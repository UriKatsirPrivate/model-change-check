# model-change-check — Repository Conventions

Dedicated repo for 2027 Idea #3 (*Model-change check* — `eval.genaitools.cloud` + open-source replay CLI `mcc`).

## Architectural Boundary
- **Imports `evallab>=0.1.2` as a Python dependency** — never duplicate statistical gating, exact McNemar, bootstrap CIs, or execution-receipt invariant math here.
- Owns only the upgrade/UX layer: upgrade orchestration, output diffs, leave-one-out prompt ablation heatmap, FastAPI + SSE workbench, downloadable release reports, and Cloud Run deploy packaging.

## Security & Data Hygiene Rules
- **Never log customer prompts, case payloads, or model outputs** on the server; keep request runs in memory and return results directly to the client.
- Enforce hard request limits (`max_cases`, `max_repeats`, `max_ablation_calls`) on all endpoints to prevent runaway LLM spend.
- Escape every dynamic string in generated HTML reports via `html.escape(..., quote=True)`.
- Frontend JS must never use `innerHTML`, `outerHTML`, `document.write`, or `insertAdjacentHTML` — construct DOM via `document.createElement` + `textContent`.
- Local server binds to `127.0.0.1` by default (never `0.0.0.0` in local dev/tests; `Dockerfile` overrides host for Cloud Run via `PORT`).
- Load YAML strictly with `yaml.safe_load`.
- Optional API key guard via `MCC_API_KEY` env var (constant-time comparison via `hmac.compare_digest`).

## Publishing Limit
- Public demos and synthetic fixtures use Gemini models only (e.g., Gemini 3.7 Flash → Gemini Helium / Gemini 4 Neon). Cross-vendor migration checks stay private for customer accounts.

## Verification
- Run `uv run pytest` (Santa on macOS blocks unverified `.venv/bin/ruff` binaries).
