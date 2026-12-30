# model-change-check (`eval.genaitools.cloud`)

Model-upgrade inspector and statistical release-gate workbench powered by [`evallab`](https://pypi.org/project/evallab/).

Designed for safe model upgrades (e.g., migrating off retiring Gemini 3.6 / 3.7 Flash endpoints onto Gemini Helium / Gemini 4 on Vertex AI, or private cross-vendor migrations):

1. **Replay & Gate (`POST /api/inspect`, `/api/inspect/stream`, `mcc inspect`):** Replays your real cases on baseline vs. candidate model/prompt using `evallab.run_suite` + `evallab.gate`, surfacing changed outputs, JSON schema breakages, tool-call breakages, execution-receipt vetoes, latency/p95/cost deltas, and a statistical `SHIP / HOLD` verdict.
2. **Self-Contained Release Report (`POST /api/report/html`):** Downloads an XSS-safe HTML report for release reviews and customer handoffs.

## Quickstart

```bash
uv sync --extra dev --extra gemini
uv run pytest

gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT="your-gcp-project"

# Start the workbench UI locally on http://127.0.0.1:8080
./run.sh

# Or run the replay CLI against your own JSON/YAML suite file
uv run mcc inspect path/to/suite.json --project "$GOOGLE_CLOUD_PROJECT" --html reports/upgrade.html
```

## Publishing Policy

Public configurations compare **Gemini models only**. Cross-vendor evaluations (e.g., OpenAI/Claude → Gemini) are kept private for individual customer engagements.
