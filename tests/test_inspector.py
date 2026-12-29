from __future__ import annotations

from model_change_check import run_upgrade_check
from model_change_check.inspector import build_executor, resolve_model_pricing
from model_change_check.presets import get_presets
from model_change_check.schemas import TargetSpec


def test_regression_preset_holds_with_schema_tool_and_receipt_breakages() -> None:
    req = get_presets()["gemini-retirement-regression"]
    report = run_upgrade_check(req)
    assert report.gate.verdict == "HOLD"
    assert report.gate.schema_breakage_count == 1
    assert report.gate.tool_call_breakage_count == 1
    assert report.gate.candidate_receipt_vetoes == 2  # 1 case * 2 repeats
    assert report.changed_output_count >= 1
    assert report.cost_delta_pct is not None and report.cost_delta_pct < 0


def test_clean_preset_ships_and_reports_progress_events() -> None:
    req = get_presets()["gemini-retirement-clean"]
    events: list[dict] = []
    report = run_upgrade_check(req, on_event=events.append)
    assert report.gate.verdict == "SHIP"
    assert report.gate.schema_breakage_count == 0
    assert report.gate.tool_call_breakage_count == 0
    assert report.gate.candidate_receipt_vetoes == 0
    assert len(events) == len(req.cases) * req.repeats * 2
    assert events[-1]["completed"] == events[-1]["total"]


def test_resolve_model_pricing_uses_defaults_and_overrides() -> None:
    default_spec = TargetSpec(label="Base", model="gemini-3.5-flash-lite")
    assert resolve_model_pricing(default_spec) == (0.30, 2.50)

    prefixed_spec = TargetSpec(label="Cand", model="models/gemini-4-hydrogen")
    assert resolve_model_pricing(prefixed_spec) == (1.50, 7.50)

    override_spec = TargetSpec(
        label="Custom",
        model="gemini-helium",
        cost_per_1m_input_usd=1.0,
        cost_per_1m_output_usd=5.0,
    )
    assert resolve_model_pricing(override_spec) == (1.0, 5.0)
    ex = build_executor(override_spec, mode="vertex_gemini", project="demo-proj")
    assert getattr(ex, "cost_per_1m_input_usd") == 1.0
    assert getattr(ex, "cost_per_1m_output_usd") == 5.0

    unknown_spec = TargetSpec(label="Unknown", model="gemini-helium")
    assert resolve_model_pricing(unknown_spec) == (None, None)
