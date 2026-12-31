from __future__ import annotations

import math

import pytest
from evallab import EvalCase, GateConfig, ToolFixture
from pydantic import ValidationError

from model_change_check.schemas import (
    MAX_BOOTSTRAP_SAMPLES,
    MAX_CASE_ID_LEN,
    MAX_FIXTURE_RESPONSE_BYTES,
    MAX_GROUP_ID_LEN,
    MAX_JSON_KEYS,
    MAX_LIST_ITEMS,
    MAX_METADATA_BYTES,
    MAX_PROMPT_LEN,
    MAX_RUBRIC_LEN,
    MAX_SUBSTRING_LEN,
    MAX_TOOL_NAME_LEN,
    InspectRequest,
    TargetSpec,
)
from conftest import make_inspect_request


def test_duplicate_case_ids_rejected() -> None:
    req = make_inspect_request(repeats=1)
    dup_case = req.cases[0].model_copy()
    data = req.model_dump()
    data["cases"].append(dup_case.model_dump())
    with pytest.raises(ValidationError, match="Duplicate case_id"):
        InspectRequest.model_validate(data)


def test_case_field_bounds_enforced() -> None:
    base = make_inspect_request(repeats=1).model_dump()
    base["cases"] = [EvalCase(case_id="c1", prompt="hello").model_dump()]

    # Exact max passes, max+1 fails
    valid = InspectRequest.model_validate(base)
    assert valid.cases[0].case_id == "c1"

    bad_cases = [
        {"case_id": "x" * (MAX_CASE_ID_LEN + 1), "prompt": "ok"},
        {"case_id": "c1", "group_id": "g" * (MAX_GROUP_ID_LEN + 1), "prompt": "ok"},
        {"case_id": "c1", "prompt": "p" * (MAX_PROMPT_LEN + 1)},
        {"case_id": "c1", "prompt": "ok", "rubric": "r" * (MAX_RUBRIC_LEN + 1)},
        {"case_id": "c1", "prompt": "ok", "required_tools": ["t"] * (MAX_LIST_ITEMS + 1)},
        {"case_id": "c1", "prompt": "ok", "forbidden_tools": ["t" * (MAX_TOOL_NAME_LEN + 1)]},
        {"case_id": "c1", "prompt": "ok", "required_substrings": ["s" * (MAX_SUBSTRING_LEN + 1)]},
        {"case_id": "c1", "prompt": "ok", "expected_json_keys": [f"k{i}" for i in range(MAX_JSON_KEYS + 1)]},
        {
            "case_id": "c1",
            "prompt": "ok",
            "tool_fixtures": {
                "big_tool": ToolFixture(
                    receipt_id="r1",
                    response={"blob": "z" * (MAX_FIXTURE_RESPONSE_BYTES + 10)},
                ).model_dump()
            },
        },
        {
            "case_id": "c1",
            "prompt": "ok",
            "metadata": {"blob": "m" * (MAX_METADATA_BYTES + 10)},
        },
    ]
    for bad in bad_cases:
        data = dict(base, cases=[bad])
        with pytest.raises(ValidationError):
            InspectRequest.model_validate(data)


def test_non_finite_floats_and_bootstrap_cap() -> None:
    with pytest.raises(ValidationError):
        TargetSpec(label="Base", model="gemini-helium", temperature=math.nan)
    with pytest.raises(ValidationError):
        TargetSpec(label="Base", model="gemini-helium", cost_per_1m_input_usd=math.inf)

    data = make_inspect_request(repeats=1).model_dump()
    data["gate_config"] = GateConfig(bootstrap_samples=MAX_BOOTSTRAP_SAMPLES + 1).model_dump()
    with pytest.raises(ValidationError, match="bootstrap_samples"):
        InspectRequest.model_validate(data)

    data["gate_config"] = {"min_delta": math.nan}
    with pytest.raises(ValidationError):
        InspectRequest.model_validate(data)
