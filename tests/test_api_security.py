from __future__ import annotations

import asyncio
import json
import threading

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from model_change_check.api import (
    _SlidingWindowRateLimiter,
    _enqueue_evicting,
    create_app,
    verify_api_key,
)
from model_change_check.inspector import RequestConfigError
from model_change_check.schemas import TargetSpec
from conftest import StubTargetExecutor, make_inspect_request


def test_health_and_security_headers() -> None:
    client = TestClient(create_app())
    res = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert "camera=()" in res.headers["permissions-policy"]
    assert "default-src 'self'" in res.headers["content-security-policy"]
    assert "form-action 'self'" in res.headers["content-security-policy"]
    assert "max-age=31536000" in res.headers["strict-transport-security"]


def test_openapi_disabled_by_default_and_api_no_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "secret-prod-project-123")
    client = TestClient(create_app())
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404

    cfg = client.get("/api/config")
    assert cfg.status_code == 200
    assert cfg.headers["cache-control"] == "no-store"
    body = cfg.json()
    assert body["project_locked"] is True
    assert body["project_configured"] is True
    assert "secret-prod-project-123" not in cfg.text


def test_inspect_sync_and_stream_ship_and_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")

    def _hold_builder(spec: TargetSpec, **_: object) -> StubTargetExecutor:
        if spec.label == "Candidate":
            return StubTargetExecutor(spec.model, fail_schema_ids={"case-001"})
        return StubTargetExecutor(spec.model)

    monkeypatch.setattr("model_change_check.inspector.build_executor", _hold_builder)
    client = TestClient(create_app())
    payload = make_inspect_request(repeats=1).model_dump()

    # Sync endpoint happy path (HOLD)
    sync_res = client.post("/api/inspect", json=payload)
    assert sync_res.status_code == 200
    assert sync_res.headers["cache-control"] == "no-store"
    sync_body = sync_res.json()
    assert sync_body["gate"]["verdict"] == "HOLD"
    assert sync_body["repeats"] == 1

    # Stream endpoint (HOLD) with exact monotonic progress counts
    with client.stream("POST", "/api/inspect/stream", json=payload) as resp:
        assert resp.status_code == 200
        assert resp.headers["cache-control"] == "no-store"
        events = [
            json.loads(line.removeprefix("data:").strip())
            for line in resp.iter_lines()
            if line.startswith("data:")
        ]
    progress = [ev for ev in events if ev["type"] == "progress"]
    expected_total = len(payload["cases"]) * payload["repeats"] * 2
    assert len(progress) == expected_total
    assert [ev["completed"] for ev in progress] == list(range(1, expected_total + 1))
    assert events[-1]["type"] == "complete"
    assert events[-1]["report"]["gate"]["verdict"] == "HOLD"

    # Stream endpoint (SHIP)
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda spec, **_: StubTargetExecutor(spec.model),
    )
    with client.stream("POST", "/api/inspect/stream", json=payload) as resp:
        assert resp.status_code == 200
        ship_events = [
            json.loads(line.removeprefix("data:").strip())
            for line in resp.iter_lines()
            if line.startswith("data:")
        ]
    assert ship_events[-1]["type"] == "complete"
    assert ship_events[-1]["report"]["gate"]["verdict"] == "SHIP"


def test_inspect_sync_maps_request_config_error_and_sanitizes_value_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda *_, **__: (_ for _ in ()).throw(RequestConfigError("bad executor configuration")),
    )
    client = TestClient(create_app())
    res = client.post("/api/inspect", json=make_inspect_request(repeats=1).model_dump())
    assert res.status_code == 400
    assert "bad executor configuration" in res.json()["detail"]

    # Unexpected generic ValueError from downstream libraries must be sanitized (502, no leak)
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda *_, **__: (_ for _ in ()).throw(ValueError("INTERNAL_LIB_VALUE_LEAK_999")),
    )
    res2 = client.post("/api/inspect", json=make_inspect_request(repeats=1).model_dump())
    assert res2.status_code == 502
    assert "INTERNAL_LIB_VALUE_LEAK_999" not in res2.text


def test_optional_and_required_api_key_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    monkeypatch.setenv("MCC_API_KEY", "test-secret-key")
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda spec, **_: StubTargetExecutor(spec.model),
    )
    client = TestClient(create_app())
    payload = make_inspect_request(repeats=1).model_dump()

    # Enforce API key across all /api/* routes (including non-ASCII -> 401, not 500 TypeError)
    assert client.get("/api/config").status_code == 401
    assert client.get("/api/config", headers={"X-API-Key": "wrong"}).status_code == 401
    with pytest.raises(HTTPException) as non_ascii_exc:
        verify_api_key("clé-non-ascii")
    assert non_ascii_exc.value.status_code == 401
    assert client.get("/api/config", headers={"X-API-Key": "test-secret-key"}).status_code == 200

    assert client.post("/api/inspect", json=payload).status_code == 401
    assert (
        client.post(
            "/api/inspect", json=payload, headers={"X-API-Key": "test-secret-key"}
        ).status_code
        == 200
    )
    assert client.post("/api/inspect/stream", json=payload).status_code == 401

    monkeypatch.delenv("MCC_API_KEY")
    monkeypatch.setenv("MCC_REQUIRE_API_KEY", "1")
    assert client.get("/api/config").status_code == 503


