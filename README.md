# model-change-check (`eval.genaitools.cloud`)

Model-upgrade inspector, prompt ablation heatmap, and statistical release-gate workbench powered by [`evallab`](https://pypi.org/project/evallab/).

Designed for safe model upgrades (e.g., migrating off retiring Gemini 3.6 / 3.7 Flash endpoints onto Gemini Helium / Gemini 4 on Vertex AI, or private cross-vendor migrations):

1. **Replay & Gate (`POST /api/inspect`, `/api/inspect/stream`, `mcc inspect`):** Replays your real cases on baseline vs. candidate model/prompt using `evallab.run_suite` + `evallab.gate`, surfacing changed outputs, JSON schema breakages, tool-call breakages, execution-receipt vetoes, latency/p95/cost deltas, and a statistical `SHIP / HOLD` verdict.
2. **Prompt Ablation Heatmap (`POST /api/ablate`, `mcc ablate`):** Removes one instruction clause at a time from your system prompt (under a strict call-count cost guard) to expose which clauses drive pass rate vs. which lines are dead tokens on the new model.
3. **Self-Contained Release Report (`POST /api/report/html`):** Downloads an XSS-safe HTML report for release reviews and customer handoffs.

## Quickstart

```bash
uv sync --extra dev
uv run pytest

# Start the workbench UI locally on http://127.0.0.1:8080
./run.sh

# Or run the replay CLI offline on the synthetic upgrade fixture
uv run mcc inspect examples/upgrade_suite.json --mode mock --html reports/upgrade.html
```

## Vertex AI Live Mode

```bash
uv sync --extra dev --extra gemini
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT="your-gcp-project"
./run.sh
```

## Publishing Policy

Public demos and synthetic examples compare **Gemini models only**. Cross-vendor evaluations (e.g., OpenAI/Claude → Gemini) are kept private for individual customer engagements.
