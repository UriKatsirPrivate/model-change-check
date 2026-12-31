"""Upgrade replay orchestrator built directly on evallab.run_suite and evallab.gate."""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from evallab import (
    EvalCase,
    EvalRecord,
    ExecutionResult,
    GeminiTargetExecutor,
    TargetExecutor,
    gate,
    run_suite,
)

from model_change_check.schemas import (
    ALLOWED_VERTEX_LOCATIONS,
    GCP_PROJECT_ID_RE,
    MODEL_ID_RE,
    VERTEX_LOCATION_RE,
    InspectRequest,
    OutputChangeDiff,
    TargetSpec,
    UpgradeReport,
    normalize_model_id,
)

ProgressHook = Callable[[dict[str, Any]], None]


class InspectionCancelledError(RuntimeError):
    """Raised when an in-flight upgrade inspection is cancelled cooperatively."""


class _CancellableExecutor:
    """Thin TargetExecutor proxy that aborts pending trials once cancel_event is set."""

    def __init__(self, inner: TargetExecutor, cancel_event: threading.Event) -> None:
        self._inner = inner
        self._cancel_event = cancel_event
        self.model_name = inner.model_name

    def execute(self, case: EvalCase, *, run_index: int = 0) -> ExecutionResult:
        if self._cancel_event.is_set():
            raise InspectionCancelledError("Inspection cancelled.")
        result = self._inner.execute(case, run_index=run_index)
        if self._cancel_event.is_set():
            raise InspectionCancelledError("Inspection cancelled.")
        return result


# Standard-tier USD pricing per 1M input / output tokens (Gemini API docs).
# Callers can override per target via TargetSpec.cost_per_1m_input_usd / cost_per_1m_output_usd.
GEMINI_MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    "gemini-4-carbon": (4.00, 20.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-helium": (1.50, 7.50),
    "gemini-3.8-flash": (1.50, 7.50),
    "gemini-3.7-flash": (1.50, 7.50),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
}


def resolve_model_pricing(spec: TargetSpec) -> tuple[float | None, float | None]:
    """Resolve (input_per_1m_usd, output_per_1m_usd) from explicit overrides or known Gemini table."""
    if spec.cost_per_1m_input_usd is not None and spec.cost_per_1m_output_usd is not None:
        return (spec.cost_per_1m_input_usd, spec.cost_per_1m_output_usd)
    normalized = normalize_model_id(spec.model)
    default_rates = GEMINI_MODEL_PRICING_PER_1M_USD.get(normalized)
    if default_rates is None:
        return (spec.cost_per_1m_input_usd, spec.cost_per_1m_output_usd)
    return (
        spec.cost_per_1m_input_usd if spec.cost_per_1m_input_usd is not None else default_rates[0],
        spec.cost_per_1m_output_usd if spec.cost_per_1m_output_usd is not None else default_rates[1],
    )


def build_executor(
    spec: TargetSpec,
    *,
    mode: str = "vertex_gemini",
    project: str | None = None,
    location: str = "global",
) -> TargetExecutor:
    """Create a live Vertex AI GeminiTargetExecutor with defense-in-depth validation."""
    if mode != "vertex_gemini":
        raise ValueError(f"Unsupported execution mode: {mode!r}")

    clean_location = location.strip().lower()
    if not VERTEX_LOCATION_RE.fullmatch(clean_location) or clean_location not in ALLOWED_VERTEX_LOCATIONS:
        raise ValueError(f"Unsupported or invalid Vertex AI location: {location!r}")

    clean_project: str | None = None
    if project is not None and project.strip():
        clean_project = project.strip()
        if not GCP_PROJECT_ID_RE.fullmatch(clean_project):
            raise ValueError(f"Invalid GCP project ID: {project!r}")

    clean_model = spec.model.strip()
    if not MODEL_ID_RE.fullmatch(clean_model):
        raise ValueError(f"Invalid model identifier: {spec.model!r}")

    cost_in, cost_out = resolve_model_pricing(spec)
    return GeminiTargetExecutor(
        model=clean_model,
        system_instruction=spec.system_instruction or "Respond concisely and accurately.",
        vertexai=True,
        project=clean_project,
        location=clean_location,
        temperature=spec.temperature,
        max_output_tokens=spec.max_output_tokens,
        thinking_level=spec.thinking_level,
        cost_per_1m_input_usd=cost_in,
        cost_per_1m_output_usd=cost_out,
    )


def _first_output_by_case(records: list[EvalRecord]) -> dict[str, str]:
    grouped: dict[str, list[EvalRecord]] = defaultdict(list)
    for rec in records:
        grouped[rec.case_id].append(rec)
    out: dict[str, str] = {}
    for cid, recs in grouped.items():
        first = min(recs, key=lambda r: r.run_index)
        out[cid] = first.output_text
    return out


