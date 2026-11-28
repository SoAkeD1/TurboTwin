"use strict";
const $ = (s) => document.querySelector(s);
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
let state = null;
let selected = null;
let configSynced = false;

const LABEL = { HEALTHY: "Healthy", PLAN_MAINTENANCE: "Plan maintenance", CRITICAL: "Critical",
  FAILED: "Failed", WARMING_UP: "Warming up" };

function healthColor(h) {
  if (h > 0.48) return css("--good");
  if (h > 0.2) return css("--warn");
  return css("--crit");
}

const STATUS_COLOR = { HEALTHY: "--good", PLAN_MAINTENANCE: "--warn", CRITICAL: "--crit", FAILED: "--off", WARMING_UP: "--off" };

function engineSvg(status) {
  const c = css(STATUS_COLOR[status] || "--off");
  return `<svg class="engine-svg" viewBox="0 0 220 54" aria-hidden="true">
    <ellipse cx="34" cy="27" rx="12" ry="24" fill="none" stroke="${c}" stroke-width="2"/>
    <path d="M34 3 H150 L200 15 V39 L150 51 H34" fill="${c}" fill-opacity=".14" stroke="${c}" stroke-width="2"/>
    <line x1="34" y1="27" x2="200" y2="27" stroke="${c}" stroke-opacity=".5"/>
    ${[70, 90, 110, 130].map((x) => `<line x1="${x}" y1="12" x2="${x}" y2="42" stroke="${c}" stroke-opacity=".6"/>`).join("")}
  </svg>`;
}

function fmtRul(e) {
  if (!e.warm) return "–";
  return e.rul_capped ? `${Math.round(e.rul)}+` : `${Math.round(e.rul)}`;
}

function renderKpis() {
  const s = state.stats, c = s.status_counts || {};
  const items = [
    [state.engines.length, "engines online"],
    [c.HEALTHY || 0, "healthy"],
    [c.PLAN_MAINTENANCE || 0, "plan maintenance"],
    [c.CRITICAL || 0, "critical"],
    [s.maintenance, "maintenance actions"],
    [s.auto_derates, "auto-derate commands"],
    [s.failures, "unplanned failures"],
    [s.maintenance ? Math.round(s.unused_life_at_maintenance / s.maintenance) : "–", "avg cycles left at maintenance"],
    [s.cycles, "fleet ticks"],
  ];
  $("#kpis").innerHTML = items.map(([v, l]) => `<div class="kpi"><b>${v}</b><span>${l}</span></div>`).join("");
}

function renderFleet() {
  if (selected === null && state.engines.length) selected = state.engines[0].unit;
  $("#fleet").innerHTML = state.engines.map((e) => {
    const failed = e.status === "FAILED";
    const pct = Math.round((e.health || 0) * 100);
    return `<div class="card ${e.unit === selected ? "sel" : ""}" data-unit="${e.unit}">
      <div class="card-top"><strong>Engine ${e.unit}</strong><span class="pill ${e.status}">${LABEL[e.status] || e.status}</span></div>
      ${engineSvg(e.status)}
      <div class="rul"><b>${failed ? "0" : fmtRul(e)}</b><span>cycles left${e.warm && !failed ? ` · 90% band ${Math.round(e.rul_low)}–${Math.round(e.rul_high)}` : ""}</span></div>
      <div class="bar"><i style="width:${pct}%;background:${healthColor(e.health || 0)}"></i></div>
      <div class="meta"><span>cycle ${e.cycle}</span><span>throttle ${Math.round((e.load || 1) * 100)}%</span><span>drift ${(e.drift || 0).toFixed(2)}</span></div>
      <div class="actions">
        <button data-action="maintain" data-unit="${e.unit}">Maintain</button>
        <button data-action="${e.load < 0.99 ? "normal" : "derate"}" data-unit="${e.unit}" ${failed ? "disabled" : ""}>
          ${e.load < 0.99 ? "Restore 100%" : "Derate to 80%"}</button>
      </div>
    </div>`;
  }).join("");
}

function renderDetail() {
  const e = state.engines.find((x) => x.unit === selected);
  if (!e) return;
  $("#detailTitle").textContent = `Engine ${e.unit}`;
  const whatIf = e.warm && e.load > 0.99 ? `<span>what-if at 80% throttle: <b>${Math.round(e.rul_if_derated)}</b> cycles</span>` : "";
  $("#detailFacts").innerHTML = `
    <span>twin RUL <b>${fmtRul(e)}</b></span>
    <span>simulator truth <b>${Math.round(e.true_rul)}</b></span>
    <span>ridge baseline <b>${e.warm ? Math.round(e.rul_ridge) : "–"}</b></span>
    ${whatIf}`;
  const h = e.history;
  drawChart($("#rulChart"), h.cycle, [
    { band: [h.low, h.high], color: css("--accent") },
    { ys: h.true.map((v) => (v === null ? null : Math.min(v, 200))), color: css("--quiet"), dash: [5, 4], label: "simulator truth" },
    { ys: h.rul, color: css("--accent"), width: 2, label: "twin estimate (90% band)" },
  ], { yMin: 0, hLines: [[state.config.plan_threshold, css("--warn")], [state.config.critical_threshold, css("--crit")]] });
  drawChart($("#s4Chart"), h.cycle, [{ ys: h.s4, color: css("--warn"), width: 1.4 }], {});
  drawChart($("#s11Chart"), h.cycle, [{ ys: h.s11, color: css("--good"), width: 1.4 }], {});
}

