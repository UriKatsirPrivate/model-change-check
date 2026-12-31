// Model-Change Check workbench client (zero innerHTML — DOM constructed safely via textContent)

const state = {
  projectLocked: true,
  projectConfigured: false,
  lastReport: null,
  lastRunSignature: null,
  activeView: "setup", // "setup" | "running" | "results"
  activeFilter: "all",
  activeAbort: null,
  timerId: null,
  runStartedAt: 0,
  runProgress: { completed: 0, total: 0 },
};

const els = {
  viewSwitcher: document.getElementById("view-switcher"),
  btnViewSetup: document.getElementById("btn-view-setup"),
  btnViewResults: document.getElementById("btn-view-results"),
  verdictPill: document.getElementById("verdict-pill"),

  resultsBar: document.getElementById("results-bar"),
  configSummaryBtn: document.getElementById("config-summary-btn"),
  summaryModels: document.getElementById("summary-models"),
  summaryMeta: document.getElementById("summary-meta"),
  btnEditSetup: document.getElementById("btn-edit-setup"),
  btnRerunInspect: document.getElementById("btn-rerun-inspect"),

  progressStrip: document.getElementById("progress-strip"),
  progressTitle: document.getElementById("progress-title"),
  progress: document.getElementById("run-progress"),
  progressPct: document.getElementById("progress-pct"),
  progressElapsed: document.getElementById("progress-elapsed"),
  btnCancelRun: document.getElementById("btn-cancel-run"),
  statusText: document.getElementById("status-text"),

  errorBanner: document.getElementById("error-banner"),

  // Setup View
  setupView: document.getElementById("setup-view"),
  btnExampleShip: document.getElementById("btn-example-ship"),
  btnExampleHold: document.getElementById("btn-example-hold"),
  btnClearSetup: document.getElementById("btn-clear-setup"),
  samePromptToggle: document.getElementById("same-prompt-toggle"),
  baselineModel: document.getElementById("baseline-model"),
  candidateModel: document.getElementById("candidate-model"),
  baselinePromptLabel: document.getElementById("baseline-prompt-label"),
  baselinePrompt: document.getElementById("baseline-prompt"),
  baselinePromptMeta: document.getElementById("baseline-prompt-meta"),
  candidatePromptMirror: document.getElementById("candidate-prompt-mirror"),
  btnCustomizeCandPrompt: document.getElementById("btn-customize-cand-prompt"),
  candidatePromptField: document.getElementById("candidate-prompt-field"),
  candidatePrompt: document.getElementById("candidate-prompt"),
  candidatePromptMeta: document.getElementById("candidate-prompt-meta"),
  projectInput: document.getElementById("project-input"),
  projectHint: document.getElementById("project-hint"),
  repeatsInput: document.getElementById("repeats-input"),
  casesJson: document.getElementById("cases-json"),
  casesStatus: document.getElementById("cases-status"),

  // Gate Rules
  gateSummaryChip: document.getElementById("gate-summary-chip"),
  gateMaxViolations: document.getElementById("gate-max-violations"),
  gateDeltaMode: document.getElementById("gate-delta-mode"),
  gateDeltaAmountWrap: document.getElementById("gate-delta-amount-wrap"),
  gateDeltaAmount: document.getElementById("gate-delta-amount"),
  gateMinDeltaHint: document.getElementById("gate-min-delta-hint"),
  gateCiMargin: document.getElementById("gate-ci-margin"),
  gateMaxCostPct: document.getElementById("gate-max-cost-pct"),
  gateMaxLatencyPct: document.getElementById("gate-max-latency-pct"),
  gateMaxP95: document.getElementById("gate-max-p95"),
  btnResetGate: document.getElementById("btn-reset-gate"),

  setupReadiness: document.getElementById("setup-readiness"),
  btnBackToResults: document.getElementById("btn-back-to-results"),
  btnRunInspect: document.getElementById("btn-run-inspect"),

  // Running View
  runningState: document.getElementById("running-state"),
  runningTitle: document.getElementById("running-title"),
  runningSubtitle: document.getElementById("running-subtitle"),
  runningStages: document.getElementById("running-stages"),
  runningProgress: document.getElementById("running-progress"),
  runningStep: document.getElementById("running-step"),
  runningMetrics: document.getElementById("running-metrics"),
  btnRunningCancel: document.getElementById("btn-running-cancel"),

  // Results View
  resultsStage: document.getElementById("results-stage"),
  verdictBanner: document.getElementById("verdict-banner"),
  verdictBadge: document.getElementById("verdict-badge"),
  inspectModeBadge: document.getElementById("inspect-mode-badge"),
  verdictMeta: document.getElementById("verdict-meta"),
  recBanner: document.getElementById("recommendation-banner"),
  kpiPass: document.getElementById("kpi-pass"),
  kpiPassDelta: document.getElementById("kpi-pass-delta"),
  kpiPassSub: document.getElementById("kpi-pass-sub"),
  kpiBreakages: document.getElementById("kpi-breakages"),
  kpiBreakagesSub: document.getElementById("kpi-breakages-sub"),
  kpiMcnemar: document.getElementById("kpi-mcnemar"),
  kpiChanged: document.getElementById("kpi-changed"),
  kpiStability: document.getElementById("kpi-stability"),
  kpiCost: document.getElementById("kpi-cost"),
  kpiLatency: document.getElementById("kpi-latency"),
  countDiffs: document.getElementById("count-diffs"),
  countBreakages: document.getElementById("count-breakages"),
  countGate: document.getElementById("count-gate"),
  diffsTbody: document.getElementById("diffs-tbody"),
  schemaTbody: document.getElementById("schema-tbody"),
  toolTbody: document.getElementById("tool-tbody"),
  gateReasonsList: document.getElementById("gate-reasons-list"),
  statCi: document.getElementById("stat-ci"),
  statMcnemar: document.getElementById("stat-mcnemar"),
  statPassk: document.getElementById("stat-passk"),
};

