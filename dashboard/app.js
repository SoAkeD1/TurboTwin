"use strict";
/* TurboTwin dashboard · Lab Notebook theme. Vanilla JS, no dependencies, works offline. */
const $ = (s) => document.querySelector(s);
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
let state = null, report = null, selected = null, configSynced = false;

/* ---------- line-icon set: 2px ink stroke, rounded caps, teal/yellow accent fills ---------- */
const ICON = {
  gauge: '<path d="M4 17a8 8 0 1 1 16 0" class="f-yellow-soft"/><path d="M12 17l4.5-5.5"/><circle cx="12" cy="17" r="1.8" class="f-teal"/>',
  shield: '<path d="M12 3l7 3v5.5c0 4.4-3 7.9-7 9.5-4-1.6-7-5.1-7-9.5V6z" class="f-teal-soft"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
  stopwatch: '<circle cx="12" cy="13.5" r="7" class="f-yellow-soft"/><path d="M10 3h4M12 3v3.5M12 13.5l3-3M18.2 6.8l1.6-1.6"/>',
  wrench: '<path d="M14.6 5.4a4.2 4.2 0 0 0-5.3 5.3L4 16l4 4 5.3-5.3a4.2 4.2 0 0 0 5.3-5.3l-2.6 2.6-2.6-.5-.5-2.6z" class="f-teal-soft"/>',
  scope: '<rect x="3" y="5" width="18" height="12" rx="2" class="f-teal-soft"/><path d="M5.5 13l2.5-4 2.5 6 2.5-7 2.5 5h3"/><path d="M8 20.5h8M12 17v3.5"/>',
  scales: '<path d="M12 4v16M7.5 20h9M5 8h14"/><path d="M5 8l-3 6h6zM19 8l-3 6h6z" class="f-yellow-soft"/>',
  throttle: '<path d="M4 17a8 8 0 1 1 16 0"/><path d="M12 17l-4-4.5"/><circle cx="12" cy="17" r="1.8" class="f-teal"/><path d="M15 20.5h5"/>',
  magnifier: '<circle cx="10.5" cy="10.5" r="6" class="f-teal-soft"/><path d="M15 15l5.5 5.5"/>',
  log: '<rect x="5" y="3" width="14" height="18" rx="2" class="f-yellow-soft"/><path d="M9 8h6M9 12h6M9 16h3.5"/>',
  vial: '<path d="M9 3h6M10 3v13.5a2 2 0 0 0 4 0V3"/><path d="M10 11h4v5.5a2 2 0 0 1-4 0z" class="f-teal-soft"/>',
  bolt: '<path d="M13 3L6 13h5l-1 8 7-10h-5z" class="f-yellow-soft"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
};
function icon(name, size = 24) {
  return `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[name]}</svg>`;
}

const LABEL = { HEALTHY: "✓ Healthy", PLAN_MAINTENANCE: "◐ Plan service", CRITICAL: "⚠ Critical",
  FAILED: "✗ Failed", WARMING_UP: "Warming up" };
const ACCENT = { HEALTHY: "rgba(0,121,107,.20)", PLAN_MAINTENANCE: "rgba(255,213,79,.65)",
  CRITICAL: "rgba(198,40,40,.18)", FAILED: "rgba(107,114,128,.18)", WARMING_UP: "rgba(107,114,128,.10)" };

/* ---------- illustrations ---------- */
function engineSvg(status) {
  return `<svg class="engine-svg" viewBox="0 0 210 70" aria-hidden="true">
    <g fill="none" stroke="var(--ink)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M26 8 H140 Q172 12 192 27 V43 Q172 58 140 62 H26 Z" fill="${ACCENT[status] || ACCENT.WARMING_UP}"/>
      <ellipse cx="26" cy="35" rx="10" ry="27" fill="var(--paper)"/>
      <path d="M26 12 V58 M19 22 L33 48 M33 22 L19 48"/>
      <path d="M36 35 H192" stroke-opacity=".55"/>
      <path d="M70 18 V52 M88 16 V54 M106 16 V54 M124 18 V52" stroke-opacity=".55"/>
      <path d="M192 30 L204 35 L192 40"/>
    </g></svg>`;
}

