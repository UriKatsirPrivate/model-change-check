// Model-Change Check workbench client (zero innerHTML — DOM constructed safely via textContent)

const state = {
  defaultProject: "",
  lastReport: null,
  lastRunSignature: null,
  activeFilter: "all",
  activeAbort: null,
  timerId: null,
  runStartedAt: 0,
  runProgress: { completed: 0, total: 0 },
};

const els = {
  configSummaryBtn: document.getElementById("config-summary-btn"),
  summaryModels: document.getElementById("summary-models"),
  summaryMeta: document.getElementById("summary-meta"),
  btnOpenDrawer: document.getElementById("btn-open-drawer"),
  btnCloseDrawer: document.getElementById("btn-close-drawer"),
  btnDrawerDone: document.getElementById("btn-drawer-done"),
  drawer: document.getElementById("setup-drawer"),
  baselineModel: document.getElementById("baseline-model"),
  candidateModel: document.getElementById("candidate-model"),
  repeatsInput: document.getElementById("repeats-input"),
  projectInput: document.getElementById("project-input"),
  baselinePrompt: document.getElementById("baseline-prompt"),
  candidatePrompt: document.getElementById("candidate-prompt"),
  baselinePromptMeta: document.getElementById("baseline-prompt-meta"),
  candidatePromptMeta: document.getElementById("candidate-prompt-meta"),
  casesJson: document.getElementById("cases-json"),
  casesStatus: document.getElementById("cases-status"),
  btnInspect: document.getElementById("btn-run-inspect"),
  btnStartConfigure: document.getElementById("btn-start-configure"),
  btnClearSetup: document.getElementById("btn-clear-setup"),
  btnSamplePass: document.getElementById("btn-sample-pass"),
  btnSampleHold: document.getElementById("btn-sample-hold"),
  btnInsertSampleCase: document.getElementById("btn-insert-sample-case"),
  btnEmptyRun: document.getElementById("btn-empty-run"),
  btnEmptyConfig: document.getElementById("btn-empty-config"),
  btnOverviewRun: document.getElementById("btn-overview-run"),
  btnBreakagesRun: document.getElementById("btn-breakages-run"),
  btnExport: document.getElementById("btn-export-html"),
  progressStrip: document.getElementById("progress-strip"),
  progressTitle: document.getElementById("progress-title"),
  progress: document.getElementById("run-progress"),
  progressPct: document.getElementById("progress-pct"),
  progressElapsed: document.getElementById("progress-elapsed"),
  btnCancelRun: document.getElementById("btn-cancel-run"),
  statusText: document.getElementById("status-text"),
  runningState: document.getElementById("running-state"),
  runningTitle: document.getElementById("running-title"),
  runningSubtitle: document.getElementById("running-subtitle"),
  runningStages: document.getElementById("running-stages"),
  runningProgress: document.getElementById("running-progress"),
  runningStep: document.getElementById("running-step"),
  runningMetrics: document.getElementById("running-metrics"),
  btnRunningCancel: document.getElementById("btn-running-cancel"),
  errorBanner: document.getElementById("error-banner"),
  emptyState: document.getElementById("empty-state"),
  blankSetupView: document.getElementById("blank-setup-view"),
  readySetupView: document.getElementById("ready-setup-view"),
  emptyModeTag: document.getElementById("empty-mode-tag"),
  emptyModels: document.getElementById("empty-models"),
  emptyDetails: document.getElementById("empty-details"),
  resultsStage: document.getElementById("results-stage"),
  gateSummary: document.getElementById("gate-summary"),
  verdictPill: document.getElementById("verdict-pill"),
  verdictBanner: document.getElementById("verdict-banner"),
  verdictBadge: document.getElementById("verdict-badge"),
  inspectModeBadge: document.getElementById("inspect-mode-badge"),
  verdictMeta: document.getElementById("verdict-meta"),
  recBanner: document.getElementById("recommendation-banner"),
  overviewEmpty: document.getElementById("overview-empty"),
  overviewContent: document.getElementById("overview-content"),
  breakagesEmpty: document.getElementById("breakages-empty"),
  breakagesContent: document.getElementById("breakages-content"),
  kpiPass: document.getElementById("kpi-pass"),
  kpiPassDelta: document.getElementById("kpi-pass-delta"),
  kpiCi: document.getElementById("kpi-ci"),
  kpiBreakages: document.getElementById("kpi-breakages"),
  kpiBreakagesSub: document.getElementById("kpi-breakages-sub"),
  kpiMcnemar: document.getElementById("kpi-mcnemar"),
  kpiChanged: document.getElementById("kpi-changed"),
  kpiStability: document.getElementById("kpi-stability"),
  kpiCost: document.getElementById("kpi-cost"),
  kpiLatency: document.getElementById("kpi-latency"),
  countDiffs: document.getElementById("count-diffs"),
  countBreakages: document.getElementById("count-breakages"),
  diffsTbody: document.getElementById("diffs-tbody"),
  schemaTbody: document.getElementById("schema-tbody"),
  toolTbody: document.getElementById("tool-tbody"),
};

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

