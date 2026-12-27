"use strict";

const DETECTOR_VERSIONS = {
  "T1-ENERGY-ARITH": "0.1.0",
  "T1-WATER-MASS": "0.1.1",
  "T1-WASTE-MASS": "0.1.1",
  "T1-GHG-PHYSICS": "0.2.0",
  "T1-SCALE-UNIT": "0.1.1",
  "T1-DENOM-SCALE": "0.2.0",
  "T1-VINTAGE-DRIFT": "0.1.0"
};

const VALID_TABS = ["review", "brief", "cases", "methodology", "data", "linter"];
const LEGACY_DATA_ANCHORS = new Set(["h1", "h2", "h3", "comparators"]);

const NON_FACT_TAGS = new Set([
  "xbrl", "schemaRef", "linkbaseRef", "roleRef", "arcroleRef", "context",
  "entity", "identifier", "segment", "scenario", "explicitMember", "typedMember",
  "period", "startDate", "endDate", "instant", "forever", "unit", "measure",
  "divide", "unitNumerator", "unitDenominator", "footnoteLink", "footnote",
  "footnoteArc", "loc"
]);

let cachedSummary = null;

function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function pct(x) {
  return x === null || x === undefined ? "—" : `${(x * 100).toFixed(1)}%`;
}

function ciText(c) {
  if (!c || c.rate === null) return `counts only (${c ? c.k : 0}/${c ? c.n : 0})`;
  return `${c.k}/${c.n} (${pct(c.rate)}, [${pct(c.ci_low)}–${pct(c.ci_high)}])`;
}

function ciBarHtml(c) {
  if (!c || c.rate === null) return `<span class="muted">n &lt; 200 (S6)</span>`;
  const left = Math.max(0, Math.min(100, c.ci_low * 100));
  const width = Math.max(1.5, Math.min(100 - left, (c.ci_high - c.ci_low) * 100));
  const dot = Math.max(0, Math.min(100, c.rate * 100));
  return `<div class="ci-track" title="${esc(ciText(c))}"><div class="ci-band" style="left:${left}%;width:${width}%"></div><div class="ci-dot" style="left:${dot}%"></div></div>`;
}

function barListHtml(items, labelKey, valKey, clsFn) {
  const maxVal = Math.max(1, ...items.map(i => i[valKey] || 0));
  return items.map(i => {
    const v = i[valKey] || 0;
    const w = Math.round((v / maxVal) * 100);
    const cls = clsFn ? clsFn(i) : "";
    return `<div class="bar-row"><div class="mono">${esc(i[labelKey])}</div><div class="bar-track"><div class="bar-fill ${cls}" style="width:${w}%"></div></div><div class="num mono">${v.toLocaleString()}</div></div>`;
  }).join("");
}

