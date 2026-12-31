"""Markdown release report generator for Model-Change Check."""

from __future__ import annotations

import re

from model_change_check.schemas import UpgradeReport

_MD_SPECIAL_RE = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>])")
_WHITESPACE_RE = re.compile(r"[\r\n\t]+")


def _sanitize_md_text(value: str, *, max_len: int = 240) -> str:
    """Escape Markdown/HTML control characters and collapse newlines to prevent injection."""
    collapsed = _WHITESPACE_RE.sub(" ", str(value)).strip()
    if len(collapsed) > max_len:
        collapsed = collapsed[: max_len - 1] + "…"
    return _MD_SPECIAL_RE.sub(r"\\\1", collapsed)


def _sanitize_md_code(value: str, *, max_len: int = 128) -> str:
    """Render an untrusted identifier inside Markdown inline code safely."""
    collapsed = _WHITESPACE_RE.sub(" ", str(value)).strip()
    if len(collapsed) > max_len:
        collapsed = collapsed[: max_len - 1] + "…"
    # Strip backticks and pipe characters so neither code spans nor table cells can break out.
    safe = collapsed.replace("`", "'").replace("|", "/")
    return f"`{safe}`"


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
        f"- **Suite:** {_sanitize_md_text(report.suite_name, max_len=120)} (`mode={report.mode}`)",
        f"- **Upgrade:** {_sanitize_md_code(report.baseline_model)} → {_sanitize_md_code(report.candidate_model)}",
        f"- **Recommendation:** {_sanitize_md_text(report.recommendation, max_len=500)}",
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
        viols = (
            ", ".join(_sanitize_md_text(v, max_len=160) for v in d.candidate_violations)
            if d.candidate_violations
            else "—"
        )
        lines.append(
            f"| {_sanitize_md_code(d.case_id)} | {_sanitize_md_code(d.group_id)} | "
            f"{d.baseline_pass_rate:.0%} | {d.candidate_pass_rate:.0%} | "
            f"{'Yes' if d.output_changed else 'No'} | {d.direction} | {viols} |"
        )

    return "\n".join(lines) + "\n"