function renderEvents() {
  $("#events").innerHTML = state.events.map((ev) =>
    `<li><time>${ev.t}</time><span class="k-${ev.kind}">Engine ${ev.unit}</span><span>${ev.text}</span></li>`).join("")
    || `<li><span>No events yet.</span></li>`;
}

function drawChart(canvas, xs, series, opt) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, hgt = canvas.height / (canvas._dpr || 1);
  canvas._dpr = dpr;
  canvas.width = w * dpr; canvas.height = hgt * dpr;
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, hgt);
  if (!xs.length) return;
  const pad = { l: 48, r: 12, t: 10, b: 24 };
  const vals = [];
  series.forEach((s) => (s.band ? s.band.flat() : s.ys).forEach((v) => v !== null && isFinite(v) && vals.push(v)));
  let lo = opt.yMin !== undefined ? opt.yMin : Math.min(...vals), hi = Math.max(...vals);
  if (hi - lo < 1e-6) { hi += 1; lo -= 1; }
  const span = hi - lo; if (opt.yMin === undefined) lo -= span * 0.08; hi += span * 0.08;
  const x0 = xs[0], x1 = Math.max(xs[xs.length - 1], x0 + 1);
  const X = (x) => pad.l + ((x - x0) / (x1 - x0)) * (w - pad.l - pad.r);
  const Y = (y) => pad.t + (1 - (y - lo) / (hi - lo)) * (hgt - pad.t - pad.b);

  ctx.font = "11px system-ui"; ctx.fillStyle = css("--quiet"); ctx.strokeStyle = css("--line"); ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const v = lo + ((hi - lo) * i) / 4, y = Y(v);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.textAlign = "right"; ctx.fillText(hi - lo >= 20 ? v.toFixed(0) : v.toFixed(1), pad.l - 6, y + 4);
  }
  ctx.textAlign = "center";
  for (let i = 0; i <= 4; i++) { const x = x0 + ((x1 - x0) * i) / 4; ctx.fillText(Math.round(x), X(x), hgt - 6); }
  (opt.hLines || []).forEach(([v, c]) => {
    if (v < lo || v > hi) return;
    ctx.save(); ctx.strokeStyle = c; ctx.setLineDash([2, 4]); ctx.globalAlpha = 0.8;
    ctx.beginPath(); ctx.moveTo(pad.l, Y(v)); ctx.lineTo(w - pad.r, Y(v)); ctx.stroke(); ctx.restore();
  });

  series.forEach((s) => {
    ctx.save();
    if (s.band) {
      const [a, b] = s.band;
      ctx.fillStyle = s.color; ctx.globalAlpha = 0.16; ctx.beginPath();
      xs.forEach((x, i) => (i ? ctx.lineTo(X(x), Y(b[i])) : ctx.moveTo(X(x), Y(b[i]))));
      for (let i = xs.length - 1; i >= 0; i--) ctx.lineTo(X(xs[i]), Y(a[i]));
      ctx.closePath(); ctx.fill();
    } else {
      ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.2; if (s.dash) ctx.setLineDash(s.dash);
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

  const labelled = series.filter((s) => s.label);
  let lx = pad.l + 8;
  labelled.forEach((s) => {
    ctx.save(); ctx.strokeStyle = s.color; ctx.lineWidth = 2; if (s.dash) ctx.setLineDash(s.dash);
    ctx.beginPath(); ctx.moveTo(lx, pad.t + 8); ctx.lineTo(lx + 18, pad.t + 8); ctx.stroke(); ctx.restore();
    ctx.fillStyle = css("--ink"); ctx.textAlign = "left"; ctx.fillText(s.label, lx + 24, pad.t + 12);
    lx += 34 + ctx.measureText(s.label).width;
  });
}

function render() {
  if (!configSynced) {
    $("#autoDerate").checked = state.config.auto_derate;
    $("#autoMaintain").checked = state.config.auto_maintain;
    $("#speed").value = state.config.speed;
    configSynced = true;
  }
  $("#speedVal").textContent = Number($("#speed").value).toFixed(1);
  renderKpis(); renderFleet(); renderDetail(); renderEvents();
}

async function post(url, body) {
  await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

async function poll() {
  try {
    const r = await fetch("/api/state");
    state = await r.json();
    $("#conn").textContent = "live"; $("#conn").className = "conn live";
    render();
  } catch (err) {
    $("#conn").textContent = "disconnected"; $("#conn").className = "conn";
  }
  setTimeout(poll, 1000);
}

$("#fleet").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button");
  if (btn) {
    ev.stopPropagation();
    await post("/api/command", { unit: Number(btn.dataset.unit), action: btn.dataset.action });
    return;
  }
  const card = ev.target.closest(".card");
  if (card) { selected = Number(card.dataset.unit); if (state) render(); }
});
$("#autoDerate").addEventListener("change", (e) => post("/api/config", { auto_derate: e.target.checked }));
$("#autoMaintain").addEventListener("change", (e) => post("/api/config", { auto_maintain: e.target.checked }));
$("#speed").addEventListener("change", (e) => post("/api/config", { speed: Number(e.target.value) }));
$("#speed").addEventListener("input", (e) => ($("#speedVal").textContent = Number(e.target.value).toFixed(1)));
window.addEventListener("resize", () => state && renderDetail());
poll();