// Reusable Accessible Tablist Controller (with optional beforematch for until-found panels)
function setupTabs(tablistEl, panelEls, useUntilFound) {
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
        panel.setAttribute("hidden", useUntilFound ? "until-found" : "");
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

  if (useUntilFound) {
    panelEls.forEach((panel, idx) => {
      panel.addEventListener("beforematch", () => activate(tabs[idx]));
    });
  }

  return { activate, tabs };
}

const mainTabs = setupTabs(
  document.querySelector(".tablist"),
  [
    document.getElementById("panel-overview"),
    document.getElementById("panel-breakages"),
  ],
  true
);

const drawerTabs = setupTabs(
  document.querySelector(".drawer-tabs"),
  [
    document.getElementById("dpanel-models"),
    document.getElementById("dpanel-prompts"),
    document.getElementById("dpanel-cases"),
  ],
  false
);

// Slide-Over Setup Drawer with Modern Web Guidance fallbacks (closedby + top-layer exit)
let supportsDisplayTransition;
function canTransitionDisplay() {
  if (supportsDisplayTransition !== undefined) return supportsDisplayTransition;
  if (!window.CSS?.supports?.("transition-behavior", "allow-discrete") || !document.body) {
    return false;
  }
  const probe = document.createElement("div");
  probe.className = "display-probe";
  document.body.appendChild(probe);
  getComputedStyle(probe).display;
  probe.classList.add("is-hidden");
  supportsDisplayTransition = getComputedStyle(probe).display === "block";
  probe.remove();
  return supportsDisplayTransition;
}

function supportsTopLayerExit() {
  return Boolean(window.CSS?.supports?.("overlay", "auto") && canTransitionDisplay());
}

function openDrawer(tabId) {
  if (tabId) {
    const targetTab = document.getElementById(tabId);
    if (targetTab) drawerTabs.activate(targetTab);
  }
  els.drawer.removeAttribute("data-closing");
  if (!els.drawer.open) {
    els.drawer.showModal();
  }
  els.btnOpenDrawer.setAttribute("aria-expanded", "true");
}

async function closeDrawer() {
  if (!els.drawer.open) return;
  if (!supportsTopLayerExit()) {
    els.drawer.setAttribute("data-closing", "");
    const animations = els.drawer.getAnimations({ subtree: true });
    if (animations.length > 0) {
      await Promise.race([
        Promise.allSettled(animations.map((a) => a.finished)),
        new Promise((r) => setTimeout(r, 400)),
      ]);
    }
    if (!els.drawer.hasAttribute("data-closing")) return;
    els.drawer.removeAttribute("data-closing");
  }
  els.drawer.close();
}

els.drawer.addEventListener("close", () => {
  els.btnOpenDrawer.setAttribute("aria-expanded", "false");
  updateConfigSummary();
});

els.drawer.addEventListener("cancel", (ev) => {
  if (!supportsTopLayerExit() && ev.cancelable) {
    ev.preventDefault();
    closeDrawer();
  }
});

// Fallback for browsers without closedby="any" (e.g. Safari)
if (!("closedBy" in HTMLDialogElement.prototype)) {
  els.drawer.addEventListener("click", (ev) => {
    if (ev.target !== els.drawer) return;
    const rect = els.drawer.getBoundingClientRect();
    const inContent =
      rect.top <= ev.clientY &&
      ev.clientY <= rect.top + rect.height &&
      rect.left <= ev.clientX &&
      ev.clientX <= rect.left + rect.width;
    if (!inContent) closeDrawer();
  });
}

// Live metadata helpers inside the Setup Drawer + Command Bar
function countPromptMeta(text) {
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  const tokens = text.trim() ? Math.max(1, Math.round(text.trim().length / 4)) : 0;
  return `${lines.length} line${lines.length === 1 ? "" : "s"} · ~${tokens} tok`;
}

