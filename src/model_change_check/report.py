"""XSS-safe HTML and Markdown release report generators for Model-Change Check."""

from __future__ import annotations

import html

from model_change_check.schemas import AblationReport, UpgradeReport


def _e(value: object) -> str:
    """Strictly escape every dynamic value before HTML interpolation."""
    return html.escape(str(value), quote=True)


def _fmt_usd(value: float | None) -> str:
    return f"${value:.5f}" if value is not None else "n/a"


def _fmt_ms(value: float | None) -> str:
    return f"{value:.0f} ms" if value is not None else "n/a"


def render_upgrade_markdown(
    report: UpgradeReport,
    ablation: AblationReport | None = None,
) -> str:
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

    if ablation is not None:
        lines.extend(
            [
                "",
                "## Prompt Ablation Summary",
                "",
                f"- **Full Prompt Pass Rate:** {ablation.full_prompt_pass_rate:.1%}",
                f"- **Dead-Token Clauses:** {ablation.dead_token_clauses}/{ablation.evaluated_clauses} "
                f"(~{ablation.dead_token_estimate} tokens)",
                "",
                "| ID | Impact | Δ Pass Rate | ~Tokens | Clause |",
                "|---|---|---:|---:|---|",
            ]
        )
        for cl in ablation.clauses:
            lines.append(
                f"| `{cl.clause_id}` | {cl.classification} | {cl.delta_vs_full:+.1%} | "
                f"{cl.token_estimate} | {cl.clause_text} |"
            )

    return "\n".join(lines) + "\n"


