// Smokescreen front-end: vanilla JS, no build step.
// Two data sources: the local server (/api/..., full filters) or the static judge demo
// (static/..., precomputed aggregates for a set of teams). Same views either way.
"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (x) => `${Math.round((x || 0) * 100)}%`;
const fmtT = (t) => (t == null ? "?" : t < 0 ? "buy" : `${Math.round(t)}s`);
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : "");
const b64bytes = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

let STATIC = false;
const cache = new Map();
async function getJSON(url, body) {
  const key = url + (body ? JSON.stringify(body) : "");
  if (cache.has(key)) return cache.get(key);
  const p = fetch(url, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {})
    .then((r) => { if (!r.ok) throw new Error(`${r.status} ${url}`); return r.json(); });
  cache.set(key, p);
  p.catch(() => cache.delete(key));
  return p;
}
const slug = (s) => encodeURIComponent(s);
const API = {
  catalogue: () => (STATIC ? getJSON("static/catalogue.json") : getJSON("/api/catalogue")),
  backdrop: (m) => (STATIC ? getJSON(`static/backdrop/${m}.json`) : getJSON(`/api/backdrop?map=${m}`)),
  query: (f) => (STATIC ? getJSON(`static/query/${slug(f.team)}/${f.map}/${f.side}/${f.category}.json`) : getJSON("/api/query", f)),
  operator: (t, m, s) => (STATIC ? getJSON(`static/operator/${slug(t)}/${m}/${s}.json`) : getJSON(`/api/operator?team=${slug(t)}&map=${m}&side=${s}`)),
  tells: (t, m) => (STATIC ? getJSON(`static/tells/${slug(t)}/${m}.json`) : getJSON(`/api/tells?team=${slug(t)}&map=${m}`)),
  drift: (t, m, s) => (STATIC ? getJSON(`static/drift/${slug(t)}/${m}/${s}.json`) : getJSON(`/api/drift?team=${slug(t)}&map=${m}&side=${s}`)),
  report: (t, m, us) => (STATIC ? getJSON(`static/report/${slug(t)}/${m}/${slug(us || "none")}.json`) : getJSON(`/api/report?team=${slug(t)}&map=${m}&us=${slug(us || "")}`)),
};

const state = { tab: "utility", team: null, us: null, map: null, side: "D", category: "Placeable", ability: "", player: "", time: "", patch: "",
  sel: -1, opSide: "D", opLayer: "kills", driftSide: "D", callouts: true };
let CAT = null;

// ------------------------------------------------------------------ colours + map drawing
const RAMP = [[27, 59, 143], [39, 168, 255], [124, 242, 194], [255, 224, 102], [255, 90, 106]];
function ramp(v) {
  v = Math.max(0, Math.min(1, v)) * (RAMP.length - 1);
  const i = Math.floor(v), f = v - i, a = RAMP[i], b = RAMP[Math.min(i + 1, RAMP.length - 1)];
  return a.map((x, k) => Math.round(x + (b[k] - x) * f));
}
const COL = { accent: "#27a8ff", def: "#36c48a", atk: "#ff5a6a", warn: "#ffb547", text: "#e6edf3", mute: "#8b98a5" };

function paintBackdrop(ctx, bd, W) {
  const n = bd.n, px = b64bytes(bd.data), img = ctx.createImageData(n, n);
  for (let i = 0; i < n * n; i++) {
    const v = px[i];
    img.data[i * 4] = 18 + v * 0.26; img.data[i * 4 + 1] = 24 + v * 0.30; img.data[i * 4 + 2] = 32 + v * 0.36; img.data[i * 4 + 3] = 255;
  }
  const off = document.createElement("canvas"); off.width = off.height = n;
  off.getContext("2d").putImageData(img, 0, 0);
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(off, 0, 0, W, W);
}

function heatArray(q) {
  if (q.heat_sparse) {
    const n = q.heat_n, h = new Uint32Array(n * n);
    for (const [i, v] of q.heat_sparse) h[i] = v;
    return h;
  }
  return new Uint16Array(b64bytes(q.heat).buffer);
}