function tubeSvg(unit, health, status) {
  const top = 10, bottom = 92, h = Math.max(0, Math.min(1, health || 0));
  const y = bottom - (bottom - top) * h;
  const fill = status === "CRITICAL" || status === "FAILED" ? "var(--red)" : status === "PLAN_MAINTENANCE" ? "var(--yellow)" : "var(--teal)";
  const ticks = Array.from({ length: 8 }, (_, i) => {
    const ty = top + ((bottom - top) * i) / 7;
    return `<path d="M25 ${ty} H${i % 7 === 0 ? 32 : 29}"/>`;
  }).join("");
  return `<svg class="tube" viewBox="0 0 34 104" role="img" aria-label="Health ${Math.round(h * 100)}%">
    <defs><clipPath id="tube-${unit}"><path d="M8 6 V92 a6.5 6.5 0 0 0 13 0 V6 Z"/></clipPath></defs>
    <rect x="6" y="${y}" width="18" height="${104 - y}" fill="${fill}" fill-opacity=".85" clip-path="url(#tube-${unit})"/>
    <g fill="none" stroke="var(--ink)" stroke-width="2" stroke-linecap="round">
      <path d="M5 6 H24"/><path d="M8 6 V92 a6.5 6.5 0 0 0 13 0 V6"/>
    </g>
    <g stroke="var(--grey)" stroke-width="1.2" stroke-linecap="round">${ticks}</g>
  </svg>`;
}

function donut(frac, size = 64) {
  const r = 26, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, frac));
  return `<svg width="${size}" height="${size}" viewBox="0 0 64 64" aria-hidden="true">
    <circle cx="32" cy="32" r="${r}" fill="none" stroke="#EFEBE2" stroke-width="8"/>
    <circle cx="32" cy="32" r="${r}" fill="none" stroke="var(--teal)" stroke-width="8" stroke-linecap="round"
      stroke-dasharray="${(c * f).toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 32 32)"/>
  </svg>`;
}

function gauge(frac, target, size = 92) {
  // half-circle gauge with a target tick
  const a = (p) => Math.PI * (1 - p), R = 34, cx = 46, cy = 44;
  const pt = (p, r = R) => `${(cx + r * Math.cos(a(p))).toFixed(1)} ${(cy - r * Math.sin(a(p))).toFixed(1)}`;
  return `<svg width="${size}" height="${size * 0.62}" viewBox="0 0 92 56" aria-hidden="true">
    <path d="M${pt(0)} A${R} ${R} 0 0 1 ${pt(1)}" fill="none" stroke="#EFEBE2" stroke-width="9" stroke-linecap="round"/>
    <path d="M${pt(0)} A${R} ${R} 0 0 1 ${pt(frac)}" fill="none" stroke="var(--teal)" stroke-width="9" stroke-linecap="round"/>
    <path d="M${pt(target, R - 9)} L${pt(target, R + 9)}" stroke="var(--ink)" stroke-width="2" stroke-linecap="round"/>
  </svg>`;
}

const fmtRul = (e) => (!e.warm ? "–" : e.rul_capped ? `${Math.round(e.rul)}+` : `${Math.round(e.rul)}`);