def render_upgrade_html(
    report: UpgradeReport,
    ablation: AblationReport | None = None,
) -> str:
    g = report.gate
    badge_bg = "#166534" if g.verdict == "SHIP" else "#991b1b"
    cost_str = f"{report.cost_delta_pct:+.1f}%" if report.cost_delta_pct is not None else "n/a"
    lat_str = f"{report.latency_delta_ms:+.1f} ms" if report.latency_delta_ms is not None else "n/a"
    cost_abs = (
        f"{_fmt_usd(g.baseline_mean_cost_usd)} → {_fmt_usd(g.candidate_mean_cost_usd)}/req"
        if g.baseline_mean_cost_usd is not None or g.candidate_mean_cost_usd is not None
        else "n/a"
    )
    lat_abs = (
        f"{_fmt_ms(g.baseline_mean_latency_ms)} → {_fmt_ms(g.candidate_mean_latency_ms)}"
        if g.baseline_mean_latency_ms is not None or g.candidate_mean_latency_ms is not None
        else "n/a"
    )

    reason_items = "".join(f"<li>{_e(r)}</li>" for r in g.reasons)
    case_rows = "".join(
        "<tr>"
        f"<th><code>{_e(d.case_id)}</code></th>"
        f"<td><code>{_e(d.group_id)}</code></td>"
        f"<td>{_e(f'{d.baseline_pass_rate:.0%} → {d.candidate_pass_rate:.0%}')}</td>"
        f"<td>{_e('Changed' if d.output_changed else 'Same')}</td>"
        f"<td>{_e(d.direction)}</td>"
        f"<td>{_e(', '.join(d.candidate_violations) if d.candidate_violations else '—')}</td>"
        "</tr>"
        for d in report.output_diffs
    )

    schema_rows = "".join(
        "<tr>"
        f"<th><code>{_e(s.case_id)}</code></th>"
        f"<td>{_e(f'{s.baseline_valid_json_rate:.0%} → {s.candidate_valid_json_rate:.0%}')}</td>"
        f"<td>{_e(', '.join(s.new_schema_violations) if s.new_schema_violations else '—')}</td>"
        "</tr>"
        for s in g.schema_breakages
    ) or "<tr><td colspan=\"3\">No schema breakages detected.</td></tr>"

    tool_rows = "".join(
        "<tr>"
        f"<th><code>{_e(t.case_id)}</code></th>"
        f"<td>{_e(', '.join(t.dropped_tools) or '—')}</td>"
        f"<td>{_e(', '.join(t.missing_required_tools) or '—')}</td>"
        f"<td>{_e(', '.join(t.forbidden_tools_called) or '—')}</td>"
        "</tr>"
        for t in g.tool_call_breakages
    ) or "<tr><td colspan=\"4\">No tool-call breakages detected.</td></tr>"

    ablation_html = ""
    if ablation is not None:
        ab_rows = "".join(
            "<tr>"
            f"<th><code>{_e(cl.clause_id)}</code></th>"
            f"<td>{_e(cl.classification)}</td>"
            f"<td>{_e(f'{cl.delta_vs_full:+.1%}')}</td>"
            f"<td>{_e(cl.token_estimate)}</td>"
            f"<td>{_e(cl.clause_text)}</td>"
            "</tr>"
            for cl in ablation.clauses
        )
        ablation_html = (
            "<h2>Prompt Ablation Heatmap</h2>"
            f"<p>Full prompt pass rate: <strong>{_e(f'{ablation.full_prompt_pass_rate:.1%}')}</strong> · "
            f"Dead-token clauses: <strong>{_e(ablation.dead_token_clauses)}/{_e(ablation.evaluated_clauses)}</strong> "
            f"(~{_e(ablation.dead_token_estimate)} tokens)</p>"
            "<table><thead><tr><th>ID</th><th>Class</th><th>Δ Pass</th><th>~Tok</th><th>Clause</th></tr></thead>"
            f"<tbody>{ab_rows}</tbody></table>"
        )

    return (
        "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"color-scheme\" content=\"light dark\">\n"
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline';\">\n"
        f"<title>Model-Change Check — {_e(g.verdict)} ({_e(report.candidate_model)})</title>\n"
        "<style>:root{color-scheme:light dark;font-family:system-ui,-apple-system,sans-serif}"
        "body{max-width:1040px;margin:2rem auto;padding:0 1rem;line-height:1.5}"
        ".badge{display:inline-block;padding:.2rem .75rem;border-radius:999px;color:#fff;font-weight:700}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:.75rem;margin:1rem 0}"
        ".card{border:1px solid color-mix(in srgb,currentColor 18%,transparent);border-radius:8px;padding:.75rem;font-variant-numeric:tabular-nums}"
        "table{width:100%;border-collapse:collapse;margin:.75rem 0 1.5rem}th,td{border-bottom:1px solid color-mix(in srgb,currentColor 15%,transparent);padding:.5rem;text-align:left}"
        "</style>\n</head>\n<body>\n"
        f"<h1>Model-Change Check <span class=\"badge\" style=\"background:{badge_bg}\">{_e(g.verdict)}</span></h1>\n"
        f"<p><strong>Suite:</strong> {_e(report.suite_name)} · "
        f"<code>{_e(report.baseline_model)}</code> → <code>{_e(report.candidate_model)}</code> "
        f"(<em>{_e(report.mode)}</em>)</p>\n"
        f"<p>{_e(report.recommendation)}</p>\n"
        "<div class=\"grid\">"
        f"<div class=\"card\"><strong>Pass Rate</strong><div>{_e(f'{g.baseline_pass_rate:.1%} → {g.candidate_pass_rate:.1%} (Δ {g.delta_pass_rate:+.1%})')}</div></div>"
        f"<div class=\"card\"><strong>95% Cluster CI</strong><div>{_e(f'[{g.ci_low:+.1%}, {g.ci_high:+.1%}]')}</div></div>"
        f"<div class=\"card\"><strong>Schema / Tool / Receipt</strong><div>{_e(f'{g.schema_breakage_count} / {g.tool_call_breakage_count} / {g.candidate_receipt_vetoes}')}</div></div>"
        f"<div class=\"card\"><strong>Cost Δ / Latency Δ</strong><div>{_e(f'{cost_str} / {lat_str}')}</div>"
        f"<div><small>{_e(f'Mean: {cost_abs} · {lat_abs}')}</small></div></div>"
        "</div>\n"
        f"<h2>Gate Reasons</h2><ul>{reason_items}</ul>\n"
        "<h2>Case Diffs</h2><table><thead><tr>"
        "<th>Case</th><th>Group</th><th>Pass Rate</th><th>Output</th><th>Direction</th><th>Violations</th>"
        f"</tr></thead><tbody>{case_rows}</tbody></table>\n"
        "<h2>Schema Breakages</h2><table><thead><tr><th>Case</th><th>Valid JSON Rate</th><th>New Violations</th></tr></thead>"
        f"<tbody>{schema_rows}</tbody></table>\n"
        "<h2>Tool-Call Breakages</h2><table><thead><tr><th>Case</th><th>Dropped</th><th>Missing Required</th><th>Forbidden Called</th></tr></thead>"
        f"<tbody>{tool_rows}</tbody></table>\n"
        f"{ablation_html}\n"
        "<p><small>Generated by model-change-check powered by evallab. Customer traces stay private; public demos use synthetic fixtures only.</small></p>\n"
        "</body>\n</html>\n"
    )
