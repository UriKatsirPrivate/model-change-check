// Model-Change Check workbench client (zero innerHTML — DOM constructed safely via textContent)

const state = {
  presets: {},
  activePresetKey: null,
  lastReport: null,
  lastAblation: null,
};

const els = {
  presetSelect: document.getElementById("preset-select"),
  modeSelect: document.getElementById("mode-select"),
  baselineModel: document.getElementById("baseline-model"),
  candidateModel: document.getElementById("candidate-model"),
  repeatsInput: document.getElementById("repeats-input"),
  projectInput: document.getElementById("project-input"),
  baselinePrompt: document.getElementById("baseline-prompt"),
  candidatePrompt: document.getElementById("candidate-prompt"),
  casesJson: document.getElementById("cases-json"),
  btnInspect: document.getElementById("btn-run-inspect"),
  btnAblate: document.getElementById("btn-run-ablate"),
  btnExport: document.getElementById("btn-export-html"),
  progress: document.getElementById("run-progress"),
  statusText: document.getElementById("status-text"),
  verdictPill: document.getElementById("verdict-pill"),
  kpiPass: document.getElementById("kpi-pass"),
  kpiCi: document.getElementById("kpi-ci"),
  kpiBreakages: document.getElementById("kpi-breakages"),
  kpiMcnemar: document.getElementById("kpi-mcnemar"),
  kpiChanged: document.getElementById("kpi-changed"),
  kpiStability: document.getElementById("kpi-stability"),
  kpiCost: document.getElementById("kpi-cost"),
  kpiLatency: document.getElementById("kpi-latency"),
  recBanner: document.getElementById("recommendation-banner"),
  diffsTbody: document.getElementById("diffs-tbody"),
  schemaTbody: document.getElementById("schema-tbody"),
  toolTbody: document.getElementById("tool-tbody"),
  ablationSummary: document.getElementById("ablation-summary"),
  ablationTheadRow: document.getElementById("ablation-thead-row"),
  ablationTbody: document.getElementById("ablation-tbody"),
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

// Accessible Tabs + beforematch sync (Modern Web Guidance)
const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));

function activateTab(selectedTab, focusTab = false) {
  tabs.forEach((tab, idx) => {
    const isSel = tab === selectedTab;
    tab.setAttribute("aria-selected", String(isSel));
    tab.tabIndex = isSel ? 0 : -1;
    const panel = panels[idx];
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
  tab.addEventListener("click", () => activateTab(tab));
  tab.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowRight") {
      ev.preventDefault();
      activateTab(tabs[(idx + 1) % tabs.length], true);
    } else if (ev.key === "ArrowLeft") {
      ev.preventDefault();
      activateTab(tabs[(idx - 1 + tabs.length) % tabs.length], true);
    } else if (ev.key === "Home") {
      ev.preventDefault();
      activateTab(tabs[0], true);
    } else if (ev.key === "End") {
      ev.preventDefault();
      activateTab(tabs[tabs.length - 1], true);
    }
  });
});

panels.forEach((panel, idx) => {
  panel.addEventListener("beforematch", () => activateTab(tabs[idx]));
});

function applyPreset(key) {
  const preset = state.presets[key];
  if (!preset) return;
  state.activePresetKey = key;
  els.modeSelect.value = preset.mode || "mock";
  els.baselineModel.value = preset.baseline.model;
  els.candidateModel.value = preset.candidate.model;
  els.repeatsInput.value = String(preset.repeats || 2);
  els.baselinePrompt.value = preset.baseline.system_instruction || "";
  els.candidatePrompt.value = preset.candidate.system_instruction || "";
  els.casesJson.value = JSON.stringify(preset.cases, null, 2);
}

function buildInspectPayload() {
  const basePreset = state.presets[state.activePresetKey] || {};
  const cases = JSON.parse(els.casesJson.value);
  return {
    suite_name: basePreset.suite_name || "Custom Upgrade Check",
    mode: els.modeSelect.value,
    project: els.projectInput.value.trim() || null,
    location: "global",
    repeats: Math.max(1, Math.min(5, Number(els.repeatsInput.value) || 2)),
    baseline: {
      ...(basePreset.baseline || { label: "Baseline" }),
      model: els.baselineModel.value.trim(),
      system_instruction: els.baselinePrompt.value,
    },
    candidate: {
      ...(basePreset.candidate || { label: "Candidate" }),
      model: els.candidateModel.value.trim(),
      system_instruction: els.candidatePrompt.value,
    },
    cases,
    gate_config: basePreset.gate_config || { bootstrap_samples: 1000, seed: 42 },
  };
}