const SAMPLE_PROMPT_PASS = [
  "You are a concise production incident triage assistant.",
  "Always be polite and professional in your tone.",
  "Summarize the incident clearly based only on the provided details.",
  "Return a single valid JSON object with keys: service, root_cause, recommended_action.",
  "Do not wrap the JSON in markdown fences or add extra commentary.",
].join("\n");

const SAMPLE_PROMPT_HOLD_CANDIDATE = [
  "You are a concise production incident triage assistant.",
  "Summarize the incident clearly based only on the provided details.",
  "Return a single valid JSON object with keys: service, summary, next_steps.",
  "Do not wrap the JSON in markdown fences or add extra commentary.",
].join("\n");

const SAMPLE_CASE_TEMPLATE = [
  {
    case_id: "case-001",
    group_id: "core",
    prompt: "Summarize the incident root cause in valid JSON.",
    require_valid_json: true,
    expected_json_keys: ["service", "root_cause", "recommended_action"],
  },
];

function parseCasesCount() {
  const raw = els.casesJson.value.trim();
  if (!raw) {
    els.casesStatus.textContent = "No cases yet";
    els.casesStatus.className = "field-meta";
    return 0;
  }
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      els.casesStatus.textContent = "Must be a JSON array";
      els.casesStatus.className = "field-meta field-meta-error";
      return null;
    }
    els.casesStatus.textContent = `${parsed.length} case${parsed.length === 1 ? "" : "s"} valid`;
    els.casesStatus.className = "field-meta";
    return parsed.length;
  } catch (err) {
    els.casesStatus.textContent = `JSON error: ${err.message}`;
    els.casesStatus.className = "field-meta field-meta-error";
    return null;
  }
}

function getReadiness() {
  const base = els.baselineModel.value.trim();
  const cand = els.candidateModel.value.trim();
  const project = els.projectInput.value.trim();
  const caseCount = parseCasesCount();
  const hasCases = typeof caseCount === "number" && caseCount > 0;
  const hasProject = Boolean(project);
  const canInspect = Boolean(base && cand && hasCases && hasProject);
  return { base, cand, project, caseCount, hasCases, hasProject, canInspect };
}

function getConfigSignature() {
  return JSON.stringify({
    base: els.baselineModel.value.trim(),
    cand: els.candidateModel.value.trim(),
    repeats: els.repeatsInput.value,
    project: els.projectInput.value.trim(),
    basePrompt: els.baselinePrompt.value,
    candPrompt: els.candidatePrompt.value,
    cases: els.casesJson.value.trim(),
  });
}

function updateCommandButtons() {
  const isSettled = Boolean(state.lastReport && state.lastRunSignature === getConfigSignature());
  els.btnOpenDrawer.className = isSettled ? "btn btn-primary" : "btn btn-secondary";
  els.btnInspect.className = isSettled ? "btn btn-secondary" : "btn btn-primary";
  els.btnInspect.textContent = isSettled ? "Re-run" : "Run Upgrade Check";
}

function resetResults() {
  state.lastReport = null;
  state.lastRunSignature = null;
  state.activeFilter = "all";
  els.resultsStage.hidden = true;
  els.gateSummary.hidden = true;
  els.emptyState.hidden = false;
  els.overviewEmpty.hidden = false;
  els.overviewContent.hidden = true;
  els.breakagesEmpty.hidden = false;
  els.breakagesContent.hidden = true;
  els.countDiffs.hidden = true;
  els.countBreakages.hidden = true;
  els.verdictPill.textContent = "READY";
  els.verdictPill.className = "badge badge-neutral";
  els.btnExport.disabled = true;
  updateCommandButtons();
  showError("");
}