// --- Tab navigation (accessible, hash deep-linkable, legacy anchor compatible) ---
function activateTab(tabId, opts) {
  const options = opts || {};
  const target = VALID_TABS.includes(tabId) ? tabId : "brief";
  VALID_TABS.forEach(t => {
    const btn = document.getElementById("tab-btn-" + t);
    const pnl = document.getElementById("panel-" + t);
    const active = t === target;
    if (btn) btn.setAttribute("aria-selected", active ? "true" : "false");
    if (pnl) pnl.classList.toggle("hidden", !active);
  });
  if (options.updateHash !== false) {
    const desiredHash = options.scrollId ? `#${options.scrollId}` : `#${target}`;
    if (window.location.hash !== desiredHash && window.history && window.history.replaceState) {
      window.history.replaceState(null, "", desiredHash);
    }
  }
  if (options.scrollId) {
    const el = document.getElementById(options.scrollId);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  } else if (options.scrollTop) {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
}

function syncFromHash() {
  const h = (window.location.hash || "").replace(/^#/, "").trim();
  if (!h) {
    activateTab("review", { updateHash: false });
  } else if (VALID_TABS.includes(h)) {
    activateTab(h, { updateHash: false });
  } else if (LEGACY_DATA_ANCHORS.has(h)) {
    activateTab("data", { updateHash: false, scrollId: h });
  } else {
    activateTab("review", { updateHash: false });
  }
}

// --- Serious Cases rendering ---
function reviewLabel(rule) {
  return rule.replace("SILENT_RESTATEMENT","PRIOR_YEAR_CHANGE")
    .replace("GHG_ENERGY_EF_IMPOSSIBLE","EMISSIONS_ENERGY_OUTLIER")
    .replace("WASTE_MASS_BALANCE_VIOLATION","WASTE_BALANCE_CHECK");
}
function renderSeriousCases() {
  const grid = document.getElementById("casesGrid");
  const countEl = document.getElementById("caseCountTxt");
  if (!grid || !cachedSummary || !Array.isArray(cachedSummary.serious_cases)) return;
  const cat = document.getElementById("caseCatFilter").value;
  const tier = document.getElementById("caseTierFilter").value;
  const examples = cachedSummary.serious_cases.filter(c => c.category !== "ghg_physics");
  const items = examples.filter(c =>
    (!cat || c.category === cat) && (!tier || c.assurance_tier === tier)
  );
  countEl.textContent = `Showing ${items.length} of ${examples.length} anonymized cases`;
  if (!items.length) {
    grid.innerHTML = `<div class="callout sans">No anonymized cases match the selected filters.</div>`;
    return;
  }
  grid.innerHTML = items.map(c => `<article class="case-card ${c.severity === "medium" ? "sev-medium-card" : ""}">
    <div class="case-head">
      <span class="case-id mono">${esc(c.case_id)}</span>
      <div class="case-tags">
        <span class="badge sev-${esc(c.severity)}">${esc(c.severity)}</span>
        <span class="badge tier-badge">${esc(c.category_label)}</span>
        <span class="badge tier-badge">tier: ${esc(c.assurance_tier)}</span>
        <span class="badge tier-badge">${esc(c.boundary)}</span>
      </div>
    </div>
    <div class="case-metric">${esc(c.summary_metric)}<span class="case-mag">(${esc(c.magnitude_label)})</span></div>
    <div class="case-formula mono">${esc(c.detector_id)} · ${esc(reviewLabel(c.rule_code))} — ${esc(c.formula_note)}</div>
    <div class="case-block why"><strong>What to check</strong>${esc(c.gravity_why)}</div>
    <div class="case-block caveat"><strong>Other explanations</strong>${esc(c.could_be_wrong_if)}</div>
  </article>`).join("");
}

function renderSummary(d) {
  cachedSummary = d;
  const den = d.denominator;
  const alarm = d.alarm_summary || null;

  document.getElementById("briefMeta").textContent =
    `Run ${d.run_id} · Pre-registration ${d.prereg_tag} · Generated ${d.generated_date} · S9 Legal Gate: ${d.s9_status}`;
  const hdrMeta = document.getElementById("headerRunMeta");
  if (hdrMeta) hdrMeta.textContent = `${d.run_id} · ${d.prereg_tag} · n=${den.fy25_26_screened.toLocaleString()} FY25–26`;

  const kpis = alarm ? [
    ["FY25–26 Screened", `${den.fy25_26_screened.toLocaleString()} / ${den.fy25_26_index.toLocaleString()}`, `${((den.fy25_26_screened / den.fy25_26_index) * 100).toFixed(1)}% universe coverage`, ""],
    ["No within-filing flag", pct(alarm.clean.rate), `${alarm.clean.k} filings (NO_SIGNAL)`, "clean"],
    ["PPP only", pct(alarm.ppp_only_quirks.rate), `${alarm.ppp_only_quirks.k} filings (ratios only)`, "quirk"],
    ["Original balance flags", pct(alarm.hard_physical_mass.rate), `${alarm.hard_physical_mass.k} filings (GHG EF, water/waste)`, "alarm"],
    ["Any non-PPP flag", pct(alarm.combined_serious_single.rate), `${alarm.combined_serious_single.k} / ${alarm.n_cy} single-filing`, "alarm"],
    ["Tenfold or from zero", pct(alarm.yoy_drift_extreme_10x.rate), `${alarm.yoy_drift_extreme_10x.k} / ${alarm.n_pairs} matched pairs`, "alarm"]
  ] : [
    ["FY25–26 Screened", `${den.fy25_26_screened.toLocaleString()} / ${den.fy25_26_index.toLocaleString()}`, `${((den.fy25_26_screened / den.fy25_26_index) * 100).toFixed(1)}% coverage`, ""],
    ["Clean (NO_SIGNAL)", den.fy25_26_no_signal.toLocaleString(), `${((den.fy25_26_no_signal / den.fy25_26_screened) * 100).toFixed(1)}% of screened`, "clean"],
    ["H1: Reasonable vs None", `${pct(d.h1_overall.find(x => x.assurance_tier === "reasonable")?.rate)} / ${pct(d.h1_overall.find(x => x.assurance_tier === "none")?.rate)}`, "overlapping 95% CIs", ""],
    ["H2: Denom-Scale", pct(d.h2_denom_scale.summary.rate), `${d.h2_denom_scale.summary.k} filings (uniform ratio)`, "alarm"],
    ["H2: PPP Outside 15–30", pct(d.h2_energy_ppp.outside_15_30.rate), `${d.h2_energy_ppp.outside_15_30.k} / ${d.h2_energy_ppp.total} Energy ratios`, "quirk"],
    ["H3: YoY Drift >5%", pct(d.h3_vintage_drift.pairs.rate), `${d.h3_vintage_drift.pairs.k} / ${d.h3_vintage_drift.pairs.n} matched pairs`, "alarm"]
  ];

  document.getElementById("kpiStrip").innerHTML = kpis.map(([l, v, s, cls]) =>
    `<div class="kpi ${cls}"><div class="k-label">${esc(l)}</div><div class="k-val">${esc(v)}</div><div class="k-sub">${esc(s)}</div></div>`
  ).join("");

  if (alarm) {
    const abRows = [
      ["No within-filing flag", "Pass", alarm.clean, "No applicable single-filing rule triggered."],
      ["PPP only", "Check units", alarm.ppp_only_quirks, "Only PPP adjustment ratio outside [10, 40] or inconsistent across tables; no other single-filing rule triggered."],
      ["Severe Ratio / Denominator Break*", "Medium–High", alarm.severe_ratio_denom, `Includes ${alarm.severe_ratio_denom.sub.uniform_denom} uniform multi-table mismatches (${alarm.severe_ratio_denom.sub.pow10} power-of-10, ${alarm.severe_ratio_denom.sub.alt_denom} alt denominator).`],
      ["Original emissions and balance flags*", "High", alarm.hard_physical_mass, `${alarm.hard_physical_mass.sub.ghg_energy_physics} baseline emissions flags before unit review; ${alarm.hard_physical_mass.sub.water_waste_mass} water/waste balance flags.`],
      ["Combined Non-PPP Single-Filing Alarms", "Substantive", alarm.combined_serious_single, "Any filing with at least one non-PPP single-filing check triggered (clean + PPP-only + combined = 100%)."],
      ["Cross-Year Revision > 5% (Matched Pair)", "Monitor", alarm.yoy_drift_any_5pct, "FY24–25 reported differently in FY25–26 prior-year column vs original FY24–25 filing."],
      ["Material Cross-Year Revision >= 20%", "Medium–High", alarm.yoy_drift_material_20pct, "Prior-year baseline moved by at least one-fifth without structured restatement code."],
      ["Extreme Cross-Year Revision (>=10x / <=0.1x / from 0)", "High", alarm.yoy_drift_extreme_10x, "Order-of-magnitude rewrite of the same historical FY24–25 number across two filings."]
    ];
    document.getElementById("alarmBreakdownWrap").innerHTML = `<table>
      <thead><tr><th>Bucket (*categories overlap)</th><th>Severity</th><th class="num">Count / Denom</th><th class="num">Share</th><th>Wilson 95% CI</th><th>Plain-English Meaning</th></tr></thead>
      <tbody>${abRows.map(([lbl, sev, cell, note]) => `<tr>
        <td><strong>${esc(lbl)}</strong></td>
        <td class="mono muted">${esc(sev)}</td>
        <td class="num mono">${cell.k} / ${cell.n}</td>
        <td class="num mono">${pct(cell.rate)}</td>
        <td>${ciBarHtml(cell)}</td>
        <td class="muted">${esc(note)}</td>
      </tr>`).join("")}</tbody>
    </table>`;

    document.getElementById("assuranceSeriousWrap").innerHTML = `<table>
      <thead><tr><th>Original screen</th><th>Denominator</th><th>none</th><th>reasonable</th></tr></thead>
      <tbody>${alarm.assurance_serious_compare.map(m => {
        const noneRow = m.rows.find(r => r.assurance_tier === "none");
        const reasRow = m.rows.find(r => r.assurance_tier === "reasonable");
        return `<tr>
          <td><strong>${esc(m.metric === "hard_physical_mass" ? "Original emissions and balance flags" : m.label)}</strong></td>
          <td class="muted">${esc(m.denom_type)}</td>
          <td class="mono">${esc(ciText(noneRow))}</td>
          <td class="mono">${esc(ciText(reasRow))}</td>
        </tr>`;
      }).join("")}</tbody>
    </table>`;
  }

  renderSeriousCases();

  // H1 overall table
  document.getElementById("h1OverallWrap").innerHTML = `<table>
    <thead><tr><th>Assurance Tier</th><th class="num">n</th><th class="num">With Signal</th><th class="num">Rate</th><th>Wilson 95% CI</th><th>S6 Status</th></tr></thead>
    <tbody>${d.h1_overall.map(r => `<tr>
      <td class="mono">${esc(r.assurance_tier)}</td>
      <td class="num mono">${r.n}</td>
      <td class="num mono">${r.k}</td>
      <td class="num mono">${pct(r.rate)}</td>
      <td>${ciBarHtml(r)}</td>
      <td class="mono muted">${esc(r.s6_status)}</td>
    </tr>`).join("")}</tbody>
  </table>`;

  // H1 per-rule comparison
  document.getElementById("h1RuleWrap").innerHTML = `<table>
    <thead><tr><th>Rule / Composite</th><th>none (n=672)</th><th>reasonable (n=325)</th></tr></thead>
    <tbody>${d.h1_per_rule.map(r => `<tr>
      <td class="mono">${esc(reviewLabel(r.rule))}</td>
      <td class="mono">${esc(ciText(r.tiers.none))}</td>
      <td class="mono">${esc(ciText(r.tiers.reasonable))}</td>
    </tr>`).join("")}</tbody>
  </table>`;

  // H1 Turnover Quartiles
  document.getElementById("h1QuartileWrap").innerHTML = `<table>
    <thead><tr><th>Quartile</th><th>INR Cr</th><th class="num">n</th><th class="num">Any</th><th class="num">Non-PPP</th><th class="num">Denom</th><th class="num">GHG EF</th></tr></thead>
    <tbody>${d.h1_turnover_quartiles.map(q => `<tr>
      <td class="mono">${esc(q.stratum)}</td>
      <td class="mono muted">${esc(q.turnover_range_inr_cr)}</td>
      <td class="num mono">${q.n}</td>
      <td class="num mono">${pct(q.any_signal.rate)}</td>
      <td class="num mono">${pct(q.non_ppp_any_signal.rate)}</td>
      <td class="num mono">${pct(q.denom_scale.rate)}</td>
      <td class="num mono">${pct(q.ghg_ef_impossible.rate)}</td>
    </tr>`).join("")}</tbody>
  </table>`;

  // H1 Half x Assurance
  document.getElementById("h1HalfWrap").innerHTML = `<table>
    <thead><tr><th>Half</th><th>Tier</th><th class="num">n</th><th>Any Signal</th><th>Denom-Scale</th></tr></thead>
    <tbody>${d.h1_half_x_assurance.map(h => `<tr>
      <td class="mono">${esc(h.half)}</td>
      <td class="mono">${esc(h.assurance_tier)}</td>
      <td class="num mono">${h.n}</td>
      <td class="mono">${esc(ciText(h.any_signal))}</td>
      <td class="mono">${h.denom_scale.rate === null ? `${h.denom_scale.k}/${h.n}` : pct(h.denom_scale.rate)}</td>
    </tr>`).join("")}</tbody>
  </table>`;

  // Boundary stratification
  document.getElementById("boundaryWrap").innerHTML = `<table>
    <thead><tr><th>Boundary</th><th class="num">n</th><th>Any Signal</th><th>Non-PPP</th><th>Denom-Scale</th><th>ALT_DENOM</th><th>Waste MB</th><th>Water Cons&gt;WD</th></tr></thead>
    <tbody>${d.boundary_stratified.map(b => `<tr>
      <td class="mono">${esc(b.boundary)}</td>
      <td class="num mono">${b.n}</td>
      <td class="mono">${esc(ciText(b.any_signal))}</td>
      <td class="mono">${b.non_ppp_any_signal.rate === null ? `${b.non_ppp_any_signal.k}/${b.n}` : pct(b.non_ppp_any_signal.rate)}</td>
      <td class="mono">${b.denom_scale.rate === null ? `${b.denom_scale.k}/${b.n}` : pct(b.denom_scale.rate)}</td>
      <td class="mono">${b.alt_turnover_denom.rate === null ? `${b.alt_turnover_denom.k}/${b.n}` : pct(b.alt_turnover_denom.rate)}</td>
      <td class="mono">${b.waste_mass_balance.rate === null ? `${b.waste_mass_balance.k}/${b.n}` : pct(b.waste_mass_balance.rate)}</td>
      <td class="mono">${b.water_cons_gt_wd.rate === null ? `${b.water_cons_gt_wd.k}/${b.n}` : pct(b.water_cons_gt_wd.rate)}</td>
    </tr>`).join("")}</tbody>
  </table>`;

  // H2 bars
  document.getElementById("h2DenomSub").textContent =
    `${d.h2_denom_scale.summary.k} of ${d.h2_denom_scale.summary.n} filings (${ciText(d.h2_denom_scale.summary)})`;
  document.getElementById("denomBars").innerHTML = barListHtml(d.h2_denom_scale.root_causes, "code", "count",
    i => i.code === "ALT_TURNOVER_DENOMINATOR" ? "med" : "bad");

  document.getElementById("h2PppSub").textContent =
    `In [15, 30]: ${ciText(d.h2_energy_ppp.in_15_30)} · Outside: ${ciText(d.h2_energy_ppp.outside_15_30)}`;
  document.getElementById("pppBars").innerHTML = barListHtml(d.h2_energy_ppp.buckets, "bucket", "filings",
    i => i.bucket === "15-30" ? "good" : (i.bucket === ">=1e4" || i.bucket === "<0.1" ? "bad" : "med"));

  // H3 drift + all rules
  const ds = d.h3_vintage_drift.by_severity || {};
  document.getElementById("h3Sub").textContent =
    `${d.h3_vintage_drift.total_shifts} total shifts (high=${ds.high || 0}, medium=${ds.medium || 0}, low=${ds.low || 0})`;
  document.getElementById("driftBars").innerHTML = barListHtml(d.h3_vintage_drift.by_metric, "tag", "count", () => "");

  document.getElementById("allRulesWrap").innerHTML = `<table>
    <thead><tr><th>Detector:Rule</th><th class="num">Findings</th></tr></thead>
    <tbody>${d.by_rule.map(r => `<tr><td class="mono">${esc(reviewLabel(r.rule))}</td><td class="num mono">${r.count.toLocaleString()}</td></tr>`).join("")}</tbody>
  </table>`;

  // Comparators & detector versions
  document.getElementById("compWrap").innerHTML = `<table>
    <thead><tr><th>Comparator</th><th>Jur.</th><th>Status</th><th>Note</th></tr></thead>
    <tbody>${d.comparators.map(c => `<tr><td class="mono">${esc(c.source)}</td><td class="mono">${esc(c.jurisdiction)}</td><td class="mono">${esc(c.status)}</td><td>${esc(c.note)}</td></tr>`).join("")}</tbody>
  </table>`;

  document.getElementById("verWrap").innerHTML = `<table>
    <thead><tr><th>Frozen Detector</th><th>Version (<code>prereg-v1</code>)</th></tr></thead>
    <tbody>${Object.entries(d.detector_versions).sort().map(([k, v]) => `<tr><td class="mono">${esc(k)}</td><td class="mono">${esc(v)}</td></tr>`).join("")}</tbody>
  </table>`;
}

// --- Zero-upload browser-local XBRL linter (parity with Python v0.2.0) ---
function localName(node) { return node.localName || (node.tagName ? node.tagName.split(":").pop() : ""); }
function parseNum(raw) {
  const s = (raw || "").trim().replace(/,/g, "");
  if (!s || /^(na|n\/a|nil|null|-|—)$/i.test(s)) return null;
  if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)) return null;
  const v = Number(s);
  return Number.isFinite(v) ? v : null;
}
function relDiff(rep, exp) { return Math.abs(rep - exp) / Math.max(Math.abs(exp), Math.abs(rep), 1e-18); }
function fmt(n) {
  if (n === null || n === undefined || !Number.isFinite(n)) return "—";
  if (Math.abs(n) !== 0 && (Math.abs(n) < 1e-3 || Math.abs(n) >= 1e5)) return n.toExponential(3);
  return Number(n.toPrecision(5)).toString();
}
function durationDays(ctx) {
  if (!ctx.periodStart || !ctx.periodEnd) return 0;
  const d0 = Date.parse(ctx.periodStart.slice(0, 10)), d1 = Date.parse(ctx.periodEnd.slice(0, 10));
  return (Number.isNaN(d0) || Number.isNaN(d1)) ? 0 : Math.max(0, Math.round((d1 - d0) / 86400000));
}
function parseXbrl(xmlText, label) {
  const doc = new DOMParser().parseFromString(xmlText, "application/xml");
  if (doc.getElementsByTagName("parsererror").length > 0) throw new Error("XML parse error in " + label);
  const units = {}, contexts = {}, facts = [], els = doc.getElementsByTagName("*");
  for (let i = 0; i < els.length; i++) {
    const el = els[i], ln = localName(el);
    if (ln === "unit" && el.getAttribute("id")) {
      const ms = [];
      const cs = el.getElementsByTagName("*");
      for (let j = 0; j < cs.length; j++) if (localName(cs[j]) === "measure" && cs[j].textContent) ms.push(cs[j].textContent.trim());
      units[el.getAttribute("id")] = ms;
    } else if (ln === "context" && el.getAttribute("id")) {
      let start = null, end = null, inst = null;
      const dims = [], cs = el.getElementsByTagName("*");
      for (let j = 0; j < cs.length; j++) {
        const c = cs[j], cl = localName(c);
        if (cl === "startDate" && c.textContent) start = c.textContent.trim();
        else if (cl === "endDate" && c.textContent) end = c.textContent.trim();
        else if (cl === "instant" && c.textContent) inst = c.textContent.trim();
        else if (cl === "explicitMember" || cl === "typedMember") dims.push([(c.getAttribute("dimension") || "").split(":").pop(), (c.textContent || "").trim()]);
      }
      const cid = el.getAttribute("id");
      contexts[cid] = { contextId: cid, periodStart: start, periodEnd: end, instant: inst, dims, isMain: dims.length === 0 };
    }
  }
  for (let i = 0; i < els.length; i++) {
    const el = els[i], ln = localName(el);
    if (NON_FACT_TAGS.has(ln)) continue;
    const ctxRef = el.getAttribute("contextRef");
    if (!ctxRef || (el.getAttribute("xsi:nil") || "").toLowerCase() === "true") continue;
    const raw = (el.textContent || "").trim();
    if (!raw) continue;
    const unitRef = el.getAttribute("unitRef");
    const ctx = contexts[ctxRef] || { isMain: false };
    facts.push({ tag: ln, contextId: ctxRef, isMain: ctx.isMain, unitRef: unitRef || "", unitMeasures: unitRef ? (units[unitRef] || []) : [], raw, num: unitRef ? parseNum(raw) : null });
  }
  let cy = null, py = null;
  if (contexts.DCYMain && contexts.DCYMain.isMain) {
    cy = "DCYMain";
    if (contexts.DPYMain && contexts.DPYMain.isMain) py = "DPYMain";
  }
  if (!cy || !py) {
    const cands = Object.values(contexts).filter(c => c.isMain && c.periodStart && c.periodEnd && durationDays(c) >= 180)
      .sort((a, b) => (b.periodEnd || "").localeCompare(a.periodEnd || "") || durationDays(b) - durationDays(a));
    if (!cy && cands.length) cy = cands[0].contextId;
    if (!py && cy) {
      const cyEnd = contexts[cy].periodEnd || "";
      const prev = cands.find(c => c.contextId !== cy && (c.periodEnd || "") < cyEnd);
      if (prev) py = prev.contextId;
    }
  }
  let hasReas = false, hasLim = false, hasNo = false;
  for (const f of facts) {
    if (!f.isMain) continue;
    const low = f.tag.toLowerCase(), vlow = f.raw.toLowerCase();
    if (low.includes("assurancesubtype") || low.includes("typeofassurance")) {
      if (vlow.includes("reasonable")) hasReas = true;
      else if (vlow.includes("limited")) hasLim = true;
      else if (["na", "n/a", "not applicable", "none", "no"].includes(vlow)) hasNo = true;
    } else if (low.includes("anyindependentassessment") && /(energy|water|greenhouse|waste)/.test(low) && ["false", "no", "0"].includes(vlow)) hasNo = true;
  }
  const assurance = (hasReas && hasLim) ? "mixed" : hasReas ? "reasonable" : hasLim ? "limited" : hasNo ? "none" : "unknown";
  return {
    label, factCount: facts.length, facts, contexts, cy, py, assurance,
    mainNum(tag, period) { const t = period === "CY" ? cy : py; return t ? (facts.find(f => f.contextId === t && f.isMain && f.tag === tag && f.num !== null) || null) : null; },
    firstNum(tags, period) { for (const t of tags) { const h = this.mainNum(t, period); if (h) return h; } return null; }
  };
}
function classifyRootCause(r) {
  if (r >= 0.95e7 && r <= 1.05e7) return ["CRORES_VS_INR_1E7", true];
  if (r >= 0.95e6 && r <= 1.05e6) return ["MILLIONS_VS_INR_1E6", true];
  if (r >= 0.95e5 && r <= 1.05e5) return ["LAKHS_VS_INR_1E5", true];
  if (r >= 0.95e-7 && r <= 1.05e-7) return ["TURNOVER_IN_CRORES_1E-7", true];
  if (r >= 0.95e-5 && r <= 1.05e-5) return ["TURNOVER_IN_LAKHS_1E-5", true];
  return ["ALT_TURNOVER_DENOMINATOR", false];
}
function addF(out, detId, rule, sev, ctx, tag, rep, exp, snippet, details) {
  out.push({ detector_id: detId, detector_version: DETECTOR_VERSIONS[detId], rule_code: rule, severity: sev, context_id: ctx || "", tag: tag || "", reported_value: rep, expected_value: exp, evidence_snippet: snippet, details: details || {} });
}
function runChecks(pf, priorPf) {
  const out = [];
  for (const period of ["CY", "PY"]) {
    const ctx = period === "CY" ? pf.cy : pf.py;
    if (!ctx) continue;
    const ren = pf.firstNum(["TotalEnergyConsumedFromRenewableSources"], period);
    const nonRen = pf.firstNum(["TotalEnergyConsumedFromNonRenewableSources"], period);
    const eTot = pf.firstNum(["TotalEnergyConsumedFromRenewableAndNonRenewableSources"], period);
    const rev = pf.firstNum(["Turnover"], period);
    const eInt = pf.firstNum(["EnergyIntensityPerRupeeOfTurnover"], period);
    for (const f of [ren, nonRen, eTot]) if (f && f.num < 0) addF(out, "T1-ENERGY-ARITH", "NEGATIVE_ENERGY", "high", ctx, f.tag, f.num, 0, `[${period}] ${f.tag}=${f.num} < 0`);
    if (ren && nonRen && eTot) {
      const exp = ren.num + nonRen.num, rd = relDiff(eTot.num, exp);
      if (rd > 0.02 && Math.abs(eTot.num - exp) > 1.0) addF(out, "T1-ENERGY-ARITH", "ENERGY_TOTAL_MISMATCH", rd >= 0.1 ? "high" : "medium", ctx, eTot.tag, eTot.num, exp, `[${period}] total=${fmt(eTot.num)} vs ren+non_ren=${fmt(exp)}`);
    }
    if (eTot && rev && eInt && eTot.num > 0 && rev.num > 0 && eInt.num > 0) {
      const exp = eTot.num / rev.num, rd = relDiff(eInt.num, exp);
      if (rd > 0.05) { const ratio = eInt.num / exp; addF(out, "T1-ENERGY-ARITH", "ENERGY_INTENSITY_MISMATCH", (ratio >= 5 || ratio <= 0.2 || rd >= 0.25) ? "high" : "medium", ctx, eInt.tag, eInt.num, exp, `[${period}] reported=${fmt(eInt.num)} vs total/turnover=${fmt(exp)} (${fmt(ratio)}x)`); }
    }
    const wd = pf.firstNum(["TotalVolumeOfWaterWithdrawal", "TotalWaterWithdrawal"], period);
    const wCons = pf.firstNum(["TotalVolumeOfWaterConsumption"], period);
    const wDis = pf.firstNum(["TotalWaterDischargedInKilolitres"], period);
    const wInt = pf.firstNum(["WaterIntensityPerRupeeOfTurnover"], period);
    if (wd && wCons && wd.num > 0 && wCons.num > wd.num * 1.02 && (wCons.num - wd.num) > 1.0) addF(out, "T1-WATER-MASS", "WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL", wCons.num > wd.num * 1.1 ? "high" : "medium", ctx, wCons.tag, wCons.num, wd.num, `[${period}] consumption=${fmt(wCons.num)} kL > withdrawal=${fmt(wd.num)} kL`);
    if (wd && wDis && wd.num > 0 && wDis.num > wd.num * 1.02 && (wDis.num - wd.num) > 1.0) addF(out, "T1-WATER-MASS", "WATER_DISCHARGE_EXCEEDS_WITHDRAWAL", wDis.num > wd.num * 1.1 ? "high" : "medium", ctx, wDis.tag, wDis.num, wd.num, `[${period}] discharge=${fmt(wDis.num)} kL > withdrawal=${fmt(wd.num)} kL`);
    if (wCons && rev && wInt && wCons.num > 0 && rev.num > 0 && wInt.num > 0) {
      const exp = wCons.num / rev.num, rd = relDiff(wInt.num, exp);
      if (rd > 0.05) { const ratio = wInt.num / exp; addF(out, "T1-WATER-MASS", "WATER_INTENSITY_MISMATCH", (ratio >= 5 || ratio <= 0.2 || rd >= 0.25) ? "high" : "medium", ctx, wInt.tag, wInt.num, exp, `[${period}] reported=${fmt(wInt.num)} vs consumption/turnover=${fmt(exp)} (${fmt(ratio)}x)`); }
    }
    const wGen = pf.firstNum(["TotalWasteGenerated"], period);
    const wRec = pf.firstNum(["TotalWasteRecovered"], period);
    const wDisp = pf.firstNum(["TotalWasteDisposed"], period);
    const wstInt = pf.firstNum(["WasteIntensityPerRupeeOfTurnover"], period);
    if (wGen && wRec && wDisp && wGen.num > 0 && (wRec.num + wDisp.num) > wGen.num * 1.05 && ((wRec.num + wDisp.num) - wGen.num) > 1.0) addF(out, "T1-WASTE-MASS", "WASTE_MASS_BALANCE_VIOLATION", "high", ctx, wGen.tag, wRec.num + wDisp.num, wGen.num, `[${period}] rec+disp=${fmt(wRec.num + wDisp.num)} t > generated=${fmt(wGen.num)} t`);
    if (wGen && rev && wstInt && wGen.num > 0 && rev.num > 0 && wstInt.num > 0) {
      const exp = wGen.num / rev.num, rd = relDiff(wstInt.num, exp);
      if (rd > 0.05) { const ratio = wstInt.num / exp; addF(out, "T1-WASTE-MASS", "WASTE_INTENSITY_MISMATCH", (ratio >= 5 || ratio <= 0.2 || rd >= 0.25) ? "high" : "medium", ctx, wstInt.tag, wstInt.num, exp, `[${period}] reported=${fmt(wstInt.num)} vs generated/turnover=${fmt(exp)} (${fmt(ratio)}x)`); }
    }
    const s1 = pf.firstNum(["TotalScope1Emissions"], period), s2 = pf.firstNum(["TotalScope2Emissions"], period), s3 = pf.firstNum(["TotalScope3Emissions"], period);
    const s12Int = pf.firstNum(["TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover"], period), s3Int = pf.firstNum(["TotalScope3EmissionsPerRupeeOfTurnover"], period);
    if (s1 && s2 && rev && s12Int && (s1.num + s2.num) > 0 && rev.num > 0 && s12Int.num > 0) {
      const exp = (s1.num + s2.num) / rev.num, rd = relDiff(s12Int.num, exp);
      if (rd > 0.05) { const ratio = s12Int.num / exp; addF(out, "T1-GHG-PHYSICS", "GHG_INTENSITY_MISMATCH", (ratio >= 5 || ratio <= 0.2 || rd >= 0.25) ? "high" : "medium", ctx, s12Int.tag, s12Int.num, exp, `[${period}] S1+S2 intensity=${fmt(s12Int.num)} vs ${fmt(exp)} (${fmt(ratio)}x)`); }
    }
    if (s3 && rev && s3Int && s3.num > 0 && rev.num > 0 && s3Int.num > 0) {
      const exp = s3.num / rev.num, rd = relDiff(s3Int.num, exp);
      if (rd > 0.05) { const ratio = s3Int.num / exp; addF(out, "T1-GHG-PHYSICS", "GHG_SCOPE3_INTENSITY_MISMATCH", (ratio >= 5 || ratio <= 0.2 || rd >= 0.25) ? "high" : "medium", ctx, s3Int.tag, s3Int.num, exp, `[${period}] S3 intensity=${fmt(s3Int.num)} vs ${fmt(exp)} (${fmt(ratio)}x)`); }
    }
    if (s1 && s2 && nonRen && nonRen.num > 100 && (s1.num + s2.num) > 0) {
      const ef = (s1.num + s2.num) / nonRen.num;
      if (ef > 2.5 || ef < 0.002) addF(out, "T1-GHG-PHYSICS", "GHG_ENERGY_EF_IMPOSSIBLE", "high", ctx, s1.tag, ef, 0.12, `[${period}] implied EF=${fmt(ef)} tCO2e/GJ (${ef > 2.5 ? "LIKELY_TJ_AS_GJ_OR_KG_AS_T" : "LIKELY_MJ_AS_GJ"})`);
    }
    const pppRatios = [];
    for (const [lbl, ti, tp] of [
      ["energy", "EnergyIntensityPerRupeeOfTurnover", "EnergyIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity"],
      ["water", "WaterIntensityPerRupeeOfTurnover", "WaterIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity"],
      ["ghg", "TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover", "TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnoverAdjustedForPurchasingPowerParity"],
      ["waste", "WasteIntensityPerRupeeOfTurnover", "WasteIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity"]
    ]) {
      const fi = pf.mainNum(ti, period), fp = pf.mainNum(tp, period);
      if (fi && fp && fi.num > 0 && fp.num > 0) {
        const r = fp.num / fi.num;
        pppRatios.push([lbl, r, fp.tag]);
        if (r < 10 || r > 40) addF(out, "T1-GHG-PHYSICS", "PPP_FACTOR_OUT_OF_RANGE", (r < 1 || r > 100) ? "high" : "medium", ctx, fp.tag, r, 20.4, `[${period}] ${lbl} PPP/INR ratio=${fmt(r)} (expected ~18-25)`);
      }
    }
    if (pppRatios.length >= 2) {
      const vals = pppRatios.map(x => x[1]), mn = Math.min(...vals), mx = Math.max(...vals);
      if (mx > 0 && (mx - mn) / mx > 0.10) addF(out, "T1-GHG-PHYSICS", "PPP_CROSS_TABLE_DISAGREEMENT", "medium", ctx, pppRatios[0][2], mx, mn, `[${period}] PPP spread >10%: ${pppRatios.map(x => `${x[0]}=${fmt(x[1])}`).join(", ")}`);
    }
    if (rev && rev.num > 0) {
      const specs = [["energy", eTot ? eTot.num : null, eInt], ["water", wCons ? wCons.num : null, wInt], ["waste", wGen ? wGen.num : null, wstInt], ["ghg_s12", (s1 && s2) ? (s1.num + s2.num) : null, s12Int], ["ghg_s3", s3 ? s3.num : null, s3Int]];
      const mm = [];
      for (const [lbl, nv, ifa] of specs) {
        if (nv === null || nv <= 0 || !ifa || ifa.num <= 0) continue;
        const exp = nv / rev.num;
        if (relDiff(ifa.num, exp) > 0.05) mm.push([lbl, ifa.num / exp, relDiff(ifa.num, exp)]);
      }
      if (mm.length >= 2) {
        const rs = mm.map(x => x[1]), mn = Math.min(...rs), mx = Math.max(...rs);
        if (mx > 0 && (mx - mn) / mx <= 0.05) {
          const srs = [...rs].sort((a, b) => a - b), mid = Math.floor(srs.length / 2);
          const med = srs.length % 2 ? srs[mid] : (srs[mid - 1] + srs[mid]) / 2;
          const [rc, isPow10] = classifyRootCause(med);
          addF(out, "T1-DENOM-SCALE", "UNIFORM_TURNOVER_DENOMINATOR_MISMATCH", (isPow10 || Math.max(...mm.map(x => x[2])) >= 0.25) ? "high" : "medium", ctx, "Turnover", med, 1.0, `[${period}] ${mm.length} tables uniformly off by ${fmt(med)}x (${rc})`, { period, root_cause: rc, median_ratio: med, table_count: mm.length });
        }
      }
    }
  }
  if (pf.cy) {
    const rateRe = /(Percentage|Proportion|ReturnToWorkRate|RetentionRate|TurnoverRate|RateOf|Rate$)/;
    const exclRe = /(LTIFR|LostTime|FrequencyRate|InjuryRate|FatalityRate|TurnoverRate|Growth|Change|Intensity|Ratio|Multiplier|Median|GreenCredits|Generated)/i;
    const bnd = pf.facts.filter(f => f.contextId === pf.cy && f.isMain && f.num !== null && (!f.unitRef || f.unitRef.toLowerCase().includes("pure") || f.unitMeasures.some(m => m.toLowerCase().includes("pure"))) && rateRe.test(f.tag) && !exclRe.test(f.tag));
    for (const f of bnd) if (f.num > 100.5) addF(out, "T1-SCALE-UNIT", "IMPOSSIBLE_SHARE_GT_100", "high", pf.cy, f.tag, f.num, 100, `[CY] ${f.tag}=${f.num} > 100%`);
    const fracs = bnd.filter(f => f.num > 0 && f.num < 0.999), pcts = bnd.filter(f => f.num > 1.5 && f.num <= 100.0);
    if (fracs.length && pcts.length) addF(out, "T1-SCALE-UNIT", "PURE_UNIT_SCALE_CONTRADICTION", "medium", pf.cy, pcts[0].tag, pcts[0].num, fracs[0].num, `[CY] mixes fraction (${fracs[0].tag}=${fracs[0].num}) and % (${pcts[0].tag}=${pcts[0].num})`);
    const ren = pf.mainNum("TotalEnergyConsumedFromRenewableSources", "CY"), tot = pf.mainNum("TotalEnergyConsumedFromRenewableAndNonRenewableSources", "CY");
    if (ren && tot && tot.num > 0 && ren.num > tot.num * 1.01) addF(out, "T1-SCALE-UNIT", "IMPOSSIBLE_SHARE_GT_100", "high", pf.cy, ren.tag, ren.num, tot.num, `[CY] renewable=${fmt(ren.num)} > total=${fmt(tot.num)}`);
  }
  if (priorPf && pf.py && priorPf.cy) {
    for (const [tag, u] of [
      ["TotalEnergyConsumedFromRenewableAndNonRenewableSources", "GJ"], ["TotalVolumeOfWaterConsumption", "kL"],
      ["TotalWasteGenerated", "t"], ["TotalScope1Emissions", "tCO2e"], ["TotalScope2Emissions", "tCO2e"], ["Turnover", "INR"]
    ]) {
      const rest = pf.mainNum(tag, "PY"), orig = priorPf.mainNum(tag, "CY");
      if (!rest || !orig || (rest.num === 0 && orig.num === 0)) continue;
      const rd = relDiff(rest.num, orig.num);
      if (rd > 0.05) {
        const ratio = orig.num !== 0 ? rest.num / orig.num : Infinity;
        const sev = (ratio >= 10 || (ratio > 0 && ratio <= 0.1) || orig.num === 0) ? "high" : rd >= 0.2 ? "medium" : "low";
        addF(out, "T1-VINTAGE-DRIFT", "SILENT_RESTATEMENT", sev, pf.py, tag, rest.num, orig.num, `${tag}: PY=${fmt(rest.num)} ${u} vs prior CY=${fmt(orig.num)} ${u} (${(rd * 100).toFixed(1)}%)`);
      }
    }
  }
  return out;
}