@pytest.mark.parametrize(
    "bad_location",
    [
        "attacker.example/",
        "attacker.example#",
        "us-central1?foo=bar",
        "evil.example@",
        "not-a-real-region99",
    ],
)
def test_ssrf_location_payloads_rejected(
    monkeypatch: pytest.MonkeyPatch, bad_location: str
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    client = TestClient(create_app())
    payload = make_inspect_request(repeats=1).model_dump()
    payload["location"] = bad_location
    res = client.post("/api/inspect", json=payload)
    assert res.status_code == 422
    assert "input" not in json.dumps(res.json())


def test_project_locking_and_path_injection_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "server-locked-proj")
    client = TestClient(create_app())

    # Path traversal in project is rejected at schema validation (422)
    payload = make_inspect_request(repeats=1).model_dump()
    payload["project"] = "../other-project"
    assert client.post("/api/inspect", json=payload).status_code == 422

    # Valid-format different project is rejected by server lock (403)
    payload["project"] = "some-other-project"
    res = client.post("/api/inspect", json=payload)
    assert res.status_code == 403


def test_model_allowlist_and_case_bounds_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    client = TestClient(create_app())

    # Unlisted model rejected
    payload = make_inspect_request(repeats=1).model_dump()
    payload["candidate"]["model"] = "gemini-unlisted-model"
    assert client.post("/api/inspect", json=payload).status_code == 400

    # Oversized prompt rejected
    payload = make_inspect_request(repeats=1).model_dump()
    payload["cases"][0]["prompt"] = "x" * 20_000
    assert client.post("/api/inspect", json=payload).status_code == 422

    # Excessive bootstrap_samples rejected
    payload = make_inspect_request(repeats=1).model_dump()
    payload["gate_config"]["bootstrap_samples"] = 50_000
    assert client.post("/api/inspect", json=payload).status_code == 422

    # Oversized HTTP body (> 512 KiB) rejected with 413
    oversized_body = '{"pad":"' + ("a" * (600 * 1024)) + '"}'
    big_res = client.post(
        "/api/inspect",
        content=oversized_body,
        headers={"Content-Type": "application/json"},
    )
    assert big_res.status_code == 413


def test_nan_json_returns_422_and_never_500(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    client = TestClient(create_app())
    res = client.post(
        "/api/inspect",
        content='{"baseline":{"label":"a","model":"gemini-helium","temperature":NaN}}',
        headers={"Content-Type": "application/json"},
    )
    assert res.status_code == 422


def test_dns_rebinding_host_and_cross_origin_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    client = TestClient(create_app())

    # Untrusted Host header blocked by TrustedHostMiddleware
    bad_host = client.get("/api/config", headers={"Host": "evil-rebind.example"})
    assert bad_host.status_code == 400

    # Cross-origin browser POST rejected with 403
    payload = make_inspect_request(repeats=1).model_dump()
    bad_origin = client.post(
        "/api/inspect",
        json=payload,
        headers={"Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Cross-scheme Origin (http against effective https under Cloud Run) rejected with 403
    monkeypatch.setenv("K_SERVICE", "model-change-check")
    monkeypatch.setenv("MCC_ALLOWED_HOSTS", "testserver")
    https_client = TestClient(create_app())
    cross_scheme = https_client.post(
        "/api/inspect",
        json=payload,
        headers={"Origin": "http://testserver", "X-Forwarded-Proto": "https"},
    )
    assert cross_scheme.status_code == 403

    # Same-origin https POST passes Origin check
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda spec, **_: StubTargetExecutor(spec.model),
    )
    same_origin = https_client.post(
        "/api/inspect",
        json=payload,
        headers={"Origin": "https://testserver", "X-Forwarded-Proto": "https"},
    )
    assert same_origin.status_code == 200


def test_rate_limit_and_sanitized_upstream_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    monkeypatch.setenv("MCC_RATE_LIMIT_PER_MIN", "2")

    def _boom(spec: TargetSpec, **_: object) -> StubTargetExecutor:
        raise RuntimeError("INTERNAL_SECRET_TOKEN_LEAK_12345")

    monkeypatch.setattr("model_change_check.inspector.build_executor", _boom)
    client = TestClient(create_app())
    payload = make_inspect_request(repeats=1).model_dump()

    # Sync endpoint sanitizes internal RuntimeError
    r1 = client.post("/api/inspect", json=payload)
    assert r1.status_code == 502
    assert "INTERNAL_SECRET_TOKEN_LEAK_12345" not in r1.text

    # Stream endpoint also sanitizes internal RuntimeError
    with client.stream("POST", "/api/inspect/stream", json=payload) as r2:
        assert r2.status_code == 200
        body = "".join(r2.iter_text())
        assert "INTERNAL_SECRET_TOKEN_LEAK_12345" not in body
        assert '"type": "error"' in body

    # 3rd request within window hits rate limit
    r3 = client.post("/api/inspect", json=payload)
    assert r3.status_code == 429
    assert r3.headers.get("retry-after") == "60"


def test_allowed_projects_multi_and_unconfigured_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCC_ALLOWED_PROJECTS", "proj-alpha-1,proj-beta-2")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-alpha-1")
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda spec, **_: StubTargetExecutor(spec.model),
    )
    client = TestClient(create_app())

    cfg = client.get("/api/config").json()
    assert cfg["project_locked"] is False
    assert cfg["allowed_projects"] == ["proj-alpha-1", "proj-beta-2"]

    payload = make_inspect_request(repeats=1).model_dump()
    payload["project"] = "proj-beta-2"
    assert client.post("/api/inspect", json=payload).status_code == 200

    payload["project"] = "proj-gamma-3"
    assert client.post("/api/inspect", json=payload).status_code == 403

    # Unconfigured project returns 503
    monkeypatch.delenv("MCC_ALLOWED_PROJECTS")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    monkeypatch.setattr("model_change_check.api.detect_default_project", lambda: None)
    unconfigured_client = TestClient(create_app())
    payload["project"] = None
    assert unconfigured_client.post("/api/inspect", json=payload).status_code == 503


