# model-change-check (`eval.genaitools.cloud`)

Model-upgrade inspector and statistical release-gate workbench powered by [`evallab`](https://pypi.org/project/evallab/).

![model-change-check overview](docs/model-change-check-overview.png)

Designed for safe model upgrades (e.g., migrating off retiring Gemini 3.6 / 3.7 Flash endpoints onto Gemini Helium / Gemini 4 on Vertex AI, or private cross-vendor migrations):

1. **Replay & Gate (`POST /api/inspect`, `/api/inspect/stream`, `mcc inspect`):** Replays your real cases on baseline vs. candidate model/prompt using `evallab.run_suite` + `evallab.gate`, surfacing changed outputs, JSON schema breakages, tool-call breakages, execution-receipt vetoes, latency/p95/cost deltas, and a statistical `SHIP / HOLD` verdict.

## Workbench UI

The web workbench streams live Vertex AI runs over SSE and highlights contract breakages, gate rules, and side-by-side JSON output diffs:

![Model-Change Check Results UI showing a HOLD verdict and expanded side-by-side JSON diff](docs/workbench-results.png)

## Quickstart

```bash
uv sync --extra dev --extra gemini
uv run pytest

gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT="your-gcp-project"

# Start the workbench UI locally on http://127.0.0.1:8080
./run.sh

# Or run the replay CLI against the included 12-case example suite
uv run mcc inspect examples/incident_triage_upgrade.json --project "$GOOGLE_CLOUD_PROJECT" --json reports/upgrade.json
```

## Publishing Policy

Public configurations compare **Gemini models only**. Cross-vendor evaluations (e.g., OpenAI/Claude → Gemini) are kept private for individual customer engagements.
