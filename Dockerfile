# Pin base image digest during release builds (update digest when refreshing python:3.12-slim).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.10.5 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install third-party dependencies first so code/UI edits reuse this cached layer.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra gemini --no-install-project --no-cache

COPY src ./src
COPY static ./static

RUN uv sync --frozen --no-dev --extra gemini --no-editable --no-cache \
    && useradd --create-home --shell /usr/sbin/nologin appuser \
    && chown -R root:root /app \
    && chmod -R a-w /app

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn model_change_check.api:app --host 0.0.0.0 --port ${PORT:-8080} --no-server-header --limit-concurrency 16 --timeout-keep-alive 15"]