function makeSampleXml(withErrors) {
  const turnover = 10000000000, mult = withErrors ? 1e7 : 1, wd = 100000, wCons = withErrors ? 125000 : 80000;
  const s1 = withErrors ? 250000 : 1500, s2 = 6000, eTot = 73000, wGen = 1000, ppp = withErrors ? 2.03 : 20.34;
  return `<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:in-capmkt="https://www.sebi.gov.in/xbrl/in-capmkt">
  <xbrli:context id="DCYMain"><xbrli:period><xbrli:startDate>2025-04-01</xbrli:startDate><xbrli:endDate>2026-03-31</xbrli:endDate></xbrli:period></xbrli:context>
  <xbrli:context id="DPYMain"><xbrli:period><xbrli:startDate>2024-04-01</xbrli:startDate><xbrli:endDate>2025-03-31</xbrli:endDate></xbrli:period></xbrli:context>
  <xbrli:unit id="INR"><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unit>
  <xbrli:unit id="pure"><xbrli:measure>xbrli:pure</xbrli:measure></xbrli:unit>
  <xbrli:unit id="GJ"><xbrli:measure>Non-SI:GJ</xbrli:measure></xbrli:unit>
  <xbrli:unit id="kL"><xbrli:measure>in-capmkt-types:kl</xbrli:measure></xbrli:unit>
  <xbrli:unit id="t"><xbrli:measure>Non-SI:t</xbrli:measure></xbrli:unit>
  <xbrli:unit id="tCO2e"><xbrli:measure>Non-SI:MtCO2e</xbrli:measure></xbrli:unit>
  <in-capmkt:AssuranceSubTypeForDetailsOfTotalEnergyConsumptionInJoulesOrMultiplesAndEnergyIntensity contextRef="DCYMain">Reasonable</in-capmkt:AssuranceSubTypeForDetailsOfTotalEnergyConsumptionInJoulesOrMultiplesAndEnergyIntensity>
  <in-capmkt:Turnover contextRef="DCYMain" unitRef="INR">${turnover}</in-capmkt:Turnover>
  <in-capmkt:TotalEnergyConsumedFromRenewableSources contextRef="DCYMain" unitRef="GJ">13000</in-capmkt:TotalEnergyConsumedFromRenewableSources>
  <in-capmkt:TotalEnergyConsumedFromNonRenewableSources contextRef="DCYMain" unitRef="GJ">60000</in-capmkt:TotalEnergyConsumedFromNonRenewableSources>
  <in-capmkt:TotalEnergyConsumedFromRenewableAndNonRenewableSources contextRef="DCYMain" unitRef="GJ">${eTot}</in-capmkt:TotalEnergyConsumedFromRenewableAndNonRenewableSources>
  <in-capmkt:EnergyIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="GJ">${(eTot / turnover) * mult}</in-capmkt:EnergyIntensityPerRupeeOfTurnover>
  <in-capmkt:EnergyIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity contextRef="DCYMain" unitRef="GJ">${(eTot / turnover) * mult * ppp}</in-capmkt:EnergyIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity>
  <in-capmkt:TotalVolumeOfWaterWithdrawal contextRef="DCYMain" unitRef="kL">${wd}</in-capmkt:TotalVolumeOfWaterWithdrawal>
  <in-capmkt:TotalVolumeOfWaterConsumption contextRef="DCYMain" unitRef="kL">${wCons}</in-capmkt:TotalVolumeOfWaterConsumption>
  <in-capmkt:WaterIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="kL">${(wCons / turnover) * mult}</in-capmkt:WaterIntensityPerRupeeOfTurnover>
  <in-capmkt:TotalWasteGenerated contextRef="DCYMain" unitRef="t">${wGen}</in-capmkt:TotalWasteGenerated>
  <in-capmkt:WasteIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="t">${(wGen / turnover) * mult}</in-capmkt:WasteIntensityPerRupeeOfTurnover>
  <in-capmkt:TotalScope1Emissions contextRef="DCYMain" unitRef="tCO2e">${s1}</in-capmkt:TotalScope1Emissions>
  <in-capmkt:TotalScope2Emissions contextRef="DCYMain" unitRef="tCO2e">${s2}</in-capmkt:TotalScope2Emissions>
  <in-capmkt:TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover contextRef="DCYMain" unitRef="tCO2e">${((s1 + s2) / turnover) * mult}</in-capmkt:TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover>
  <in-capmkt:PercentageOfContributionOfExportsInTheTotalTurnoverOfTheEntity contextRef="DCYMain" unitRef="pure">${withErrors ? 0.35 : 35}</in-capmkt:PercentageOfContributionOfExportsInTheTotalTurnoverOfTheEntity>
  <in-capmkt:ReturnToWorkRatePermanentEmployeesThatTookParentalLeave contextRef="DCYMain" unitRef="pure">92</in-capmkt:ReturnToWorkRatePermanentEmployeesThatTookParentalLeave>
</xbrli:xbrl>`;
}