const EXAMPLE_PROMPT_CLEAN = [
  "You are a concise production incident triage assistant.",
  "Always be polite and professional in your tone.",
  "Summarize the incident clearly based only on the provided details.",
  "Return a single valid JSON object with keys: service, root_cause, recommended_action.",
  "Do not wrap the JSON in markdown fences or add extra commentary.",
].join("\n");

const EXAMPLE_PROMPT_REGRESSION = [
  "You are a concise production incident triage assistant.",
  "Summarize the incident clearly based only on the provided details.",
  "For checkout incidents, return a single valid JSON object with keys: service, root_cause, recommended_action.",
  "For billing or auth incidents, return a single valid JSON object with keys: service, summary, next_steps.",
  "Do not wrap the JSON in markdown fences or add extra commentary.",
].join("\n");

const EXAMPLE_CASES = [
  {
    case_id: "case-001",
    group_id: "checkout",
    prompt: "checkout-api p99 latency spiked from 180ms to 8.4s after deploy rev-1402 shrunk db_pool_size from 50 to 5. Summarize the incident in valid JSON.",
    require_valid_json: true,
    expected_json_keys: ["service", "root_cause", "recommended_action"],
  },
  {
    case_id: "case-002",
    group_id: "checkout",
    prompt: "checkout-api returned HTTP 504 errors to payments clients after rev-1402 exhausted the 5-connection DB pool. Summarize the incident in valid JSON.",
    require_valid_json: true,
    expected_json_keys: ["service", "root_cause", "recommended_action"],
  },
  {
    case_id: "case-003",
    group_id: "billing",
    prompt: "billing-exporter nightly jobs failed with PERMISSION_DENIED because billing-worker lost roles/bigquery.dataEditor in rev-1601. Summarize the incident in valid JSON.",
    require_valid_json: true,
    expected_json_keys: ["service", "root_cause", "recommended_action"],
  },
  {
    case_id: "case-004",
    group_id: "auth",
    prompt: "auth-gateway pods are OOMKilling under the 256MB cap after rev-1804 introduced an unbounded session cache. Summarize the incident in valid JSON.",
    require_valid_json: true,
    expected_json_keys: ["service", "root_cause", "recommended_action"],
  },
];

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function fmtPct(v) {
  return `${(v * 100).toFixed(1)}%`;
}

function fmtUsd(v) {
  return v !== null && v !== undefined ? `$${Number(v).toFixed(5)}` : "n/a";
}

function fmtMs(v) {
  return v !== null && v !== undefined ? `${Math.round(Number(v))} ms` : "n/a";
}

function fmtSignedPct(v) {
  const pct = (v * 100).toFixed(1);
  return `${v >= 0 ? "+" : ""}${pct}%`;
}

function fmtNowTime() {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function showError(msg) {
  if (!msg) {
    els.errorBanner.hidden = true;
    els.errorBanner.textContent = "";
    return;
  }
  els.errorBanner.textContent = msg;
  els.errorBanner.hidden = false;
}

// Accessible Tablist Controller (Results tabs)
function setupTabs(tablistEl, panelEls) {
  const tabs = Array.from(tablistEl.querySelectorAll('[role="tab"]'));

  function activate(selectedTab, focusTab = false) {
    tabs.forEach((tab, idx) => {
      const isSel = tab === selectedTab;
      tab.setAttribute("aria-selected", String(isSel));
      tab.tabIndex = isSel ? 0 : -1;
      const panel = panelEls[idx];
      if (isSel) {
        panel.removeAttribute("hidden");
        panel.tabIndex = 0;
      } else {
        panel.setAttribute("hidden", "until-found");
        panel.removeAttribute("tabindex");
      }
    });
    if (focusTab) selectedTab.focus();
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => activate(tab));
    tab.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowRight") {
        ev.preventDefault();
        activate(tabs[(idx + 1) % tabs.length], true);
      } else if (ev.key === "ArrowLeft") {
        ev.preventDefault();
        activate(tabs[(idx - 1 + tabs.length) % tabs.length], true);
      } else if (ev.key === "Home") {
        ev.preventDefault();
        activate(tabs[0], true);
      } else if (ev.key === "End") {
        ev.preventDefault();
        activate(tabs[tabs.length - 1], true);
      }
    });
  });

  panelEls.forEach((panel, idx) => {
    panel.addEventListener("beforematch", () => activate(tabs[idx]));
  });

  return { activate, tabs };
}

const mainTabs = setupTabs(
  document.querySelector(".tablist"),
  [
    document.getElementById("panel-overview"),
    document.getElementById("panel-breakages"),
    document.getElementById("panel-gate"),
  ]
);

// View Switcher (Setup <-> Running <-> Results)
function showView(view) {
  state.activeView = view;
  const hasReport = Boolean(state.lastReport);

  els.setupView.hidden = view !== "setup";
  els.runningState.hidden = view !== "running";
  els.resultsStage.hidden = view !== "results";
  els.resultsBar.hidden = view !== "results";

  els.viewSwitcher.hidden = !hasReport || view === "running";
  els.btnBackToResults.hidden = !hasReport;
  els.btnViewSetup.classList.toggle("is-active", view === "setup");
  els.btnViewResults.classList.toggle("is-active", view === "results");
}

// Prompt & Cases Helpers
function countPromptMeta(text) {
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  const tokens = text.trim() ? Math.max(1, Math.round(text.trim().length / 4)) : 0;
  return `${lines.length} line${lines.length === 1 ? "" : "s"} · ~${tokens} tok`;
}