def run_upgrade_check(
    request: InspectRequest,
    *,
    baseline_executor: TargetExecutor | None = None,
    candidate_executor: TargetExecutor | None = None,
    on_event: ProgressHook | None = None,
    cancel_event: threading.Event | None = None,
) -> UpgradeReport:
    """Replay all cases across baseline & candidate, gate with evallab, and compute diffs."""
    if cancel_event is not None and cancel_event.is_set():
        raise InspectionCancelledError("Inspection cancelled.")

    base_exec = baseline_executor or build_executor(
        request.baseline,
        mode=request.mode,
        project=request.project,
        location=request.location,
    )
    cand_exec = candidate_executor or build_executor(
        request.candidate,
        mode=request.mode,
        project=request.project,
        location=request.location,
    )

    if cancel_event is not None:
        base_exec = _CancellableExecutor(base_exec, cancel_event)
        cand_exec = _CancellableExecutor(cand_exec, cancel_event)

    total_trials = len(request.cases) * request.repeats * 2
    completed = 0
    progress_lock = threading.Lock()

    def _emit_progress(stage: str, rec: EvalRecord) -> None:
        nonlocal completed
        if cancel_event is not None and cancel_event.is_set():
            return
        with progress_lock:
            completed += 1
            done_count = completed
        if on_event is not None:
            on_event(
                {
                    "type": "progress",
                    "stage": stage,
                    "case_id": rec.case_id,
                    "run_index": rec.run_index,
                    "completed": done_count,
                    "total": total_trials,
                }
            )

    base_records = run_suite(
        request.cases,
        base_exec,
        repeats=request.repeats,
        max_workers=request.max_workers,
        on_progress=lambda _done, _tot, rec: _emit_progress("baseline", rec),
    )
    if cancel_event is not None and cancel_event.is_set():
        raise InspectionCancelledError("Inspection cancelled.")

    cand_records = run_suite(
        request.cases,
        cand_exec,
        repeats=request.repeats,
        max_workers=request.max_workers,
        on_progress=lambda _done, _tot, rec: _emit_progress("candidate", rec),
    )
    if cancel_event is not None and cancel_event.is_set():
        raise InspectionCancelledError("Inspection cancelled.")

    gate_report = gate(base_records, cand_records, request.gate_config)

    base_outputs = _first_output_by_case(base_records)
    cand_outputs = _first_output_by_case(cand_records)

    output_diffs: list[OutputChangeDiff] = []
    changed_count = 0
    for cmp in gate_report.cases:
        b_txt = base_outputs.get(cmp.case_id, "")
        c_txt = cand_outputs.get(cmp.case_id, "")
        changed = b_txt.strip() != c_txt.strip()
        if changed:
            changed_count += 1
        output_diffs.append(
            OutputChangeDiff(
                case_id=cmp.case_id,
                group_id=cmp.group_id,
                direction=cmp.direction,
                output_changed=changed,
                baseline_output=b_txt,
                candidate_output=c_txt,
                baseline_pass_rate=cmp.baseline_pass_rate,
                candidate_pass_rate=cmp.candidate_pass_rate,
                candidate_violations=cmp.candidate_violations,
            )
        )

    latency_delta: float | None = None
    if (
        gate_report.baseline_mean_latency_ms is not None
        and gate_report.candidate_mean_latency_ms is not None
    ):
        latency_delta = round(
            gate_report.candidate_mean_latency_ms - gate_report.baseline_mean_latency_ms, 2
        )

    p95_delta: float | None = None
    if (
        gate_report.baseline_p95_latency_ms is not None
        and gate_report.candidate_p95_latency_ms is not None
    ):
        p95_delta = round(
            gate_report.candidate_p95_latency_ms - gate_report.baseline_p95_latency_ms, 2
        )

    cost_delta_pct: float | None = None
    if (
        gate_report.baseline_mean_cost_usd
        and gate_report.candidate_mean_cost_usd is not None
    ):
        cost_delta_pct = round(
            ((gate_report.candidate_mean_cost_usd - gate_report.baseline_mean_cost_usd)
             / gate_report.baseline_mean_cost_usd)
            * 100.0,
            2,
        )

    if gate_report.verdict == "SHIP":
        recommendation = (
            f"SHIP {request.candidate.model}: cleared statistical gate "
            f"(Δ {gate_report.delta_pass_rate:+.1%}), zero schema/tool/receipt regressions."
        )
    else:
        recommendation = (
            f"HOLD {request.candidate.model} (keep {request.baseline.model}): "
            + " ".join(gate_report.reasons)
        )

    return UpgradeReport(
        suite_name=request.suite_name,
        mode=request.mode,
        repeats=request.repeats,
        baseline_label=request.baseline.label,
        baseline_model=request.baseline.model,
        candidate_label=request.candidate.label,
        candidate_model=request.candidate.model,
        gate=gate_report,
        changed_output_count=changed_count,
        latency_delta_ms=latency_delta,
        p95_latency_delta_ms=p95_delta,
        cost_delta_pct=cost_delta_pct,
        output_diffs=output_diffs,
        recommendation=recommendation,
    )