function updateConfigSummary() {
  const r = getReadiness();
  const repeats = Math.max(1, Math.min(5, Number(els.repeatsInput.value) || 1));
  const casesLabel =
    r.caseCount === null
      ? "invalid JSON"
      : `${r.caseCount} case${r.caseCount === 1 ? "" : "s"}`;
  const runsLabel = repeats === 1 ? "1 run" : `${repeats} runs`;

  if (r.canInspect) {
    const modelsText = `${r.base} → ${r.cand}`;
    els.summaryModels.textContent = modelsText;
    els.summaryMeta.textContent = `Vertex AI · ${runsLabel} · ${casesLabel}`;
    els.emptyModels.textContent = modelsText;
    els.emptyDetails.textContent = `${casesLabel} · ${runsLabel} each`;
    els.emptyModeTag.textContent = "Live Vertex AI";
    els.emptyModeTag.className = "mode-badge mode-badge-live";
    els.blankSetupView.hidden = true;
    els.readySetupView.hidden = false;
  } else {
    els.summaryModels.textContent = r.base || r.cand ? `${r.base || "?"} → ${r.cand || "?"}` : "Not configured";
    els.summaryMeta.textContent = "Live Vertex AI";
    els.blankSetupView.hidden = false;
    els.readySetupView.hidden = true;
  }

  els.btnInspect.disabled = !r.canInspect;
  els.btnEmptyRun.disabled = !r.canInspect;
  els.baselinePromptMeta.textContent = countPromptMeta(els.baselinePrompt.value);
  els.candidatePromptMeta.textContent = countPromptMeta(els.candidatePrompt.value);
  updateCommandButtons();
}

function resetToBlank() {
  els.baselineModel.value = "";
  els.candidateModel.value = "";
  els.repeatsInput.value = "1";
  els.projectInput.value = state.defaultProject || "";
  els.baselinePrompt.value = "";
  els.candidatePrompt.value = "";
  els.casesJson.value = "";
  resetResults();
  updateConfigSummary();
}

function buildInspectPayload() {
  const cases = JSON.parse(els.casesJson.value);
  return {
    suite_name: "Custom Upgrade Check",
    mode: "vertex_gemini",
    project: els.projectInput.value.trim() || null,
    location: "global",
    repeats: Math.max(1, Math.min(5, Number(els.repeatsInput.value) || 1)),
    baseline: {
      label: "Baseline",
      model: els.baselineModel.value.trim(),
      system_instruction: els.baselinePrompt.value,
    },
    candidate: {
      label: "Candidate",
      model: els.candidateModel.value.trim(),
      system_instruction: els.candidatePrompt.value,
    },
    cases,
    gate_config: { bootstrap_samples: 1000, seed: 42 },
  };
}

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

  for (const d of filtered) {
    const tr = el("tr");
    tr.appendChild(el("th", "", d.case_id));
    tr.appendChild(el("td", "", d.group_id));
    tr.appendChild(el("td", "", `${fmtPct(d.baseline_pass_rate)} → ${fmtPct(d.candidate_pass_rate)}`));

    const outTd = el("td");
    const details = el("details", "diff-details");
    details.appendChild(el("summary", "", d.output_changed ? "Changed · View diff" : "Identical"));
    const grid = el("div", "diff-grid");
    const baseBox = el("div");
    baseBox.appendChild(el("div", "diff-label", "Baseline"));
    baseBox.appendChild(el("pre", "diff-pre", formatDiffOutput(d.baseline_output)));
    const candBox = el("div");
    candBox.appendChild(el("div", "diff-label", "Candidate"));
    candBox.appendChild(el("pre", "diff-pre", formatDiffOutput(d.candidate_output)));
    grid.appendChild(baseBox);
    grid.appendChild(candBox);
    details.appendChild(grid);
    outTd.appendChild(details);
    tr.appendChild(outTd);

    const outcome = formatCaseOutcome(d);
    const dirTd = el("td");
    dirTd.appendChild(el("span", `pill ${outcome.cls}`, outcome.label));
    tr.appendChild(dirTd);
    tr.appendChild(el("td", "", d.candidate_violations.length ? d.candidate_violations.join(", ") : "—"));
    els.diffsTbody.appendChild(tr);
  }
}