let lastReport = null;
function renderLint(pf, findings) {
  lastReport = { tool: "esg-lint-browser", version: "0.2.0", label: pf.label, assurance_tier: pf.assurance, finding_count: findings.length, findings };
  document.getElementById("dlBtn").disabled = false;
  document.getElementById("resultsPanel").classList.remove("hidden");
  const hi = findings.filter(f => f.severity === "high").length;
  const md = findings.filter(f => f.severity === "medium").length;
  const lo = findings.filter(f => f.severity === "low").length;
  document.getElementById("lintKpis").innerHTML = [
    ["Assurance Tier", pf.assurance], ["Contexts", `${pf.cy || "—"} / ${pf.py || "—"}`],
    ["Facts Parsed", pf.factCount], ["Findings", findings.length], ["High / Med / Low", `${hi} / ${md} / ${lo}`]
  ].map(([k, v]) => `<div class="kpi"><div class="k-label">${esc(k)}</div><div class="k-val">${esc(v)}</div></div>`).join("");

  const denom = findings.filter(f => f.detector_id === "T1-DENOM-SCALE");
  const diag = document.getElementById("diagBox");
  if (denom.length) {
    diag.classList.remove("hidden");
    diag.innerHTML = "<strong>Root-Cause Diagnosis:</strong> " + denom.map(h =>
      `[${esc(h.details.period)}] <code>${esc(h.details.root_cause)}</code> (${fmt(h.details.median_ratio)}x across ${h.details.table_count} tables)`
    ).join("; ");
  } else diag.classList.add("hidden");

  const clean = document.getElementById("cleanBox"), ctrl = document.getElementById("findingsControls");
  if (!findings.length) { clean.classList.remove("hidden"); ctrl.classList.add("hidden"); }
  else { clean.classList.add("hidden"); ctrl.classList.remove("hidden"); renderLintTable(); }
}