function paintHeat(ctx, q, W) {
  const n = q.heat_n, h = heatArray(q);
  let max = 0; for (const v of h) max = Math.max(max, v);
  if (!max) return;
  const off = document.createElement("canvas"); off.width = off.height = n;
  const octx = off.getContext("2d"), img = octx.createImageData(n, n);
  for (let i = 0; i < n * n; i++) {
    if (!h[i]) continue;
    const v = Math.sqrt(h[i] / max), [r, g, b] = ramp(v);
    img.data.set([r, g, b, Math.round(90 + 165 * v)], i * 4);
  }
  octx.putImageData(img, 0, 0);
  ctx.save(); ctx.filter = `blur(${W / 256}px)`; ctx.drawImage(off, 0, 0, W, W); ctx.restore();
}

function paintCallouts(ctx, bd, W) {
  if (!state.callouts || !bd.callouts) return;
  const S = W / 256;
  ctx.save();
  ctx.font = `${Math.round(W / 85)}px system-ui, sans-serif`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  for (const c of bd.callouts) {
    if (c.px < 0 || c.px > 256 || c.py < 0 || c.py > 256) continue;
    ctx.fillStyle = "rgba(230,237,243,.42)";
    ctx.fillText(c.name, c.px * S, c.py * S);
  }
  ctx.restore();
}

function paintSpots(ctx, spots, W, opts = {}) {
  const S = W / 256;
  spots.forEach((h, i) => {
    const x = h.x * S, y = h.y * S, r = Math.max(W / 70, h.radius_px * S);
    const color = opts.colorOf ? opts.colorOf(h) : COL.accent;
    ctx.beginPath(); ctx.arc(x, y, r, 0, 7);
    ctx.lineWidth = i === opts.sel ? 4 : 2; ctx.strokeStyle = i === opts.sel ? "#fff" : color; ctx.stroke();
    ctx.fillStyle = color; ctx.beginPath(); ctx.arc(x, y - r, W / 60, 0, 7); ctx.fill();
    ctx.fillStyle = "#001522"; ctx.font = `bold ${Math.round(W / 62)}px system-ui`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(opts.badge ? opts.badge(h, i) : String(i + 1), x, y - r);
    ctx.fillStyle = "#fff"; ctx.font = `bold ${Math.round(W / 55)}px system-ui`; ctx.textBaseline = "top";
    ctx.shadowColor = "#000"; ctx.shadowBlur = 5;
    ctx.fillText(opts.label ? opts.label(h) : pct(h.rate), x, y + r + 4);
    ctx.shadowBlur = 0;
  });
}

async function drawMap(canvas, { q = null, spots = [], opts = {} } = {}) {
  const bd = await API.backdrop(state.map);
  const ctx = canvas.getContext("2d"), W = canvas.width;
  ctx.clearRect(0, 0, W, W);
  paintBackdrop(ctx, bd, W);
  if (q && (q.heat || q.heat_sparse)) paintHeat(ctx, q, W);
  paintCallouts(ctx, bd, W);
  paintSpots(ctx, spots, W, opts);
}

function bars(el, rows, total, fmt) {
  const max = Math.max(1, ...rows.map((r) => r.n));
  el.innerHTML = rows.map((r) => `<div class="bar"><span title="${esc(r.label || r.name)}">${esc(r.label || r.name)}</span><i style="width:${(r.n / max) * 100}%"></i><span>${fmt ? fmt(r) : total ? pct(r.n / total) : r.n}</span></div>`).join("") || `<div class="empty">No data</div>`;
}
const ciBar = (rate, ci) => `<div class="ci" title="95% interval ${pct(ci[0])}–${pct(ci[1])}"><i style="left:${ci[0] * 100}%;width:${(ci[1] - ci[0]) * 100}%"></i><b style="left:${rate * 100}%"></b></div>`;
const sideName = (s) => ({ A: "attack", D: "defense" }[s] || "");