/* ---------- 01 Abstract ---------- */
function renderAbstract() {
  const s = state.stats, c = s.status_counts || {}, n = state.engines.length;
  const healthy = c.HEALTHY || 0;
  const avgLeft = s.maintenance ? Math.round(s.unused_life_at_maintenance / s.maintenance) : "–";
  const failCls = s.failures ? "redpen" : "teal";
  $("#hero").innerHTML = `
    <div class="card">${donut(n ? healthy / n : 0)}
      <div><b class="teal">${healthy}<span style="font-size:22px;color:var(--grey)"> / ${n}</span></b>
      <div class="label">engines healthy</div>
      <div class="note">${c.PLAN_MAINTENANCE || 0} plan maintenance · ${c.CRITICAL || 0} critical</div></div></div>
    <div class="card">${icon("shield", 56)}
      <div><b class="${failCls}"><span class="hl">${s.failures}</span></b>
      <div class="label">unplanned failures, live</div>
      <div class="note">${s.failures ? "✗ an engine failed before the twin acted" : "✓ every engine pulled before failure"}</div></div></div>
    <div class="card">${icon("stopwatch", 56)}
      <div><b>${avgLeft}</b>
      <div class="label">avg cycles left at maintenance</div>
      <div class="note">life given up to stay safe</div></div></div>`;
  $("#minor").innerHTML = `
    <span>${icon("wrench", 18)} <strong>${s.maintenance}</strong> maintenance actions</span>
    <span>${icon("throttle", 18)} <strong>${s.auto_derates}</strong> auto-derate commands</span>
    <span>${icon("scope", 18)} <strong>${s.cycles}</strong> fleet cycles simulated</span>
    <span>${icon("log", 18)} <strong>${s.messages.toLocaleString()}</strong> bus messages</span>`;
}

/* ---------- 02 Observation ----------
   Cards are built once per engine and then updated in place, so buttons are never destroyed
   under the cursor (a full re-render every second used to swallow clicks and lose focus). */
const cards = new Map();
const pending = new Set(); // "unit:action" while a command is in flight
const pad2 = (u) => String(u).padStart(2, "0");
const pct = (x) => `${Math.round(x * 100)}%`;

function buildCard(unit) {
  const el = document.createElement("article");
  el.className = "card engine";
  el.dataset.unit = unit;
  el.tabIndex = 0;
  el.innerHTML = `
    <div class="engine-top"><h3>Engine ${pad2(unit)}</h3><span class="tag" data-r="tag"></span></div>
    <div class="engine-body">
      <div><div data-r="art"></div>
        <div class="rul"><b data-r="rul"></b><span data-r="note"></span></div></div>
      <div data-r="tube"></div>
    </div>
    <div class="meta"><span>cycle <strong data-r="cycle"></strong></span>
      <span>throttle <strong data-r="load"></strong></span>
      <span>drift <strong data-r="drift"></strong></span></div>
    <div class="actions">
      <button type="button" data-r="maint" data-action="maintain" data-unit="${unit}">${icon("wrench", 16)} Maintain</button>
      <button type="button" data-r="loadBtn" data-unit="${unit}">${icon("throttle", 16)} <span data-r="loadLbl"></span></button>
    </div>`;
  const refs = {};
  el.querySelectorAll("[data-r]").forEach((n) => (refs[n.dataset.r] = n));
  return { el, refs, cache: {} };
}

function put(card, key, html, asText = false) {
  if (card.cache[key] === html) return;
  card.cache[key] = html;
  if (asText) card.refs[key].textContent = html; else card.refs[key].innerHTML = html;
}

