"use strict";
/* cc-retrospect "command": keyboard-first bento dashboard. Vanilla, offline. */
let D = JSON.parse(document.getElementById("data").textContent);
const meta = document.querySelector('meta[name="retrospect-token"]');
const PH = "{" + "{TOKEN}" + "}";
const TOKEN = meta && meta.content && meta.content !== PH ? meta.content : "";
const $ = (s, r) => (r || document).querySelector(s);
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = v => (typeof v === "number" && isFinite(v) ? v : null);
const UNK = "Unknown";
const HN = { claude: "Claude Code", codex: "Codex" };

/* ---------- formatting ----------
   Precision rule: hours always show one decimal (a total and its parts add up on screen); USD whole; tokens compact. */
const fH = v => (num(v) == null ? UNK : Math.abs(v) < 1e-9 ? "0 h" : Math.abs(v) < 0.05 ? "<0.1 h" : v.toFixed(1) + " h"); // 0 and tiny values never print as "0.0 h"
const fD = v => (num(v) == null ? UNK : "$" + Math.round(v).toLocaleString("en-US"));
const fT = v => {
  if (num(v) == null) return UNK;
  const a = Math.abs(v);
  if (a >= 1e6) return (a >= 1e7 ? Math.round(v / 1e6) : (v / 1e6).toFixed(1)) + "M";
  if (a >= 1e3) return (a >= 1e4 ? Math.round(v / 1e3) : (v / 1e3).toFixed(1)) + "k";
  return String(Math.round(v));
};
const fN = v => (num(v) == null ? UNK : Math.round(v).toLocaleString("en-US"));
const FM = { hours: fH, tokens: fT, usd: fD, actions: fN };
const fx = (k, v) => (FM[k] || fN)(v);
const H1 = fH;

/* ---------- state ---------- */
let sortKey = "hours", sortDir = -1, filter = "", busy = false;
const RISK = { none: 0, low: 1, medium: 2, high: 3 };
const ST = { proposed: "Ready", applied: "Applied", reverted: "Previously undone", failed: "Failed", manual: "Manual", conflict: "Conflict" };
const EV = { measured: ["measured", "Measured from logs"], estimate: ["estimate", "Estimated by model"], unverified: ["unverified", "Unverified guess"] };
const EVK = c => (EV[c.evidence] ? c.evidence : "unverified");
const canUndo = c => c.status === "applied" && c.undoable === true && !!TOKEN;
const canApply = c => !!TOKEN && (c.status === "proposed" || c.status === "reverted");
const sv = (c, k) => num(c.saving && c.saving[{ hours: "hours", tokens: "tokens", usd: "usd", actions: "actions" }[k]]);
const sumSv = k => (D.changes.some(c => sv(c, k) != null) ? D.changes.reduce((a, c) => a + (sv(c, k) || 0), 0) : null); // null = no fix has a number
const store = { get: k => { try { return localStorage.getItem(k) } catch (e) { return null } }, set: (k, v) => { try { localStorage.setItem(k, v) } catch (e) { /* private mode */ } } };

/* Negligible saving: hours < 0.05, tokens < 1000, usd < 0.01 (unknown stays unknown). If every fix is negligible the report is "quiet". */
const neg = c => { const h = sv(c, "hours"), t = sv(c, "tokens"), u = sv(c, "usd"); return h != null && h < 0.05 && !(t >= 1e3) && !(u >= 0.01); };
const quiet = () => D.changes.length > 0 && D.changes.every(neg);
if (quiet()) { sortKey = "risk"; sortDir = 1; }