// ------------------------------------------------------------------ init + pickers
async function init() {
  // Hosted judge demo (GitHub Pages, or ?static): read precomputed files; otherwise ask the local server.
  STATIC = /github\.io$/.test(location.hostname) || new URLSearchParams(location.search).has("static");
  try { CAT = await API.catalogue(); } catch (e) { if (STATIC) throw e; STATIC = true; CAT = await API.catalogue(); }
  STATIC = STATIC || !!CAT.static;
  document.body.classList.toggle("static", STATIC);
  $("#mode").innerHTML = STATIC
    ? `<b>Judge demo</b> · precomputed from the GRID data for ${CAT.teams.length} teams · <a href="https://github.com/brandosabatini/smokescreen#run-it">run locally for every team + filter</a>`
    : `<b>Local</b> · live queries on the full dataset`;
  $("#meta").textContent = `${CAT.n_casts.toLocaleString()} pro utility casts · ${CAT.n_games.toLocaleString()} maps · ${CAT.date_range[0]} → ${CAT.date_range[1]}`;
  $("#team-list").innerHTML = CAT.teams.map((t) => `<option value="${esc(t.name)}">${t.maps} maps</option>`).join("");
  const usTeams = CAT.teams.filter((t) => /^Cloud9/.test(t.name));
  $("#us").innerHTML = `<option value="">(none)</option>` + usTeams.map((t) => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join("");
  $("#patch").innerHTML += (CAT.patches || []).map((p) => `<option>${esc(p)}</option>`).join("");
  $("#category").innerHTML = ["Placeable", "Recon", "Smoke", "Flash", "Stall"]
    .map((c) => `<button data-v="${c}" class="${c === state.category ? "on" : ""}">${c}</button>`).join("");

  // deep link: #team=..&map=..&tab=..
  const hp = new URLSearchParams(location.hash.slice(1));
  const byName = (n) => CAT.teams.find((t) => t.name.toLowerCase() === String(n).toLowerCase() || t.id === n);
  const first = byName(hp.get("team") || "") || CAT.teams.find((t) => t.name === (CAT.default_team || "Sentinels")) || CAT.teams.find((t) => !/^Cloud9/.test(t.name)) || CAT.teams[0];
  setTeam(first);
  state.us = (usTeams[0] || {}).id || "";
  if (first && /GC|Game Changers/i.test(first.circuit || "") && usTeams[1]) state.us = usTeams[1].id;
  $("#us").value = state.us;
  if (hp.get("map")) state.map = hp.get("map");
  if (hp.get("tab")) state.tab = hp.get("tab");
  fillMaps();
  fillAbilities();

  $("#team-search").addEventListener("change", (e) => { const t = byName(e.target.value); if (t) { setTeam(t); fillMaps(); refresh(); } });
  $("#map").addEventListener("change", (e) => { state.map = e.target.value; refresh(); });
  $("#us").addEventListener("change", (e) => { state.us = e.target.value; refresh(); });
  $("#mirror").addEventListener("click", () => { const t = byName(state.us) || usTeams[0]; if (t) { setTeam(t); fillMaps(); refresh(); } });
  $("#ability").addEventListener("change", (e) => { state.ability = e.target.value; refresh(); });
  $("#player").addEventListener("change", (e) => { state.player = e.target.value; refresh(); });
  $("#patch").addEventListener("change", (e) => { state.patch = e.target.value; refresh(); });
  $("#show-callouts").addEventListener("change", (e) => { state.callouts = e.target.checked; refresh(); });
  seg("#side", "side"); seg("#time", "time");
  seg("#category", "category", () => { state.ability = ""; fillAbilities(); });
  seg("#op-side", "opSide"); seg("#op-layer", "opLayer"); seg("#drift-side", "driftSide");
  $$(".tab").forEach((b) => b.addEventListener("click", () => { state.tab = b.dataset.tab; refresh(); }));
  $("#map-canvas").addEventListener("click", onMapClick);
  $("#print").addEventListener("click", () => window.print());
  $("#copy-dossier").addEventListener("click", async (e) => {
    await navigator.clipboard.writeText($("#dossier").innerText);
    e.target.textContent = "Copied"; setTimeout(() => (e.target.textContent = "Copy as text"), 2000);
  });
  window.addEventListener("hashchange", () => {
    const h = new URLSearchParams(location.hash.slice(1));
    if (h.get("tab") && h.get("tab") !== state.tab) { state.tab = h.get("tab"); refresh(); }
  });
  refresh();
}

function setTeam(t) {
  state.team = t.id; state.player = "";
  $("#team-search").value = t.name;
}

function fillMaps() {
  const t = CAT.teams.find((x) => x.id === state.team);
  const allowed = t && t.map_ids ? new Set(t.map_ids.map(String)) : null;
  const maps = CAT.maps.filter((m) => !allowed || allowed.has(String(m.id)));
  $("#map").innerHTML = maps.map((m) => `<option value="${m.id}">${cap(m.name)}${t && t.map_games ? ` (${t.map_games[m.id] || 0})` : ` (${m.games})`}</option>`).join("");
  if (!maps.some((m) => String(m.id) === String(state.map))) {
    const best = t && t.map_games ? maps.slice().sort((a, b) => (t.map_games[b.id] || 0) - (t.map_games[a.id] || 0))[0] : maps[0];
    state.map = String(best.id);
  }
  $("#map").value = state.map;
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
  const list = (CAT.abilities || []).filter((a) => a.category === state.category && a.n >= 50).sort((a, b) => b.n - a.n);
  $("#ability").innerHTML = `<option value="">All ${state.category.toLowerCase()} utility</option>` +
    list.map((a) => `<option value="${a.id}">${esc(a.label)} (${esc(a.agent)})</option>`).join("");
}

let seq = 0, lastTab = null;
async function refresh() {
  document.body.dataset.ready = "0";
  $$(".tab").forEach((x) => x.classList.toggle("active", x.dataset.tab === state.tab));
  ["utility", "operator", "tells", "drift", "dossier"].forEach((id) => $(`#${id}`).classList.toggle("hidden", id !== state.tab));
  if (state.tab !== lastTab) { $(`#${state.tab}`).scrollTop = 0; lastTab = state.tab; }
  const t = CAT.teams.find((x) => x.id === state.team);
  history.replaceState(null, "", `#team=${encodeURIComponent(t ? t.name : "")}&map=${state.map}&tab=${state.tab}`);
  const my = ++seq;
  try {
    if (state.tab === "utility") await viewUtility(my);
    if (state.tab === "operator") await viewOperator(my);
    if (state.tab === "tells") await viewTells(my);
    if (state.tab === "drift") await viewDrift(my);
    if (state.tab === "dossier") await viewDossier(my);
  } catch (e) {
    console.error(e);
    const el = $(`#${state.tab} .side-panel, #${state.tab}`);
    if (el && my === seq) el.insertAdjacentHTML("afterbegin", `<div class="empty err">Could not load this view (${esc(e.message)}).</div>`);
  }
  document.body.dataset.ready = "1";
}

// ------------------------------------------------------------------ Utility
let lastQuery = null;
function filters() {
  const f = { team: state.team, map: Number(state.map), side: state.side, view: "placement", category: state.category };
  if (!STATIC) {
    if (state.ability) { f.abilities = [Number(state.ability)]; delete f.category; }
    if (state.player) f.player = state.player;
    if (state.patch) f.patches = [state.patch];
    if (state.time) { const [a, b] = state.time.split(",").map(Number); f.t_min = a; f.t_max = b; }
  }
  return f;
}

async function viewUtility(my) {
  const q = await API.query(filters());
  if (my !== seq) return;
  lastQuery = q; state.sel = -1;
  await drawMap($("#map-canvas"), { q, spots: q.hotspots || [] });
  $("#summary").innerHTML = q.error ? `<div class="empty">${esc(q.error)}</div>` : !q.rounds ? `<div class="empty">No rounds match these filters (for example, this team played no maps on that patch).</div>` : `
    <div class="row">
      <div><b>${q.rounds_with}/${q.rounds}</b><small>${sideName(state.side)} rounds with ${state.category.toLowerCase()} utility</small></div>
      <div><b>${q.games}</b><small>maps analysed</small></div>
      <div><b>${q.n_casts.toLocaleString()}</b><small>casts</small></div>
    </div>`;
  const hs = q.hotspots || [];
  $("#hotspots").innerHTML = hs.map((h, i) => `
    <li data-i="${i}">
      <span class="num">${i + 1}</span>
      <span><b>${esc(h.where || "")}</b> · ${h.abilities.map((a) => esc(a.name)).join(" / ")}<br><small>${h.players.map((p) => esc(p.name)).slice(0, 2).join(", ")}</small></span>
      <span class="rate">${pct(h.rate)}<small>${h.rounds_with}/${h.rounds} rds</small></span>
      <span class="line2">${timing(h.t_window)} · ${h.games} maps · ${h.n_casts} casts</span>
      <span class="line2 wide">${ciBar(h.rate, h.ci)}</span>
    </li>`).join("") || `<div class="empty">No repeated spot (needs 3+ rounds). Try another side or utility type.</div>`;
  $$("#hotspots li").forEach((li) => li.addEventListener("click", () => select(Number(li.dataset.i))));
  bars($("#timebars"), q.time_profile || [], q.n_casts);
  bars($("#who"), (q.players || []).slice(0, 6), q.n_casts);
  if (!state.ability && !STATIC) {   // offer the abilities this team actually used here
    $("#ability").innerHTML = `<option value="">All ${state.category.toLowerCase()} utility</option>` +
      (q.abilities || []).map((a) => `<option value="${a.id}">${esc(a.name)} (${esc(a.agent)}, ${a.n})</option>`).join("");
  }
  if (!state.player && !STATIC) {
    $("#player").innerHTML = `<option value="">All players</option>` + (q.players || []).map((p) => `<option>${esc(p.name)}</option>`).join("");
  }
}

function timing(w) {
  if (!w) return "";
  if (w[1] < 0) return "set up in the buy phase";
  if (w[0] < 0) return `buy phase → ${fmtT(w[1])}`;
  return `usually ${fmtT(w[0])} → ${fmtT(w[1])}`;
}

function onMapClick(e) {
  if (!lastQuery) return;
  const rect = e.target.getBoundingClientRect(), S = rect.width / 256;
  const x = (e.clientX - rect.left) / S, y = (e.clientY - rect.top) / S;
  let best = -1, bd = 1e9;
  (lastQuery.hotspots || []).forEach((h, i) => { const d = Math.hypot(h.x - x, h.y - y); if (d < Math.max(8, h.radius_px * 1.3) && d < bd) { bd = d; best = i; } });
  select(best);
}

async function select(i) {
  state.sel = i;
  await drawMap($("#map-canvas"), { q: lastQuery, spots: lastQuery.hotspots || [], opts: { sel: i } });
  $$("#hotspots li").forEach((li, k) => li.classList.toggle("sel", k === i));
  if (i >= 0) $$("#hotspots li")[i].scrollIntoView({ block: "nearest", behavior: "smooth" });
}

// ------------------------------------------------------------------ Operator
async function viewOperator(my) {
  const p = await API.operator(state.team, state.map, state.opSide);
  if (my !== seq) return;
  const spots = state.opLayer === "kills" ? p.kill_spots || [] : p.death_spots || [];
  const color = state.opLayer === "kills" ? COL.warn : COL.atk;
  await drawMap($("#op-canvas"), { spots, opts: { colorOf: () => color,
    label: (h) => { const best = Object.entries(h.time_share || {}).sort((a, b) => b[1] - a[1])[0]; return `${pct(h.rate)} · ${best ? pct(best[1]) + " " + best[0] : ""}`; } } });
  $("#op-summary").innerHTML = p.error ? `<div class="empty">${esc(p.error)}</div>` : `
    <div class="row">
      <div><b>${p.op_rounds}/${p.rounds}</b><small>${sideName(state.opSide)} rounds with an Operator (${pct(p.op_rate)})</small></div>
      <div><b>${pct(p.first_kill_rate)}</b><small>Operator rounds it opens with the first kill</small></div>
      <div><b>${pct(p.early_share)}</b><small>of its kills in the first 20s</small></div>
    </div>${ciBar(p.op_rate || 0, p.op_ci || [0, 0])}`;
  $("#op-insights").innerHTML = (p.insights || []).map((s) => `<p>${esc(s)}</p>`).join("");
  $("#op-spots-title").textContent = state.opLayer === "kills" ? "Where its kills happen" : "Where the Operator player dies";
  $("#op-spots").innerHTML = spots.map((h, i) => `
    <li><span class="num" style="background:${color}">${i + 1}</span>
      <span><b>${esc(h.where)}</b><br><small>${h.players.map((x) => esc(x.name)).join(", ")} · ${h.n} ${state.opLayer}</small></span>
      <span class="rate">${pct(h.rate)}<small>${h.rounds_with}/${h.rounds} Op rds</small></span>
      <span class="line2 wide">${(h.time_bins || []).filter((b) => b.n).map((b) => `${b.label}: ${pct(b.n / Math.max(1, h.n))}`).join(" · ")}</span>
    </li>`).join("") || `<div class="empty">No repeated spot (needs 3+ Operator rounds).</div>`;
  bars($("#op-time"), state.opLayer === "kills" ? p.kill_time_bins || [] : p.death_time_bins || [], state.opLayer === "kills" ? p.kills_total : p.deaths_total);
  bars($("#op-who"), (p.players || []).map((x) => ({ name: x.name, n: x.rounds })), p.op_rounds);
}

// ------------------------------------------------------------------ Tells
async function viewTells(my) {
  $("#tells-headline").innerHTML = `<span class="loading">Training the cross-validated site model for this team and map…</span>`;
  const t = await API.tells(state.team, state.map);
  if (my !== seq) return;
  $("#tells-headline").innerHTML = t.error ? `<div class="empty">${esc(t.error)}</div>` : esc(t.headline);
  drawCurve(t.curve || []);
  $("#curve-note").textContent = t.curve ? `Each point: an L2 logistic model (league knowledge from ${(t.curve[0] || {}).league_rounds || 0} other-team rounds + this team's own habits) trained without the map it predicts. Dashed: always guessing their most common site. n = ${t.n_rounds} attack rounds with a plant on ${t.n_games} maps.` : "";
  bars($("#site-split"), (t.site_split || []).map((s) => ({ name: `Site ${s.site}`, n: s.n })), t.n_rounds);
  $("#tell-list").innerHTML = (t.tells || []).map((x) => `
    <li><span class="site s${esc(x.site)}">${esc(x.site)}</span>
      <span><b>${esc(x.feature)}</b> <small>by ${esc(x.who)}, ~${fmtT(x.t_median)}</small><br>
      <small>→ site ${esc(x.site)} in <b>${x.k}/${x.n}</b> rounds (${pct(x.rate)}, CI ${pct(x.ci[0])}–${pct(x.ci[1])}) vs ${pct(x.base)} base</small></span></li>`).join("")
    || `<div class="empty">No single tell clears the base rate with confidence.</div>`;
  $("#recent").innerHTML = (t.recent || []).slice().reverse().map((r) => {
    const pred = r.pred ? Object.entries(r.pred).sort((a, b) => b[1] - a[1]) : [];
    const ok = pred.length && pred[0][0] === r.site;
    return `<div class="rr ${ok ? "ok" : "miss"}">
      <div class="rr-h"><span>${esc(r.date)} · round ${r.round}</span><span>planted <b class="site s${esc(r.site)}">${esc(r.site)}</b> ${ok ? "✓" : "✗"}</span></div>
      <div class="probs">${pred.map(([s, v]) => `<div><span>${esc(s)}</span><i style="width:${v * 100}%"></i><em>${pct(v)}</em></div>`).join("")}</div>
      <div class="rr-c">${(r.casts || []).filter((c) => c.t < 15).slice(0, 4).map((c) => `${fmtT(c.t)} ${esc(c.what)}`).join("<br>") || "<i>no utility before 15s</i>"}</div>
    </div>`;
  }).join("");
}

function drawCurve(curve) {
  const svg = $("#curve"), W = 560, H = 260, L = 44, B = 34, T = 14, R = 30;
  if (!curve.length) { svg.innerHTML = ""; return; }
  const x = (i) => L + (i * (W - L - R)) / Math.max(1, curve.length - 1), y = (v) => T + (1 - v) * (H - T - B);
  const pts = curve.map((c, i) => `${x(i)},${y(c.accuracy)}`).join(" ");
  const band = curve.map((c, i) => `${x(i)},${y(c.ci[1])}`).join(" ") + " " + curve.slice().reverse().map((c, i) => `${x(curve.length - 1 - i)},${y(c.ci[0])}`).join(" ");
  const grid = [0, 0.25, 0.5, 0.75, 1].map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="grid"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v * 100}%</text>`).join("");
  svg.innerHTML = `${grid}
    <polygon points="${band}" class="band"/>
    <polyline points="${curve.map((c, i) => `${x(i)},${y(c.baseline)}`).join(" ")}" class="base"/>
    <polyline points="${pts}" class="acc"/>
    ${curve.map((c, i) => `<circle cx="${x(i)}" cy="${y(c.accuracy)}" r="4.5" class="dot"><title>${c.label}: ${pct(c.accuracy)} (CI ${pct(c.ci[0])}-${pct(c.ci[1])}), baseline ${pct(c.baseline)}, n=${c.n}</title></circle>
      <text x="${x(i)}" y="${H - 12}" text-anchor="middle">${c.label}</text>
      <text x="${x(i)}" y="${y(c.accuracy) - 10}" text-anchor="middle" class="v">${pct(c.accuracy)}</text>`).join("")}`;
}

// ------------------------------------------------------------------ Drift
async function viewDrift(my) {
  const d = await API.drift(state.team, state.map, state.driftSide);
  if (my !== seq) return;
  $("#drift-headline").innerHTML = d.error ? esc(d.error)
    : `Last <b>${d.recent_maps}</b> maps (since ${esc(d.since)}, ${d.rounds_recent} ${sideName(d.side)} rounds) vs the <b>${d.earlier_maps}</b> before (${d.rounds_earlier} rounds): <b>${(d.alerts || []).length}</b> alerts.`;
  const all = [...(d.alerts || []), ...(d.stable || [])];
  await drawMap($("#drift-canvas"), { spots: all, opts: {
    colorOf: (h) => (h.kind === "NEW" ? COL.def : h.kind === "DROPPED" ? COL.atk : COL.mute),
    badge: (h) => (h.kind === "NEW" ? "+" : h.kind === "DROPPED" ? "−" : "="),
    label: (h) => (h.kind === "STABLE" ? "" : `${pct(h.rate_earlier)} → ${pct(h.rate_recent)}`) } });
  const row = (a) => `<div class="alert ${a.kind.toLowerCase()}"><span class="kind">${a.kind}</span>
    <span><b>${esc(a.ability)}</b> at <b>${esc(a.where)}</b> <small>(${esc(a.player)}, ${esc(a.category)})</small><br>
    <small>${a.k_earlier}/${a.n_earlier} rounds before (${pct(a.rate_earlier)}) → ${a.k_recent}/${a.n_recent} recently (${pct(a.rate_recent)}) · p=${a.p < 0.001 ? "<0.001" : a.p.toFixed(3)}</small></span></div>`;
  $("#alerts").innerHTML = (d.alerts || []).map(row).join("") || `<div class="empty">No significant change: the season data still describes them.</div>`;
  $("#stable").innerHTML = (d.stable || []).map(row).join("") || `<div class="empty">—</div>`;
  $("#agents").innerHTML = (d.agents || []).map((a) => `<div class="agent ${a.changed ? "changed" : ""}"><b>${esc(a.player)}</b> ${a.earlier ? esc(cap(a.earlier)) : "new"} → ${esc(cap(a.recent))}</div>`).join("");
}

// ------------------------------------------------------------------ Dossier
async function viewDossier(my) {
  const r = await API.report(state.team, state.map, state.us === state.team ? "" : state.us);  // self-scout: no "answers"
  if (my !== seq) return;
  const bd = await API.backdrop(state.map);
  $("#report-title").innerHTML = `<h2>${esc(r.team)} on ${esc(cap(r.map))}</h2><p>Smokescreen dossier${r.us ? ` for ${esc(r.us)}` : ""} · every claim with its rounds, maps and 95% interval · generated ${new Date().toISOString().slice(0, 10)}</p>`;
  const body = $("#report-body"); body.innerHTML = "";
  const sec = (html) => { const d = document.createElement("div"); d.className = "rsec"; d.innerHTML = html; body.append(d); return d; };
  if (r.tells && !r.tells.error) sec(`<h3>Site read</h3><div class="item"><div class="h">${esc(r.tells.headline)}</div>
    ${(r.tells.tells || []).slice(0, 3).map((x) => `<div class="e">• ${esc(x.feature)} → ${esc(x.site)} in ${x.k}/${x.n} rounds (base ${pct(x.base)})</div>`).join("")}</div>`);
  const alerts = [...((r.drift || {}).alerts || []).map((a) => ({ ...a, side: "D" })),
    ...((r.drift_attack || {}).alerts || []).map((a) => ({ ...a, side: "A" }))].sort((a, b) => a.p - b.p);
  if (alerts.length) sec(`<h3>Changed in their last ${r.drift.recent_maps} maps</h3>${alerts.slice(0, 4).map((a) => `<div class="item warn"><div class="h">${a.kind} on ${sideName(a.side)}: ${esc(a.ability)} at ${esc(a.where)}</div><div class="e">${a.k_earlier}/${a.n_earlier} rounds before → ${a.k_recent}/${a.n_recent} recently (p=${a.p < 0.001 ? "<0.001" : a.p.toFixed(3)})</div></div>`).join("")}`);
  for (const s of r.sides) {
    const wrap = sec(`<h3>${s.side === "D" ? "Defense" : "Attack"} utility · ${s.rounds} rounds analysed</h3>`);
    const row = document.createElement("div"); row.className = "rside";
    const cv = document.createElement("canvas"); cv.width = cv.height = 840;
    const items = document.createElement("div"); items.className = "items";
    items.innerHTML = s.items.map((it, i) => `
      <div class="item"><div class="h">${i + 1}. ${esc(it.headline)}</div><div class="e">${esc(it.category)} · ${esc(it.evidence)}</div>
      <div class="c">${esc(it.counter)}</div>${(it.answers || []).length ? `<div class="a">${esc(r.us || "Us")}: ${it.answers.map(esc).join(" · ")}</div>` : ""}</div>`).join("")
      || `<div class="empty">No pattern strong enough to report on this side (needs 20%+ of rounds and 5+ rounds).</div>`;
    row.append(cv, items); wrap.append(row);
    const ctx = cv.getContext("2d");
    paintBackdrop(ctx, bd, cv.width); paintCallouts(ctx, bd, cv.width); paintSpots(ctx, s.items, cv.width);
  }
  for (const [key, label] of [["operator", "defense"], ["operator_attack", "attack"]]) {
    const p = r[key];
    if (p && p.op_rounds) sec(`<h3>Operator · ${label}</h3><div class="item">${(p.insights || []).map((x) => `<div class="h">${esc(x)}</div>`).join("")}
      ${(p.answers || []).length ? `<div class="a">${esc(r.us || "Us")}: ${p.answers.map(esc).join(" · ")}</div>` : ""}</div>`);
  }
}

init();
