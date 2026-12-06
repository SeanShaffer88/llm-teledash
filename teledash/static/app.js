/* llm-teledash dashboard: polls /api/metrics and renders live charts. */
"use strict";

const WINDOW_SECONDS = 60;
const MAX_POINTS = 240;
const PALETTE = ["#58a6ff", "#3fb950", "#d29922", "#f778ba", "#a371f7", "#39c5cf", "#ff7b72", "#79c0ff"];

const history = new Map(); // endpoint -> [{t, tps, latency, util, online}]

function colorFor(name) {
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return PALETTE[h % PALETTE.length];
}

function pushPoint(name, s) {
  if (!history.has(name)) history.set(name, []);
  const pts = history.get(name);
  pts.push({ t: s.generated_at || Date.now() / 1000, tps: s.tokens_per_sec, latency: s.latency_ms, util: s.context_utilization, online: s.online });
  if (pts.length > MAX_POINTS) pts.shift();
}

function fmt(n, digits = 1) {
  if (!isFinite(n)) return "--";
  return Number(n).toFixed(digits);
}

function renderCards(data) {
  const el = document.getElementById("cards");
  el.innerHTML = "";
  for (const [name, s] of Object.entries(data.endpoints)) {
    const card = document.createElement("div");
    card.className = "card";
    const pct = fmt(s.context_utilization * 100, 1);
    card.innerHTML = `
      <h3>${name} <span class="dot ${s.online ? "online" : "offline"}" title="${s.online ? "online" : s.error}"></span></h3>
      <dl>
        <dt>throughput</dt><dd>${fmt(s.tokens_per_sec)} tok/s (avg ${fmt(s.tokens_per_sec_avg)})</dd>
        <dt>latency</dt><dd>${fmt(s.latency_ms, 0)} ms (p95 ${fmt(s.latency_ms_p95, 0)})</dd>
        <dt>context</dt><dd>${s.context_used} / ${s.context_size} (${pct}%)</dd>
      </dl>`;
    el.appendChild(card);
  }
  if (Object.keys(data.endpoints).length === 0) {
    el.innerHTML = "<div class='card'>No endpoints reporting yet&hellip;</div>";
  }
}

function setupCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth || 600;
  canvas.width = w * dpr;
  canvas.height = 220 * dpr;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w, h: 220 };
}

function drawLineChart(canvasId, metric, yLabel) {
  const canvas = document.getElementById(canvasId);
  const { ctx, w, h } = setupCanvas(canvas);
  const pad = { l: 44, r: 10, t: 10, b: 20 };
  const iw = w - pad.l - pad.r, ih = h - pad.t - pad.b;

  let maxV = 1;
  for (const pts of history.values()) for (const p of pts) maxV = Math.max(maxV, p[metric] || 0);

  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = "#2d333b";
  ctx.fillStyle = "#8b949e";
  ctx.font = "11px sans-serif";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + ih - (ih * i) / 4;
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    ctx.fillText(fmt((maxV * i) / 4, maxV >= 100 ? 0 : 1), 4, y + 3);
  }
  ctx.fillText(yLabel, pad.l, pad.t - 2 + 8);

  const names = [...history.keys()];
  const allPts = names.flatMap((n) => history.get(n));
  if (allPts.length === 0) return;
  const tMin = Math.min(...allPts.map((p) => p.t));
  const tMax = Math.max(...allPts.map((p) => p.t), tMin + 1);
  const x = (t) => pad.l + ((t - tMin) / (tMax - tMin)) * iw;
  const y = (v) => pad.t + ih - (v / maxV) * ih;

  for (const name of names) {
    const pts = history.get(name);
    ctx.strokeStyle = colorFor(name);
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    pts.forEach((p, i) => {
      const px = x(p.t), py = y(p[metric] || 0);
      if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    });
    ctx.stroke();
  }

  let lx = pad.l;
  for (const name of names) {
    ctx.fillStyle = colorFor(name);
    ctx.fillRect(lx, h - 14, 8, 8);
    ctx.fillText(name, lx + 12, h - 6);
    lx += 12 + ctx.measureText(name).width + 16;
  }
}

function drawBarChart(canvasId) {
  const canvas = document.getElementById(canvasId);
  const { ctx, w, h } = setupCanvas(canvas);
  const pad = { l: 44, r: 40, t: 10, b: 20 };
  const names = [...history.keys()];
  ctx.clearRect(0, 0, w, h);
  if (names.length === 0) return;
  const rowH = Math.min(34, (h - pad.t - pad.b) / names.length);
  ctx.font = "12px sans-serif";
  names.forEach((name, i) => {
    const pts = history.get(name);
    const last = pts[pts.length - 1];
    const util = last ? last.util : 0;
    const y = pad.t + i * rowH;
    const bw = w - pad.l - pad.r;
    ctx.fillStyle = "#2d333b";
    ctx.fillRect(pad.l, y + 4, bw, rowH - 12);
    ctx.fillStyle = util > 0.9 ? "#f85149" : util > 0.7 ? "#d29922" : colorFor(name);
    ctx.fillRect(pad.l, y + 4, bw * util, rowH - 12);
    ctx.fillStyle = "#e6edf3";
    ctx.fillText(name, 4, y + rowH / 2 + 4);
    ctx.fillText(fmt(util * 100, 1) + "%", pad.l + bw + 6, y + rowH / 2 + 4);
  });
}

async function poll() {
  const status = document.getElementById("status");
  try {
    const resp = await fetch(`/api/metrics?window=${WINDOW_SECONDS}`);
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const data = await resp.json();
    document.getElementById("window").textContent = WINDOW_SECONDS;
    for (const [name, s] of Object.entries(data.endpoints)) pushPoint(name, { ...s, generated_at: data.generated_at });
    renderCards(data);
    status.textContent = "live";
    status.className = "pill online";
  } catch (err) {
    status.textContent = "offline";
    status.className = "pill offline";
  }
  drawLineChart("chart-tps", "tps", "tok/s");
  drawBarChart("chart-context");
  drawLineChart("chart-latency", "latency", "ms");
  document.getElementById("clock").textContent = new Date().toLocaleTimeString();
}

poll();
setInterval(poll, 1000);
