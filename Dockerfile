# Multi-stage build: install locked dependencies in builder, copy read-only app into clean runtime.
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.10.5 /uv /usr/local/bin/uv

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra gemini --no-install-project --no-cache

COPY src ./src
COPY static ./static

RUN uv sync --frozen --no-dev --extra gemini --no-editable --no-cache \
    && chmod -R a-w /app

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

RUN useradd --create-home --shell /usr/sbin/nologin appuser

COPY --from=builder --chown=root:root /app /app

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn model_change_check.api:app --host 0.0.0.0 --port \"${PORT:-8080}\" --no-server-header --limit-concurrency 16 --timeout-keep-alive 15"]