function renderUpgradeReport(report) {
  state.lastReport = report;
  const g = report.gate;
  const isShip = g.verdict === "SHIP";

  els.emptyState.hidden = true;
  els.resultsStage.hidden = false;
  els.gateSummary.hidden = false;
  els.overviewEmpty.hidden = true;
  els.overviewContent.hidden = false;
  els.breakagesEmpty.hidden = true;
  els.breakagesContent.hidden = false;

  els.inspectModeBadge.textContent = "Live Vertex AI · Completed";
  els.inspectModeBadge.className = "mode-badge mode-badge-live";
  els.inspectModeBadge.hidden = false;

  els.verdictPill.textContent = g.verdict;
  els.verdictPill.className = `badge ${isShip ? "badge-ship" : "badge-hold"}`;
  els.verdictBadge.textContent = g.verdict;
  els.verdictBadge.className = `badge ${isShip ? "badge-ship" : "badge-hold"}`;
  els.verdictBanner.className = `verdict-banner ${isShip ? "verdict-ship" : "verdict-hold"}`;
  els.recBanner.textContent = report.recommendation;
  els.verdictMeta.textContent =
    `${report.baseline_model} → ${report.candidate_model} · ${g.case_count} ${g.case_count === 1 ? "case" : "cases"} · Ran at ${fmtNowTime()}`;
  els.btnExport.disabled = false;
  updateCommandButtons();

  // Card 1: Pass Rate
  els.kpiPass.textContent = `${fmtPct(g.baseline_pass_rate)} → ${fmtPct(g.candidate_pass_rate)}`;
  els.kpiPassDelta.textContent = fmtSignedPct(g.delta_pass_rate);
  els.kpiPassDelta.className = `delta-pill ${g.delta_pass_rate > 0 ? "delta-pos" : g.delta_pass_rate < 0 ? "delta-neg" : "delta-flat"}`;
  els.kpiPassDelta.hidden = false;
  els.kpiCi.textContent = `95% CI: [${fmtSignedPct(g.ci_low)}, ${fmtSignedPct(g.ci_high)}]`;

  // Card 2: Breakages
  const totalBreakages = g.schema_breakage_count + g.tool_call_breakage_count + g.candidate_receipt_vetoes;
  els.kpiBreakages.textContent = totalBreakages === 0 ? "0 — Clean" : `${totalBreakages} found`;
  els.kpiBreakagesSub.textContent = `${g.schema_breakage_count} schema · ${g.tool_call_breakage_count} tool · ${g.candidate_receipt_vetoes} receipt`;
  els.kpiMcnemar.textContent = `Exact McNemar: ${g.mcnemar_b_improved}↑ / ${g.mcnemar_c_regressed}↓ (p=${g.mcnemar_p_value.toFixed(4)})`;

  // Card 3: Output Stability
  els.kpiChanged.textContent = `${report.changed_output_count} / ${g.case_count} changed`;
  els.kpiStability.textContent = `pass^k: ${fmtPct(g.baseline_pass_all_k)} → ${fmtPct(g.candidate_pass_all_k)}`;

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
  }
  if (g.baseline_mean_latency_ms !== null && g.candidate_mean_latency_ms !== null) {
    els.kpiLatency.title = `${fmtMs(g.baseline_mean_latency_ms)} → ${fmtMs(g.candidate_mean_latency_ms)}`;
  }

  // Tab counts
  els.countDiffs.textContent = String(g.case_count);
  els.countDiffs.hidden = false;

  const contractCount = g.schema_breakages.length + g.tool_call_breakages.length;
  els.countBreakages.textContent = String(contractCount);
  els.countBreakages.className = `tab-count ${contractCount > 0 ? "tab-count-alert" : ""}`;
  els.countBreakages.hidden = false;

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
}

