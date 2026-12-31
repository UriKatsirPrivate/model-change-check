"""Pydantic v2 contracts for Model-Change Check requests and reports."""

from __future__ import annotations

import json
import math
import re
from typing import Literal

from evallab import EvalCase, GateConfig, GateReport
from pydantic import BaseModel, Field, field_validator


ExecutionMode = Literal["vertex_gemini"]

# Strict regex patterns for GCP identifiers and Gemini model names.
GCP_PROJECT_ID_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
MODEL_ID_RE = re.compile(r"^(?:models/)?[a-z0-9][a-z0-9._-]{0,119}$")

ALLOWED_VERTEX_LOCATIONS: frozenset[str] = frozenset(
    {
        "global",
        "us-central1",
        "us-east1",
        "us-east4",
        "us-east5",
        "us-south1",
        "us-west1",
        "us-west4",
        "northamerica-northeast1",
        "southamerica-east1",
        "europe-central2",
        "europe-north1",
        "europe-southwest1",
        "europe-west1",
        "europe-west2",
        "europe-west3",
        "europe-west4",
        "europe-west6",
        "europe-west8",
        "europe-west9",
        "asia-east1",
        "asia-east2",
        "asia-northeast1",
        "asia-northeast3",
        "asia-south1",
        "asia-southeast1",
        "australia-southeast1",
        "me-central1",
        "me-central2",
        "me-west1",
    }
)

# Canonical Gemini model pricing (USD per 1M input / output tokens) and public allowlist.
GEMINI_MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    "gemini-4-carbon": (4.00, 20.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-helium": (1.50, 7.50),
    "gemini-3.8-flash": (1.50, 7.50),
    "gemini-3.7-flash": (1.50, 7.50),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
}

PUBLIC_ALLOWED_MODELS: frozenset[str] = frozenset(GEMINI_MODEL_PRICING_PER_1M_USD)

# Per-case and suite-wide safety bounds to prevent memory/CPU/token DoS.
MAX_CASE_ID_LEN = 128
MAX_GROUP_ID_LEN = 128
MAX_PROMPT_LEN = 16_000
MAX_RUBRIC_LEN = 4_000
MAX_TOTAL_PROMPT_CHARS = 200_000
MAX_LIST_ITEMS = 20
MAX_JSON_KEYS = 50
MAX_TOOL_NAME_LEN = 100
MAX_SUBSTRING_LEN = 500
MAX_FIXTURE_RESPONSE_BYTES = 16_000
MAX_METADATA_BYTES = 8_000
MAX_BOOTSTRAP_SAMPLES = 5_000


def normalize_model_id(model: str) -> str:
    """Normalize a Gemini model identifier for allowlist and pricing lookups."""
    return model.strip().lower().removeprefix("models/")


class TargetSpec(BaseModel):
    """Model and prompt configuration for either baseline or candidate."""

    label: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    system_instruction: str = Field(default="", max_length=32000)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0, allow_inf_nan=False)
    max_output_tokens: int = Field(default=1024, ge=64, le=8192)
    thinking_level: Literal["minimal", "low", "medium", "high"] | None = "low"
    # Optional per-1M-token pricing overrides for live Vertex AI cost estimation
    cost_per_1m_input_usd: float | None = Field(
        default=None, ge=0.0, le=10_000.0, allow_inf_nan=False
    )
    cost_per_1m_output_usd: float | None = Field(
        default=None, ge=0.0, le=10_000.0, allow_inf_nan=False
    )

    @field_validator("model")
    @classmethod
    def _validate_model_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not MODEL_ID_RE.fullmatch(cleaned):
            raise ValueError(
                "Invalid model identifier. Use lowercase alphanumeric characters, "
                "dots, hyphens, or underscores (optionally prefixed with 'models/')."
            )
        return cleaned