/* ---------- tiles ---------- */
function tileSaving() {
  const m = D.metrics.hours || {}, tot = sumSv("hours");
  const diff = num(m.before) != null && num(m.after) != null ? m.before - m.after : null;
  const ok = diff != null && tot != null && Math.abs(diff - tot) < 0.05;
  const done = D.changes.filter(c => c.status === "applied");
  const doneH = tot == null ? null : done.reduce((a, c) => a + (sv(c, "hours") || 0), 0), waitH = tot == null ? null : tot - doneH;
  const rank = D.changes.filter(c => sv(c, "hours")).sort((a, b) => sv(b, "hours") - sv(a, "hours"));
  const segs = rank.map(c => `<i class="seg s-${esc(c.status)}" style="flex:${sv(c, "hours")}" title="${esc(c.label)}: ${esc(fH(sv(c, "hours")))} (${esc(ST[c.status] || c.status)})"></i>`).join("");
  const evH = { measured: 0, estimate: 0, unverified: 0 };
  D.changes.forEach(c => (evH[EVK(c)] += sv(c, "hours") || 0));
  const evTxt = Object.keys(evH).filter(k => evH[k] > 0).map(k => `<span class="ev e-${k}" title="${esc(EV[k][1])}"><b></b>${esc(fH(evH[k]))} ${k}</span>`).join("");
  const q = quiet();
  const mets = ["tokens", "usd", "actions"].map(k => {
    const mm = D.metrics[k] || {}, s = sumSv(k);
    return `<div class="mini"><span class="lbl">${{ tokens: "Tokens", usd: "Money", actions: "Calls" }[k]}</span><b class="mono">${esc(q ? "None" : fx(k, s))}</b><span class="mono dim">${esc(fx(k, mm.before))} &rarr; ${esc(fx(k, mm.after))}</span></div>`;
  }).join("");
  const nxt = next();
  return `<section class="tile t-saving" id="s-saving" aria-labelledby="h-saving">
  <h2 id="h-saving">Estimated saving <button class="link" data-act="method" type="button">how derived</button></h2>
  <div class="verdict"><div class="big mono">${q ? "None" : esc(fH(tot))}<small>${q ? " measurable" : " est. possible"}</small></div>
  <p class="vtxt">${q ? `No big waste found in this window. ${nxt ? `${D.changes.filter(c => c.status === "proposed").length} setup fixes are ready to review.` : "Setup fixes are already applied."}` : nxt ? `<b>${esc(nxt.label)}</b> first: est. ${esc(fH(sv(nxt, "hours")))} possible.` : `All recommended fixes are in place.${doneH > 0.05 ? ` Projected: about ${esc(fH(doneH))} of agent time (estimate). The next report shows whether the waste actually dropped.` : ""}`}</p></div>
  <div class="meter"${q ? " hidden" : ""} role="img" aria-label="Estimated saving by fix: ${esc(fH(doneH))} applied (projected), ${esc(fH(waitH))} waiting">${segs}</div>
  <div class="eq mono"${q ? " hidden" : ""}><span><i class="sw applied"></i>${esc(fH(doneH))} applied (projected)</span> + <span><i class="sw wait"></i>${esc(fH(waitH))} waiting</span>
   <span class="${ok ? "okc" : tot == null ? "dim" : "bad"}">${ok ? `= ${esc(H1(tot))} = ${esc(H1(m.before))} &minus; ${esc(H1(m.after))}` : (tot == null ? "Savings Unknown" : `Totals disagree: fixes sum ${esc(H1(tot))}, before&minus;after ${esc(diff == null ? UNK : H1(diff))}`)}</span></div>
  <div class="evs">${evTxt || `<span class="dim">Evidence ${UNK}</span>`}</div>
  <div class="mets">${mets}</div>
  <div class="cta">${nxt ? `<button class="primary" type="button" data-apply="${esc(nxt.id)}"${canApply(nxt) ? "" : " disabled"}>Apply ${esc(nxt.label)}<kbd>${neg(nxt) ? "Setup" : esc(fH(sv(nxt, "hours")))}</kbd></button>` : ""}</div>
  </section>`;
}

function next() {
  const l = D.changes.filter(c => c.status === "proposed" && sv(c, "hours") != null);
  if (quiet()) return l.sort((a, b) => (RISK[a.risk] ?? 9) - (RISK[b.risk] ?? 9) || String(a.label).localeCompare(String(b.label)))[0] || null;
  return l.sort((a, b) => sv(b, "hours") - sv(a, "hours"))[0] || null;
}

