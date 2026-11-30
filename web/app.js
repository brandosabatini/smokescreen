// Smokescreen front-end: vanilla JS, no build step.
const $ = (s) => document.querySelector(s);
const api = (p, body) => fetch(p, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}).then((r) => r.json());

const state = { team: null, map: null, side: "D", category: "Placeable", ability: "", player: "", time: "", patch: "", view: "placement", sel: -1 };
let CAT = null, lastQuery = null;
const backdrops = {};

// colour ramp for heat
const RAMP = [[27, 59, 143], [39, 168, 255], [124, 242, 194], [255, 224, 102], [255, 90, 106]];
function ramp(v) {
  v = Math.max(0, Math.min(1, v)) * (RAMP.length - 1);
  const i = Math.floor(v), f = v - i, a = RAMP[i], b = RAMP[Math.min(i + 1, RAMP.length - 1)];
  return a.map((x, k) => Math.round(x + (b[k] - x) * f));
}
const b64bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const pct = (x) => `${Math.round(x * 100)}%`;
const fmtT = (t) => (t == null ? "?" : t < 0 ? "buy" : `${Math.round(t)}s`);

async function init() {
  CAT = await api("/api/catalogue");
  $("#meta").textContent = `${CAT.n_casts.toLocaleString()} pro utility casts · ${CAT.n_games.toLocaleString()} maps · ${CAT.date_range[0]} → ${CAT.date_range[1]}`;
  $("#team-list").innerHTML = CAT.teams.map((t) => `<option value="${t.name}">${t.maps} maps</option>`).join("");
  $("#map").innerHTML = CAT.maps.map((m) => `<option value="${m.id}">${m.name[0].toUpperCase() + m.name.slice(1)} (${m.games})</option>`).join("");
  $("#patch").innerHTML += CAT.patches.map((p) => `<option>${p}</option>`).join("");
  $("#category").innerHTML = ["Placeable", "Recon", "Smoke", "Flash", "Stall", "Damage", "Ultimate"]
    .map((c) => `<button data-v="${c}" class="${c === state.category ? "on" : ""}">${c}</button>`).join("");

  const c9 = CAT.teams.find((t) => t.name === "Cloud9") || CAT.teams[0];
  state.team = c9.id; $("#team-search").value = c9.name;
  state.map = String(CAT.maps[0].id);
  fillAbilities();

  $("#team-search").addEventListener("change", (e) => {
    const t = CAT.teams.find((t) => t.name.toLowerCase() === e.target.value.toLowerCase());
    state.team = t ? t.id : null; state.player = ""; refresh();
  });
  $("#map").addEventListener("change", (e) => { state.map = e.target.value; refresh(); });
  $("#ability").addEventListener("change", (e) => { state.ability = e.target.value; refresh(); });
  $("#player").addEventListener("change", (e) => { state.player = e.target.value; refresh(); });
  $("#patch").addEventListener("change", (e) => { state.patch = e.target.value; refresh(); });
  seg("#side", "side"); seg("#time", "time"); seg("#view", "view");
  seg("#category", "category", () => { state.ability = ""; fillAbilities(); });
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === b));
    $("#explore").classList.toggle("hidden", b.dataset.tab !== "explore");
    $("#report").classList.toggle("hidden", b.dataset.tab !== "report");
    if (b.dataset.tab === "report") loadReport();
  }));
  $("#print").addEventListener("click", () => window.print());
  $("#map-canvas").addEventListener("click", onMapClick);
  refresh();
}

function seg(sel, key, after) {
  $(sel).addEventListener("click", (e) => {
    if (e.target.tagName !== "BUTTON") return;
    $(sel).querySelectorAll("button").forEach((b) => b.classList.toggle("on", b === e.target));
    state[key] = e.target.dataset.v;
    if (after) after();
    refresh();
  });
}

function fillAbilities() {
  const list = CAT.abilities.filter((a) => a.category === state.category && a.n >= 50).sort((a, b) => b.n - a.n);
  $("#ability").innerHTML = `<option value="">All ${state.category.toLowerCase()} utility</option>` +
    list.map((a) => `<option value="${a.id}">${a.label} (${a.agent})</option>`).join("");
}

function filters() {
  const f = { team: state.team, map: Number(state.map), side: state.side || null, view: state.view };
  if (state.ability) f.abilities = [Number(state.ability)]; else f.category = state.category;
  if (state.player) f.player = state.player;
  if (state.patch) f.patches = [state.patch];
  if (state.time) { const [a, b] = state.time.split(",").map(Number); f.t_min = a; f.t_max = b; }
  return f;
}

