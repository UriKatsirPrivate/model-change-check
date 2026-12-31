# Why "Drop-In" Model Upgrades Break Production (and How I Built `model-change-check`)

![model-change-check overview](https://raw.githubusercontent.com/UriKatsirPrivate/model-change-check/main/docs/model-change-check-overview.png)

Swapping a retiring Vertex AI endpoint (such as migrating off Gemini 3.6 or 3.7 Flash onto Gemini Helium or Gemini 4) looks like a one-line config change. Even when the new model is faster and returns valid JSON, it can still omit an error code your downstream alert expects, shift severity labels, rename a JSON key on one service, or double your per-request cost.

I built [`model-change-check`](https://github.com/UriKatsirPrivate/model-change-check) on top of [`evallab`](https://github.com/UriKatsirPrivate/evallab) (`pip install evallab`) to test model and prompt upgrades before shipping them. It is a stateless FastAPI + vanilla JS workbench and replay CLI (`mcc`) that imports `evallab.run_suite` and `evallab.gate` directly (no duplicated gating math) and adds side-by-side output diffs, built-in Vertex AI Gemini token pricing, configurable gate rules, and Cloud Run packaging.

Below are three live Vertex AI upgrade runs: a `gemini-3.8-flash` to `gemini-helium` upgrade that failed on a missing HTTP status code, the workbench's built-in schema-regression walkthrough showing how the UI isolates broken JSON keys, and a `gemini-helium` to `gemini-4-neon` upgrade blocked by cost and latency caps despite a 100% pass rate. I also cover what I removed from the codebase to keep it focused and how to run the same gate in CI or Cloud Run.

## 1. A `gemini-3.8-flash` to `gemini-helium` upgrade returned `HOLD`

To test a realistic migration (`gemini-3.8-flash` to `gemini-helium`, both priced at $1.50 / $7.50 per 1M input / output tokens), I created a 12-case synthetic incident-triage suite ([`examples/incident_triage_upgrade.json`](https://github.com/UriKatsirPrivate/model-change-check/blob/main/examples/incident_triage_upgrade.json)) grouped into four service clusters (`checkout`, `billing`, `auth`, `catalog`). Each case requires valid JSON with keys `service`, `severity`, `root_cause`, and `recommended_action`, plus key incident identifiers via `required_substrings`.

I first ran the suite live on Vertex AI (`location="global"`, `thinking_level="low"`, `temperature=0.0`, `repeats=2`, 48 model calls total) using the same system prompt on both models:

```bash
uv run mcc inspect examples/incident_triage_upgrade.json \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --json reports/flash_to_helium.json
```

The gate returned **`HOLD`** (exit code `1`).

`gemini-helium` was faster (`2,517 ms` to `2,221 ms` mean latency) and returned valid JSON with all four keys on 12/12 cases. However, it failed both runs of `chk-02` (`missing_substring:504`). On that prompt (`checkout-api` returning HTTP 504 errors to 38% of mobile clients after `rev-1402` exhausted the 5-connection Postgres pool), `gemini-3.8-flash` wrote `"rev-1402 exhausted the 5-connection Postgres pool, causing HTTP 504 errors."` while `gemini-helium` shortened `root_cause` to `"rev-1402 exhausted the 5-connection Postgres pool"` and dropped `504`.

Inspecting the side-by-side output diffs also showed behavioral changes on passing cases: 12/12 outputs changed wording, `auth-01` changed from `P1` to `P0`, `cat-02` and `cat-03` changed from `P2` to `P1`, and slightly longer outputs raised mean per-request cost by `+8.5%` despite identical token prices.

The fix was adding one sentence to the candidate system prompt (now included in `examples/incident_triage_upgrade.json`): *"Preserve exact service names, deployment revisions, config keys, and HTTP or error codes mentioned in the incident."* Re-running the same suite returned **`SHIP`** (exit code `0`):

| Metric (`gemini-3.8-flash` → `gemini-helium`) | Same prompt (Run 1) | +1-line prompt fix (Run 2) |
|---|---:|---:|
| Pass rate (12 cases / 4 clusters, 2 repeats) | 100.0% → 91.7% (Δ -8.3%) | 100.0% → 100.0% (Δ +0.0%) |
| 95% cluster CI | `[-25.0%, +0.0%]` | `[+0.0%, +0.0%]` |
| Exact two-sided McNemar | 0 improved / 1 regressed (`p = 1.0000`) | 0 improved / 0 regressed (`p = 1.0000`) |
| Hard contract violations / `pass^2` | 2 (`chk-02` × 2) / 91.7% | 0 / 100.0% |
| Mean latency (base → cand) | 2,517 ms → 2,221 ms (-296 ms) | 2,891 ms → 1,622 ms (-1,269 ms) |
| P95 latency (base → cand) | 4,870 ms → 3,779 ms (-1,091 ms) | 4,997 ms → 2,647 ms (-2,351 ms) |
| Mean cost per request | $0.00075 → $0.00081 (+8.5%) | $0.00073 → $0.00086 (+17.0%) |
| **Verdict** | **`HOLD`** (exit `1`) | **`SHIP`** (exit `0`) |

(The wider latency drop in Run 2 reflects normal run-to-run variance across 24 calls per model rather than the one-line prompt edit.)

## 2. Inspecting schema breakages in the web workbench

CLI summaries work well in CI, but debugging why an upgrade failed is faster when you can expand the exact baseline and candidate outputs side by side. To demo that workflow out of the box, the Setup UI includes a one-click **Schema regression** starter: four incident cases across `checkout`, `billing`, and `auth` paired with a candidate prompt that keeps `root_cause` and `recommended_action` on `checkout` but switches to `summary` and `next_steps` on `billing` and `auth`.

Running that starter live in the workbench (`gemini-3.8-flash` to `gemini-helium`, 2 repeats) produced syntactically valid JSON on 4/4 cases, cut mean latency by `-1,230 ms` (`-1,537 ms` p95), and kept cost flat (`+0.0%`), yet returned **`HOLD`** (`100.0%` to `50.0%`, 2 schema breakages on `case-003` and `case-004`):

![Model-Change Check Results UI showing a HOLD verdict and expanded side-by-side JSON diff](https://raw.githubusercontent.com/UriKatsirPrivate/model-change-check/main/docs/workbench-results.png)

Expanding `case-003` shows why a `json.loads()` check would have missed the regression: both responses are valid JSON, but the candidate renamed two keys expected by downstream parsers. The **Breakages** tab groups those schema key regressions alongside tool-call regressions (`dropped_tools`, `missing_required_tools`, `forbidden_tools_called`) separately from benign wording changes, and the **Gate Details** tab displays the exact rules that triggered `HOLD`, the 95% cluster CI, McNemar p-value, and `pass^k` stability.

## 3. A 100% pass rate still failed cost and latency caps

To test cost and latency guardrails, I ran the same 12-case suite (2 repeats, unfixed prompt) upgrading `gemini-helium` ($1.50 / $7.50 per 1M tokens) to `gemini-4-neon` ($3.00 / $15.00 per 1M tokens) with `max_cost_increase_ratio=0.25` and `max_latency_increase_ratio=0.25`.

| Metric | `gemini-helium` (base) | `gemini-4-neon` (cand) | Result |
|---|---:|---:|---|
| Pass rate (`pass^2`) | 100.0% (100.0%) | 100.0% (100.0%) | Δ +0.0% (95% cluster CI `[+0.0%, +0.0%]`) |
| Schema / Tool / Receipt breakages | 0 / 0 / 0 | 0 / 0 / 0 | 0 failures |
| Mean cost per request | $0.00081 | $0.00166 | **+105.0%** (exceeded +25% cap) |
| Mean / p95 latency | 1,923 ms / 3,752 ms | 7,083 ms / 8,768 ms | **+268.4%** mean / +5,016 ms p95 |
| **Verdict** | — | — | **`HOLD`** (exit `1`) |

Note that `gemini-helium` passed `chk-02` on both trials here despite failing both in Section 1 with the same unfixed prompt and `temperature=0.0`, which is why making the status-code requirement explicit in the prompt mattered.

On this extraction task, moving to `gemini-4-neon` added no accuracy while more than doubling per-request cost and tripling mean latency. The gate held the baseline. In the web UI, these rules are configured with plain dropdowns and positive percentages (`No drop allowed`, `Allow drop up to…`, `Max Cost Increase`, `Max Latency Increase`, `Max P95 Latency`) and mapped into signed `evallab.GateConfig` fields automatically (for example, turning a 2% CI margin into `max_regression_ci_low=-0.02`).

## 4. What I kept and what I cut

In the first commit, I included a mock execution mode, a prompt-ablation runner, and HTML report export. In the next two commits, I deleted all three (over 1,500 lines removed). Mock mode hid real Vertex AI auth and latency behavior, prompt ablation did not belong inside an upgrade gate, and the 3-tab UI (`Overview & Diffs`, `Breakages`, `Gate Details`) plus JSON and Markdown CLI outputs already covered both interactive debugging and CI.

What stayed:

- **Single source of gating math:** All statistics (95% cluster-paired bootstrap CI, exact two-sided McNemar, `pass@k` / `pass^k`) and contract checks come from `evallab>=0.1.2`.
- **No server-side prompt logging:** Runs stay in memory, stream progress over SSE (`POST /api/inspect/stream`) with `Cache-Control: no-store`, and never write prompts, cases, or outputs to logs or disk.
- **Scoped frontend and request limits:** The vanilla JS frontend builds DOM nodes with `document.createElement` and `textContent` (no `innerHTML`) under strict CSP headers. The API enforces a 512 KiB body cap, up to 50 cases and 5 repeats per run, alias-free YAML loading in the CLI, and `0600` report file permissions.
- **Locked-down Cloud Run defaults:** Local dev binds to `127.0.0.1`, GCP project billing is server-managed, optional `MCC_API_KEY` uses `hmac.compare_digest`, and `deploy.sh` deploys with `--no-allow-unauthenticated` and a least-privilege runtime service account (`roles/aiplatform.user`).

## 5. Running the gate in CI and Cloud Run

The CLI and web workbench share the same Pydantic `InspectRequest` schema, so a suite debugged in the browser runs directly in CI:

```bash
uv run mcc inspect examples/incident_triage_upgrade.json \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --baseline-model gemini-3.8-flash \
  --candidate-model gemini-helium \
  --repeats 2 \
  --json reports/upgrade.json
# Prints a Markdown summary; exits 0 (SHIP), 1 (HOLD), or 2 (error)
```

To run the workbench locally or deploy it to Cloud Run (non-root Python 3.12 container with a 300s SSE timeout):

```bash
# Local workbench on http://127.0.0.1:8080 (uses GOOGLE_CLOUD_PROJECT / ADC)
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT="your-gcp-project"
./run.sh

# Deploy to Cloud Run (IAM/IAP-authenticated, least-privilege SA)
REGION=europe-west1 ./deploy.sh
```

## Try it

Source code, tests, the 12-case example suite, Dockerfile, and Cloud Run deploy script are at [github.com/UriKatsirPrivate/model-change-check](https://github.com/UriKatsirPrivate/model-change-check). Public configurations compare Gemini models on Vertex AI (cross-vendor evaluations stay private). The underlying gating and calibration library is at [github.com/UriKatsirPrivate/evallab](https://github.com/UriKatsirPrivate/evallab) and [pypi.org/project/evallab](https://pypi.org/project/evallab/).

**Disclaimer:** This code is provided “as-is” as a demonstration only to illustrate a potential solution. The code does not constitute a Google product or service of any kind, and Google offers no support, warranties, or liability of any kind with its regard. Whoever chooses to use this code accepts all responsibility related to it, including for its implementation, use, and ongoing maintenance. For the avoidance of doubt, this code is not eligible for the Google Open Source Software Vulnerability Rewards Program.