function sortVal(c) {
  if (sortKey === "risk") return RISK[c.risk] == null ? null : RISK[c.risk];
  return sv(c, sortKey);
}
function rows() {
  const q = filter.trim().toLowerCase();
  const list = D.changes.filter(c => !q || [c.label, c.mechanism, c.status, c.risk, c.evidence, (c.harness || []).join(" ")].join(" ").toLowerCase().includes(q));
  return list.sort((a, b) => {
    const x = sortVal(a), y = sortVal(b);
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return (x - y) * sortDir || String(a.label).localeCompare(String(b.label));
  });
}
function rowHtml(c) {
  const ev = EV[EVK(c)];
  let act;
  if (canUndo(c)) act = `<button class="btn" type="button" data-undo="${esc(c.id)}" aria-label="Undo ${esc(c.label)}">Undo</button>`;
  else if (canApply(c)) act = `<button class="btn go" type="button" data-apply="${esc(c.id)}" aria-label="Apply ${esc(c.label)}">${"Apply"}</button>`;
  else if (c.status === "applied") act = `<span class="dim sm">${TOKEN ? "" : ""}</span>`;
  else act = `<span class="dim sm">${esc(ST[c.status] || c.status)}</span>`;
  const note = c.status === "proposed" ? "" : `<span class="st st-${esc(c.status)}">${esc(ST[c.status] || c.status)}</span>`;
  const why = ["failed", "manual", "conflict"].includes(c.status) && c.reason ? `<span class="why">${esc(c.reason)}${c.blocking && c.blocking.length ? " (undo first: " + esc(c.blocking.join(", ")) + ")" : ""}</span>` : "";
  return `<li class="row" data-id="${esc(c.id)}">
  <div class="nm"><b>${esc(c.label)}</b>${note}${why}<span class="sub mono">${esc(c.mechanism || "")} &middot; ${esc((c.harness || []).map(x => HN[x] || x).join(" + "))}</span>${c.why ? `<span class="wy" title="${esc(c.why)}">${esc(c.why)}</span>` : ""}</div>
  <span class="rk r-${esc(c.risk)}" title="Risk: ${esc(c.risk || UNK)}"><i></i>${esc(c.risk || UNK)}</span>
  <span class="ev e-${EVK(c)}" title="${esc(ev[1])}"><b></b>${esc(ev[0])}</span>
  <span class="n mono" data-l="h">${neg(c) ? "Setup" : esc(fH(sv(c, "hours")))}</span>
  <span class="n mono" data-l="tok">${neg(c) ? "&ndash;" : esc(fT(sv(c, "tokens")))}</span>
  <span class="n mono" data-l="$">${neg(c) ? "&ndash;" : esc(fD(sv(c, "usd")))}</span>
  <span class="ac">${act}</span></li>`;
}
function tileFixes() {
  const th = [["hours", "Hours"], ["tokens", "Tokens"], ["usd", "$"], ["risk", "Risk"]].map(([k, l]) =>
    `<button class="sortb${sortKey === k ? " on" : ""}" type="button" data-sort="${k}" aria-label="Sort by ${l}"${sortKey === k ? ` aria-pressed="true"` : ""}>${l}${sortKey === k ? (sortDir < 0 ? " &darr;" : " &uarr;") : ""}</button>`).join("");
  const wait = D.changes.filter(c => c.status === "proposed"), anyU = D.changes.some(canUndo);
  return `<section class="tile t-fixes" id="s-fixes" aria-labelledby="h-fixes">
  <h2 id="h-fixes">Ranked fixes <span class="dim mono">${D.changes.length}</span>
   <label class="flt"><span class="vh">Filter fixes</span><input id="flt" type="text" placeholder="filter  /" value="${esc(filter)}" autocomplete="off"></label></h2>
  <div class="sorts" role="group" aria-label="Sort fixes"><span class="dim sm">sort</span>${th}</div>
  <ul class="rows" id="rows">${rows().map(rowHtml).join("") || `<li class="empty dim">No fix matches the filter.</li>`}</ul>
  <div class="foot"><button class="btn" type="button" data-all="1"${TOKEN && wait.length ? "" : " disabled"}>Apply all ready (${wait.length})</button>
  <button class="btn" type="button" data-undoall="1"${anyU ? "" : " disabled"}>Undo all</button></div></section>`;
}