function renderFleet() {
  const fleet = $("#fleet"), cfg = state.config;
  if (selected === null && state.engines.length) selected = state.engines[0].unit;
  const live = new Set(state.engines.map((e) => e.unit));
  for (const [u, c] of cards) if (!live.has(u)) { c.el.remove(); cards.delete(u); }
  state.engines.forEach((e, i) => {
    let c = cards.get(e.unit);
    if (!c) { c = buildCard(e.unit); cards.set(e.unit, c); }
    if (fleet.children[i] !== c.el) fleet.insertBefore(c.el, fleet.children[i] || null);
    const failed = e.status === "FAILED", derated = e.load < 0.99;
    c.el.classList.toggle("sel", e.unit === selected);
    c.el.setAttribute("aria-label", `Engine ${e.unit}, ${LABEL[e.status] || e.status}`);
    if (c.cache.status !== e.status) { c.refs.tag.className = `tag ${e.status}`; c.cache.status = e.status; }
    put(c, "tag", LABEL[e.status] || e.status, true);
    put(c, "art", engineSvg(e.status));
    put(c, "rul", failed ? "0" : fmtRul(e), true);
    c.refs.rul.className = failed ? "redpen" : "teal";
    put(c, "note", `cycles left${e.warm && !failed ? `<br>${pct(cfg.band_level)} band ${Math.round(e.rul_low)}–${Math.round(e.rul_high)}` : ""}`);
    put(c, "tube", tubeSvg(e.unit, failed ? 0 : e.health, e.status));
    put(c, "cycle", String(e.cycle), true);
    put(c, "load", pct(e.load || 1) + (e.operator_hold ? " · manual" : ""), true);
    put(c, "drift", (e.drift || 0).toFixed(2), true);
    const act = derated ? "normal" : "derate";
    c.refs.loadBtn.dataset.action = act;
    put(c, "loadLbl", derated ? "Restore 100%" : `Derate ${pct(cfg.derate_load)}`, true);
    c.refs.loadBtn.disabled = failed || pending.has(`${e.unit}:${act}`);
    c.refs.maint.disabled = pending.has(`${e.unit}:maintain`);
  });
}

/* ---------- 03 Results ---------- */
function renderDetail() {
  const e = state.engines.find((x) => x.unit === selected);
  if (!e) return;
  $("#detailTitle").textContent = `engine ${String(e.unit).padStart(2, "0")} trace`;
  const whatIf = e.warm && e.load > 0.99 ? `<span>what-if at ${pct(e.what_if_load)} throttle <b>${Math.round(e.rul_if_derated)}</b></span>` : "";
  $("#detailFacts").innerHTML = `
    <span class="twin">twin RUL <b>${fmtRul(e)}</b></span>
    <span>simulator truth <b>${Math.round(e.true_rul)}</b></span>
    <span>ridge baseline <b>${e.warm ? Math.round(e.rul_ridge) : "–"}</b></span>
    ${whatIf}`;
  const h = e.history;
  // Early in life the true RUL can be several times the model's horizon; clip it to keep the
  // twin's band readable, and say so under the title instead of hiding it.
  const clip = Math.round(Math.max(state.config.rul_cap, ...h.high.filter(Number.isFinite)) * 1.25);
  const clipped = h.true.some((v) => v !== null && v > clip);
  $("#truthNote").textContent = clipped ? `Simulator truth above ${clip} cycles is drawn at ${clip} so the band stays readable.` : "";
  drawChart($("#rulChart"), h.cycle, [
    { band: [h.low, h.high], color: css("--teal") },
    { ys: h.true.map((v) => (v === null ? null : Math.min(v, clip))), color: css("--ink"), dash: [6, 5], width: 1.5, label: "simulator truth" },
    { ys: h.rul, color: css("--teal"), width: 2.4, label: `twin estimate · ${pct(state.config.band_level)} band` },
  ], { yMin: 0, hLines: [
    [state.config.plan_threshold, css("--yellow"), `plan ≤ ${state.config.plan_threshold}`],
    [state.config.critical_threshold, css("--red"), `critical ≤ ${state.config.critical_threshold}`]] });
  drawChart($("#s4Chart"), h.cycle, [{ ys: h.s4, color: css("--ink"), width: 1.4 }], {});
  drawChart($("#s11Chart"), h.cycle, [{ ys: h.s11, color: css("--teal"), width: 1.4 }], {});
}

const bandLevel = () => (state ? state.config.band_level : 0.9);
// "Calibrated" is a claim, so it is computed: coverage within 5 points of the target band level.
function coverageVerdict(cov) {
  const gap = Math.round((cov - bandLevel()) * 100);
  if (Math.abs(gap) <= 5) return { ok: true, note: gap < 0 ? `${-gap} pts under target, within tolerance` : gap > 0 ? `${gap} pts over target (conservative)` : "on target" };
  return { ok: false, note: gap < 0 ? `${-gap} pts under target: band too narrow` : `${gap} pts over target: band too wide` };
}

