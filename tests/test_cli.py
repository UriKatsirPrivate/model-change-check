from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from model_change_check.cli import app

runner = CliRunner()
SUITE = Path(__file__).resolve().parents[1] / "examples" / "upgrade_suite.json"


def test_cli_inspect_holds_on_example_fixture(tmp_path: Path) -> None:
    html_out = tmp_path / "report.html"
    res = runner.invoke(app, ["inspect", str(SUITE), "--mode", "mock", "--html", str(html_out)])
    assert res.exit_code == 1
    assert "HOLD" in res.stdout
    assert html_out.is_file()
    assert "Model-Change Check" in html_out.read_text(encoding="utf-8")


def test_cli_ablate_runs_and_writes_json(tmp_path: Path) -> None:
    json_out = tmp_path / "ablation.json"
    res = runner.invoke(app, ["ablate", str(SUITE), "--max-calls", "60", "--json", str(json_out)])
    assert res.exit_code == 0
    assert "dead clauses=" in res.stdout
    assert json_out.is_file()