function getEffectiveCandidatePrompt() {
  return els.samePromptToggle.checked ? els.baselinePrompt.value : els.candidatePrompt.value;
}

function syncPromptModeUI() {
  const same = els.samePromptToggle.checked;
  els.candidatePromptMirror.hidden = !same;
  els.candidatePromptField.hidden = same;
  els.baselinePromptLabel.replaceChildren();
  els.baselinePromptLabel.appendChild(document.createTextNode(same ? "Shared System Prompt " : "Baseline System Prompt "));
  els.baselinePromptLabel.appendChild(el("em", "optional-tag", "(optional)"));
}

let _cachedCasesRaw = null;
let _cachedCasesResult = { count: 0, text: "No cases yet", cls: "field-meta" };

function parseCasesCount() {
  const raw = els.casesJson.value.trim();
  if (raw !== _cachedCasesRaw) {
    _cachedCasesRaw = raw;
    if (!raw) {
      _cachedCasesResult = { count: 0, text: "No cases yet", cls: "field-meta" };
    } else {
      try {
        const parsed = JSON.parse(raw);
        if (!Array.isArray(parsed)) {
          _cachedCasesResult = {
            count: null,
            text: "Must be a JSON array",
            cls: "field-meta field-meta-error",
          };
        } else {
          _cachedCasesResult = {
            count: parsed.length,
            text: `${parsed.length} case${parsed.length === 1 ? "" : "s"} valid`,
            cls: "field-meta",
          };
        }
      } catch (err) {
        _cachedCasesResult = {
          count: null,
          text: `JSON error: ${err.message}`,
          cls: "field-meta field-meta-error",
        };
      }
    }
  }
  els.casesStatus.textContent = _cachedCasesResult.text;
  els.casesStatus.className = _cachedCasesResult.cls;
  return _cachedCasesResult.count;
}

// Gate Rules (sign-safe UI -> evallab.GateConfig)
function parseOptionalNumber(inputEl, { min = -Infinity, max = Infinity } = {}) {
  const raw = inputEl.value.trim();
  if (!raw) return null;
  const num = Number(raw);
  if (!Number.isFinite(num)) return null;
  return Math.max(min, Math.min(max, num));
}

function buildGateConfig() {
  const maxViolRaw = parseOptionalNumber(els.gateMaxViolations, { min: 0 });
  const mode = els.gateDeltaMode.value;
  const deltaAmt = parseOptionalNumber(els.gateDeltaAmount, { min: 0, max: 100 }) ?? 0;
  let minDelta = 0.0;
  if (mode === "allow_drop") {
    minDelta = Number((-deltaAmt / 100).toFixed(4));
  } else if (mode === "require_gain") {
    minDelta = Number((deltaAmt / 100).toFixed(4));
  }

  const ciMargin = parseOptionalNumber(els.gateCiMargin, { min: 0, max: 100 });
  const ciFloor = ciMargin === null ? -0.02 : Number((-ciMargin / 100).toFixed(4));

  const maxCostPct = parseOptionalNumber(els.gateMaxCostPct, { min: 0 });
  const maxLatPct = parseOptionalNumber(els.gateMaxLatencyPct, { min: 0 });
  const maxP95 = parseOptionalNumber(els.gateMaxP95, { min: 1 });

  return {
    bootstrap_samples: 1000,
    seed: 42,
    max_hard_invariant_failures: maxViolRaw === null ? 0 : Math.floor(maxViolRaw),
    min_delta: minDelta,
    max_regression_ci_low: ciFloor,
    max_cost_increase_ratio: maxCostPct === null ? null : Number((maxCostPct / 100).toFixed(4)),
    max_latency_increase_ratio: maxLatPct === null ? null : Number((maxLatPct / 100).toFixed(4)),
    max_p95_latency_ms: maxP95,
  };
}

function isCustomGateConfig(cfg) {
  return (
    cfg.max_hard_invariant_failures !== 0 ||
    cfg.min_delta !== 0 ||
    cfg.max_regression_ci_low !== -0.02 ||
    cfg.max_cost_increase_ratio !== null ||
    cfg.max_latency_increase_ratio !== null ||
    cfg.max_p95_latency_ms !== null
  );
}

function updateGateUI(cfg) {
  const mode = els.gateDeltaMode.value;
  els.gateDeltaAmountWrap.hidden = mode === "match";
  const amt = parseOptionalNumber(els.gateDeltaAmount, { min: 0, max: 100 }) ?? 0;

  if (mode === "match") {
    els.gateMinDeltaHint.textContent = "Candidate pass rate must at least match baseline.";
    els.gateMinDeltaHint.className = "field-hint";
  } else if (mode === "allow_drop") {
    els.gateMinDeltaHint.textContent = `Allows up to a ${amt}% net pass-rate drop vs. baseline.`;
    els.gateMinDeltaHint.className = "field-hint";
  } else {
    els.gateMinDeltaHint.textContent = `Candidate must beat baseline by at least +${amt}% (cannot pass if baseline is already 100%).`;
    els.gateMinDeltaHint.className = "field-hint field-hint-warn";
  }

  const custom = isCustomGateConfig(cfg);
  if (!custom) {
    els.gateSummaryChip.textContent = "Strict defaults · 0 violations, no pass-rate drop";
    els.gateSummaryChip.className = "disclosure-chip";
  } else {
    const parts = [];
    if (cfg.max_hard_invariant_failures > 0) {
      parts.push(`≤${cfg.max_hard_invariant_failures} violations`);
    } else {
      parts.push("0 violations");
    }
    if (cfg.min_delta < 0) parts.push(`≤${Math.round(Math.abs(cfg.min_delta) * 100)}% drop`);
    else if (cfg.min_delta > 0) parts.push(`≥+${Math.round(cfg.min_delta * 100)}% gain`);
    if (cfg.max_cost_increase_ratio !== null) parts.push(`cost ≤+${Math.round(cfg.max_cost_increase_ratio * 100)}%`);
    if (cfg.max_latency_increase_ratio !== null) parts.push(`latency ≤+${Math.round(cfg.max_latency_increase_ratio * 100)}%`);
    if (cfg.max_p95_latency_ms !== null) parts.push(`p95 ≤${cfg.max_p95_latency_ms}ms`);
    els.gateSummaryChip.textContent = `Custom · ${parts.join(", ")}`;
    els.gateSummaryChip.className = "disclosure-chip disclosure-chip-custom";
  }
  return custom;
}