function renderStamp() {
  const st = $("#stamp");
  if (!report || !report.accuracy) { st.innerHTML = "TWIN<br>NOT EVALUATED"; st.className = "stamp off"; return; }
  const cov = report.accuracy.band90_coverage, v = coverageVerdict(cov);
  st.className = v.ok ? "stamp" : "stamp off";
  st.innerHTML = v.ok ? `TWIN<br>CALIBRATED ✓<small>${pct(cov)} in ${pct(bandLevel())} band</small>`
                      : `TWIN<br>RECALIBRATE ⚠<small>${pct(cov)} in ${pct(bandLevel())} band</small>`;
}

function renderReport() {
  renderStamp();
  if (!report || !report.accuracy) {
    $("#offlineAcc").innerHTML = `<h3>Offline accuracy</h3><p class="caption">Run <code>python -m turbotwin all</code> to generate the report.</p>`;
    $("#offlinePolicy").innerHTML = "";
    return;
  }
  const a = report.accuracy, p = report.maintenance_policy;
  const maxR = Math.max(a.rmse_ridge, a.rmse_ensemble) * 1.15;
  $("#offlineAcc").innerHTML = `
    <h3>${icon("magnifier", 20)} Offline accuracy · ${a.test_engines} unseen engines</h3>
    <p class="subhead">RMSE, cycles (lower is better)</p>
    <div class="rowbar"><span>Ridge baseline</span><div class="track"><div class="fill" style="width:${(a.rmse_ridge / maxR) * 100}%"></div></div><span class="val">${a.rmse_ridge}</span></div>
    <div class="rowbar"><span><b>MLP ensemble</b></span><div class="track"><div class="fill teal" style="width:${(a.rmse_ensemble / maxR) * 100}%"></div></div><span class="val teal">${a.rmse_ensemble}</span></div>
    <div class="gauge-row">${gauge(a.band90_coverage, bandLevel())}
      <div><b style="font-size:26px">${pct(a.band90_coverage)}</b> of true RUL inside the ${pct(bandLevel())} band
      <div class="caption" style="margin:2px 0 0">tick = ${pct(bandLevel())} target; ${coverageVerdict(a.band90_coverage).note}</div></div></div>`;
  if (!p) { $("#offlinePolicy").innerHTML = ""; return; }
  const rows = [["Run to failure", p.run_to_failure, ""], [`Fixed every ${Math.round(p.fixed_interval_cycles)} cycles`, p.fixed_interval, ""],
    ["Digital twin", p.digital_twin, "teal"]];
  const maxW = Math.max(...rows.map((r) => r[1].mean_unused_life), 1) * 1.1;
  $("#offlinePolicy").innerHTML = `
    <h3>${icon("scales", 20)} Maintenance policy replay · ${p.engines} engines</h3>
    <p class="subhead">Unplanned failures</p>
    ${rows.map(([n, r, cls]) => `<div class="rowbar"><span>${cls ? `<b>${n}</b>` : n}</span>
      <div class="track"><div class="fill ${r.unplanned_failures ? "red" : "teal"}" style="width:${Math.max(r.unplanned_failures ? 2 : 0, (r.unplanned_failures / p.engines) * 100)}%"></div></div>
      <span class="val ${r.unplanned_failures ? "redpen" : "teal"}">${r.unplanned_failures ? "✗ " : "✓ "}${r.unplanned_failures}</span></div>`).join("")}
    <p class="subhead">Useful life thrown away, cycles per engine</p>
    ${rows.map(([n, r, cls]) => `<div class="rowbar"><span>${cls ? `<b>${n}</b>` : n}</span>
      <div class="track"><div class="fill ${cls}" style="width:${(r.mean_unused_life / maxW) * 100}%"></div></div>
      <span class="val ${cls}">${r.mean_unused_life}</span></div>`).join("")}`;
  const cut = Math.round((1 - p.digital_twin.mean_unused_life / p.fixed_interval.mean_unused_life) * 100);
  $("#resultTag").innerHTML = `<b>RESULT:</b> The twin pulled every engine before failure (${p.digital_twin.unplanned_failures} vs ${p.fixed_interval.unplanned_failures} on a fixed schedule) and threw away ${cut}% less useful life (${p.digital_twin.mean_unused_life} vs ${p.fixed_interval.mean_unused_life} cycles).`;
}

