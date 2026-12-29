from __future__ import annotations

import pytest

from model_change_check import AblationRequest, run_ablation, split_prompt_clauses
from model_change_check.presets import get_presets


def test_split_prompt_clauses_handles_sentences_and_bullets() -> None:
    prompt = "- Keep JSON valid.\n- Cite receipts.\nFirst sentence. Second sentence!"
    clauses = split_prompt_clauses(prompt)
    assert clauses == [
        "- Keep JSON valid.",
        "- Cite receipts.",
        "First sentence.",
        "Second sentence!",
    ]


def test_ablation_detects_critical_vs_dead_token_clauses() -> None:
    preset = get_presets()["gemini-retirement-clean"]
    req = AblationRequest(
        suite_name="ablation-test",
        mode="mock",
        target=preset.candidate,
        cases=preset.cases,
        max_calls=120,
    )
    report = run_ablation(req)
    assert report.full_prompt_pass_rate == 1.0
    assert report.dead_token_clauses >= 1
    classes = {cl.classification for cl in report.clauses}
    assert "critical" in classes
    assert "dead_token" in classes
    assert report.total_calls_executed <= req.max_calls


def test_ablation_enforces_hard_max_calls_guard() -> None:
    preset = get_presets()["gemini-retirement-clean"]
    req = AblationRequest(
        suite_name="tiny-budget",
        mode="mock",
        target=preset.candidate,
        cases=preset.cases,
        max_calls=12,  # 6 cases -> full (6) + 1 variant (6) = 12 max
    )
    report = run_ablation(req)
    assert report.evaluated_clauses == 1
    assert report.total_calls_executed == 12

    too_small = req.model_copy(update={"max_calls": 6})
    with pytest.raises(ValueError, match="too small"):
        run_ablation(too_small)