async function getBackdrop(m) {
  if (!backdrops[m]) backdrops[m] = await api(`/api/backdrop?map=${m}`);
  return backdrops[m];
}

let seq = 0;
async function refresh() {
  if (!state.team) { $("#summary").innerHTML = `<div class="empty">Pick a team to scout.</div>`; return; }
  const my = ++seq;
  const [q, bd] = await Promise.all([api("/api/query", filters()), getBackdrop(state.map)]);
  if (my !== seq) return;
  lastQuery = q; state.sel = -1;
  draw(q, bd);
  panel(q);
  if (!$("#report").classList.contains("hidden")) loadReport();
}

function paintBackdrop(ctx, bd, W) {
  const n = bd.n, px = b64bytes(bd.data), img = ctx.createImageData(n, n);
  for (let i = 0; i < n * n; i++) {
    const v = px[i];
    img.data[i * 4] = 22 + v * 0.28; img.data[i * 4 + 1] = 28 + v * 0.32; img.data[i * 4 + 2] = 36 + v * 0.38; img.data[i * 4 + 3] = 255;
  }
  const off = document.createElement("canvas"); off.width = off.height = n;
  off.getContext("2d").putImageData(img, 0, 0);
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(off, 0, 0, W, W);
}

function draw(q, bd, canvas = $("#map-canvas"), opts = {}) {
  const ctx = canvas.getContext("2d"), W = canvas.width, S = W / 256;
  ctx.clearRect(0, 0, W, W);
  paintBackdrop(ctx, bd, W);
  if (q && q.heat) {
    // heat layer (blurred)
    const n = q.heat_n, h = new Uint16Array(b64bytes(q.heat).buffer);
    let max = 0; for (const v of h) max = Math.max(max, v);
    const off = document.createElement("canvas"); off.width = off.height = n;
    const octx = off.getContext("2d"), img = octx.createImageData(n, n);
    for (let i = 0; i < n * n; i++) {
      if (!h[i]) continue;
      const v = Math.sqrt(h[i] / max), [r, g, b] = ramp(v);
      img.data.set([r, g, b, Math.round(90 + 165 * v)], i * 4);
    }
    octx.putImageData(img, 0, 0);
    ctx.save(); ctx.filter = "blur(3px)"; ctx.drawImage(off, 0, 0, W, W); ctx.restore();
  }
  if (q && q.dots && state.ability && !opts.noDots) {
    ctx.globalAlpha = 0.5; ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1;
    for (const [cx, cy, qx, qy] of q.dots.slice(0, 600)) {
      ctx.beginPath(); ctx.moveTo(cx * S, cy * S); ctx.lineTo(qx * S, qy * S); ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }
  const spots = opts.spots || (q ? q.hotspots : []);
  spots.forEach((h, i) => {
    const x = h.x * S, y = h.y * S, r = Math.max(10, h.radius_px * S);
    ctx.beginPath(); ctx.arc(x, y, r, 0, 7);
    ctx.lineWidth = i === state.sel ? 3 : 1.6; ctx.strokeStyle = i === state.sel ? "#ffffff" : "rgba(255,255,255,.75)"; ctx.stroke();
    ctx.fillStyle = "#27a8ff"; ctx.beginPath(); ctx.arc(x, y - r, 11, 0, 7); ctx.fill();
    ctx.fillStyle = "#001522"; ctx.font = "bold 12px system-ui"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(String(i + 1), x, y - r);
    ctx.fillStyle = "#fff"; ctx.font = "bold 13px system-ui"; ctx.textBaseline = "top";
    ctx.shadowColor = "#000"; ctx.shadowBlur = 4;
    ctx.fillText(pct(h.rate), x, y + r + 3);
    ctx.shadowBlur = 0;
  });
}

function onMapClick(e) {
  if (!lastQuery) return;
  const rect = e.target.getBoundingClientRect(), S = rect.width / 256;
  const x = (e.clientX - rect.left) / S, y = (e.clientY - rect.top) / S;
  let best = -1, bd = 1e9;
  lastQuery.hotspots.forEach((h, i) => { const d = Math.hypot(h.x - x, h.y - y); if (d < Math.max(8, h.radius_px * 1.3) && d < bd) { bd = d; best = i; } });
  select(best);
}

async function select(i) {
  state.sel = i;
  draw(lastQuery, await getBackdrop(state.map));
  document.querySelectorAll("#hotspots li").forEach((li, k) => li.classList.toggle("sel", k === i));
  if (i >= 0) document.querySelectorAll("#hotspots li")[i].scrollIntoView({ block: "nearest", behavior: "smooth" });
}

function bars(el, rows, total) {
  const max = Math.max(1, ...rows.map((r) => r.n));
  el.innerHTML = rows.map((r) => `<div class="bar"><span>${r.label || r.name}</span><i style="width:${(r.n / max) * 100}%"></i><span>${total ? pct(r.n / total) : r.n}</span></div>`).join("") || `<div class="empty">No data</div>`;
}

function panel(q) {
  const side = { A: "attack", D: "defense", "": "" }[state.side || ""];
  $("#summary").innerHTML = q.error ? `<div class="empty">${q.error}</div>` : `
    <div class="row">
      <div><b>${q.n_casts.toLocaleString()}</b><small>casts</small></div>
      <div><b>${q.rounds_with}/${q.rounds}</b><small>${side} rounds with this utility</small></div>
      <div><b>${q.games}</b><small>maps analysed</small></div>
    </div>`;
  const hs = q.hotspots || [];
  $("#hotspots").innerHTML = hs.map((h, i) => `
    <li data-i="${i}">
      <span class="num">${i + 1}</span>
      <span><b>${h.players.map((p) => p.name).slice(0, 2).join(", ")}</b> · ${h.abilities.map((a) => a.name).join(" / ")}</span>
      <span class="rate">${pct(h.rate)}<small>${h.rounds_with}/${h.rounds} rds</small></span>
      <span class="line2">${h.t_window ? `usually ${fmtT(h.t_window[0])} → ${fmtT(h.t_window[1])}` : ""} · seen on ${h.games} maps · ${h.n_casts} casts</span>
      <span></span>
      <span class="line2" style="grid-column: 2 / span 2">
        <div class="ci" title="95% confidence interval ${pct(h.ci[0])}-${pct(h.ci[1])}"><i style="left:${h.ci[0] * 100}%;width:${(h.ci[1] - h.ci[0]) * 100}%"></i><b style="left:${h.rate * 100}%"></b></div>
      </span>
    </li>`).join("") || `<div class="empty">No repeated spot found (needs 3+ rounds). Widen the filters.</div>`;
  document.querySelectorAll("#hotspots li").forEach((li) => li.addEventListener("click", () => select(Number(li.dataset.i))));
  bars($("#timebars"), q.time_profile || [], q.n_casts);
  bars($("#who"), (q.players || []).slice(0, 6), q.n_casts);
  // player picker follows the current team / map
  if (!state.player) {
    $("#player").innerHTML = `<option value="">All players</option>` + (q.players || []).map((p) => `<option>${p.name}</option>`).join("");
  }
}

async function loadReport() {
  if (!state.team) return;
  const r = await api(`/api/report?team=${encodeURIComponent(state.team)}&map=${state.map}`);
  const bd = await getBackdrop(state.map);
  const mapName = r.map[0].toUpperCase() + r.map.slice(1);
  $("#report-title").innerHTML = `<h2>${r.team} on ${mapName}</h2><p>Automated utility scouting report · patterns used in at least 20% of rounds and 5+ rounds</p>`;
  const body = $("#report-body"); body.innerHTML = "";
  for (const s of r.sides) {
    const wrap = document.createElement("div");
    wrap.innerHTML = `<h3>${s.side === "D" ? "Defense" : "Attack"} · ${s.rounds} rounds analysed</h3>`;
    const row = document.createElement("div"); row.className = "rside";
    const cv = document.createElement("canvas"); cv.width = cv.height = 420;
    const items = document.createElement("div"); items.className = "items";
    items.innerHTML = s.items.map((it, i) => `
      <div class="item"><div class="h">${i + 1}. ${it.headline}</div><div class="e">${it.category} · ${it.evidence}</div><div class="c">${it.counter}</div></div>`).join("")
      || `<div class="empty">No pattern strong enough to report on this side.</div>`;
    row.append(cv, items); wrap.append(row); body.append(wrap);
    state.sel = -1;
    draw(null, bd, cv, { spots: s.items, noDots: true });
  }
}

init();