/* ---------- 04 Method ---------- */
function renderSteps() {
  const c = state.config;
  const steps = [
    ["scope", "Sense", `Each engine publishes ${c.n_sensors_total} sensors every flight cycle on fleet/+/telemetry; the twin uses the ${c.n_sensors_used} that carry wear.`, "physical → twin"],
    ["gauge", "Estimate", `An ensemble of ${c.n_mlps} MLPs turns a ${c.window}-cycle window into RUL with a ${pct(c.band_level)} band.`, "uncertainty, not a guess"],
    ["scales", "Decide", `Policy reads the band's low end: plan ≤ ${c.plan_threshold}, critical ≤ ${c.critical_threshold}, maintain ≤ ${c.maintain_threshold} cycles.`, "acts early when unsure"],
    ["wrench", "Act", `Commands go back on fleet/+/command: derate to ${pct(c.derate_load)} throttle, or send to the shop.`, "twin → physical"],
  ];
  const key = JSON.stringify(steps);
  if (renderSteps.last === key) return; // only redraw when the config changes
  renderSteps.last = key;
  $("#steps").innerHTML = steps.map(([ic, t, d, why], i) => `<li><div class="card">
    <div class="step-head"><span class="step-n">${i + 1}</span>${icon(ic, 30)}<h3 style="margin:0">${t}</h3></div>
    <p>${d}</p><p class="why">↑ ${why}</p></div></li>`).join("");
}

/* ---------- 05 Controls ---------- */
const MARK = { fail: "✗", warn: "◐", ok: "✓", info: "i" };
function renderEvents() {
  $("#events").innerHTML = state.events.map((ev) =>
    `<li class="k-${ev.kind}"><span class="mark">${MARK[ev.kind] || "·"}</span><time>${ev.t}</time>
      <span class="who">Engine ${String(ev.unit).padStart(2, "0")}</span><span>${ev.text}</span></li>`).join("")
    || `<li><span></span><span></span><span></span><span class="caption" style="margin:0">No entries yet.</span></li>`;
}

