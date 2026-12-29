"""Typer CLI (`mcc inspect`, `mcc ablate`, `mcc serve`) for Model-Change Check."""

from __future__ import annotations

import json
from pathlib import Path

import typer
import uvicorn
import yaml

from model_change_check.ablation import run_ablation
from model_change_check.inspector import run_upgrade_check
from model_change_check.report import render_upgrade_html, render_upgrade_markdown
from model_change_check.schemas import AblationRequest, InspectRequest

app = typer.Typer(
    name="mcc",
    help="Model-Change Check: replay real cases, inspect breakages & prompt ablations, gate releases.",
    no_args_is_help=True,
)


def _load_structured(path: Path) -> dict:
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Suite file not found: {resolved}")
    raw = resolved.read_text(encoding="utf-8")
    if resolved.suffix.lower() in {".yaml", ".yml"}:
        data = yaml.safe_load(raw) or {}
    else:
        data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected object/mapping in {resolved}")
    return data


def _write_text(path: Path, content: str) -> None:
    resolved = path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(content, encoding="utf-8")


@app.command()
def inspect(
    suite: Path = typer.Argument(..., help="JSON or YAML InspectRequest suite file."),
    mode: str | None = typer.Option(None, "--mode", help="Override mode: mock | vertex_gemini."),
    project: str | None = typer.Option(None, "--project", help="GCP project for vertex_gemini."),
    location: str | None = typer.Option(None, "--location", help="Vertex AI location (default: global)."),
    baseline_model: str | None = typer.Option(None, "--baseline-model", help="Override baseline model ID."),
    candidate_model: str | None = typer.Option(None, "--candidate-model", help="Override candidate model ID."),
    repeats: int | None = typer.Option(None, "--repeats", help="Override repeats per case (1..5)."),
    html_out: Path | None = typer.Option(None, "--html", help="Write self-contained HTML report."),
    json_out: Path | None = typer.Option(None, "--json", help="Write JSON UpgradeReport."),
) -> None:
    """Run baseline vs. candidate replay and exit 0 (SHIP) or 1 (HOLD)."""
    try:
        data = _load_structured(suite)
        if mode is not None:
            data["mode"] = mode
        if project is not None:
            data["project"] = project
        if location is not None:
            data["location"] = location
        if repeats is not None:
            data["repeats"] = repeats
        if baseline_model is not None and isinstance(data.get("baseline"), dict):
            data["baseline"]["model"] = baseline_model
        if candidate_model is not None and isinstance(data.get("candidate"), dict):
            data["candidate"]["model"] = candidate_model
        req = InspectRequest.model_validate(data)
        report = run_upgrade_check(req)
    except Exception as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc

    md = render_upgrade_markdown(report)
    typer.echo(md)
    if html_out is not None:
        _write_text(html_out, render_upgrade_html(report))
    if json_out is not None:
        _write_text(json_out, report.model_dump_json(indent=2) + "\n")

    if report.gate.verdict != "SHIP":
        raise typer.Exit(code=1)


@app.command()
def ablate(
    suite: Path = typer.Argument(..., help="JSON or YAML InspectRequest or AblationRequest file."),
    max_calls: int = typer.Option(120, "--max-calls", help="Hard cap on total model calls."),
    json_out: Path | None = typer.Option(None, "--json", help="Write JSON AblationReport."),
) -> None:
    """Run leave-one-out prompt clause ablation and report dead tokens."""
    try:
        data = _load_structured(suite)
        if "target" not in data and "candidate" in data:
            data = {
                "suite_name": data.get("suite_name", "ablation"),
                "mode": data.get("mode", "mock"),
                "project": data.get("project"),
                "location": data.get("location", "global"),
                "target": data["candidate"],
                "cases": data["cases"],
                "max_calls": max_calls,
            }
        else:
            data["max_calls"] = max_calls
        req = AblationRequest.model_validate(data)
        report = run_ablation(req)
    except Exception as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc

    typer.echo(
        f"Ablation ({report.model}): full pass={report.full_prompt_pass_rate:.1%} | "
        f"dead clauses={report.dead_token_clauses}/{report.evaluated_clauses} "
        f"(~{report.dead_token_estimate} tokens) | calls={report.total_calls_executed}"
    )
    for cl in report.clauses:
        typer.echo(f"  {cl.clause_id} [{cl.classification:10s}] Δ={cl.delta_vs_full:+.1%} | {cl.clause_text}")
    if json_out is not None:
        _write_text(json_out, report.model_dump_json(indent=2) + "\n")


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (127.0.0.1 for local dev)."),
    port: int = typer.Option(8080, "--port", help="Bind port."),
) -> None:
    """Start the Model-Change Check web workbench."""
    uvicorn.run("model_change_check.api:app", host=host, port=port)