function tileSplit() {
  const hs = D.harnesses || [];
  const a = hs.find(h => h.id === "claude") || {}, b = hs.find(h => h.id === "codex") || {};
  const r = (l, k, f) => {
    const x = num(a[k]), y = num(b[k]), t = (x || 0) + (y || 0);
    const bar = x != null && y != null && t > 0 ? `<div class="duo"><i class="cl" style="flex:${x}"></i><i class="cx" style="flex:${y}"></i></div>` : `<div class="duo"><i class="un" style="flex:1"></i></div>`;
    return `<div class="srow"><div class="mono sv"><b class="c-cl">${esc(f(x))}</b><span class="dim">${l}</span><b class="c-cx">${esc(f(y))}</b></div>${bar}</div>`;
  };
  return `<section class="tile t-split" id="s-split" aria-labelledby="h-split"><h2 id="h-split">Claude Code vs Codex</h2>
  <div class="who"><span class="c-cl">&#9632; Claude Code</span><span class="c-cx">Codex &#9632;</span></div>
  ${r("calls", "calls", fN)}${r("hours", "est_hours", fH)}${r("spend", "est_usd", fD)}</section>`;
}

function tileHeat() {
  const hs = D.harnesses || [];
  const strip = h => {
    const d = h.daily || [], mx = Math.max(1, ...d.map(x => num(x.est_hours) || 0));
    return `<div class="hrow"><span class="dim sm">${esc(h.id)}</span><div class="heat">${d.map(x => {
      const v = num(x.est_hours);
      return `<i class="cell" style="--v:${v == null ? 0 : (0.12 + 0.88 * v / mx).toFixed(2)}" title="${esc(x.date)}: ${esc(fH(v))}, ${esc(fN(x.calls))} calls"></i>`;
    }).join("")}</div></div>`;
  };
  const w = D.window || {};
  return `<section class="tile t-heat" id="s-activity" aria-labelledby="h-heat"><h2 id="h-heat">30-day activity <span class="dim mono">hours/day</span></h2>
  ${hs.map(strip).join("") || `<p class="dim">${UNK}</p>`}
  <div class="axis mono dim"><span>${esc((w.from || "").slice(5))}</span><span class="lg">less<i style="--v:.12"></i><i style="--v:.4"></i><i style="--v:.7"></i><i style="--v:1"></i>more</span><span>${esc((w.to || "").slice(5))}</span></div></section>`;
}

function tileParity() {
  const p = D.parity || {};
  const yn = (l, v) => `<li class="${v === true ? "same" : v === false ? "diff" : "unk"}"><span>${l}</span><b class="mono">${v === true ? "in sync" : v === false ? "differs" : UNK}</b></li>`;
  const chips = (l, arr) => `<div class="chips"><span class="dim sm">${l}</span>${Array.isArray(arr) && arr.length ? arr.map(s => `<code>${esc(s)}</code>`).join("") : `<span class="dim sm">${Array.isArray(arr) ? "none" : UNK}</span>`}</div>`;
  return `<section class="tile t-parity" id="s-parity" aria-labelledby="h-par"><h2 id="h-par">Setup parity</h2>
  <ul class="checks">${yn("Rules", p.rules_same)}${yn("Hooks", p.hooks_same)}${yn("MCP", p.mcp_same)}</ul>
  ${chips("Skills only in Claude Code", p.skills_only_claude)}${chips("Skills only in Codex", p.skills_only_codex)}</section>`;
}

function tileContext() {
  const c = D.context || {}, b = num(c.claude_base_tokens), u = num(c.claude_user_tokens), ax = num(c.codex_agents_md_bytes);
  const tot = (b || 0) + (u || 0);
  return `<section class="tile t-ctx" id="s-context" aria-labelledby="h-ctx"><h2 id="h-ctx">Startup context</h2>
  <div class="cl1"><span class="c-cl">Claude Code</span><b class="mono">${b == null && u == null ? UNK : esc(fT(tot)) + " tokens"}</b></div>
  <div class="duo ctxbar"><i class="b1" style="flex:${b || 0}" title="base ${esc(fT(b))}"></i><i class="b2" style="flex:${u || 0}" title="user ${esc(fT(u))}"></i></div>
  <div class="dim sm mono">base ${esc(fT(b))} + user ${esc(fT(u))}</div>
  <div class="cl1"><span class="c-cx">Codex AGENTS.md</span><b class="mono">${ax == null ? UNK : esc((ax / 1000).toFixed(0)) + " KB"}</b></div>
  <div class="dim sm">Bytes, not tokens: not comparable to the Claude Code figure.</div></section>`;
}