def test_timeout_holds_semaphore_until_worker_thread_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    monkeypatch.setenv("MCC_MAX_CONCURRENT_INSPECTIONS", "1")
    monkeypatch.setenv("MCC_INSPECT_TIMEOUT_SEC", "5")
    # Force a very short timeout via module-level helper patch so test finishes in <0.5s
    monkeypatch.setattr(
        "model_change_check.api._parse_positive_int_env",
        lambda name, default, **kw: 1
        if name == "MCC_MAX_CONCURRENT_INSPECTIONS"
        else (100 if name == "MCC_RATE_LIMIT_PER_MIN" else 0.05),
    )

    entered = threading.Event()
    release_thread = threading.Event()

    def _blocking_run(req: object, **_: object) -> object:
        entered.set()
        release_thread.wait(timeout=5.0)
        raise RuntimeError("unblocked after timeout")

    monkeypatch.setattr("model_change_check.api.run_upgrade_check", _blocking_run)
    payload = make_inspect_request(repeats=1).model_dump()

    with TestClient(create_app()) as client:
        # First call times out with 504 while worker thread is still blocked
        r1 = client.post("/api/inspect", json=payload)
        assert r1.status_code == 504
        assert entered.is_set()

        # Slot must STILL be held while background thread is running -> 429 Retry-After: 5
        r2 = client.post("/api/inspect", json=payload)
        assert r2.status_code == 429
        assert r2.headers.get("retry-after") == "5"

        # Unblock worker thread, wait briefly for cleanup, then next request succeeds
        release_thread.set()
        monkeypatch.setattr(
            "model_change_check.api.run_upgrade_check",
            lambda req, **_: __import__(
                "model_change_check.inspector", fromlist=["run_upgrade_check"]
            ).run_upgrade_check(
                req,
                baseline_executor=StubTargetExecutor(req.baseline.model),
                candidate_executor=StubTargetExecutor(req.candidate.model),
            ),
        )
        # Allow event loop to process thread-side call_soon_threadsafe release
        r3 = None
        for _ in range(50):
            r3 = client.post("/api/inspect", json=payload)
            if r3.status_code == 200:
                break
        assert r3 is not None and r3.status_code == 200


def test_sse_queue_eviction_and_rate_limiter_lru() -> None:
    q: asyncio.Queue[dict | None] = asyncio.Queue(maxsize=2)
    _enqueue_evicting(q, {"type": "progress", "completed": 1})
    _enqueue_evicting(q, {"type": "progress", "completed": 2})
    # Queue is full; terminal event must evict oldest without blocking
    _enqueue_evicting(q, {"type": "complete"})
    items = [q.get_nowait(), q.get_nowait()]
    assert items == [{"type": "progress", "completed": 2}, {"type": "complete"}]

    limiter = _SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0, max_keys=2)
    assert limiter.allow("a") is True
    assert limiter.allow("b") is True
    assert limiter.allow("a") is True  # promotes 'a' as MRU, 'b' is LRU
    assert limiter.allow("a") is False  # 'a' hit cap
    assert limiter.allow("c") is True  # evicts LRU 'b', keeps 'a'
    assert limiter.allow("a") is False  # 'a' still tracked and capped
