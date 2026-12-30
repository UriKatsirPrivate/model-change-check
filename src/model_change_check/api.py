"""FastAPI service + SSE streaming workbench for Model-Change Check."""

from __future__ import annotations

import asyncio
import functools
import hmac
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from model_change_check.ablation import run_ablation
from model_change_check.inspector import run_upgrade_check
from model_change_check.presets import get_presets
from model_change_check.report import render_upgrade_html
from model_change_check.schemas import (
    AblationReport,
    AblationRequest,
    InspectRequest,
    UpgradeReport,
)

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


class ReportExportRequest(BaseModel):
    report: UpgradeReport
    ablation: AblationReport | None = None


@functools.lru_cache(maxsize=1)
def _detect_adc_project() -> str | None:
    """Best-effort detection of the default GCP project ID from local/Cloud Run credentials."""
    try:
        import google.auth

        _, detected = google.auth.default()
        val = (detected or "").strip()
        return val or None
    except Exception:
        return None


def detect_default_project() -> str | None:
    """Return GOOGLE_CLOUD_PROJECT if set, otherwise the credential's default project ID."""
    env_project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
    if env_project:
        return env_project
    return _detect_adc_project()


def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Optional API-key guard activated whenever MCC_API_KEY is set."""
    expected = os.environ.get("MCC_API_KEY", "").strip()
    if not expected:
        return
    if not x_api_key or not hmac.compare_digest(x_api_key.strip(), expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key.")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Model-Change Check",
        version="0.1.0",
        description="LLM model-upgrade inspector, ablation heatmap, and evallab release gate.",
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'"
        )
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "model-change-check", "version": "0.1.0"}

    @app.get("/api/presets")
    def list_presets(_: None = Depends(verify_api_key)) -> dict[str, Any]:
        presets = get_presets()
        return {
            "default_project": detect_default_project(),
            "presets": {k: v.model_dump() for k, v in presets.items()},
        }

    @app.post("/api/inspect", response_model=UpgradeReport)
    async def inspect_sync(
        payload: InspectRequest,
        _: None = Depends(verify_api_key),
    ) -> UpgradeReport:
        try:
            return await asyncio.to_thread(run_upgrade_check, payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/inspect/stream")
    async def inspect_stream(
        payload: InspectRequest,
        _: None = Depends(verify_api_key),
    ) -> StreamingResponse:
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def _on_event(ev: dict[str, Any]) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, ev)

        async def _worker() -> None:
            try:
                report = await asyncio.to_thread(run_upgrade_check, payload, on_event=_on_event)
                await queue.put({"type": "complete", "report": report.model_dump()})
            except Exception as exc:
                await queue.put({"type": "error", "message": str(exc)})
            finally:
                await queue.put(None)

        async def _event_gen() -> AsyncIterator[str]:
            task = asyncio.create_task(_worker())
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield f"data: {json.dumps(item)}\n\n"
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(
            _event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/ablate", response_model=AblationReport)
    async def ablate_prompt(
        payload: AblationRequest,
        _: None = Depends(verify_api_key),
    ) -> AblationReport:
        try:
            return await asyncio.to_thread(run_ablation, payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/ablate/stream")
    async def ablate_prompt_stream(
        payload: AblationRequest,
        _: None = Depends(verify_api_key),
    ) -> StreamingResponse:
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def _on_event(ev: dict[str, Any]) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, ev)

        async def _worker() -> None:
            try:
                report = await asyncio.to_thread(run_ablation, payload, on_event=_on_event)
                await queue.put({"type": "complete", "report": report.model_dump()})
            except Exception as exc:
                await queue.put({"type": "error", "message": str(exc)})
            finally:
                await queue.put(None)

        async def _event_gen() -> AsyncIterator[str]:
            task = asyncio.create_task(_worker())
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield f"data: {json.dumps(item)}\n\n"
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(
            _event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/report/html")
    def export_html_report(
        payload: ReportExportRequest,
        _: None = Depends(verify_api_key),
    ) -> HTMLResponse:
        doc = render_upgrade_html(payload.report, payload.ablation)
        return HTMLResponse(
            content=doc,
            headers={
                "Content-Disposition": 'attachment; filename="model-change-check-report.html"',
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline';",
            },
        )

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")

    return app


app = create_app()
