from __future__ import annotations

import threading

import pytest
from pydantic import ValidationError

from model_change_check import InspectRequest, run_upgrade_check
from model_change_check.inspector import (
    InspectionCancelledError,
    build_executor,
    resolve_model_pricing,
)
from model_change_check.schemas import TargetSpec
from conftest import StubTargetExecutor, make_inspect_request


def test_regression_holds_with_schema_tool_and_receipt_breakages() -> None:
    req = make_inspect_request(repeats=2)
    base_exec = StubTargetExecutor(req.baseline.model, cost_usd=0.0022)
    cand_exec = StubTargetExecutor(
        req.candidate.model,
        fail_schema_ids={"case-001"},
        drop_tool_ids={"case-002"},
        fabricate_receipt_ids={"case-003"},
        cost_usd=0.0018,
    )
    report = run_upgrade_check(req, baseline_executor=base_exec, candidate_executor=cand_exec)
    assert report.gate.verdict == "HOLD"
    assert report.gate.schema_breakage_count == 1
    assert report.gate.tool_call_breakage_count == 1
    assert report.gate.candidate_receipt_vetoes == 2  # 1 case * 2 repeats
    assert report.changed_output_count >= 1
    assert report.cost_delta_pct is not None and report.cost_delta_pct < 0


def test_clean_upgrade_ships_and_reports_progress_events() -> None:
    req = make_inspect_request(repeats=2)
    base_exec = StubTargetExecutor(req.baseline.model, fail_schema_ids={"case-004"}, cost_usd=0.0022)
    cand_exec = StubTargetExecutor(req.candidate.model, cost_usd=0.0016)
    events: list[dict] = []
    report = run_upgrade_check(
        req,
        baseline_executor=base_exec,
        candidate_executor=cand_exec,
        on_event=events.append,
    )
    assert report.gate.verdict == "SHIP"
    assert report.gate.schema_breakage_count == 0
    assert report.gate.tool_call_breakage_count == 0
    assert report.gate.candidate_receipt_vetoes == 0
    assert len(events) == len(req.cases) * req.repeats * 2
    assert events[-1]["completed"] == events[-1]["total"]


def test_only_vertex_gemini_mode_is_accepted() -> None:
    req_data = make_inspect_request(repeats=1).model_dump()
    req_data["mode"] = "unsupported_mode"
    with pytest.raises(ValidationError):
        InspectRequest.model_validate(req_data)

    spec = TargetSpec(label="Base", model="gemini-helium")
    with pytest.raises(ValueError, match="Unsupported execution mode"):
        build_executor(spec, mode="unsupported_mode")


def test_resolve_model_pricing_uses_defaults_and_overrides() -> None:
    default_spec = TargetSpec(label="Base", model="gemini-3.5-flash-lite")
    assert resolve_model_pricing(default_spec) == (0.30, 2.50)

    prefixed_spec = TargetSpec(label="Cand", model="models/gemini-helium")
    assert resolve_model_pricing(prefixed_spec) == (1.50, 7.50)

    override_spec = TargetSpec(
        label="Custom",
        model="gemini-helium",
        cost_per_1m_input_usd=1.0,
        cost_per_1m_output_usd=5.0,
    )
    assert resolve_model_pricing(override_spec) == (1.0, 5.0)
    ex = build_executor(override_spec, mode="vertex_gemini", project="test-gcp-project")
    assert getattr(ex, "cost_per_1m_input_usd") == 1.0
    assert getattr(ex, "cost_per_1m_output_usd") == 5.0

    helium_spec = TargetSpec(label="Helium", model="gemini-helium")
    assert resolve_model_pricing(helium_spec) == (1.50, 7.50)

    unknown_spec = TargetSpec(label="Unknown", model="gemini-custom-unpriced")
    assert resolve_model_pricing(unknown_spec) == (None, None)


def test_build_executor_rejects_unsafe_location_and_project() -> None:
    spec = TargetSpec(label="Base", model="gemini-helium")
    with pytest.raises(ValueError, match="location"):
        build_executor(spec, project="test-gcp-project", location="attacker.example/")
    with pytest.raises(ValueError, match="project"):
        build_executor(spec, project="../evil-proj", location="global")


def test_run_upgrade_check_honors_cancel_event() -> None:
    req = make_inspect_request(repeats=2)
    base_exec = StubTargetExecutor(req.baseline.model)
    cand_exec = StubTargetExecutor(req.candidate.model)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(InspectionCancelledError):
        run_upgrade_check(
            req,
            baseline_executor=base_exec,
            candidate_executor=cand_exec,
            cancel_event=cancel,
        )


def test_mid_run_cancellation_stops_before_candidate_and_suppresses_events() -> None:
    req = make_inspect_request(repeats=1).model_copy(update={"max_workers": 1})
    cancel = threading.Event()
    candidate_calls = 0
    seen_events: list[dict] = []

    class _CountingCand(StubTargetExecutor):
        def execute(self, case, *, run_index: int = 0):
            nonlocal candidate_calls
            candidate_calls += 1
            return super().execute(case, run_index=run_index)

    def _on_event(ev: dict) -> None:
        seen_events.append(ev)
        if ev["completed"] == 1:
            cancel.set()

    with pytest.raises(InspectionCancelledError):
        run_upgrade_check(
            req,
            baseline_executor=StubTargetExecutor(req.baseline.model),
            candidate_executor=_CountingCand(req.candidate.model),
            on_event=_on_event,
            cancel_event=cancel,
        )
    assert candidate_calls == 0
    assert len(seen_events) == 1


def test_progress_counts_strictly_monotonic_under_concurrent_workers() -> None:
    req = make_inspect_request(repeats=2).model_copy(update={"max_workers": 4})
    completed_seq: list[int] = []
    run_upgrade_check(
        req,
        baseline_executor=StubTargetExecutor(req.baseline.model),
        candidate_executor=StubTargetExecutor(req.candidate.model),
        on_event=lambda ev: completed_seq.append(ev["completed"]),
    )
    assert completed_seq == list(range(1, len(req.cases) * req.repeats * 2 + 1))


def test_latency_cost_deltas_and_edge_cases() -> None:
    req = make_inspect_request(repeats=2)
    base_exec = StubTargetExecutor(req.baseline.model, latency_ms=100.0, cost_usd=0.0)
    cand_exec = StubTargetExecutor(req.candidate.model, latency_ms=145.5, cost_usd=0.002)
    report = run_upgrade_check(req, baseline_executor=base_exec, candidate_executor=cand_exec)
    assert report.repeats == 2
    assert report.latency_delta_ms == 45.5
    assert report.p95_latency_delta_ms == 45.5
    # Zero baseline cost must avoid division-by-zero and return None
    assert report.cost_delta_pct is None

    # Partial pricing override uses table fallback for the unset side
    partial_spec = TargetSpec(
        label="Partial",
        model="gemini-helium",
        cost_per_1m_input_usd=1.25,
    )
    assert resolve_model_pricing(partial_spec) == (1.25, 7.50)
