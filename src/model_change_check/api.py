"""FastAPI service + SSE streaming workbench for Model-Change Check."""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
import hmac
from importlib.metadata import PackageNotFoundError, version as pkg_version
import json
import logging
import os
from pathlib import Path
import threading
import time
from collections.abc import AsyncIterator, Callable
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from model_change_check.inspector import (
    InspectionCancelledError,
    RequestConfigError,
    run_upgrade_check,
)
from model_change_check.schemas import (
    GCP_PROJECT_ID_RE,
    PUBLIC_ALLOWED_MODELS,
    ConfigResponse,
    HealthResponse,
    InspectRequest,
    UpgradeReport,
    normalize_model_id,
)

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
MAX_BODY_BYTES = 512 * 1024  # 512 KiB hard cap on HTTP request bodies
SSE_QUEUE_MAXSIZE = 600  # Exceeds max 500 progress events + terminal event + sentinel

try:
    APP_VERSION = pkg_version("model-change-check")
except PackageNotFoundError:
    APP_VERSION = "0.1.0"

logger = logging.getLogger("model_change_check.api")

_adc_project_lock = threading.Lock()
_cached_adc_project: str | None = None


def _detect_adc_project() -> str | None:
    """Best-effort detection of the default GCP project ID; caches only non-empty results."""
    global _cached_adc_project
    if _cached_adc_project is not None:
        return _cached_adc_project
    with _adc_project_lock:
        if _cached_adc_project is not None:
            return _cached_adc_project
        try:
            import google.auth

            _, detected = google.auth.default()
            val = (detected or "").strip()
            if val:
                _cached_adc_project = val
                return val
            return None
        except Exception:
            return None


def detect_default_project() -> str | None:
    """Return GOOGLE_CLOUD_PROJECT if set, otherwise the credential's default project ID."""
    env_project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
    if env_project:
        return env_project
    return _detect_adc_project()


def get_allowed_projects() -> tuple[str, ...]:
    """Optional comma-separated GCP project allowlist via MCC_ALLOWED_PROJECTS."""
    raw = os.environ.get("MCC_ALLOWED_PROJECTS", "").strip()
    if not raw:
        return ()
    projects: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if cleaned and GCP_PROJECT_ID_RE.fullmatch(cleaned):
            projects.append(cleaned)
    return tuple(dict.fromkeys(projects))


def get_allowed_models() -> frozenset[str]:
    """Server-side model allowlist (MCC_ALLOWED_MODELS or public Gemini defaults)."""
    raw = os.environ.get("MCC_ALLOWED_MODELS", "").strip()
    if not raw:
        return PUBLIC_ALLOWED_MODELS
    models = {normalize_model_id(m) for m in raw.split(",") if m.strip()}
    return frozenset(models) if models else PUBLIC_ALLOWED_MODELS


def get_allowed_hosts() -> list[str]:
    """Allowed HTTP Host header values (mitigates DNS rebinding on local and Cloud Run)."""
    raw = os.environ.get("MCC_ALLOWED_HOSTS", "").strip()
    if raw:
        hosts = [h.strip() for h in raw.split(",") if h.strip()]
        if hosts:
            return hosts
    if os.environ.get("K_SERVICE"):
        return ["*.run.app", "eval.genaitools.cloud", "localhost", "127.0.0.1"]
    return ["127.0.0.1", "localhost", "testserver"]


def _parse_positive_int_env(name: str, default: int, *, minimum: int = 1, maximum: int = 1000) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, val))


def resolve_server_project(requested_project: str | None) -> str:
    """Lock server-mode Vertex AI calls to GOOGLE_CLOUD_PROJECT or MCC_ALLOWED_PROJECTS."""
    allowed = get_allowed_projects()
    default_proj = detect_default_project()

    if allowed:
        if requested_project is not None:
            if requested_project not in allowed:
                raise HTTPException(
                    status_code=403,
                    detail="Requested GCP project is not permitted by server configuration.",
                )
            return requested_project
        if default_proj and default_proj in allowed:
            return default_proj
        return allowed[0]

    if not default_proj:
        raise HTTPException(
            status_code=503,
            detail="Server GCP project is not configured. Set GOOGLE_CLOUD_PROJECT.",
        )
    if requested_project is not None and requested_project != default_proj:
        raise HTTPException(
            status_code=403,
            detail="Server is locked to its configured GCP project.",
        )
    return default_proj


def validate_server_models(payload: InspectRequest) -> None:
    """Ensure baseline and candidate models are in the server's Gemini allowlist."""
    allowed = get_allowed_models()
    for role, model in (("baseline", payload.baseline.model), ("candidate", payload.candidate.model)):
        if normalize_model_id(model) not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Requested {role} model is not permitted by server policy.",
            )