function renderLintTable() {
  if (!lastReport) return;
  const sev = document.getElementById("sevFilter").value, det = document.getElementById("detFilter").value;
  const rows = lastReport.findings.filter(f => (!sev || f.severity === sev) && (!det || f.detector_id === det));
  document.getElementById("filteredCount").textContent = `Showing ${rows.length} of ${lastReport.findings.length}`;
  document.getElementById("findingsBody").innerHTML = rows.map(f => `<tr>
    <td><span class="badge sev-${esc(f.severity)}">${esc(f.severity)}</span></td>
    <td class="mono">${esc(f.detector_id)}</td>
    <td class="mono">${esc(reviewLabel(f.rule_code))}</td>
    <td class="mono">${esc(f.context_id)}</td>
    <td class="mono">${esc(f.tag)}</td>
    <td class="mono">${fmt(f.reported_value)} vs ${fmt(f.expected_value)}</td>
    <td>${esc(f.evidence_snippet)}</td>
  </tr>`).join("");
}

document.addEventListener("DOMContentLoaded", () => {
  // Tab button listeners + keyboard navigation
  const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));
  tabBtns.forEach((btn, idx) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab, { scrollTop: false }));
    btn.addEventListener("keydown", e => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const nextIdx = e.key === "ArrowRight" ? (idx + 1) % tabBtns.length : (idx - 1 + tabBtns.length) % tabBtns.length;
        tabBtns[nextIdx].focus();
        activateTab(tabBtns[nextIdx].dataset.tab);
      }
    });
  });

  // In-page jump buttons inside Policy Brief
  document.querySelectorAll("[data-jump]").forEach(el => {
    el.addEventListener("click", () => activateTab(el.dataset.jump, { scrollTop: true }));
  });

  window.addEventListener("hashchange", syncFromHash);
  syncFromHash();

  // Case filters
  document.getElementById("caseCatFilter").addEventListener("change", renderSeriousCases);
  document.getElementById("caseTierFilter").addEventListener("change", renderSeriousCases);

  fetch("./data/g2_summary.json")
    .then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(renderSummary)
    .catch(err => {
      document.getElementById("briefMeta").textContent = "Failed to load g2_summary.json: " + err.message;
    });

  const cyInput = document.getElementById("cyFile"), pyInput = document.getElementById("pyFile");
  const runBtn = document.getElementById("runBtn"), dlBtn = document.getElementById("dlBtn"), statusTxt = document.getElementById("statusTxt");
  cyInput.addEventListener("change", () => { runBtn.disabled = !cyInput.files.length; statusTxt.textContent = cyInput.files.length ? cyInput.files[0].name : ""; });
  document.getElementById("sevFilter").addEventListener("change", renderLintTable);
  document.getElementById("detFilter").addEventListener("change", renderLintTable);
  runBtn.addEventListener("click", async () => {
    try {
      const pf = parseXbrl(await cyInput.files[0].text(), cyInput.files[0].name);
      const prior = pyInput.files.length ? parseXbrl(await pyInput.files[0].text(), pyInput.files[0].name) : null;
      statusTxt.textContent = `Checked ${pf.label} locally`;
      renderLint(pf, runChecks(pf, prior));
    } catch (e) { statusTxt.textContent = "Error: " + e.message; }
  });
  document.getElementById("demoCleanBtn").addEventListener("click", () => {
    const pf = parseXbrl(makeSampleXml(false), "synthetic_clean_sample.xml");
    statusTxt.textContent = "Loaded synthetic clean sample";
    renderLint(pf, runChecks(pf, null));
  });
  document.getElementById("demoErrBtn").addEventListener("click", () => {
    const pf = parseXbrl(makeSampleXml(true), "synthetic_planted_errors_sample.xml");
    statusTxt.textContent = "Loaded synthetic planted-error sample";
    renderLint(pf, runChecks(pf, null));
  });
  dlBtn.addEventListener("click", () => {
    if (!lastReport) return;
    const blob = new Blob([JSON.stringify(lastReport, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "esg_lint_report.json";
    a.click();
    URL.revokeObjectURL(a.href);
  });
});
