from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from model_change_check.api import create_app, verify_api_key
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


def test_inspect_sync_maps_value_error_to_400(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-gcp-project")
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda *_, **__: (_ for _ in ()).throw(ValueError("bad executor configuration")),
    )
    client = TestClient(create_app())
    res = client.post("/api/inspect", json=make_inspect_request(repeats=1).model_dump())
    assert res.status_code == 400
    assert "bad executor configuration" in res.json()["detail"]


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