function resetGateDefaults() {
  els.gateMaxViolations.value = "0";
  els.gateDeltaMode.value = "match";
  els.gateDeltaAmount.value = "5";
  els.gateCiMargin.value = "2";
  els.gateMaxCostPct.value = "";
  els.gateMaxLatencyPct.value = "";
  els.gateMaxP95.value = "";
}

function getReadiness() {
  const base = els.baselineModel.value.trim();
  const cand = els.candidateModel.value.trim();
  const project = state.projectLocked ? "" : els.projectInput.value.trim();
  const caseCount = parseCasesCount();
  const hasCases = typeof caseCount === "number" && caseCount > 0;
  const hasProject = state.projectLocked ? state.projectConfigured : Boolean(project);
  const canInspect = Boolean(base && cand && hasCases && hasProject);
  return { base, cand, project, caseCount, hasCases, hasProject, canInspect };
}

function getClampedRepeats() {
  return Math.max(1, Math.min(5, Math.trunc(Number(els.repeatsInput.value)) || 1));
}

function getConfigSignature(gateCfg = buildGateConfig()) {
  return JSON.stringify({
    base: els.baselineModel.value.trim(),
    cand: els.candidateModel.value.trim(),
    repeats: els.repeatsInput.value,
    project: state.projectLocked ? null : els.projectInput.value.trim(),
    basePrompt: els.baselinePrompt.value,
    candPrompt: getEffectiveCandidatePrompt(),
    cases: els.casesJson.value.trim(),
    gate: gateCfg,
  });
}

function updateConfigSummary() {
  syncPromptModeUI();
  const r = getReadiness();
  const gateCfg = buildGateConfig();
  const customGate = updateGateUI(gateCfg);
  const repeats = getClampedRepeats();
  const casesLabel =
    r.caseCount === null
      ? "invalid JSON"
      : `${r.caseCount} case${r.caseCount === 1 ? "" : "s"}`;
  const runsLabel = repeats === 1 ? "1 run" : `${repeats} runs`;
  const gateSuffix = customGate ? " · custom gate" : "";

  els.summaryModels.textContent = r.base || r.cand ? `${r.base || "?"} → ${r.cand || "?"}` : "Not configured";
  els.summaryMeta.textContent = r.canInspect
    ? `Vertex AI · ${runsLabel} · ${casesLabel}${gateSuffix}`
    : `Live Vertex AI${gateSuffix}`;

  const missing = [];
  if (!r.base) missing.push("Baseline model");
  if (!r.cand) missing.push("Candidate model");
  if (!r.hasProject) missing.push("GCP Project ID");
  if (r.caseCount === null) missing.push("valid Cases JSON");
  else if (!r.hasCases) missing.push("≥1 test case");

  if (missing.length) {
    els.setupReadiness.textContent = `Missing: ${missing.join(", ")}`;
    els.setupReadiness.className = "setup-readiness";
  } else {
    els.setupReadiness.textContent = `Ready · ${r.base} → ${r.cand} · ${casesLabel} · ${runsLabel} each${gateSuffix}`;
    els.setupReadiness.className = "setup-readiness setup-readiness-ready";
  }

  const busy = Boolean(state.activeAbort);
  els.btnRunInspect.disabled = !r.canInspect || busy;
  els.btnRerunInspect.disabled = !r.canInspect || busy;

  const isSettled = Boolean(state.lastReport && state.lastRunSignature === getConfigSignature(gateCfg));
  els.btnEditSetup.className = isSettled ? "btn btn-primary" : "btn btn-secondary";
  els.btnRerunInspect.className = isSettled ? "btn btn-secondary" : "btn btn-primary";
  els.btnRerunInspect.textContent = isSettled ? "Re-run" : "Run Upgrade Check";

  els.baselinePromptMeta.textContent = countPromptMeta(els.baselinePrompt.value);
  els.candidatePromptMeta.textContent = countPromptMeta(els.candidatePrompt.value);
}

function buildInspectPayload() {
  const cases = JSON.parse(els.casesJson.value);
  return {
    suite_name: "Upgrade Check",
    mode: "vertex_gemini",
    project: state.projectLocked ? null : (els.projectInput.value.trim() || null),
    location: "global",
    repeats: getClampedRepeats(),
    baseline: {
      label: "Baseline",
      model: els.baselineModel.value.trim(),
      system_instruction: els.baselinePrompt.value,
    },
    candidate: {
      label: "Candidate",
      model: els.candidateModel.value.trim(),
      system_instruction: getEffectiveCandidatePrompt(),
    },
    cases,
    gate_config: buildGateConfig(),
  };
}

// Diff & Results Rendering
function formatDiffOutput(text) {
  if (!text) return "(empty)";
  try {
    const parsed = JSON.parse(text);
    if (parsed !== null && typeof parsed === "object") {
      return JSON.stringify(parsed, null, 2);
    }
  } catch {
    // Keep raw text for non-JSON or broken-JSON outputs.
  }
  return text;
}