class InspectRequest(BaseModel):
    """Input payload for running a baseline vs. candidate upgrade inspection."""

    suite_name: str = Field(default="custom-upgrade-suite", min_length=1, max_length=120)
    mode: ExecutionMode = "vertex_gemini"
    project: str | None = Field(default=None, max_length=64)
    location: str = Field(default="global", max_length=64)
    repeats: int = Field(default=2, ge=1, le=5)
    max_workers: int = Field(default=4, ge=1, le=8)
    baseline: TargetSpec
    candidate: TargetSpec
    cases: list[EvalCase] = Field(min_length=1, max_length=50)
    gate_config: GateConfig = Field(default_factory=GateConfig)

    @field_validator("project")
    @classmethod
    def _validate_project(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not GCP_PROJECT_ID_RE.fullmatch(cleaned):
            raise ValueError(
                "Invalid GCP project ID format. Must be 6-30 lowercase letters, "
                "digits, or hyphens starting with a letter and ending with a letter/digit."
            )
        return cleaned

    @field_validator("location")
    @classmethod
    def _validate_location(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in ALLOWED_VERTEX_LOCATIONS:
            raise ValueError(
                f"Unsupported or invalid Vertex AI location {value!r}. "
                "Use 'global' or a supported GCP region (e.g. 'us-central1', 'europe-west1')."
            )
        return cleaned

    @field_validator("cases")
    @classmethod
    def _validate_cases_bounds(cls, cases: list[EvalCase]) -> list[EvalCase]:
        total_prompt_chars = 0
        seen_case_ids: set[str] = set()
        for idx, case in enumerate(cases):
            if len(case.case_id) > MAX_CASE_ID_LEN:
                raise ValueError(f"cases[{idx}].case_id exceeds {MAX_CASE_ID_LEN} characters.")
            if case.case_id in seen_case_ids:
                raise ValueError(f"Duplicate case_id {case.case_id!r} in cases.")
            seen_case_ids.add(case.case_id)
            if case.group_id is not None and len(case.group_id) > MAX_GROUP_ID_LEN:
                raise ValueError(f"cases[{idx}].group_id exceeds {MAX_GROUP_ID_LEN} characters.")
            if len(case.prompt) > MAX_PROMPT_LEN:
                raise ValueError(f"cases[{idx}].prompt exceeds {MAX_PROMPT_LEN} characters.")
            total_prompt_chars += len(case.prompt)
            if total_prompt_chars > MAX_TOTAL_PROMPT_CHARS:
                raise ValueError(
                    f"Total prompt length across all cases exceeds {MAX_TOTAL_PROMPT_CHARS} characters."
                )
            if len(case.rubric) > MAX_RUBRIC_LEN:
                raise ValueError(f"cases[{idx}].rubric exceeds {MAX_RUBRIC_LEN} characters.")

            for field_name, items in (
                ("required_tools", case.required_tools),
                ("forbidden_tools", case.forbidden_tools),
            ):
                if len(items) > MAX_LIST_ITEMS:
                    raise ValueError(f"cases[{idx}].{field_name} exceeds {MAX_LIST_ITEMS} entries.")
                if any(len(item) > MAX_TOOL_NAME_LEN for item in items):
                    raise ValueError(
                        f"cases[{idx}].{field_name} contains an entry exceeding {MAX_TOOL_NAME_LEN} chars."
                    )

            for field_name, items in (
                ("required_substrings", case.required_substrings),
                ("forbidden_substrings", case.forbidden_substrings),
            ):
                if len(items) > MAX_LIST_ITEMS:
                    raise ValueError(f"cases[{idx}].{field_name} exceeds {MAX_LIST_ITEMS} entries.")
                if any(len(item) > MAX_SUBSTRING_LEN for item in items):
                    raise ValueError(
                        f"cases[{idx}].{field_name} contains an entry exceeding {MAX_SUBSTRING_LEN} chars."
                    )

            if len(case.expected_json_keys) > MAX_JSON_KEYS:
                raise ValueError(
                    f"cases[{idx}].expected_json_keys exceeds {MAX_JSON_KEYS} entries."
                )
            if any(len(k) > MAX_CASE_ID_LEN for k in case.expected_json_keys):
                raise ValueError(
                    f"cases[{idx}].expected_json_keys contains a key exceeding {MAX_CASE_ID_LEN} chars."
                )
            if len(case.expected_json_types) > MAX_JSON_KEYS:
                raise ValueError(
                    f"cases[{idx}].expected_json_types exceeds {MAX_JSON_KEYS} entries."
                )
            if any(len(k) > MAX_CASE_ID_LEN for k in case.expected_json_types):
                raise ValueError(
                    f"cases[{idx}].expected_json_types contains a key exceeding {MAX_CASE_ID_LEN} chars."
                )

            if len(case.tool_fixtures) > MAX_LIST_ITEMS:
                raise ValueError(
                    f"cases[{idx}].tool_fixtures exceeds {MAX_LIST_ITEMS} entries."
                )
            for tool_name, fixture in case.tool_fixtures.items():
                if len(tool_name) > MAX_TOOL_NAME_LEN:
                    raise ValueError(
                        f"cases[{idx}].tool_fixtures key exceeds {MAX_TOOL_NAME_LEN} chars."
                    )
                if len(fixture.receipt_id) > MAX_CASE_ID_LEN:
                    raise ValueError(
                        f"cases[{idx}].tool_fixtures[{tool_name!r}].receipt_id exceeds {MAX_CASE_ID_LEN} chars."
                    )
                resp_bytes = len(json.dumps(fixture.response, separators=(",", ":")).encode("utf-8"))
                if resp_bytes > MAX_FIXTURE_RESPONSE_BYTES:
                    raise ValueError(
                        f"cases[{idx}].tool_fixtures[{tool_name!r}].response exceeds "
                        f"{MAX_FIXTURE_RESPONSE_BYTES} bytes."
                    )

            if case.metadata:
                meta_bytes = len(json.dumps(case.metadata, separators=(",", ":")).encode("utf-8"))
                if meta_bytes > MAX_METADATA_BYTES:
                    raise ValueError(
                        f"cases[{idx}].metadata exceeds {MAX_METADATA_BYTES} bytes."
                    )
        return cases

    @field_validator("gate_config")
    @classmethod
    def _validate_gate_config(cls, cfg: GateConfig) -> GateConfig:
        if cfg.bootstrap_samples > MAX_BOOTSTRAP_SAMPLES:
            raise ValueError(
                f"gate_config.bootstrap_samples must be <= {MAX_BOOTSTRAP_SAMPLES}."
            )
        for field_name in (
            "min_delta",
            "max_regression_ci_low",
            "alpha",
            "max_cost_increase_ratio",
            "max_latency_increase_ratio",
            "max_p95_latency_ms",
        ):
            val = getattr(cfg, field_name)
            if val is not None and not math.isfinite(val):
                raise ValueError(f"gate_config.{field_name} must be a finite number.")
        return cfg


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


class HealthResponse(BaseModel):
    """Health-check payload returned by GET /health."""

    status: Literal["ok"] = "ok"
    service: str = "model-change-check"


class ConfigResponse(BaseModel):
    """Runtime configuration summary returned by GET /api/config."""

    project_locked: bool
    project_configured: bool
    allowed_models: list[str]
    allowed_projects: list[str] | None = None


class UpgradeReport(BaseModel):
    """Complete model-upgrade inspection report wrapping evallab.GateReport."""

    suite_name: str
    mode: ExecutionMode
    repeats: int = Field(default=1, ge=1)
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
