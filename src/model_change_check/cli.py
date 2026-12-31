"""Typer CLI (`mcc inspect`, `mcc serve`) for Model-Change Check."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import typer
import uvicorn
import yaml

from model_change_check.inspector import run_upgrade_check
from model_change_check.report import render_upgrade_markdown
from model_change_check.schemas import InspectRequest

MAX_SUITE_FILE_BYTES = 5 * 1024 * 1024  # 5 MiB cap on CLI suite files


class _NoAliasSafeLoader(yaml.SafeLoader):
    """SafeLoader subclass that rejects YAML aliases to prevent alias-expansion bombs."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML aliases are not allowed in suite files.")
        return super().compose_node(parent, index)


app = typer.Typer(
    name="mcc",
    help="Model-Change Check: replay real cases, inspect breakages, and gate releases.",
    no_args_is_help=True,
)


def _load_structured(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Suite file not found: {resolved}")
    size = resolved.stat().st_size
    if size > MAX_SUITE_FILE_BYTES:
        raise ValueError(
            f"Suite file exceeds maximum allowed size ({MAX_SUITE_FILE_BYTES} bytes): {resolved}"
        )
    raw = resolved.read_text(encoding="utf-8")
    if resolved.suffix.lower() in {".yaml", ".yml"}:
        parsed = yaml.load(raw, Loader=_NoAliasSafeLoader)
        data = {} if parsed is None else parsed
    else:
        data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected object/mapping in {resolved}")
    return data


def _write_text(path: Path, content: str) -> None:
    resolved = path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(resolved, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
        fh = os.fdopen(fd, "w", encoding="utf-8")
    except Exception:
        os.close(fd)
        raise
    with fh:
        fh.write(content)


@app.command()
def inspect(
    suite: Path = typer.Argument(..., help="JSON or YAML InspectRequest suite file."),
    mode: str | None = typer.Option(None, "--mode", help="Execution mode (vertex_gemini)."),
    project: str | None = typer.Option(None, "--project", help="GCP project for vertex_gemini."),
    location: str | None = typer.Option(None, "--location", help="Vertex AI location (default: global)."),
    baseline_model: str | None = typer.Option(None, "--baseline-model", help="Override baseline model ID."),
    candidate_model: str | None = typer.Option(None, "--candidate-model", help="Override candidate model ID."),
    repeats: int | None = typer.Option(None, "--repeats", help="Override repeats per case (1..5)."),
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
        if baseline_model is not None:
            if not isinstance(data.get("baseline"), dict):
                raise ValueError("--baseline-model requires a 'baseline' object in the suite file.")
            data["baseline"]["model"] = baseline_model
        if candidate_model is not None:
            if not isinstance(data.get("candidate"), dict):
                raise ValueError("--candidate-model requires a 'candidate' object in the suite file.")
            data["candidate"]["model"] = candidate_model
        req = InspectRequest.model_validate(data)
        report = run_upgrade_check(req)
    except Exception as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=2) from exc

    md = render_upgrade_markdown(report)
    typer.echo(md)
    if json_out is not None:
        try:
            _write_text(json_out, report.model_dump_json(indent=2) + "\n")
        except OSError as exc:
            typer.echo(f"Error writing JSON report to {json_out}: {exc}", err=True)
            raise typer.Exit(code=2) from exc

    if report.gate.verdict != "SHIP":
        raise typer.Exit(code=1)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (127.0.0.1 for local dev)."),
    port: int = typer.Option(8080, "--port", help="Bind port."),
) -> None:
    """Start the Model-Change Check web workbench."""
    uvicorn.run("model_change_check.api:app", host=host, port=port)