function formatCaseOutcome(d) {
  if (d.direction === "improved") return { label: "Improved", cls: "pill-improved" };
  if (d.direction === "regressed") return { label: "Regressed", cls: "pill-regressed" };
  if (d.candidate_pass_rate >= 1) return { label: "Passed", cls: "pill-passed" };
  if (d.candidate_pass_rate <= 0) return { label: "Still failing", cls: "pill-failing" };
  return { label: "Same pass rate", cls: "pill-unchanged" };
}

function renderDiffRows() {
  const report = state.lastReport;
  if (!report) return;

  const filtered = report.output_diffs.filter((d) => {
    if (state.activeFilter === "regressed") return d.direction === "regressed";
    if (state.activeFilter === "changed") return d.output_changed;
    return true;
  });

  els.diffsTbody.replaceChildren();
  if (!filtered.length) {
    const tr = el("tr");
    const td = el("td", "empty-cell", "No cases match this filter.");
    td.colSpan = 6;
    tr.appendChild(td);
    els.diffsTbody.appendChild(tr);
    return;
  }

  for (const [idx, d] of filtered.entries()) {
    const tr = el("tr");
    tr.appendChild(el("th", "", d.case_id));
    tr.appendChild(el("td", "", d.group_id));
    tr.appendChild(el("td", "", `${fmtPct(d.baseline_pass_rate)} → ${fmtPct(d.candidate_pass_rate)}`));

    const detailRowId = `diff-row-${idx}`;
    const outTd = el("td");
    const toggleBtn = el("button", "diff-toggle");
    toggleBtn.type = "button";
    toggleBtn.setAttribute("aria-expanded", "false");
    toggleBtn.setAttribute("aria-controls", detailRowId);
    toggleBtn.appendChild(el("span", "diff-chevron", "▸"));
    toggleBtn.appendChild(el("span", "", d.output_changed ? "Changed · View diff" : "Identical · View"));
    outTd.appendChild(toggleBtn);
    tr.appendChild(outTd);

    const outcome = formatCaseOutcome(d);
    const dirTd = el("td");
    dirTd.appendChild(el("span", `pill ${outcome.cls}`, outcome.label));
    tr.appendChild(dirTd);
    tr.appendChild(el("td", "", d.candidate_violations.length ? d.candidate_violations.join(", ") : "—"));
    els.diffsTbody.appendChild(tr);

    const detailTr = el("tr", "diff-detail-row");
    detailTr.id = detailRowId;
    detailTr.hidden = true;
    const detailTd = el("td", "diff-detail-cell");
    detailTd.colSpan = 6;
    const grid = el("div", "diff-grid");
    const baseBox = el("div", "diff-pane");
    baseBox.appendChild(el("div", "diff-label", "Baseline"));
    baseBox.appendChild(el("pre", "diff-pre", formatDiffOutput(d.baseline_output)));
    const candBox = el("div", "diff-pane");
    candBox.appendChild(el("div", "diff-label", "Candidate"));
    candBox.appendChild(el("pre", "diff-pre", formatDiffOutput(d.candidate_output)));
    grid.appendChild(baseBox);
    grid.appendChild(candBox);
    detailTd.appendChild(grid);
    detailTr.appendChild(detailTd);
    els.diffsTbody.appendChild(detailTr);

    toggleBtn.addEventListener("click", () => {
      const nextOpen = detailTr.hidden;
      detailTr.hidden = !nextOpen;
      toggleBtn.setAttribute("aria-expanded", String(nextOpen));
      tr.classList.toggle("is-expanded", nextOpen);
    });
  }
}

