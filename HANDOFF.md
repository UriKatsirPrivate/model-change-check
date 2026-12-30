# Handoff — model-change-check (2026-12-29)

## Context & Role in 2027 Portfolio

- **Source plan:** `~/Projects/slides-with-claude/ideas-2027/ideas-2027.md` — Idea **#3** (*Model-change check*, Rank #6, Tier 1A, `eval.genaitools.cloud`).
- **Core dependency:** `evallab>=0.1.2` (PyPI / `~/Projects/evallab`). Do not duplicate gating/calibration math; import `evallab`.
- **Target window:** Gemini 3.6 & 3.7 Flash retire on Vertex AI on **2027-01-28**.

## Current State (`v0.1.0` scaffold)

- **Backend & CLI (`src/model_change_check/`):**
  - `schemas.py` — Pydantic v2 contracts for `InspectRequest`, `UpgradeReport`, `OutputChangeDiff`.
  - `inspector.py` — Runs baseline vs. candidate via `evallab.run_suite`, gates via `evallab.gate`, computes changed-output diffs + cost/latency deltas, executes live on Vertex AI via `evallab.GeminiTargetExecutor`.
  - `report.py` — XSS-safe self-contained HTML & Markdown release report generator.
  - `api.py` — FastAPI app serving REST (`/api/config`, `/api/inspect`, `/api/report/html`), SSE streaming (`/api/inspect/stream`), security headers, optional `MCC_API_KEY` auth, and single-port static workbench UI (`static/`).
  - `cli.py` — `mcc inspect`, `mcc serve` (CI exit codes `0` SHIP / `1` HOLD / `2` error).
- **Frontend (`static/`):** Accessible 2-tab workbench (Overview & Diffs, Breakages) with slide-over setup drawer, SSE progress bar, light/dark `color-scheme`, responsive tables, zero `innerHTML`, reduced-motion safe.
- **Deployment:** `Dockerfile`, `deploy.sh` (Cloud Run with 300s SSE timeout), `run.sh`.

## Next Steps for Session 1 in `~/Projects/model-change-check`

1. **Live Vertex AI test:** Install `uv sync --extra dev --extra gemini`, run a real upgrade comparison (e.g., `gemini-3.8-flash` → `gemini-helium` or `gemini-3.5-flash-lite` → `gemini-helium`) and verify live cost/latency & schema-breakage rendering.
2. **Add pre-recorded trace upload (JSONL replay):** Allow uploading raw customer baseline/candidate `EvalRecord` JSONL directly in the UI (skipping live execution when customer traces already exist).
3. **Wire `Gemini-Migration-Assistant` & `prompt-optimizer-8` recommendations:** On a `HOLD` verdict with schema/tool breakages, generate targeted prompt-patch suggestions using `prompt-optimizer-8` principles.
4. **Deploy to Cloud Run (`eval.genaitools.cloud`)** via `./deploy.sh` and create GitHub repo `UriKatsirPrivate/model-change-check`.
