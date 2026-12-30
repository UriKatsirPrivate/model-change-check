"""Pydantic v2 contracts for Model-Change Check requests and reports."""

from __future__ import annotations

from typing import Literal

from evallab import EvalCase, GateConfig, GateReport
from pydantic import BaseModel, Field


ExecutionMode = Literal["vertex_gemini"]


class TargetSpec(BaseModel):
    """Model and prompt configuration for either baseline or candidate."""

    label: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    system_instruction: str = Field(default="", max_length=32000)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=1024, ge=64, le=8192)
    thinking_level: Literal["minimal", "low", "medium", "high"] | None = "low"
    # Optional per-1M-token pricing overrides for live Vertex AI cost estimation
    cost_per_1m_input_usd: float | None = Field(default=None, ge=0.0)
    cost_per_1m_output_usd: float | None = Field(default=None, ge=0.0)


class InspectRequest(BaseModel):
    """Input payload for running a baseline vs. candidate upgrade inspection."""

    suite_name: str = Field(default="custom-upgrade-suite", min_length=1, max_length=120)
    mode: ExecutionMode = "vertex_gemini"
    project: str | None = Field(default=None, max_length=128)
    location: str = Field(default="global", max_length=64)
    repeats: int = Field(default=2, ge=1, le=5)
    max_workers: int = Field(default=4, ge=1, le=8)
    baseline: TargetSpec
    candidate: TargetSpec
    cases: list[EvalCase] = Field(min_length=1, max_length=50)
    gate_config: GateConfig = Field(default_factory=GateConfig)


class OutputChangeDiff(BaseModel):
    """Per-case side-by-side output comparison between baseline and candidate."""

    case_id: str
    group_id: str
    direction: Literal["improved", "regressed", "unchanged"]
    output_changed: bool
    baseline_output: str
    candidate_output: str
    baseline_pass_rate: float
    candidate_pass_rate: float
    candidate_violations: list[str] = Field(default_factory=list)


class UpgradeReport(BaseModel):
    """Complete model-upgrade inspection report wrapping evallab.GateReport."""

    suite_name: str
    mode: ExecutionMode
    baseline_label: str
    baseline_model: str
    candidate_label: str
    candidate_model: str
    gate: GateReport
    changed_output_count: int
    latency_delta_ms: float | None = None
    p95_latency_delta_ms: float | None = None
    cost_delta_pct: float | None = None
    output_diffs: list[OutputChangeDiff] = Field(default_factory=list)
    recommendation: str