/* ---------- render ---------- */
const SECTIONS = [["s-saving", "Saving"], ["s-fixes", "Ranked fixes"], ["s-split", "Claude Code vs Codex"], ["s-activity", "Activity"], ["s-parity", "Setup parity"], ["s-context", "Startup context"]];
function render() {
  const keep = document.activeElement && document.activeElement.id === "flt" ? [document.activeElement.selectionStart] : null;
  $("#grid").innerHTML = tileSaving() + tileFixes() + tileSplit() + tileHeat() + tileParity() + tileContext();
  const w = D.window || {};
  $("#win").textContent = `${w.from || UNK} to ${w.to || UNK}`;
  $("#ro").hidden = !!TOKEN;
  const f = $("#flt");
  if (f) f.oninput = () => { filter = f.value; renderRows(); };
  if (keep) { f.focus(); f.setSelectionRange(keep[0], keep[0]); }
  themeBtn();
}
function renderRows() {
  $("#rows").innerHTML = rows().map(rowHtml).join("") || `<li class="empty dim">No fix matches the filter.</li>`;
}
function themeBtn() { const d = document.documentElement.dataset.theme === "dark"; $("#theme").textContent = d ? "Light" : "Dark"; }
function toggleTheme() { const r = document.documentElement, t = r.dataset.theme === "dark" ? "light" : "dark"; r.dataset.theme = t; store.set("ccr-theme", t); themeBtn(); }

/* ---------- actions ---------- */
function toast(kind, msg) {
  const t = document.createElement("div");
  t.className = "toast " + kind; t.textContent = msg;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), 5200);
}
async function post(url, body) {
  if (busy) return;
  busy = true; document.body.classList.add("busy");
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Retrospect-Token": TOKEN }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (j.report && j.report.metrics) { D = j.report; render(); }
    $("#toasts").replaceChildren(); // one result message at a time
    const res = j.results || [], bad = res.filter(x => !x.ok);
    if (bad.length) bad.slice(0, 3).forEach(b => toast("err", `${b.id}: ${b.status || "failed"}${b.reason ? " - " + String(b.reason).slice(0, 90) : ""}${b.blocking && b.blocking.length ? " (undo first: " + b.blocking.join(", ") + ")" : ""}`));
    else if (!r.ok) throw new Error("HTTP " + r.status);
    else { const n = res.length - bad.length; toast("ok", url === "/api/apply" ? `Applied ${n} ${n === 1 ? "change" : "changes"}` : `Undone ${n} ${n === 1 ? "change" : "changes"}`); }
  } catch (e) { toast("err", "Request failed: " + (e && e.message ? e.message : "network error")); }
  busy = false; document.body.classList.remove("busy");
}
const apply = ids => post("/api/apply", { ids });
const undo = id => post("/api/undo", { id });
const undoAll = () => post("/api/undo-all", {});
const applyAllReady = () => { const ids = D.changes.filter(c => c.status === "proposed").map(c => c.id); if (ids.length) apply(ids); };
const jump = id => { const e = document.getElementById(id); if (e) { e.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); e.classList.add("flash"); setTimeout(() => e.classList.remove("flash"), 900); } };

function showMethod() {
  const m = D.method || {};
  const keys = Object.keys(m);
  $("#mbox").innerHTML = `<h2>How the numbers are derived</h2><dl>${keys.map(k => `<dt class="mono">${esc(k)}</dt><dd>${esc(m[k])}</dd>`).join("") || `<dd>${UNK}</dd>`}</dl>
  <p class="dim sm">Saving = sum of per-fix estimates = before &minus; after. Evidence per fix: measured, estimate or unverified.</p><button class="btn" type="button" data-close="meth">Close</button>`;
  $("#meth").showModal();
}

