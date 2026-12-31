from __future__ import annotations

import stat
from pathlib import Path

import pytest
from typer.testing import CliRunner

from model_change_check.cli import app
from model_change_check.inspector import run_upgrade_check
from model_change_check.report import render_upgrade_markdown
from model_change_check.schemas import TargetSpec
from conftest import StubTargetExecutor, make_inspect_request

runner = CliRunner()


def test_cli_inspect_holds_and_writes_json(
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

    json_out = tmp_path / "report.json"
    res = runner.invoke(app, ["inspect", str(suite_path), "--json", str(json_out)])
    assert res.exit_code == 1
    assert "HOLD" in res.stdout
    assert json_out.is_file()
    assert '"verdict": "HOLD"' in json_out.read_text(encoding="utf-8")
    # Sensitive report file must be owner-only (0600)
    assert stat.S_IMODE(json_out.stat().st_mode) == 0o600


def test_cli_rejects_yaml_alias_bomb(tmp_path: Path) -> None:
    yaml_bomb = tmp_path / "bomb.yaml"
    yaml_bomb.write_text("a: &a ['lol', 'lol']\nb: [*a, *a]\n", encoding="utf-8")
    res = runner.invoke(app, ["inspect", str(yaml_bomb)])
    assert res.exit_code == 2
    assert "aliases are not allowed" in res.output


def test_cli_ship_yaml_and_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import yaml

    suite_data = make_inspect_request(repeats=1).model_dump()
    suite_path = tmp_path / "suite.yaml"
    suite_path.write_text(yaml.safe_dump(suite_data), encoding="utf-8")

    captured: list[tuple[str, str | None, str]] = []

    def _capture_builder(
        spec: TargetSpec, *, project: str | None = None, location: str = "global", **_: object
    ) -> StubTargetExecutor:
        captured.append((spec.model, project, location))
        return StubTargetExecutor(spec.model)

    monkeypatch.setattr("model_change_check.inspector.build_executor", _capture_builder)

    res = runner.invoke(
        app,
        [
            "inspect",
            str(suite_path),
            "--project",
            "override-proj-123",
            "--location",
            "europe-west1",
            "--baseline-model",
            "gemini-3.8-flash",
            "--candidate-model",
            "gemini-4-neon",
            "--repeats",
            "2",
        ],
    )
    assert res.exit_code == 0
    assert "SHIP" in res.stdout
    assert captured == [
        ("gemini-3.8-flash", "override-proj-123", "europe-west1"),
        ("gemini-4-neon", "override-proj-123", "europe-west1"),
    ]


def test_cli_json_write_error_and_non_mapping_yaml_exit_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Non-mapping YAML list must raise Expected object/mapping (exit 2), not coerce to {}
    bad_yaml = tmp_path / "list.yaml"
    bad_yaml.write_text("- item1\n- item2\n", encoding="utf-8")
    r_bad = runner.invoke(app, ["inspect", str(bad_yaml)])
    assert r_bad.exit_code == 2
    assert "Expected object/mapping" in r_bad.output

    # Passing a directory as --json must fail with exit code 2 (not collide with HOLD=1)
    suite_path = tmp_path / "suite.json"
    suite_path.write_text(make_inspect_request(repeats=1).model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(
        "model_change_check.inspector.build_executor",
        lambda spec, **_: StubTargetExecutor(spec.model),
    )
    out_dir = tmp_path / "existing_dir"
    out_dir.mkdir()
    r_dir = runner.invoke(app, ["inspect", str(suite_path), "--json", str(out_dir)])
    assert r_dir.exit_code == 2
    assert "Error writing JSON report" in r_dir.output


def test_cli_missing_oversized_empty_and_bad_override_exit_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Missing suite file
    r_missing = runner.invoke(app, ["inspect", str(tmp_path / "missing.json")])
    assert r_missing.exit_code == 2

    # Oversized suite file
    big_file = tmp_path / "big.json"
    big_file.write_text('{"x":"' + "a" * 200 + '"}', encoding="utf-8")
    monkeypatch.setattr("model_change_check.cli.MAX_SUITE_FILE_BYTES", 50)
    r_big = runner.invoke(app, ["inspect", str(big_file)])
    assert r_big.exit_code == 2
    assert "maximum allowed size" in r_big.output
    monkeypatch.setattr("model_change_check.cli.MAX_SUITE_FILE_BYTES", 5 * 1024 * 1024)

    # Empty YAML file -> fails InspectRequest validation with exit 2
    empty_yaml = tmp_path / "empty.yaml"
    empty_yaml.write_text("", encoding="utf-8")
    r_empty = runner.invoke(app, ["inspect", str(empty_yaml)])
    assert r_empty.exit_code == 2

    # --baseline-model against suite missing baseline mapping fails clearly with exit 2
    no_base = tmp_path / "no_base.json"
    no_base.write_text("{}", encoding="utf-8")
    r_override = runner.invoke(
        app, ["inspect", str(no_base), "--baseline-model", "gemini-helium"]
    )
    assert r_override.exit_code == 2
    assert "--baseline-model requires" in r_override.output


def test_markdown_report_escapes_untrusted_violations() -> None:
    req = make_inspect_request(repeats=1).model_copy(
        update={"suite_name": "suite | [evil](https://evil.example)\n<img src=x>"}
    )
    base_exec = StubTargetExecutor(req.baseline.model)
    cand_exec = StubTargetExecutor(req.candidate.model, fabricate_receipt_ids={"case-001"})
    report = run_upgrade_check(req, baseline_executor=base_exec, candidate_executor=cand_exec)
    # Simulate an LLM-injected Markdown link/table breakout inside candidate_violations
    report.output_diffs[0].candidate_violations.append(
        "ungrounded_receipt:x | ![](https://attacker.example/leak)\n<script>alert(1)</script>"
    )
    md = render_upgrade_markdown(report)
    assert "<img src=x>" not in md
    assert "<script>" not in md
    assert "![](https://attacker.example/leak)" not in md
    assert r"\!\[\\\]" not in md  # ensure clean escaping without double-escaping bugs
    assert r"\!\[\]\(https://attacker\.example/leak\)" in md