/* ---------- canvas chart on graph paper ---------- */
function drawChart(canvas, xs, series, opt) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, hgt = canvas.height / (canvas._dpr || 1);
  canvas._dpr = dpr;
  canvas.width = w * dpr; canvas.height = hgt * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, hgt);
  if (!xs.length) return;
  const pad = { l: 46, r: 14, t: 28, b: 26 };
  const vals = [];
  series.forEach((s) => (s.band ? s.band.flat() : s.ys).forEach((v) => v !== null && isFinite(v) && vals.push(v)));
  let lo = opt.yMin !== undefined ? opt.yMin : Math.min(...vals), hi = Math.max(...vals);
  if (hi - lo < 1e-6) { hi += 1; lo -= 1; }
  const span = hi - lo; if (opt.yMin === undefined) lo -= span * 0.08; hi += span * 0.08;
  const x0 = xs[0], x1 = Math.max(xs[xs.length - 1], x0 + 1);
  const X = (x) => pad.l + ((x - x0) / (x1 - x0)) * (w - pad.l - pad.r);
  const Y = (y) => pad.t + (1 - (y - lo) / (hi - lo)) * (hgt - pad.t - pad.b);

  ctx.font = "12px Arial"; ctx.fillStyle = css("--grey"); ctx.strokeStyle = css("--rule"); ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const v = lo + ((hi - lo) * i) / 4, y = Y(v);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.textAlign = "right"; ctx.fillText(hi - lo >= 20 ? v.toFixed(0) : v.toFixed(1), pad.l - 6, y + 4);
  }
  ctx.textAlign = "center";
  for (let i = 0; i <= 4; i++) { const x = x0 + ((x1 - x0) * i) / 4; ctx.fillText(Math.round(x), X(x), hgt - 7); }
  ctx.strokeStyle = css("--ink"); ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(pad.l, pad.t - 4); ctx.lineTo(pad.l, hgt - pad.b); ctx.lineTo(w - pad.r, hgt - pad.b); ctx.stroke();

  (opt.hLines || []).forEach(([v, c, label]) => {
    if (v < lo || v > hi) return;
    ctx.save(); ctx.strokeStyle = c; ctx.lineWidth = 2; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(pad.l, Y(v)); ctx.lineTo(w - pad.r, Y(v)); ctx.stroke(); ctx.restore();
    ctx.fillStyle = css("--ink"); ctx.textAlign = "right"; ctx.font = "12px Arial";
    ctx.fillText(label, w - pad.r - 4, Y(v) - 5);
  });

  series.forEach((s) => {
    ctx.save();
    if (s.band) {
      const [a, b] = s.band;
      ctx.fillStyle = s.color; ctx.globalAlpha = 0.14; ctx.beginPath();
      xs.forEach((x, i) => (i ? ctx.lineTo(X(x), Y(b[i])) : ctx.moveTo(X(x), Y(b[i]))));
      for (let i = xs.length - 1; i >= 0; i--) ctx.lineTo(X(xs[i]), Y(a[i]));
      ctx.closePath(); ctx.fill();
    } else {
      ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.2; ctx.lineCap = "round"; ctx.lineJoin = "round";
      if (s.dash) ctx.setLineDash(s.dash);
      ctx.beginPath(); let pen = false;
      xs.forEach((x, i) => {
        const v = s.ys[i];
        if (v === null || !isFinite(v)) { pen = false; return; }
        pen ? ctx.lineTo(X(x), Y(v)) : ctx.moveTo(X(x), Y(v)); pen = true;
      });
      ctx.stroke();
    }
    ctx.restore();
  });

  let lx = pad.l;
  series.filter((s) => s.label).forEach((s) => {
    ctx.save(); ctx.strokeStyle = s.color; ctx.lineWidth = 2.4; ctx.lineCap = "round"; if (s.dash) ctx.setLineDash(s.dash);
    ctx.beginPath(); ctx.moveTo(lx, 12); ctx.lineTo(lx + 22, 12); ctx.stroke(); ctx.restore();
    ctx.fillStyle = css("--ink"); ctx.textAlign = "left"; ctx.font = "13px Arial"; ctx.fillText(s.label, lx + 28, 16);
    lx += 44 + ctx.measureText(s.label).width;
  });
}

/* ---------- wiring ---------- */
function syncControls() {
  const c = state.config, sp = $("#speed");
  // follow the server, but never fight a control the user is touching
  if (document.activeElement !== $("#autoDerate")) $("#autoDerate").checked = c.auto_derate;
  if (document.activeElement !== $("#autoMaintain")) $("#autoMaintain").checked = c.auto_maintain;
  sp.min = c.speed_min; sp.max = c.speed_max;
  if (document.activeElement !== sp) sp.value = c.speed;
  $("#speedVal").textContent = Number(sp.value).toFixed(1);
  const vals = { rul_cap: c.rul_cap, band_pct: pct(c.band_level), derate_pct: pct(c.derate_load), maintain_threshold: c.maintain_threshold };
  document.querySelectorAll("[data-cfg]").forEach((n) => { const v = String(vals[n.dataset.cfg]); if (n.textContent !== v) n.textContent = v; });
}

