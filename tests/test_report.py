from __future__ import annotations

from model_change_check.inspector import run_upgrade_check
from model_change_check.report import render_upgrade_markdown
from conftest import StubTargetExecutor, make_inspect_request


def test_render_upgrade_markdown_ship_and_none_metrics() -> None:
    req = make_inspect_request(repeats=1)
    base_exec = StubTargetExecutor(req.baseline.model, cost_usd=0.0, latency_ms=100.0)
    cand_exec = StubTargetExecutor(req.candidate.model, cost_usd=0.0, latency_ms=80.0)
    report = run_upgrade_check(req, baseline_executor=base_exec, candidate_executor=cand_exec)
    report = report.model_copy(
        update={
            "latency_delta_ms": None,
            "p95_latency_delta_ms": None,
            "cost_delta_pct": None,
        }
    )
    md = render_upgrade_markdown(report)
    assert "# Model-Change Check Release Report — SHIP" in md
    assert "n/a" in md
    assert "| `case-001` | `grp-a` | 100% | 100% | No | unchanged | — |" in md


def test_render_upgrade_markdown_hold_with_violations_and_changed_outputs() -> None:
    req = make_inspect_request(repeats=1)
    base_exec = StubTargetExecutor(req.baseline.model, cost_usd=0.002, latency_ms=100.0)
    cand_exec = StubTargetExecutor(
        req.candidate.model,
        fail_schema_ids={"case-001"},
        cost_usd=0.003,
        latency_ms=150.0,
    )
    report = run_upgrade_check(req, baseline_executor=base_exec, candidate_executor=cand_exec)
    md = render_upgrade_markdown(report)
    assert "# Model-Change Check Release Report — HOLD" in md
    assert "+50.0%" in md
    assert "+50.0 ms" in md
    assert "| `case-001` | `grp-a` | 100% | 0% | Yes | regressed |" in md
    assert "invalid\\_json\\_output" in md