function renderStagePills(stages, activeIdx) {
  els.runningStages.replaceChildren();
  stages.forEach((label, idx) => {
    const cls = idx < activeIdx ? "stage-step is-done" : idx === activeIdx ? "stage-step is-active" : "stage-step";
    const prefix = idx < activeIdx ? "✓ " : `${idx + 1}. `;
    els.runningStages.appendChild(el("li", cls, `${prefix}${label}`));
  });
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

function startProgress({ title, subtitle, stages, initialDetail, total }) {
  const hadResults = Boolean(state.lastReport);
  state.runStartedAt = performance.now();
  state.activeAbort = new AbortController();

  els.progressTitle.textContent = title;
  els.runningTitle.textContent = title;
  els.runningSubtitle.textContent = subtitle;

  setBusy(true);
  if (hadResults) {
    els.progressStrip.hidden = false;
    els.runningState.hidden = true;
  } else {
    els.emptyState.hidden = true;
    els.resultsStage.hidden = true;
    els.progressStrip.hidden = true;
    els.runningState.hidden = false;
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

function stopProgress() {
  if (state.timerId) {
    clearInterval(state.timerId);
    state.timerId = null;
  }
  state.activeAbort = null;
  els.progressStrip.hidden = true;
  els.runningState.hidden = true;
  if (!state.lastReport) {
    els.emptyState.hidden = false;
  }
  setBusy(false);
}

function cancelActiveRun() {
  if (state.activeAbort) {
    state.activeAbort.abort();
  }
}

function setBusy(busy) {
  const r = getReadiness();
  els.btnInspect.disabled = busy || !r.canInspect;
  els.btnEmptyRun.disabled = busy || !r.canInspect;
  els.btnOverviewRun.disabled = busy || !r.canInspect;
  els.btnBreakagesRun.disabled = busy || !r.canInspect;
}

async function readSseStream(res, onMessage) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() || "";

    for (const chunk of chunks) {
      const line = chunk.trim();
      if (!line.startsWith("data:")) continue;
      onMessage(JSON.parse(line.slice(5).trim()));
    }
  }
}

async function runInspectStream() {
  showError("");
  let payload;
  try {
    payload = buildInspectPayload();
  } catch (err) {
    showError(`Invalid suite JSON: ${err.message}`);
    openDrawer("dtab-cases");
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
  });

  els.verdictPill.textContent = "RUNNING";
  els.verdictPill.className = "badge badge-neutral";

  try {
    const res = await fetch("/api/inspect/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(errBody.detail || `HTTP ${res.status}`);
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
        state.lastRunSignature = runSignature;
        renderUpgradeReport(msg.report);
        mainTabs.activate(document.getElementById("tab-overview"));
      } else if (msg.type === "error") {
        showError(`Inspection error: ${msg.message}`);
      }
    });
  } catch (err) {
    if (err.name === "AbortError") {
      showError("Upgrade check cancelled.");
    } else {
      showError(`Inspection failed: ${err.message}`);
    }
    if (!state.lastReport) {
      els.verdictPill.textContent = "READY";
      els.verdictPill.className = "badge badge-neutral";
    }
  } finally {
    stopProgress();
  }
}

async function exportHtmlReport() {
  if (!state.lastReport) return;
  const res = await fetch("/api/report/html", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ report: state.lastReport }),
  });
  if (!res.ok) {
    showError(`Export failed: HTTP ${res.status}`);
    return;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "model-change-check-report.html";
  a.click();
  URL.revokeObjectURL(url);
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
els.configSummaryBtn.addEventListener("click", () => openDrawer("dtab-models"));
els.btnOpenDrawer.addEventListener("click", () => openDrawer("dtab-models"));
els.btnCloseDrawer.addEventListener("click", () => closeDrawer());
els.btnDrawerDone.addEventListener("click", () => closeDrawer());

els.btnInspect.addEventListener("click", runInspectStream);
els.btnStartConfigure.addEventListener("click", () => openDrawer("dtab-models"));
els.btnClearSetup.addEventListener("click", resetToBlank);
els.btnSamplePass.addEventListener("click", () => {
  els.baselinePrompt.value = SAMPLE_PROMPT_PASS;
  els.candidatePrompt.value = SAMPLE_PROMPT_PASS;
  updateConfigSummary();
});
els.btnSampleHold.addEventListener("click", () => {
  els.baselinePrompt.value = SAMPLE_PROMPT_PASS;
  els.candidatePrompt.value = SAMPLE_PROMPT_HOLD_CANDIDATE;
  updateConfigSummary();
});
els.btnInsertSampleCase.addEventListener("click", () => {
  els.casesJson.value = JSON.stringify(SAMPLE_CASE_TEMPLATE, null, 2);
  updateConfigSummary();
});
els.btnEmptyRun.addEventListener("click", runInspectStream);
els.btnOverviewRun.addEventListener("click", runInspectStream);
els.btnBreakagesRun.addEventListener("click", runInspectStream);
els.btnEmptyConfig.addEventListener("click", () => openDrawer("dtab-prompts"));
els.btnCancelRun.addEventListener("click", cancelActiveRun);
els.btnRunningCancel.addEventListener("click", cancelActiveRun);
els.btnExport.addEventListener("click", exportHtmlReport);

[
  els.baselineModel,
  els.candidateModel,
  els.repeatsInput,
].forEach((sel) => sel.addEventListener("change", updateConfigSummary));

[
  els.projectInput,
  els.baselinePrompt,
  els.candidatePrompt,
  els.casesJson,
].forEach((input) => input.addEventListener("input", updateConfigSummary));

async function init() {
  const res = await fetch("/api/config");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  state.defaultProject = (data.default_project || "").trim();
  resetToBlank();
}

init().catch((err) => {
  showError(`Failed to load configuration: ${err.message}`);
});