/* ---------- command palette ---------- */
let items = [], sel = 0;
function commands() {
  const out = [];
  D.changes.forEach(c => {
    if (c.status === "applied" || canUndo(c)) out.push({ t: "undo " + c.label, h: canUndo(c) ? "" : "not undoable", on: canUndo(c), run: () => undo(c.id) });
    if (c.status !== "applied" && ["proposed", "reverted", "failed", "manual", "conflict"].includes(c.status)) out.push({ t: "apply " + c.label, h: canApply(c) ? fH(sv(c, "hours")) : (TOKEN ? ST[c.status] : "read-only"), on: canApply(c), run: () => apply([c.id]) });
  });
  out.push({ t: "undo all", h: "", on: D.changes.some(canUndo), run: undoAll });
  out.push({ t: "toggle theme", h: "", on: true, run: toggleTheme });
  out.push({ t: "how numbers are derived", h: "", on: true, run: showMethod });
  SECTIONS.forEach(([id, l]) => out.push({ t: "jump to " + l, h: "", on: true, run: () => jump(id) }));
  return out;
}
function score(q, s) { // subsequence match; consecutive and early hits score higher
  q = q.toLowerCase(); s = s.toLowerCase();
  let i = 0, sc = 0, run = 0;
  for (let k = 0; k < s.length && i < q.length; k++) {
    if (s[k] === q[i]) { i++; run++; sc += 1 + run * 2 - (k > 12 ? 1 : 0); } else run = 0;
  }
  return i === q.length ? sc : -1;
}
function palRender() {
  const q = $("#pq").value.trim();
  items = commands().map(c => ({ c, s: q ? score(q, c.t) : 0 })).filter(x => x.s >= 0).sort((a, b) => b.s - a.s || (b.c.on - a.c.on)).map(x => x.c);
  sel = Math.min(sel, Math.max(0, items.length - 1));
  $("#pl").innerHTML = items.map((c, i) => `<li role="option" id="po${i}" data-i="${i}" aria-selected="${i === sel}" class="${i === sel ? "sel" : ""}${c.on ? "" : " off"}"><span>${esc(c.t)}</span><span class="dim mono sm">${esc(c.h)}</span></li>`).join("") || `<li class="off"><span>No command matches</span></li>`;
  const s = $("#po" + sel); if (s) s.scrollIntoView({ block: "nearest" });
}
function palOpen() { const d = $("#pal"); if (!d.open) d.showModal(); $("#pq").value = ""; sel = 0; palRender(); $("#pq").focus(); }
function palRun(i) {
  const c = items[i]; if (!c) return;
  if (!c.on) { toast("err", TOKEN ? "Not available right now" : "Read-only: open through the cc-retrospect local server to apply"); return; }
  $("#pal").close(); c.run();
}

/* ---------- events ---------- */
document.addEventListener("click", e => {
  const t = e.target;
  const a = t.closest("[data-apply]"); if (a) return apply([a.dataset.apply]);
  const u = t.closest("[data-undo]"); if (u) return undo(u.dataset.undo);
  if (t.closest("[data-all]")) return applyAllReady();
  if (t.closest("[data-undoall]")) return undoAll();
  const s = t.closest("[data-sort]");
  if (s) { const k = s.dataset.sort; if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k === "risk" ? 1 : -1; } return render(); }
  if (t.closest("[data-act=method]")) return showMethod();
  const cl = t.closest("[data-close]"); if (cl) return $("#" + cl.dataset.close).close();
  if (t.closest("#kbar")) return palOpen();
  if (t.closest("#theme")) return toggleTheme();
  const li = t.closest("#pl li[data-i]"); if (li) return palRun(+li.dataset.i);
  if (t.tagName === "DIALOG") t.close(); // backdrop click
});
document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); const d = $("#pal"); return d.open ? d.close() : palOpen(); }
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
  if (e.key === "/" && !typing && !document.querySelector("dialog[open]")) { e.preventDefault(); const f = $("#flt"); if (f) { f.focus(); f.select(); } return; }
  if (e.key === "Escape" && document.activeElement && document.activeElement.id === "flt") { filter = ""; document.activeElement.value = ""; renderRows(); document.activeElement.blur(); return; }
  if ($("#pal").open) {
    if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(items.length - 1, sel + 1); palRender(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(0, sel - 1); palRender(); }
    else if (e.key === "Enter") { e.preventDefault(); palRun(sel); }
  }
});
$("#pq").addEventListener("input", () => { sel = 0; palRender(); });
$("#pl").addEventListener("mousemove", e => { const li = e.target.closest("li[data-i]"); if (li && +li.dataset.i !== sel) { sel = +li.dataset.i; palRender(); } });
$("#kbd").textContent = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent) ? "⌘ K" : "Ctrl K";
render();
