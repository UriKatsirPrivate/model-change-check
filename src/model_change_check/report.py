"""Markdown release report generator for Model-Change Check."""

from __future__ import annotations

from model_change_check.schemas import UpgradeReport


def _fmt_usd(value: float | None) -> str:
    return f"${value:.5f}" if value is not None else "n/a"


def _fmt_ms(value: float | None) -> str:
    return f"{value:.0f} ms" if value is not None else "n/a"


def render_upgrade_markdown(report: UpgradeReport) -> str:
    g = report.gate
    cost_str = f"{report.cost_delta_pct:+.1f}%" if report.cost_delta_pct is not None else "n/a"
    cost_abs = (
        f" ({_fmt_usd(g.baseline_mean_cost_usd)} → {_fmt_usd(g.candidate_mean_cost_usd)}/req)"
        if g.baseline_mean_cost_usd is not None or g.candidate_mean_cost_usd is not None
        else ""
    )
    lat_str = f"{report.latency_delta_ms:+.1f} ms" if report.latency_delta_ms is not None else "n/a"
    lat_abs = (
        f" ({_fmt_ms(g.baseline_mean_latency_ms)} → {_fmt_ms(g.candidate_mean_latency_ms)})"
        if g.baseline_mean_latency_ms is not None or g.candidate_mean_latency_ms is not None
        else ""
    )
    p95_str = f"{report.p95_latency_delta_ms:+.1f} ms" if report.p95_latency_delta_ms is not None else "n/a"

    lines = [
        f"# Model-Change Check Release Report — {g.verdict}",
        "",
        f"- **Suite:** {report.suite_name} (`mode={report.mode}`)",
        f"- **Upgrade:** `{report.baseline_model}` → `{report.candidate_model}`",
        f"- **Recommendation:** {report.recommendation}",
        f"- **Pass Rate:** {g.baseline_pass_rate:.1%} → {g.candidate_pass_rate:.1%} "
        f"(Δ {g.delta_pass_rate:+.1%}, 95% cluster CI [{g.ci_low:+.1%}, {g.ci_high:+.1%}])",
        f"- **Exact McNemar:** {g.mcnemar_b_improved} improved / {g.mcnemar_c_regressed} regressed "
        f"(p={g.mcnemar_p_value:.4f})",
        f"- **Changed Outputs:** {report.changed_output_count}/{g.case_count}",
        f"- **Schema / Tool / Receipt Breakages:** "
        f"{g.schema_breakage_count} / {g.tool_call_breakage_count} / {g.candidate_receipt_vetoes}",
        f"- **Cost Δ / Mean Latency Δ / P95 Latency Δ:** {cost_str}{cost_abs} / {lat_str}{lat_abs} / {p95_str}",
        "",
        "## Case Comparison",
        "",
        "| Case | Group | Base | Cand | Changed | Direction | Violations |",
        "|---|---|---:|---:|:---:|---|---|",
    ]
    for d in report.output_diffs:
        viols = ", ".join(d.candidate_violations) if d.candidate_violations else "—"
        lines.append(
            f"| `{d.case_id}` | `{d.group_id}` | {d.baseline_pass_rate:.0%} | "
            f"{d.candidate_pass_rate:.0%} | {'Yes' if d.output_changed else 'No'} | "
            f"{d.direction} | {viols} |"
        )

    return "\n".join(lines) + "\n"