def _client_key(request: Request) -> str:
    """Derive a rate-limit key without trusting client-spoofable X-Forwarded-For locally."""
    if os.environ.get("K_SERVICE"):
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if parts:
                # Google Front End appends the verified client IP as the rightmost entry.
                return parts[-1]
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class _SlidingWindowRateLimiter:
    """Bounded in-memory sliding-window rate limiter with O(1) LRU eviction."""

    def __init__(self, max_requests: int, window_seconds: float = 60.0, max_keys: int = 1024) -> None:
        self._max_requests = max_requests
        self._window = window_seconds
        self._max_keys = max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            bucket = self._hits.get(key)
            if bucket is None:
                while len(self._hits) >= self._max_keys:
                    self._hits.popitem(last=False)
                bucket = deque()
                self._hits[key] = bucket
            else:
                self._hits.move_to_end(key)
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                return False
            bucket.append(now)
            return True


def _enqueue_evicting(
    queue: asyncio.Queue[dict[str, Any] | None], item: dict[str, Any] | None
) -> None:
    """Non-blocking put that evicts the oldest queued progress item if full."""
    try:
        queue.put_nowait(item)
        return
    except asyncio.QueueFull:
        pass
    try:
        queue.get_nowait()
    except asyncio.QueueEmpty:
        pass
    try:
        queue.put_nowait(item)
    except asyncio.QueueFull:
        pass