function render() {
  syncControls();
  renderAbstract(); renderFleet(); renderDetail(); renderSteps(); renderEvents();
  if (!configSynced) { configSynced = true; renderReport(); } // band level now known for the stamp
}

function flash(msg) {
  const c = $("#conn");
  c.textContent = msg; c.className = "conn err";
  clearTimeout(flash.t); flash.t = setTimeout(() => { c.textContent = "LIVE"; c.className = "conn live"; }, 2500);
}

async function post(url, body) {
  // returns true on success; the server answers with the new state so the UI updates at once
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await r.json();
    if (!r.ok) { flash(`REJECTED: ${data.error}`); return false; }
    if (data.state) { state = data.state; render(); }
    return true;
  } catch (err) { flash("DISCONNECTED"); return false; }
}

async function poll() {
  try {
    state = await (await fetch("/api/state")).json();
    if ($("#conn").className !== "conn err") { $("#conn").textContent = "LIVE"; $("#conn").className = "conn live"; }
    render();
  } catch (err) {
    $("#conn").textContent = "DISCONNECTED"; $("#conn").className = "conn";
  }
  setTimeout(poll, 1000);
}

async function loadReport() {
  try { report = await (await fetch("/api/report")).json(); } catch (err) { report = null; }
  renderReport();
}

function select(unit) { selected = unit; if (state) render(); }
$("#fleet").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button");
  if (btn) {
    ev.stopPropagation();
    const unit = Number(btn.dataset.unit), action = btn.dataset.action, key = `${unit}:${action}`;
    if (pending.has(key)) return;
    pending.add(key); btn.disabled = true;
    await post("/api/command", { unit, action });
    pending.delete(key);
    if (state) renderFleet();
    return;
  }
  const card = ev.target.closest(".engine");
  if (card) select(Number(card.dataset.unit));
});
$("#fleet").addEventListener("keydown", (ev) => {
  const card = ev.target.closest(".engine");
  if (card && (ev.key === "Enter" || ev.key === " ") && ev.target === card) { ev.preventDefault(); select(Number(card.dataset.unit)); }
});
$("#autoDerate").addEventListener("change", (e) => post("/api/config", { auto_derate: e.target.checked }));
$("#autoMaintain").addEventListener("change", (e) => post("/api/config", { auto_maintain: e.target.checked }));
$("#speed").addEventListener("change", (e) => post("/api/config", { speed: Number(e.target.value) }));
$("#speed").addEventListener("input", (e) => ($("#speedVal").textContent = Number(e.target.value).toFixed(1)));
window.addEventListener("resize", () => state && renderDetail());

/* section tracker: the current section is the last one whose top has passed under the bar.
   At the very bottom of the page the last section wins (it may be too short to reach the bar). */
const links = [...document.querySelectorAll(".tracker a")];
const sections = links.map((l) => document.getElementById(l.dataset.sec));
const BAR = 56; // sticky tracker height + a little air
function updateTracker() {
  let cur = 0;
  sections.forEach((s, i) => { if (s.getBoundingClientRect().top <= BAR + 24) cur = i; });
  if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2) cur = sections.length - 1;
  links.forEach((l, i) => l.classList.toggle("on", i === cur));
}
window.addEventListener("scroll", updateTracker, { passive: true }); // 5 rect reads: cheap enough per event
updateTracker();
// Scroll in code: the native #hash jump raced the smooth scroll and could land on the wrong section.
links.forEach((l, i) => l.addEventListener("click", (ev) => {
  ev.preventDefault();
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: sections[i].getBoundingClientRect().top + window.scrollY - BAR, behavior: reduce ? "auto" : "smooth" });
  history.replaceState(null, "", `#${l.dataset.sec}`);
  links.forEach((x) => x.classList.toggle("on", x === l));
}));

loadReport();
poll();
