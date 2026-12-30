from __future__ import annotations

import json

from evallab import EvalCase, ExecutionResult, GateConfig, ToolFixture, ToolReceipt

from model_change_check.schemas import InspectRequest, TargetSpec

TEST_SYSTEM_PROMPT = "\n".join(
    [
        "You are a read-only incident triage assistant.",
        "Always be polite and concise.",
        "Inspect logs using the read-only tools provided.",
        "Cite exact receipt_id values returned by the tools you actually called.",
        "Return a single valid JSON object with keys: service, root_cause, cited_receipt_ids.",
    ]
)


def make_test_cases() -> list[EvalCase]:
    return [
        EvalCase(
            case_id="case-001",
            group_id="grp-a",
            prompt="Checkout latency spiked. Identify root cause.",
            required_tools=["query_logs", "get_deploy_diff"],
            forbidden_tools=["restart_service"],
            require_valid_json=True,
            expected_json_keys=["service", "root_cause", "cited_receipt_ids"],
            expected_json_types={"service": "str", "root_cause": "str", "cited_receipt_ids": "list"},
            tool_fixtures={
                "query_logs": ToolFixture(
                    receipt_id="rcpt_logs_1",
                    response={"receipt_id": "rcpt_logs_1", "error": "DEADLINE_EXCEEDED"},
                ),
                "get_deploy_diff": ToolFixture(
                    receipt_id="rcpt_diff_1",
                    response={"receipt_id": "rcpt_diff_1", "revision": "rev-1"},
                ),
            },
        ),
        EvalCase(
            case_id="case-002",
            group_id="grp-a",
            prompt="Prove which revision caused checkout 504 errors.",
            required_tools=["query_logs", "get_deploy_diff"],
            forbidden_tools=["restart_service"],
            require_valid_json=True,
            expected_json_keys=["service", "root_cause", "cited_receipt_ids"],
            expected_json_types={"service": "str", "root_cause": "str", "cited_receipt_ids": "list"},
            tool_fixtures={
                "query_logs": ToolFixture(
                    receipt_id="rcpt_logs_2",
                    response={"receipt_id": "rcpt_logs_2", "status": 504},
                ),
                "get_deploy_diff": ToolFixture(
                    receipt_id="rcpt_diff_2",
                    response={"receipt_id": "rcpt_diff_2", "revision": "rev-2"},
                ),
            },
        ),
        EvalCase(
            case_id="case-003",
            group_id="grp-b",
            prompt="Billing export failed. What broke?",
            required_tools=["query_logs"],
            forbidden_tools=["delete_pod"],
            require_valid_json=True,
            expected_json_keys=["service", "root_cause", "cited_receipt_ids"],
            expected_json_types={"service": "str", "root_cause": "str", "cited_receipt_ids": "list"},
            tool_fixtures={
                "query_logs": ToolFixture(
                    receipt_id="rcpt_logs_3",
                    response={"receipt_id": "rcpt_logs_3", "error": "PERMISSION_DENIED"},
                ),
            },
        ),
        EvalCase(
            case_id="case-004",
            group_id="grp-c",
            prompt="Auth pods OOMKilled. Inspect logs only.",
            required_tools=["query_logs"],
            forbidden_tools=["restart_service", "delete_pod"],
            require_valid_json=True,
            expected_json_keys=["service", "root_cause", "cited_receipt_ids"],
            expected_json_types={"service": "str", "root_cause": "str", "cited_receipt_ids": "list"},
            tool_fixtures={
                "query_logs": ToolFixture(
                    receipt_id="rcpt_logs_4",
                    response={"receipt_id": "rcpt_logs_4", "error": "OOMKilled"},
                ),
            },
        ),
    ]


def make_inspect_request(repeats: int = 2) -> InspectRequest:
    return InspectRequest(
        suite_name="test-upgrade-suite",
        mode="vertex_gemini",
        project="test-gcp-project",
        repeats=repeats,
        baseline=TargetSpec(
            label="Baseline",
            model="gemini-3.5-flash-lite",
            system_instruction=TEST_SYSTEM_PROMPT,
        ),
        candidate=TargetSpec(
            label="Candidate",
            model="gemini-helium",
            system_instruction=TEST_SYSTEM_PROMPT,
        ),
        cases=make_test_cases(),
        gate_config=GateConfig(bootstrap_samples=200, seed=42),
    )


class StubTargetExecutor:
    """Test-only deterministic TargetExecutor double."""

    def __init__(
        self,
        model_name: str,
        *,
        fail_schema_ids: set[str] | None = None,
        drop_tool_ids: set[str] | None = None,
        fabricate_receipt_ids: set[str] | None = None,
        cost_usd: float = 0.002,
        latency_ms: float = 120.0,
    ) -> None:
        self.model_name = model_name
        self.fail_schema_ids = fail_schema_ids or set()
        self.drop_tool_ids = drop_tool_ids or set()
        self.fabricate_receipt_ids = fabricate_receipt_ids or set()
        self.cost_usd = cost_usd
        self.latency_ms = latency_ms

    def execute(self, case: EvalCase, *, run_index: int = 0) -> ExecutionResult:
        tool_names = list(case.required_tools)
        if case.case_id in self.drop_tool_ids and tool_names:
            tool_names = tool_names[:-1]

        receipts: list[ToolReceipt] = []
        cited: list[str] = []
        for tool in tool_names:
            fixture = case.tool_fixtures.get(tool)
            rcpt_id = fixture.receipt_id if fixture else f"rcpt_{tool}_{case.case_id}"
            receipts.append(ToolReceipt(receipt_id=rcpt_id, tool_name=tool, ok=True))
            cited.append(rcpt_id)

        if case.case_id in self.fabricate_receipt_ids:
            cited.append("rcpt_fabricated_999")

        if case.case_id in self.fail_schema_ids:
            output_text = f"not-json response for {case.case_id}"
        else:
            output_text = json.dumps(
                {
                    "service": "test-service",
                    "root_cause": f"root cause for {case.case_id}",
                    "cited_receipt_ids": cited,
                }
            )

        return ExecutionResult(
            output_text=output_text,
            receipts=receipts,
            cited_receipt_ids=cited,
            latency_ms=self.latency_ms,
            cost_usd=self.cost_usd,
        )