function renderUpgradeReport(report) {
  state.lastReport = report;
  const g = report.gate;
  const isShip = g.verdict === "SHIP";

  els.inspectModeBadge.textContent = "Live Vertex AI · Completed";
  els.inspectModeBadge.className = "mode-badge mode-badge-live";
  els.inspectModeBadge.hidden = false;

  els.verdictPill.textContent = g.verdict;
  els.verdictPill.className = `badge ${isShip ? "badge-ship" : "badge-hold"}`;
  els.verdictBadge.textContent = g.verdict;
  els.verdictBadge.className = `badge ${isShip ? "badge-ship" : "badge-hold"}`;
  els.verdictBanner.className = `verdict-banner ${isShip ? "verdict-ship" : "verdict-hold"}`;
  els.recBanner.textContent = isShip
    ? `Safe to upgrade to ${report.candidate_model}`
    : `Hold upgrade to ${report.candidate_model} — keep ${report.baseline_model}`;
  els.verdictMeta.textContent =
    `${report.baseline_model} → ${report.candidate_model} · ${g.case_count} ${g.case_count === 1 ? "case" : "cases"} · Ran at ${fmtNowTime()}`;

  // Card 1: Pass Rate
  els.kpiPass.textContent = `${fmtPct(g.baseline_pass_rate)} → ${fmtPct(g.candidate_pass_rate)}`;
  els.kpiPassDelta.textContent = fmtSignedPct(g.delta_pass_rate);
  els.kpiPassDelta.className = `delta-pill ${g.delta_pass_rate > 0 ? "delta-pos" : g.delta_pass_rate < 0 ? "delta-neg" : "delta-flat"}`;
  els.kpiPassDelta.hidden = false;
  const improved = g.mcnemar_b_improved;
  const regressed = g.mcnemar_c_regressed;
  els.kpiPassSub.textContent =
    improved === 0 && regressed === 0
      ? "Matched baseline on every case"
      : `${improved} improved · ${regressed} regressed`;

  // Card 2: Breakages
  const totalBreakages = g.schema_breakage_count + g.tool_call_breakage_count + g.candidate_receipt_vetoes;
  els.kpiBreakages.textContent = totalBreakages === 0 ? "0 — Clean" : `${totalBreakages} found`;
  els.kpiBreakagesSub.textContent = `${g.schema_breakage_count} schema · ${g.tool_call_breakage_count} tool · ${g.candidate_receipt_vetoes} receipt`;
  els.kpiMcnemar.textContent = `${improved} improved · ${regressed} regressed`;

  // Card 3: Output Stability
  els.kpiChanged.textContent = `${report.changed_output_count} / ${g.case_count} changed`;
  const runsPerCase = Math.max(1, Number(report.repeats) || getClampedRepeats());
  if (runsPerCase <= 1) {
    els.kpiStability.textContent =
      report.changed_output_count === 0
        ? "Identical outputs across models"
        : "Output wording changed vs. baseline";
  } else {
    els.kpiStability.textContent =
      `Consistent across all ${runsPerCase} runs: ${fmtPct(g.baseline_pass_all_k)} → ${fmtPct(g.candidate_pass_all_k)}`;
  }

  // Card 4: Cost & Latency
  const costTxt =
    report.cost_delta_pct !== null
      ? `${report.cost_delta_pct >= 0 ? "+" : ""}${report.cost_delta_pct.toFixed(1)}% cost`
      : "Cost n/a";
  const latTxt =
    report.latency_delta_ms !== null
      ? `Mean ${report.latency_delta_ms >= 0 ? "+" : ""}${report.latency_delta_ms.toFixed(0)} ms`
      : "Mean n/a";
  const p95Txt =
    report.p95_latency_delta_ms !== null
      ? `P95 ${report.p95_latency_delta_ms >= 0 ? "+" : ""}${report.p95_latency_delta_ms.toFixed(0)} ms`
      : "P95 n/a";
  els.kpiCost.textContent = costTxt;
  els.kpiLatency.textContent = `${latTxt} · ${p95Txt}`;
  if (g.baseline_mean_cost_usd !== null && g.candidate_mean_cost_usd !== null) {
    els.kpiCost.title = `${fmtUsd(g.baseline_mean_cost_usd)} → ${fmtUsd(g.candidate_mean_cost_usd)}`;
  } else {
    els.kpiCost.removeAttribute("title");
  }
  if (g.baseline_mean_latency_ms !== null && g.candidate_mean_latency_ms !== null) {
    els.kpiLatency.title = `${fmtMs(g.baseline_mean_latency_ms)} → ${fmtMs(g.candidate_mean_latency_ms)}`;
  } else {
    els.kpiLatency.removeAttribute("title");
  }

  // Tab counts
  els.countDiffs.textContent = String(g.case_count);
  els.countDiffs.hidden = false;

  const contractCount = g.schema_breakages.length + g.tool_call_breakages.length;
  els.countBreakages.textContent = String(contractCount);
  els.countBreakages.className = `tab-count ${contractCount > 0 ? "tab-count-alert" : ""}`;
  els.countBreakages.hidden = false;

  els.countGate.textContent = String(g.reasons.length);
  els.countGate.className = `tab-count ${!isShip ? "tab-count-alert" : ""}`;
  els.countGate.hidden = false;

  // Gate Details tab
  els.gateReasonsList.replaceChildren();
  for (const reason of g.reasons) {
    els.gateReasonsList.appendChild(el("li", isShip ? "reason-item reason-pass" : "reason-item reason-fail", reason));
  }
  els.statCi.textContent = `[${fmtSignedPct(g.ci_low)}, ${fmtSignedPct(g.ci_high)}]`;
  els.statMcnemar.textContent = `${improved} improved / ${regressed} regressed (p = ${g.mcnemar_p_value.toFixed(4)})`;
  els.statPassk.textContent = `${fmtPct(g.baseline_pass_all_k)} → ${fmtPct(g.candidate_pass_all_k)} (${runsPerCase} ${runsPerCase === 1 ? "run" : "runs"}/case)`;

  renderDiffRows();

  // Schema Breakages
  els.schemaTbody.replaceChildren();
  if (!g.schema_breakages.length) {
    const tr = el("tr");
    const td = el("td", "empty-cell", "No schema breakages detected.");
    td.colSpan = 3;
    tr.appendChild(td);
    els.schemaTbody.appendChild(tr);
  } else {
    for (const s of g.schema_breakages) {
      const tr = el("tr");
      tr.appendChild(el("th", "", s.case_id));
      tr.appendChild(el("td", "", `${fmtPct(s.baseline_valid_json_rate)} → ${fmtPct(s.candidate_valid_json_rate)}`));
      tr.appendChild(el("td", "", s.new_schema_violations.join(", ") || "—"));
      els.schemaTbody.appendChild(tr);
    }
  }

  // Tool-Call Breakages
  els.toolTbody.replaceChildren();
  if (!g.tool_call_breakages.length) {
    const tr = el("tr");
    const td = el("td", "empty-cell", "No tool-call breakages detected.");
    td.colSpan = 4;
    tr.appendChild(td);
    els.toolTbody.appendChild(tr);
  } else {
    for (const t of g.tool_call_breakages) {
      const tr = el("tr");
      tr.appendChild(el("th", "", t.case_id));
      tr.appendChild(el("td", "", t.dropped_tools.join(", ") || "—"));
      tr.appendChild(el("td", "", t.missing_required_tools.join(", ") || "—"));
      tr.appendChild(el("td", "", t.forbidden_tools_called.join(", ") || "—"));
      els.toolTbody.appendChild(tr);
    }
  }

  updateConfigSummary();
  showView("results");
}

