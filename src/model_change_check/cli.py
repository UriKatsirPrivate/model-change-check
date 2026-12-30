"""Typer CLI (`mcc inspect`, `mcc serve`) for Model-Change Check."""

from __future__ import annotations

import json
from pathlib import Path

import typer
import uvicorn
import yaml

from model_change_check.inspector import run_upgrade_check
from model_change_check.report import render_upgrade_html, render_upgrade_markdown
from model_change_check.schemas import InspectRequest

app = typer.Typer(
    name="mcc",
    help="Model-Change Check: replay real cases, inspect breakages, and gate releases.",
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
    mode: str | None = typer.Option(None, "--mode", help="Execution mode (vertex_gemini)."),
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
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (127.0.0.1 for local dev)."),
    port: int = typer.Option(8080, "--port", help="Bind port."),
) -> None:
    """Start the Model-Change Check web workbench."""
    uvicorn.run("model_change_check.api:app", host=host, port=port)
