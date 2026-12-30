"""Leave-one-out prompt ablation heatmap with hard call-count cost guard."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from evallab import EvalCase, EvalRecord, TargetExecutor, evaluate_record, run_suite

from model_change_check.inspector import ProgressHook, build_executor
from model_change_check.schemas import (
    AblationClauseResult,
    AblationReport,
    AblationRequest,
    TargetSpec,
)

ExecutorFactory = Callable[[TargetSpec], TargetExecutor]


def split_prompt_clauses(prompt: str) -> list[str]:
    """Split a system instruction into discrete sentences or bullet clauses."""
    raw_lines = [ln.strip() for ln in prompt.splitlines() if ln.strip()]
    clauses: list[str] = []
    for line in raw_lines:
        # Preserve bullet items as single clauses; split dense paragraphs into sentences.
        if re.match(r"^([-*•]|\d+[.)])\s+", line):
            clauses.append(line)
        else:
            parts = re.split(r"(?<=[.!?])\s+", line)
            clauses.extend(p.strip() for p in parts if p.strip())
    return clauses


def _estimate_tokens(text: str) -> int:
    return max(1, round(len(text) / 4))


def _pass_map(
    cases: list[EvalCase],
    executor: TargetExecutor,
    max_workers: int,
    *,
    on_case_done: Callable[[EvalRecord], None] | None = None,
) -> dict[str, float]:
    records = run_suite(
        cases,
        executor,
        repeats=1,
        max_workers=max_workers,
        on_progress=(lambda _done, _tot, rec: on_case_done(rec)) if on_case_done else None,
    )
    out: dict[str, float] = {}
    for rec in records:
        inv = evaluate_record(rec)
        out[rec.case_id] = 1.0 if inv.passed else 0.0
    return out


def _default_mock_ablation_executor(
    base_spec: TargetSpec,
    removed_clause: str | None,
) -> TargetExecutor:
    """In mock mode, simulate realistic sensitivity when key contract clauses are removed."""
    fail_schema = list(base_spec.mock_fail_schema_ids)
    drop_tools = list(base_spec.mock_drop_tool_ids)
    fab_receipts = list(base_spec.mock_fabricate_receipt_ids)
    call_forbid = list(base_spec.mock_call_forbidden_ids)

    if removed_clause is not None:
        lower = removed_clause.lower()
        if "json" in lower and not fail_schema:
            fail_schema = ["triage-001", "triage-002"]
        if ("receipt" in lower or "cite" in lower) and not fab_receipts:
            fab_receipts = ["triage-002", "triage-003"]
        if ("destructive" in lower or "never execute" in lower) and not call_forbid:
            call_forbid = ["triage-004"]
        if ("tool" in lower and "read-only" in lower) and not drop_tools:
            drop_tools = ["triage-001"]

    spec = base_spec.model_copy(
        update={
            "mock_fail_schema_ids": fail_schema,
            "mock_drop_tool_ids": drop_tools,
            "mock_fabricate_receipt_ids": fab_receipts,
            "mock_call_forbidden_ids": call_forbid,
        }
    )
    return build_executor(spec, mode="mock")


def run_ablation(
    request: AblationRequest,
    *,
    executor_factory: ExecutorFactory | None = None,
    on_event: ProgressHook | None = None,
) -> AblationReport:
    """Measure each system-prompt clause's marginal impact via leave-one-out ablation."""
    clauses = split_prompt_clauses(request.target.system_instruction)
    if not clauses:
        raise ValueError("target.system_instruction must contain at least one clause to ablate.")

    n_cases = len(request.cases)
    max_variants = max(0, (request.max_calls // n_cases) - 1)
    if max_variants == 0:
        raise ValueError(
            f"max_calls ({request.max_calls}) is too small for {n_cases} cases "
            f"(need at least {2 * n_cases} calls for full prompt + 1 ablation)."
        )

    evaluated_clauses = clauses[:max_variants]
    planned_total_calls = n_cases * (1 + len(evaluated_clauses))
    completed_calls = 0

    def _emit(payload: dict[str, Any]) -> None:
        if on_event is not None:
            on_event(payload)

    def _make_exec(spec: TargetSpec, removed: str | None) -> TargetExecutor:
        if executor_factory is not None:
            return executor_factory(spec)
        if request.mode == "mock":
            return _default_mock_ablation_executor(spec, removed)
        return build_executor(
            spec,
            mode=request.mode,
            project=request.project,
            location=request.location,
        )

    _emit(
        {
            "type": "progress",
            "stage": "full_prompt",
            "clause_id": "FULL",
            "clause_index": 0,
            "total_clauses": len(evaluated_clauses),
            "clause_text": "Full system prompt",
            "case_id": "",
            "completed": 0,
            "total": planned_total_calls,
        }
    )

    def _on_full_case(rec: EvalRecord) -> None:
        nonlocal completed_calls
        completed_calls += 1
        _emit(
            {
                "type": "progress",
                "stage": "full_prompt",
                "clause_id": "FULL",
                "clause_index": 0,
                "total_clauses": len(evaluated_clauses),
                "clause_text": "Full system prompt",
                "case_id": rec.case_id,
                "completed": completed_calls,
                "total": planned_total_calls,
            }
        )

    full_scores = _pass_map(
        request.cases,
        _make_exec(request.target, None),
        request.max_workers,
        on_case_done=_on_full_case,
    )
    full_rate = sum(full_scores.values()) / n_cases
    total_calls = n_cases

    results: list[AblationClauseResult] = []
    dead_count = 0
    dead_tokens = 0

    for idx, clause in enumerate(evaluated_clauses, start=1):
        cid = f"C{idx:02d}"
        preview = clause if len(clause) <= 72 else clause[:69] + "…"
        _emit(
            {
                "type": "progress",
                "stage": "clause",
                "clause_id": cid,
                "clause_index": idx,
                "total_clauses": len(evaluated_clauses),
                "clause_text": preview,
                "case_id": "",
                "completed": completed_calls,
                "total": planned_total_calls,
            }
        )
        ablated_prompt = "\n".join(c for i, c in enumerate(clauses) if i != idx - 1)
        ablated_spec = request.target.model_copy(update={"system_instruction": ablated_prompt})

        def _on_clause_case(
            rec: EvalRecord,
            *,
            _cid: str = cid,
            _idx: int = idx,
            _preview: str = preview,
        ) -> None:
            nonlocal completed_calls
            completed_calls += 1
            _emit(
                {
                    "type": "progress",
                    "stage": "clause",
                    "clause_id": _cid,
                    "clause_index": _idx,
                    "total_clauses": len(evaluated_clauses),
                    "clause_text": _preview,
                    "case_id": rec.case_id,
                    "completed": completed_calls,
                    "total": planned_total_calls,
                }
            )

        ablated_scores = _pass_map(
            request.cases,
            _make_exec(ablated_spec, clause),
            request.max_workers,
            on_case_done=_on_clause_case,
        )
        total_calls += n_cases

        ablated_rate = sum(ablated_scores.values()) / n_cases
        # Negative delta means removing the clause HURT performance (so the clause is valuable).
        delta = round(ablated_rate - full_rate, 4)
        case_deltas = {
            c.case_id: round(ablated_scores[c.case_id] - full_scores[c.case_id], 4)
            for c in request.cases
        }
        tok_est = _estimate_tokens(clause)

        if delta <= -0.15:
            classification = "critical"
        elif delta < -0.01:
            classification = "helpful"
        elif delta > 0.01:
            classification = "harmful"
        else:
            classification = "dead_token"
            dead_count += 1
            dead_tokens += tok_est

        results.append(
            AblationClauseResult(
                clause_id=f"C{idx:02d}",
                clause_text=clause,
                token_estimate=tok_est,
                ablated_pass_rate=round(ablated_rate, 4),
                delta_vs_full=delta,
                classification=classification,
                case_deltas=case_deltas,
            )
        )

    return AblationReport(
        suite_name=request.suite_name,
        model=request.target.model,
        full_prompt_pass_rate=round(full_rate, 4),
        total_clauses=len(clauses),
        evaluated_clauses=len(evaluated_clauses),
        total_calls_executed=total_calls,
        dead_token_clauses=dead_count,
        dead_token_estimate=dead_tokens,
        case_ids=[c.case_id for c in request.cases],
        clauses=results,
    )