function renderUpgradeReport(report) {
  state.lastReport = report;
  const g = report.gate;
  const isShip = g.verdict === "SHIP";

  els.verdictPill.textContent = g.verdict;
  els.verdictPill.className = `badge ${isShip ? "badge-ship" : "badge-hold"}`;
  els.btnExport.disabled = false;

  els.kpiPass.textContent = `${fmtPct(g.baseline_pass_rate)} → ${fmtPct(g.candidate_pass_rate)} (${fmtSignedPct(g.delta_pass_rate)})`;
  els.kpiCi.textContent = `95% cluster CI: [${fmtSignedPct(g.ci_low)}, ${fmtSignedPct(g.ci_high)}]`;

  els.kpiBreakages.textContent = `${g.schema_breakage_count} / ${g.tool_call_breakage_count} / ${g.candidate_receipt_vetoes}`;
  els.kpiMcnemar.textContent = `McNemar: ${g.mcnemar_b_improved}↑ / ${g.mcnemar_c_regressed}↓ (p=${g.mcnemar_p_value.toFixed(4)})`;

  els.kpiChanged.textContent = `${report.changed_output_count} / ${g.case_count}`;
  els.kpiStability.textContent = `pass^k: ${fmtPct(g.baseline_pass_all_k)} → ${fmtPct(g.candidate_pass_all_k)}`;

  const costTxt = report.cost_delta_pct !== null ? `${report.cost_delta_pct >= 0 ? "+" : ""}${report.cost_delta_pct.toFixed(1)}%` : "n/a";
  const latTxt = report.latency_delta_ms !== null ? `${report.latency_delta_ms >= 0 ? "+" : ""}${report.latency_delta_ms.toFixed(1)} ms` : "n/a";
  els.kpiCost.textContent = `${costTxt} / ${latTxt}`;
  const p95Txt = report.p95_latency_delta_ms !== null ? `${report.p95_latency_delta_ms >= 0 ? "+" : ""}${report.p95_latency_delta_ms.toFixed(1)} ms` : "n/a";
  const absCost =
    g.baseline_mean_cost_usd !== null || g.candidate_mean_cost_usd !== null
      ? `${fmtUsd(g.baseline_mean_cost_usd)} → ${fmtUsd(g.candidate_mean_cost_usd)}`
      : "n/a";
  const absLat =
    g.baseline_mean_latency_ms !== null || g.candidate_mean_latency_ms !== null
      ? `${fmtMs(g.baseline_mean_latency_ms)} → ${fmtMs(g.candidate_mean_latency_ms)}`
      : "n/a";
  els.kpiLatency.textContent = `${absCost} · ${absLat} · P95 Δ ${p95Txt}`;

  els.recBanner.textContent = report.recommendation;

  // Render Case Diffs
  els.diffsTbody.replaceChildren();
  for (const d of report.output_diffs) {
    const tr = el("tr");
    tr.appendChild(el("th", "", d.case_id));
    tr.appendChild(el("td", "", d.group_id));
    tr.appendChild(el("td", "", `${fmtPct(d.baseline_pass_rate)} → ${fmtPct(d.candidate_pass_rate)}`));
    const outTd = el("td");
    const details = el("details", "diff-details");
    details.appendChild(el("summary", "", d.output_changed ? "Changed (inspect)" : "Same (inspect)"));
    const grid = el("div", "diff-grid");
    const baseBox = el("div");
    baseBox.appendChild(el("div", "diff-label", "Baseline"));
    baseBox.appendChild(el("pre", "diff-pre", d.baseline_output || "(empty)"));
    const candBox = el("div");
    candBox.appendChild(el("div", "diff-label", "Candidate"));
    candBox.appendChild(el("pre", "diff-pre", d.candidate_output || "(empty)"));
    grid.appendChild(baseBox);
    grid.appendChild(candBox);
    details.appendChild(grid);
    outTd.appendChild(details);
    tr.appendChild(outTd);
    const dirTd = el("td");
    dirTd.appendChild(el("span", `pill pill-${d.direction}`, d.direction));
    tr.appendChild(dirTd);
    tr.appendChild(el("td", "", d.candidate_violations.length ? d.candidate_violations.join(", ") : "—"));
    els.diffsTbody.appendChild(tr);
  }

  // Render Schema Breakages
  els.schemaTbody.replaceChildren();
  if (!g.schema_breakages.length) {
    const tr = el("tr");
    const td = el("td", "", "No schema breakages detected.");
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

  // Render Tool-Call Breakages
  els.toolTbody.replaceChildren();
  if (!g.tool_call_breakages.length) {
    const tr = el("tr");
    const td = el("td", "", "No tool-call breakages detected.");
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

function renderAblationReport(ab) {
  state.lastAblation = ab;
  els.ablationSummary.textContent =
    `Full prompt pass rate: ${fmtPct(ab.full_prompt_pass_rate)} · ` +
    `Dead-token clauses: ${ab.dead_token_clauses}/${ab.evaluated_clauses} (~${ab.dead_token_estimate} tokens) · ` +
    `Total calls: ${ab.total_calls_executed}`;

  els.ablationTheadRow.replaceChildren();
  for (const h of ["Clause", "Impact", "Δ Pass", "~Tok", "Instruction Text", ...ab.case_ids]) {
    els.ablationTheadRow.appendChild(el("th", "", h));
  }

  els.ablationTbody.replaceChildren();
  for (const cl of ab.clauses) {
    const tr = el("tr");
    tr.appendChild(el("th", "", cl.clause_id));
    const badgeTd = el("td");
    badgeTd.appendChild(el("span", `pill pill-${cl.classification}`, cl.classification));
    tr.appendChild(badgeTd);
    tr.appendChild(el("td", "", fmtSignedPct(cl.delta_vs_full)));
    tr.appendChild(el("td", "", String(cl.token_estimate)));
    tr.appendChild(el("td", "", cl.clause_text));
    for (const cid of ab.case_ids) {
      const delta = cl.case_deltas[cid] ?? 0;
      const cls = delta < 0 ? "heat-cell heat-drop" : delta > 0 ? "heat-cell heat-gain" : "heat-cell";
      tr.appendChild(el("td", cls, delta === 0 ? "0" : fmtSignedPct(delta)));
    }
    els.ablationTbody.appendChild(tr);
  }
}

async function runInspectStream() {
  let payload;
  try {
    payload = buildInspectPayload();
  } catch (err) {
    els.statusText.textContent = `Invalid suite JSON: ${err.message}`;
    return;
  }

  els.btnInspect.disabled = true;
  els.progress.hidden = false;
  els.progress.value = 0;
  els.statusText.textContent = "Streaming baseline & candidate trials...";

  try {
    const res = await fetch("/api/inspect/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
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
        const msg = JSON.parse(line.slice(5).trim());
        if (msg.type === "progress") {
          els.progress.max = msg.total;
          els.progress.value = msg.completed;
          els.statusText.textContent = `${msg.stage}: ${msg.case_id} (${msg.completed}/${msg.total})`;
        } else if (msg.type === "complete") {
          renderUpgradeReport(msg.report);
          els.statusText.textContent = `Done — Verdict: ${msg.report.gate.verdict}`;
        } else if (msg.type === "error") {
          els.statusText.textContent = `Error: ${msg.message}`;
        }
      }
    }
  } catch (err) {
    els.statusText.textContent = `Inspection failed: ${err.message}`;
  } finally {
    els.btnInspect.disabled = false;
    els.progress.hidden = true;
  }
}

async function runAblation() {
  let inspectPayload;
  try {
    inspectPayload = buildInspectPayload();
  } catch (err) {
    els.statusText.textContent = `Invalid suite JSON: ${err.message}`;
    return;
  }

  els.btnAblate.disabled = true;
  els.statusText.textContent = "Running leave-one-out prompt ablation...";

  try {
    const res = await fetch("/api/ablate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        suite_name: inspectPayload.suite_name,
        mode: inspectPayload.mode,
        project: inspectPayload.project,
        location: inspectPayload.location,
        target: inspectPayload.candidate,
        cases: inspectPayload.cases,
        max_calls: 120,
      }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      throw new Error(errBody.detail || `HTTP ${res.status}`);
    }
    const report = await res.json();
    renderAblationReport(report);
    activateTab(document.getElementById("tab-ablation"));
    els.statusText.textContent = `Ablation done: ${report.dead_token_clauses} dead-token clause(s) found.`;
  } catch (err) {
    els.statusText.textContent = `Ablation failed: ${err.message}`;
  } finally {
    els.btnAblate.disabled = false;
  }
}

async function exportHtmlReport() {
  if (!state.lastReport) return;
  const res = await fetch("/api/report/html", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ report: state.lastReport, ablation: state.lastAblation }),
  });
  if (!res.ok) return;
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "model-change-check-report.html";
  a.click();
  URL.revokeObjectURL(url);
}

async function init() {
  const res = await fetch("/api/presets");
  const data = await res.json();
  state.presets = data.presets || {};
  els.presetSelect.replaceChildren();
  for (const [key, preset] of Object.entries(state.presets)) {
    const opt = el("option", "", preset.suite_name);
    opt.value = key;
    els.presetSelect.appendChild(opt);
  }
  const firstKey = Object.keys(state.presets)[0];
  if (firstKey) applyPreset(firstKey);
}

els.presetSelect.addEventListener("change", () => applyPreset(els.presetSelect.value));
els.btnInspect.addEventListener("click", runInspectStream);
els.btnAblate.addEventListener("click", runAblation);
els.btnExport.addEventListener("click", exportHtmlReport);

init().catch((err) => {
  els.statusText.textContent = `Failed to load presets: ${err.message}`;
});
