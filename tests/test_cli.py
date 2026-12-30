from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from model_change_check.cli import app
from model_change_check.schemas import TargetSpec
from conftest import StubTargetExecutor, make_inspect_request

runner = CliRunner()


def test_cli_inspect_holds_and_writes_html(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suite_path = tmp_path / "suite.json"
    suite_path.write_text(make_inspect_request(repeats=1).model_dump_json(indent=2), encoding="utf-8")

    def _stub_builder(spec: TargetSpec, **_: object) -> StubTargetExecutor:
        if spec.label == "Candidate":
            return StubTargetExecutor(spec.model, fail_schema_ids={"case-001"})
        return StubTargetExecutor(spec.model)

    monkeypatch.setattr("model_change_check.inspector.build_executor", _stub_builder)

    html_out = tmp_path / "report.html"
    res = runner.invoke(app, ["inspect", str(suite_path), "--html", str(html_out)])
    assert res.exit_code == 1
    assert "HOLD" in res.stdout
    assert html_out.is_file()
    assert "Model-Change Check" in html_out.read_text(encoding="utf-8")