// Progress & SSE Execution
function renderStagePills(stages, activeIdx) {
  els.runningStages.replaceChildren();
  stages.forEach((label, idx) => {
    const cls = idx < activeIdx ? "stage-step is-done" : idx === activeIdx ? "stage-step is-active" : "stage-step";
    const prefix = idx < activeIdx ? "✓ " : `${idx + 1}. `;
    els.runningStages.appendChild(el("li", cls, `${prefix}${label}`));
  });
}

function refreshProgressMetrics() {
  const elapsedSec = Math.max(0, (performance.now() - state.runStartedAt) / 1000);
  const elapsedTxt = `${elapsedSec.toFixed(1)}s`;
  const { completed, total } = state.runProgress;
  if (total > 0) {
    const pct = Math.min(100, Math.round((completed / total) * 100));
    els.progressPct.textContent = `${pct}% (${completed}/${total})`;
    els.runningMetrics.textContent = `${pct}% · ${completed}/${total} calls · ${elapsedTxt}`;
  } else {
    els.progressPct.textContent = "Working…";
    els.runningMetrics.textContent = elapsedTxt;
  }
  els.progressElapsed.textContent = elapsedTxt;
}

function updateProgressUI({ completed, total, detail, stages, activeStageIdx }) {
  const hasTotals = typeof total === "number" && total > 0;
  state.runProgress = { completed: completed || 0, total: total || 0 };

  if (hasTotals) {
    els.progress.max = total;
    els.progress.value = completed;
    els.runningProgress.max = total;
    els.runningProgress.value = completed;
  } else {
    els.progress.removeAttribute("value");
    els.runningProgress.removeAttribute("value");
  }

  if (detail) {
    els.statusText.textContent = detail;
    els.runningStep.textContent = detail;
  }
  if (stages) {
    renderStagePills(stages, activeStageIdx ?? 0);
  }
  refreshProgressMetrics();
}

function startProgress({ title, subtitle, stages, initialDetail, total, inline }) {
  state.runStartedAt = performance.now();
  state.activeAbort = new AbortController();

  els.progressTitle.textContent = title;
  els.runningTitle.textContent = title;
  els.runningSubtitle.textContent = subtitle;

  updateConfigSummary();
  if (inline) {
    els.progressStrip.hidden = false;
  } else {
    els.progressStrip.hidden = true;
    showView("running");
  }

  updateProgressUI({
    completed: 0,
    total: total || 0,
    detail: initialDetail,
    stages,
    activeStageIdx: 0,
  });

  if (state.timerId) clearInterval(state.timerId);
  state.timerId = setInterval(refreshProgressMetrics, 100);
  return state.activeAbort.signal;
}

function stopProgress({ completedSuccessfully }) {
  if (state.timerId) {
    clearInterval(state.timerId);
    state.timerId = null;
  }
  state.activeAbort = null;
  els.progressStrip.hidden = true;
  if (!completedSuccessfully && state.activeView === "running") {
    showView("setup");
  }
  updateConfigSummary();
}

function cancelActiveRun() {
  if (state.activeAbort) {
    state.activeAbort.abort();
  }
}

function restoreVerdictPill() {
  if (!state.lastReport) {
    els.verdictPill.textContent = "READY";
    els.verdictPill.className = "badge badge-neutral";
    return;
  }
  const isShip = state.lastReport.gate.verdict === "SHIP";
  els.verdictPill.textContent = state.lastReport.gate.verdict;
  els.verdictPill.className = `badge ${isShip ? "badge-ship" : "badge-hold"}`;
}

async function readSseStream(res, onMessage) {
  if (!res.body) {
    throw new Error("Response body stream unavailable.");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let streamFinished = false;

  const processChunk = (chunk) => {
    const line = chunk.trim();
    if (!line.startsWith("data:")) return;
    onMessage(JSON.parse(line.slice(5).trim()));
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        streamFinished = true;
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() || "";
      for (const chunk of chunks) {
        processChunk(chunk);
      }
    }
    buffer += decoder.decode();
    for (const chunk of buffer.split("\n\n")) {
      if (chunk.trim()) processChunk(chunk);
    }
  } finally {
    if (!streamFinished) {
      await reader.cancel().catch(() => {});
    }
    reader.releaseLock();
  }
}

async function runInspectStream({ inline = false } = {}) {
  showError("");
  let payload;
  try {
    payload = buildInspectPayload();
  } catch (err) {
    showError(`Invalid suite JSON: ${err.message}`);
    showView("setup");
    els.casesJson.focus();
    return;
  }

  const runSignature = getConfigSignature();
  const totalCalls = payload.cases.length * payload.repeats * 2;
  const stages = ["Baseline", "Candidate", "Release Gate"];
  const signal = startProgress({
    title: "Running Upgrade Check",
    subtitle: `${payload.baseline.model} → ${payload.candidate.model} · ${payload.cases.length} cases · Live Vertex AI`,
    stages,
    initialDetail: `Running baseline (${payload.baseline.model})…`,
    total: totalCalls,
    inline,
  });

  els.verdictPill.textContent = "RUNNING";
  els.verdictPill.className = "badge badge-neutral";

  let completedSuccessfully = false;
  let sawError = false;
  try {
    const res = await fetch("/api/inspect/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      const detail = Array.isArray(errBody.detail)
        ? errBody.detail.map((d) => d.msg || "Invalid input").join("; ")
        : errBody.detail;
      throw new Error(detail || `HTTP ${res.status}`);
    }
    await readSseStream(res, (msg) => {
      if (msg.type === "progress") {
        const isCand = msg.stage === "candidate";
        const modelLabel = isCand ? payload.candidate.model : payload.baseline.model;
        const stageIdx = msg.completed >= msg.total ? 2 : isCand ? 1 : 0;
        updateProgressUI({
          completed: msg.completed,
          total: msg.total,
          detail: `${isCand ? "Candidate" : "Baseline"} (${modelLabel}) · ${msg.case_id}`,
          stages,
          activeStageIdx: stageIdx,
        });
      } else if (msg.type === "complete") {
        completedSuccessfully = true;
        state.lastRunSignature = runSignature;
        renderUpgradeReport(msg.report);
        mainTabs.activate(document.getElementById("tab-overview"));
      } else if (msg.type === "error") {
        sawError = true;
        showError(`Inspection error: ${msg.message}`);
      }
    });
    if (!completedSuccessfully && !sawError) {
      showError("Inspection stream ended unexpectedly before completing.");
    }
  } catch (err) {
    if (err.name === "AbortError") {
      showError("Upgrade check cancelled.");
    } else {
      showError(`Inspection failed: ${err.message}`);
    }
  } finally {
    if (!completedSuccessfully) {
      restoreVerdictPill();
    }
    stopProgress({ completedSuccessfully });
  }
}