def _log_worker_task_result(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("Unhandled SSE worker task exception: %s", type(exc).__name__)


def _effective_request_scheme(request: Request) -> str:
    if os.environ.get("K_SERVICE"):
        forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if forwarded in {"http", "https"}:
            return forwarded
    return request.url.scheme.lower()


def _is_same_origin(origin: str, request: Request) -> bool:
    parsed = urlparse(origin)
    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        return False
    req_host = (request.headers.get("host") or "").strip().lower()
    if not req_host or parsed.netloc.lower() != req_host:
        return False
    return parsed.scheme.lower() == _effective_request_scheme(request)


def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """API-key guard activated whenever MCC_API_KEY is set (fail-closed if MCC_REQUIRE_API_KEY=1)."""
    expected = os.environ.get("MCC_API_KEY", "").strip()
    require_key = os.environ.get("MCC_REQUIRE_API_KEY", "").strip() == "1"
    if not expected:
        if require_key:
            raise HTTPException(status_code=503, detail="API authentication is not configured.")
        return
    if not x_api_key or not hmac.compare_digest(
        x_api_key.strip().encode("utf-8"),
        expected.encode("utf-8"),
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key.")


def create_app() -> FastAPI:
    enable_docs = os.environ.get("MCC_ENABLE_DOCS", "").strip() == "1"
    app = FastAPI(
        title="Model-Change Check",
        version=APP_VERSION,
        description="LLM model-upgrade inspector and evallab release gate.",
        max_body_size=MAX_BODY_BYTES,
        docs_url="/docs" if enable_docs else None,
        redoc_url="/redoc" if enable_docs else None,
        openapi_url="/openapi.json" if enable_docs else None,
    )

    max_concurrent = _parse_positive_int_env("MCC_MAX_CONCURRENT_INSPECTIONS", 2, minimum=1, maximum=16)
    rate_per_min = _parse_positive_int_env("MCC_RATE_LIMIT_PER_MIN", 10, minimum=1, maximum=300)
    inspect_timeout_sec = float(
        _parse_positive_int_env("MCC_INSPECT_TIMEOUT_SEC", 240, minimum=5, maximum=290)
    )
    concurrency_sem = asyncio.Semaphore(max_concurrent)
    rate_limiter = _SlidingWindowRateLimiter(max_requests=rate_per_min, window_seconds=60.0)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_allowed_hosts())

    @app.exception_handler(RequestValidationError)
    async def sanitized_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Strip raw "input" values to avoid echoing customer payloads and prevent NaN JSON crashes.
        safe_errors = [
            {
                "loc": list(err.get("loc", ())),
                "msg": str(err.get("msg", "Invalid input.")),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": safe_errors})

    @app.middleware("http")
    async def enforce_origin_and_security_headers(request: Request, call_next: Any) -> Response:
        # Reject cross-origin / cross-scheme browser POST requests to /api/*.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin and not _is_same_origin(origin, request):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin API requests are forbidden."},
                )

        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        if (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").strip().lower() == "https"
        ):
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "no-cache"
        return response

    def _prepare_server_request(request: Request, payload: InspectRequest) -> InspectRequest:
        if not rate_limiter.allow(_client_key(request)):
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please wait before starting another inspection.",
                headers={"Retry-After": "60"},
            )
        validate_server_models(payload)
        resolved_project = resolve_server_project(payload.project)
        return payload.model_copy(update={"project": resolved_project})

    async def _acquire_slot() -> None:
        if concurrency_sem.locked():
            raise HTTPException(
                status_code=429,
                detail="Another upgrade inspection is already running. Try again shortly.",
                headers={"Retry-After": "5"},
            )
        await concurrency_sem.acquire()

    def _bind_thread_slot(
        loop: asyncio.AbstractEventLoop,
        fn: Callable[[], UpgradeReport],
    ) -> tuple[Callable[[], UpgradeReport], Callable[[], None]]:
        """Hold concurrency_sem until the worker OS thread actually exits."""
        state_lock = threading.Lock()
        thread_started = False
        thread_finished = False
        coro_exited = False
        slot_released = False

        def _wrapped() -> UpgradeReport:
            nonlocal thread_started, thread_finished, slot_released
            with state_lock:
                thread_started = True
            try:
                return fn()
            finally:
                should_release = False
                with state_lock:
                    thread_finished = True
                    if coro_exited and not slot_released:
                        slot_released = True
                        should_release = True
                if should_release and not loop.is_closed():
                    try:
                        loop.call_soon_threadsafe(concurrency_sem.release)
                    except RuntimeError:
                        pass

        def _on_coro_finally() -> None:
            nonlocal coro_exited, slot_released
            should_release = False
            with state_lock:
                coro_exited = True
                if (not thread_started or thread_finished) and not slot_released:
                    slot_released = True
                    should_release = True
            if should_release:
                concurrency_sem.release()

        return _wrapped, _on_coro_finally

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse()

    @app.get("/api/config", response_model=ConfigResponse)
    def get_config(_: None = Depends(verify_api_key)) -> ConfigResponse:
        allowed_projects = get_allowed_projects()
        default_project = detect_default_project()
        return ConfigResponse(
            project_locked=len(allowed_projects) <= 1,
            project_configured=bool(default_project or allowed_projects),
            allowed_models=sorted(get_allowed_models()),
            allowed_projects=list(allowed_projects) if len(allowed_projects) > 1 else None,
        )

    @app.post("/api/inspect", response_model=UpgradeReport)
    async def inspect_sync(
        request: Request,
        payload: InspectRequest,
        _: None = Depends(verify_api_key),
    ) -> UpgradeReport:
        effective_payload = _prepare_server_request(request, payload)
        await _acquire_slot()
        cancel_event = threading.Event()
        loop = asyncio.get_running_loop()
        run_bound, on_coro_finally = _bind_thread_slot(
            loop,
            lambda: run_upgrade_check(effective_payload, cancel_event=cancel_event),
        )
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(run_bound),
                timeout=inspect_timeout_sec,
            )
        except TimeoutError as exc:
            cancel_event.set()
            raise HTTPException(status_code=504, detail="Inspection timed out.") from exc
        except InspectionCancelledError as exc:
            raise HTTPException(status_code=499, detail="Inspection cancelled.") from exc
        except RequestConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            logger.error("Sync inspection failed: %s", type(exc).__name__)
            raise HTTPException(
                status_code=502,
                detail="Inspection failed due to an upstream or internal error.",
            ) from exc
        finally:
            cancel_event.set()
            on_coro_finally()

    @app.post("/api/inspect/stream")
    async def inspect_stream(
        request: Request,
        payload: InspectRequest,
        _: None = Depends(verify_api_key),
    ) -> StreamingResponse:
        effective_payload = _prepare_server_request(request, payload)
        await _acquire_slot()

        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=SSE_QUEUE_MAXSIZE)
        cancel_event = threading.Event()
        client_disconnected = threading.Event()
        loop = asyncio.get_running_loop()

        def _put_safe(ev: dict[str, Any]) -> None:
            if cancel_event.is_set() or client_disconnected.is_set():
                return
            _enqueue_evicting(queue, ev)

        def _on_event(ev: dict[str, Any]) -> None:
            if cancel_event.is_set() or client_disconnected.is_set() or loop.is_closed():
                return
            try:
                loop.call_soon_threadsafe(_put_safe, ev)
            except RuntimeError:
                pass

        run_bound, on_coro_finally = _bind_thread_slot(
            loop,
            lambda: run_upgrade_check(
                effective_payload,
                on_event=_on_event,
                cancel_event=cancel_event,
            ),
        )

        async def _worker() -> None:
            try:
                report = await asyncio.wait_for(
                    asyncio.to_thread(run_bound),
                    timeout=inspect_timeout_sec,
                )
                if not cancel_event.is_set() and not client_disconnected.is_set():
                    _enqueue_evicting(queue, {"type": "complete", "report": report.model_dump()})
            except TimeoutError:
                cancel_event.set()
                if not client_disconnected.is_set():
                    _enqueue_evicting(queue, {"type": "error", "message": "Inspection timed out."})
            except InspectionCancelledError:
                pass
            except RequestConfigError as exc:
                if not client_disconnected.is_set():
                    _enqueue_evicting(queue, {"type": "error", "message": str(exc)})
            except Exception as exc:
                logger.error("Streaming inspection failed: %s", type(exc).__name__)
                if not client_disconnected.is_set():
                    _enqueue_evicting(
                        queue,
                        {
                            "type": "error",
                            "message": "Inspection failed due to an upstream or internal error.",
                        },
                    )
            finally:
                on_coro_finally()
                if not client_disconnected.is_set():
                    _enqueue_evicting(queue, None)

        worker_task = asyncio.create_task(_worker())
        worker_task.add_done_callback(_log_worker_task_result)

        async def _event_gen() -> AsyncIterator[str]:
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield f"data: {json.dumps(item)}\n\n"
            finally:
                client_disconnected.set()
                cancel_event.set()
                if not worker_task.done():
                    worker_task.cancel()

        return StreamingResponse(
            _event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")

    return app


app = create_app()
