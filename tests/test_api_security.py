from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from model_change_check.api import create_app
from model_change_check.schemas import TargetSpec
from conftest import StubTargetExecutor, make_inspect_request


def test_health_and_security_headers() -> None:
    client = TestClient(create_app())
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in res.headers["content-security-policy"]


def test_inspect_stream_and_html_export_escapes_xss(monkeypatch: pytest.MonkeyPatch) -> None:
    def _stub_builder(spec: TargetSpec, **_: object) -> StubTargetExecutor:
        if spec.label == "Candidate":
            return StubTargetExecutor(spec.model, fail_schema_ids={"case-001"})
        return StubTargetExecutor(spec.model)

    monkeypatch.setattr("model_change_check.inspector.build_executor", _stub_builder)
    client = TestClient(create_app())
    xss = "<script>alert('xss')</script>"
    payload = make_inspect_request(repeats=1).model_copy(update={"suite_name": xss}).model_dump()

    with client.stream("POST", "/api/inspect/stream", json=payload) as resp:
        assert resp.status_code == 200
        events = [
            json.loads(line.removeprefix("data:").strip())
            for line in resp.iter_lines()
            if line.startswith("data:")
        ]
    assert events[-1]["type"] == "complete"
    report = events[-1]["report"]
    assert report["gate"]["verdict"] == "HOLD"

    html_res = client.post("/api/report/html", json={"report": report})
    assert html_res.status_code == 200
    assert "<script>" not in html_res.text
    assert "&lt;script&gt;" in html_res.text


def test_optional_api_key_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCC_API_KEY", "test-secret-key")
    client = TestClient(create_app())
    assert client.get("/api/config").status_code == 401
    assert client.get("/api/config", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/config", headers={"X-API-Key": "test-secret-key"}).status_code == 200