// Starter Examples & Clear
function applyExample({ regression }) {
  showError("");
  els.baselinePrompt.value = EXAMPLE_PROMPT_CLEAN;
  if (regression) {
    els.samePromptToggle.checked = false;
    els.candidatePrompt.value = EXAMPLE_PROMPT_REGRESSION;
  } else {
    els.samePromptToggle.checked = true;
    els.candidatePrompt.value = "";
  }
  els.casesJson.value = JSON.stringify(EXAMPLE_CASES, null, 2);
  resetGateDefaults();
  updateConfigSummary();
}

function syncProjectField() {
  if (state.projectLocked) {
    els.projectInput.readOnly = true;
    els.projectInput.required = false;
    els.projectInput.value = state.projectConfigured
      ? "Server-managed (GOOGLE_CLOUD_PROJECT)"
      : "Not configured on server";
    if (els.projectHint) {
      els.projectHint.textContent = state.projectConfigured
        ? "Locked server-side to GOOGLE_CLOUD_PROJECT."
        : "Set GOOGLE_CLOUD_PROJECT or run gcloud auth application-default login on the server.";
    }
  } else {
    els.projectInput.readOnly = false;
    els.projectInput.required = true;
    if (els.projectHint) {
      els.projectHint.textContent = "Enter an allowlisted Vertex AI GCP project ID.";
    }
  }
}

function clearSetup() {
  showError("");
  els.baselineModel.value = "";
  els.candidateModel.value = "";
  els.samePromptToggle.checked = true;
  els.baselinePrompt.value = "";
  els.candidatePrompt.value = "";
  els.casesJson.value = "";
  els.repeatsInput.value = "1";
  if (!state.projectLocked) {
    els.projectInput.value = "";
  }
  syncProjectField();
  resetGateDefaults();
  updateConfigSummary();
}

// Filter pills
const filterBtns = Array.from(document.querySelectorAll(".filter-pill"));
filterBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    state.activeFilter = btn.dataset.filter || "all";
    filterBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
    renderDiffRows();
  });
});

// Event listeners
els.btnViewSetup.addEventListener("click", () => showView("setup"));
els.btnViewResults.addEventListener("click", () => {
  if (state.lastReport) showView("results");
});
els.btnEditSetup.addEventListener("click", () => showView("setup"));
els.configSummaryBtn.addEventListener("click", () => showView("setup"));
els.btnBackToResults.addEventListener("click", () => {
  if (state.lastReport) showView("results");
});

els.btnExampleShip.addEventListener("click", () => applyExample({ regression: false }));
els.btnExampleHold.addEventListener("click", () => applyExample({ regression: true }));
els.btnClearSetup.addEventListener("click", clearSetup);

els.samePromptToggle.addEventListener("change", () => {
  if (!els.samePromptToggle.checked && !els.candidatePrompt.value.trim()) {
    els.candidatePrompt.value = els.baselinePrompt.value;
  }
  updateConfigSummary();
});
els.btnCustomizeCandPrompt.addEventListener("click", () => {
  els.samePromptToggle.checked = false;
  if (!els.candidatePrompt.value.trim()) {
    els.candidatePrompt.value = els.baselinePrompt.value;
  }
  updateConfigSummary();
  els.candidatePrompt.focus();
});

els.btnResetGate.addEventListener("click", () => {
  resetGateDefaults();
  updateConfigSummary();
});

els.btnRunInspect.addEventListener("click", () => runInspectStream({ inline: false }));
els.btnRerunInspect.addEventListener("click", () => runInspectStream({ inline: true }));
els.btnCancelRun.addEventListener("click", cancelActiveRun);
els.btnRunningCancel.addEventListener("click", cancelActiveRun);

[
  els.baselineModel,
  els.candidateModel,
  els.repeatsInput,
  els.projectInput,
  els.baselinePrompt,
  els.candidatePrompt,
  els.casesJson,
  els.gateMaxViolations,
  els.gateDeltaMode,
  els.gateDeltaAmount,
  els.gateCiMargin,
  els.gateMaxCostPct,
  els.gateMaxLatencyPct,
  els.gateMaxP95,
].forEach((field) => {
  field.addEventListener("input", updateConfigSummary);
  field.addEventListener("change", updateConfigSummary);
});

async function init() {
  const res = await fetch("/api/config");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  state.projectLocked = data.project_locked !== false;
  state.projectConfigured = Boolean(data.project_configured);
  syncProjectField();
  if (state.projectLocked && !state.projectConfigured) {
    showError(
      "Server GCP project is not configured. Set GOOGLE_CLOUD_PROJECT or run 'gcloud auth application-default login' and restart."
    );
  }
  resetGateDefaults();
  updateConfigSummary();
  showView("setup");
}

init().catch((err) => {
  showError(`Failed to load configuration: ${err.message}`);
  updateConfigSummary();
  showView("setup");
});
