"use strict";
/* cc-retrospect "cards": guided one-decision-at-a-time review. Vanilla, offline. */
const $ = s => document.querySelector(s);
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const meta = document.querySelector('meta[name="retrospect-token"]');
const PH = "{" + "{TOKEN}" + "}"; const TOKEN = meta && meta.content && meta.content !== PH ? meta.content : "";
let D = JSON.parse(document.getElementById("data").textContent);
const S = { view: "hero", i: 0, pick: {}, busy: false };
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const wide = () => matchMedia("(min-width: 960px)").matches;

/* ---------- formatting: unknown is "Unknown", never 0 or NaN ---------- */
const ok = v => typeof v === "number" && isFinite(v);
// Precision rule: hours always show one decimal, so a total and its parts always add up on screen.
const hnum = v => Math.abs(v) < 1e-9 ? "0" : Math.abs(v) < 0.05 ? "<0.1" : v.toFixed(1);
const fh = v => ok(v) ? hnum(v) + " h" : "Unknown";
const fu = v => ok(v) ? "$" + Math.round(v).toLocaleString("en") : "Unknown";
const fn = v => ok(v) ? Math.round(v).toLocaleString("en") : "Unknown";
const ft = v => {
  if (!ok(v)) return "Unknown";
  if (v >= 1e6) return (v / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
  if (v >= 1e3) return (v >= 1e5 ? String(Math.round(v / 1e3)) : (v / 1e3).toFixed(1).replace(/\.0$/, "")) + "k";
  return String(Math.round(v));
};
const fd = iso => { const d = new Date(iso + "T00:00:00Z"); return isNaN(d) ? esc(iso) : d.toLocaleDateString("en", { month: "short", day: "numeric", timeZone: "UTC" }); };
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : "Unknown";
const HN = { claude: "Claude Code", codex: "Codex" };
const hname = id => HN[id] || cap(id);
const sum = a => a.reduce((x, y) => x + y, 0);

/* ---------- derived model (one source of every number on screen) ---------- */
const hrs = c => (c.saving && ok(c.saving.hours)) ? c.saving.hours : 0;
/* Negligible saving: hours < 0.05, tokens < 1000, usd < 0.01 (unknown stays unknown). If every fix is negligible the report is "quiet". */
const neg = c => { const s = c.saving || {}; return ok(s.hours) && s.hours < 0.05 && !(s.tokens >= 1e3) && !(s.usd >= 0.01); };
const RN = { none: 0, low: 1, medium: 2, high: 3 };
const byRisk = (a, b) => (RN[a.risk] ?? 9) - (RN[b.risk] ?? 9) || String(a.label).localeCompare(String(b.label));
const hv = c => (c.saving && ok(c.saving.hours)) ? c.saving.hours : null; // null stays "Unknown" on screen
function model() {
  const ch = D.changes || [];
  const review = ch.filter(c => c.status === "proposed" || c.status === "reverted").sort((a, b) => (D.changes.length && D.changes.every(neg)) ? byRisk(a, b) : (hrs(b) - hrs(a) || byRisk(a, b)));
  const done = ch.filter(c => c.status === "applied");
  const stuck = ch.filter(c => ["failed", "manual", "conflict"].includes(c.status));
  const total = sum(ch.map(hrs)), applied = sum(done.map(hrs));
  const mh = D.metrics && D.metrics.hours;
  const diff = mh && ok(mh.before) && ok(mh.after) ? mh.before - mh.after : null;
  return { ch, review, done, stuck, quiet: ch.length > 0 && ch.every(neg), total, applied, mh, mismatch: ch.length && ch.some(c => ok(c.saving && c.saving.hours)) && diff != null && Math.abs(diff - total) > 0.05 ? diff : null };
}
let M = model();
const canUndo = c => c.status === "applied" && c.undoable === true && !!TOKEN;
const picked = () => M.review.filter(c => S.pick[c.id] === "apply");
function split() { const u = !M.ch.some(c => ok(c.saving && c.saving.hours)); return u ? { t: "Unknown", a: "Unknown", w: "Unknown" } : { t: fh(M.total), a: fh(M.applied), w: fh(M.total - M.applied) }; }

/* ---------- small components ---------- */
const EV = { measured: "Measured", estimate: "Estimate", unverified: "Unverified" };
const badge = e => `<span class="ev ev-${esc(EV[e] ? e : "unknown")}" title="Evidence level: ${esc(EV[e] ? e : "unknown")}. Open More for how numbers are derived."><i aria-hidden="true"></i>${esc(EV[e] || "Unknown")}</span>`;
const RK = { none: "No risk", low: "Low risk", medium: "Medium risk", high: "High risk" };
const risk = r => `<span class="risk r-${esc(RK[r] ? r : "unknown")}"><i aria-hidden="true"></i>${esc(RK[r] || "Risk unknown")}</span>`;

function spark(c) {
  const fs = (D.findings || []).filter(f => (c.finding_ids || []).includes(f.id) && Array.isArray(f.daily));
  if (!fs.length) return `<p class="nospark">No trend data</p>`;
  const by = {};
  fs.forEach(f => f.daily.forEach(p => { if (ok(p.value)) by[p.date] = (by[p.date] || 0) + p.value; }));
  const days = Object.keys(by).sort(), v = days.map(d => by[d]);
  if (v.length < 2) return `<p class="nospark">No trend data</p>`;
  const W = 300, H = 56, mx = Math.max(...v) || 1;
  const pts = v.map((y, k) => [(k / (v.length - 1)) * W, H - 4 - (y / mx) * (H - 12)]);
  const line = pts.map((p, k) => (k ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join("");
  const last = pts[pts.length - 1];
  return `<figure class="spark"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(fs[0].label)} daily trend over ${v.length} days"><path class="sa" d="${line}L${W} ${H}L0 ${H}Z"/><path class="sl" d="${line}" vector-effect="non-scaling-stroke"/></svg><span class="sdot" style="left:100%;top:${(last[1] / H * 100).toFixed(1)}%"></span>
  <figcaption><span>${esc(fs.map(f => f.label).join(" + "))}</span><span>${fd(days[0])} to ${fd(days[days.length - 1])}</span></figcaption></figure>`;
}

/* ---------- hero ---------- */
function hero() {
  const sp = split(), n = M.review.length, top = M.review[0];
  const pct = M.total > 0 ? Math.min(100, M.applied / M.total * 100) : 0;
  const verdict = M.quiet
    ? `No big waste found in this window. ${n ? `${n} setup fix${n === 1 ? " is" : "es are"} ready to review.` : "Setup fixes are already applied."}`
    : top
    ? `${esc(top.label)} first${hv(top) == null || neg(top) ? "" : `: est. ${esc(fh(hv(top)))} possible`}`
    : M.done.length ? `All recommended fixes are in place. Projected: about ${esc(sp.a)} (estimate, not yet re-measured)` : "No fixes to review right now";
  const m = D.metrics || {}, mt = m.tokens || {}, mu = m.usd || {};
  const chip = (a, label) => `<li><b>${esc(a)}</b> ${esc(label)}</li>`;
  const possT = ok(mt.before) && ok(mt.after) ? ft(mt.before - mt.after) : "Unknown";
  const possU = ok(mu.before) && ok(mu.after) ? fu(mu.before - mu.after) : "Unknown";
  $("#hero").innerHTML = `
  <div class="ringbox"><svg class="ring" viewBox="0 0 120 120" role="img" aria-label="${esc(sp.a)} projected of ${esc(sp.t)} possible (estimate)">
    <defs><linearGradient id="rg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="var(--g1)"/><stop offset="1" stop-color="var(--g2)"/></linearGradient></defs>
    <circle class="rt" cx="60" cy="60" r="52" pathLength="100"/><circle class="rp" id="rp" cx="60" cy="60" r="52" pathLength="100" stroke-dasharray="100" stroke-dashoffset="${reduce ? 100 - pct : 100}" data-pct="${pct}"/></svg>
    <div class="ringc"><span class="rn">${M.quiet ? `<small>None</small>` : sp.a === "Unknown" ? `<small>Unknown</small>` : esc(sp.a.replace(" h", "")) + "<small>h</small>"}</span><span class="rl">${M.quiet ? "measurable" : "projected"}</span></div></div>
  <div class="herotxt">
    <p class="kicker">${M.quiet ? "Nothing measurable to fix yet" : `of ${esc(sp.t)} possible`}</p>
    <h1>${verdict}</h1>
    ${M.quiet ? "" : `<p class="sum"><b>${esc(sp.t)}</b> possible = <b>${esc(sp.a)}</b> applied (projected) + <b>${esc(sp.w)}</b> waiting</p>`}
    ${M.mismatch != null ? `<p class="warn">Metrics say ${esc(fh(M.mismatch))}, but fixes add up to ${esc(fh(M.total))}.</p>` : ""}
    <ul class="chips">${M.quiet ? "" : chip(possT, "tokens possible") + chip(possU, "possible")}${m.hours && ok(m.hours.before) ? chip(fh(m.hours.before), "agent time in window") : ""}</ul>
    <button class="cta" type="button" data-act="review"${n ? "" : " disabled"}>${n ? `Review ${n} fix${n === 1 ? "" : "es"}` : "Nothing to review"}<span aria-hidden="true">›</span></button>
  </div>`;
  if (!reduce) requestAnimationFrame(() => requestAnimationFrame(() => { const r = $("#rp"); if (r) r.setAttribute("stroke-dashoffset", 100 - pct); }));
}

/* ---------- card stack ---------- */
function card(c, k, n) {
  const s = c.saving || {}, tg = c.targets || [], hs = [].concat(c.harness || []);
  return `<article class="card" data-k="${k}" data-id="${esc(c.id)}" aria-label="Fix ${k + 1} of ${n}: ${esc(c.label)}">
  <div class="ctop"><span class="rank">${k + 1} of ${n}</span>${badge(c.evidence)}${risk(c.risk)}${c.status === "reverted" ? `<span class="tag">Previously undone</span>` : ""}</div>
  <div class="cmain"><div class="cnum"><div class="big">${neg(c) ? "Setup" : ok(s.hours) ? esc(hnum(s.hours)) + "<small>h</small>" : "Unknown"}</div>
    <p class="subs">${neg(c) ? "No measured saving" : `est. possible &middot; ${esc(ft(s.tokens))} tokens &middot; ${esc(fu(s.usd))} &middot; ${esc(fn(s.actions))} calls`}</p></div>
  <div class="cbody"><h2>${esc(c.label)}</h2>${c.why ? `<p class="wy">${esc(c.why)}</p>` : ""}
    <dl class="what"><div><dt>Changes</dt><dd>${esc(cap(c.mechanism))} for ${esc(hs.map(hname).join(" + ") || "Unknown")}</dd></div>
    <div><dt>Where</dt><dd>${tg.length ? tg.map(t => `<code>${esc(t)}</code>`).join("") : "Unknown"}</dd></div></dl>
    ${spark(c)}</div></div>
  <div class="acts"><button type="button" class="btn skip" data-pick="skip" aria-pressed="${S.pick[c.id] === "skip"}">Skip</button>
  <button type="button" class="btn apply" data-pick="apply" aria-pressed="${S.pick[c.id] === "apply"}">Apply</button></div></article>`;
}
function stack() {
  const n = M.review.length;
  $("#stack").innerHTML = M.review.map((c, k) => card(c, k, n)).join("") +
    `<article class="card endcard" data-k="${n}" aria-label="All reviewed"><div class="endin"><div class="big">${n ? "Done" : "Clear"}</div><p class="endp" id="endp"></p>
    <button type="button" class="btn apply" data-act="confirm" id="endgo">Apply</button></div></article>`;
  const dots = $("#dots");
  dots.innerHTML = `<button type="button" class="ghost back" data-act="hero" aria-label="Back to summary">&lsaquo; Summary</button><span class="dl">` +
    M.review.map((c, k) => `<button type="button" class="dot" data-go="${k}" aria-label="Fix ${k + 1}: ${esc(c.label)}"></button>`).join("") + `</span><span class="ctr" id="ctr"></span>`;
  $("#stepnav").innerHTML = `<button type="button" class="ghost" data-act="prev">&lsaquo; Back</button><span class="kh">Keys: &larr; &rarr; move, A apply, S skip</span><button type="button" class="ghost" data-act="next">Next &rsaquo;</button>`;
  bindSwipe();
}

/* ---------- plan / summary ---------- */
function plan() {
  const n = picked().length, rest = M.review.length - n;
  const undec = M.review.filter(c => !S.pick[c.id]).length;
  const hsel = sum(picked().map(hrs));
  const rows = M.review.map((c, k) => {
    const p = S.pick[c.id];
    return `<li class="row"><button type="button" class="rmain" data-go="${k}"><span class="rk">${k + 1}</span><span class="rl2">${esc(c.label)}${c.status === "reverted" ? ` <em>previously undone</em>` : ""}</span><span class="rh">${esc(neg(c) ? "Setup" : fh(hv(c)))}</span></button>
    <button type="button" class="tog t-${p || "none"}" data-tog="${esc(c.id)}" aria-pressed="${p === "apply"}" aria-label="${esc(c.label)}: ${p === "apply" ? "will apply, click to skip" : p === "skip" ? "skipped, click to apply" : "undecided, click to apply"}">${p === "apply" ? "&check; Apply" : p === "skip" ? "Skip" : "Pick"}</button></li>`;
  }).join("");
  const doneRows = M.done.map(c => `<li class="row static"><span class="rl2">${esc(c.label)}</span><span class="rh">${esc(neg(c) ? "Setup" : fh(hv(c)))}</span><span class="tag ok">Applied</span>${canUndo(c) ? `<button type="button" class="undo" data-undo="${esc(c.id)}" aria-label="Undo ${esc(c.label)}"${S.busy ? " disabled" : ""}>Undo</button>` : ""}</li>`).join("");
  const stuckRows = M.stuck.map(c => `<li class="row static"><span class="rl2">${esc(c.label)}<em>${esc(c.reason || "No reason given")}</em></span><span class="tag bad">${esc(cap(c.status))}</span></li>`).join("");
  const any = M.done.some(canUndo);
  $("#plan").innerHTML = `
  <div class="phead"><button type="button" class="ghost back" data-act="review" aria-label="Back to cards">&lsaquo; Cards</button><h2>Your plan</h2></div>
  ${rows ? `<ol class="rows">${rows}</ol>` : `<p class="muted">Nothing waiting to review.</p>`}
  <button type="button" class="cta" data-act="confirm"${n && TOKEN && !S.busy ? "" : " disabled"}>${S.busy ? "Working..." : n ? `Apply ${n}${hsel >= 0.05 ? ` &middot; +${esc(fh(hsel))}` : ""}` : "Apply 0"}</button>
  <p class="muted tiny">${n} chosen, ${rest - undec} skipped, ${undec} not decided${TOKEN ? "" : ". Read-only: nothing can be applied."}</p>
  ${doneRows ? `<h3>Applied${any ? ` <button type="button" class="undo" data-act="undoall"${S.busy ? " disabled" : ""}>Undo all</button>` : ""}</h3><ul class="rows">${doneRows}</ul>` : ""}
  ${stuckRows ? `<h3>Can't be applied</h3><ul class="rows">${stuckRows}</ul>` : ""}`;
  const ep = $("#endp"); if (ep) ep.textContent = `${n} to apply, ${rest - undec} skipped${undec ? `, ${undec} undecided` : ""}.`;
  const eg = $("#endgo"); if (eg) { eg.textContent = `Apply ${n}`; eg.disabled = !(n && TOKEN) || S.busy; }
}

/* ---------- state sync (no re-render of cards, so transitions run) ---------- */
function sync() {
  const n = M.review.length;
  S.i = Math.max(0, Math.min(S.i, n));
  document.body.dataset.view = S.view;
  document.querySelectorAll("#stack .card").forEach(el => {
    const o = +el.dataset.k - S.i;
    el.dataset.s = o < 0 ? "past" : o === 0 ? "front" : o === 1 ? "n1" : o === 2 ? "n2" : "far";
    el.classList.toggle("front", o === 0);
    el.toggleAttribute("inert", o !== 0);
    el.setAttribute("aria-hidden", o !== 0);
    const id = el.dataset.id;
    el.querySelectorAll("[data-pick]").forEach(b => { b.setAttribute("aria-pressed", S.pick[id] === b.dataset.pick); b.disabled = !!id && b.dataset.pick === "apply" && !TOKEN; });
  });
  document.querySelectorAll("#dots .dot").forEach((d, k) => {
    const p = S.pick[M.review[k].id];
    d.className = "dot" + (k === S.i ? " cur" : "") + (p ? " p-" + p : "");
    if (k === S.i) d.setAttribute("aria-current", "step"); else d.removeAttribute("aria-current");
  });
  const c = $("#ctr"); if (c) c.textContent = S.i < n ? `${S.i + 1} / ${n}` : "Done";
  const pv = document.querySelector('[data-act="prev"]'), nx = document.querySelector('[data-act="next"]');
  if (pv) pv.disabled = S.i === 0; if (nx) nx.disabled = S.i >= n;
  plan();
}
function go(i) {
  S.i = i;
  if (i >= M.review.length && !wide()) S.view = "summary"; else if (S.view !== "review" && !wide()) S.view = "review";
  sync();
}
function choose(id, v) {
  if (v === "apply" && !TOKEN) return;
  S.pick[id] = v;
  const k = M.review.findIndex(c => c.id === id);
  sync();
  if (k === S.i) setTimeout(() => go(S.i + 1), reduce ? 0 : 180);
}

/* ---------- swipe (optional; buttons and keys do the same) ---------- */
function bindSwipe() {
  document.querySelectorAll("#stack .card[data-id]").forEach(el => {
    let x0 = null, dx = 0;
    el.addEventListener("pointerdown", e => { if (!el.classList.contains("front") || e.target.closest("button,a")) return; x0 = e.clientX; dx = 0; });
    el.addEventListener("pointermove", e => {
      if (x0 == null) return; dx = e.clientX - x0;
      if (Math.abs(dx) > 8) { el.setPointerCapture(e.pointerId); el.classList.add("drag"); el.style.setProperty("--dx", dx + "px"); }
    });
    const end = () => {
      if (x0 == null) return; const d = dx; x0 = null; el.classList.remove("drag"); el.style.removeProperty("--dx");
      if (d > 90) choose(el.dataset.id, "apply"); else if (d < -90) choose(el.dataset.id, "skip");
    };
    el.addEventListener("pointerup", end); el.addEventListener("pointercancel", end);
  });
}

/* ---------- network ---------- */
function toast(kind, msg) {
  const t = document.createElement("div"); t.className = "toast " + kind; t.textContent = msg;
  $("#toasts").appendChild(t); setTimeout(() => t.remove(), kind === "err" ? 9000 : 4500);
}
async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Retrospect-Token": TOKEN }, body: JSON.stringify(body) });
  let j = null; try { j = await r.json(); } catch (e) { /* non-JSON body */ }
  if (!r.ok && !j) throw new Error("HTTP " + r.status);
  return j || {};
}
async function act(path, body, okMsg) {
  if (!TOKEN || S.busy) return;
  S.busy = true; plan();
  try {
    const j = await post(path, body), res = j.results || [];
    const name = id => { const c = M.ch.find(x => x.id === id); return c ? c.label : id; };
    res.filter(r => !r.ok).forEach(r => toast("err", `${name(r.id)}: ${r.reason || r.status || "failed"}${r.blocking && r.blocking.length ? " (undo first: " + r.blocking.join(", ") + ")" : ""}`));
    const good = res.filter(r => r.ok);
    if (j.report) D = j.report; else good.forEach(r => { const c = (D.changes || []).find(x => x.id === r.id); if (c && r.status) c.status = r.status; });
    if (good.length) { toast("ok", okMsg(good.length)); S.pick = {}; S.i = 0; S.view = "hero"; }
    build();
  } catch (e) {
    toast("err", "Could not reach the local server. Nothing was changed.");
  } finally { S.busy = false; sync(); }
}

/* ---------- More ---------- */
function more() {
  const hs = D.harnesses || [], rows = (a, f) => `<ul class="kv">${a.map(f).join("")}</ul>`;
  const stat = h => `<li><span>${esc(hname(h.id))}</span><span class="mono">${esc(fn(h.sessions))} sessions &middot; ${esc(fn(h.calls))} calls &middot; ${esc(fh(h.est_hours))} &middot; ${esc(ft(h.est_tokens))} tokens &middot; ${esc(fu(h.est_usd))}</span></li>`;
  const byDay = {};
  hs.forEach(h => (h.daily || []).forEach(d => { if (ok(d.est_hours)) { const o = byDay[d.date] || (byDay[d.date] = { h: 0, c: 0 }); o.h += d.est_hours; o.c += ok(d.calls) ? d.calls : 0; } }));
  const top = Object.entries(byDay).sort((a, b) => b[1].h - a[1].h).slice(0, 5), mx = top.length ? top[0][1].h : 1;
  const day = ([d, o]) => `<li class="bar"><span>${fd(d)}</span><span class="track"><i style="width:${(o.h / mx * 100).toFixed(0)}%"></i></span><span class="mono">${esc(fh(o.h))} &middot; ${esc(fn(o.c))} calls</span></li>`;
  const p = D.parity || {}, x = D.context || {};
  const same = (v, l) => `<li><span>${l}</span><span>${v === true ? "Same on both" : v === false ? "Differ" : "Unknown"}</span></li>`;
  const only = (l, a) => `<li><span>${l}</span><span class="mono">${Array.isArray(a) && a.length ? a.map(esc).join(", ") : "None"}</span></li>`;
  const base = x.claude_base_tokens, usr = x.claude_user_tokens;
  const me = D.method || {}, names = { time: "Time", tokens: "Tokens", usd: "Money", actions: "Calls" };
  $("#morebody").innerHTML = `
  <h3>Claude Code vs Codex</h3>${hs.length ? rows(hs, stat) : `<p class="muted">Unknown</p>`}
  <h3>Busiest days</h3>${top.length ? `<ul class="kv">${top.map(day).join("")}</ul>` : `<p class="muted">Unknown</p>`}
  <h3>Setup</h3><ul class="kv">${same(p.rules_same, "Rules")}${same(p.hooks_same, "Hooks")}${same(p.mcp_same, "MCP servers")}${only("Skills only in Claude Code", p.skills_only_claude)}${only("Skills only in Codex", p.skills_only_codex)}
  <li><span>Claude Code startup context</span><span class="mono">${ok(base) && ok(usr) ? `${esc(ft(base))} + ${esc(ft(usr))} = ${esc(ft(base + usr))} tokens` : "Unknown"}</span></li>
  <li><span>Codex AGENTS.md</span><span class="mono">${ok(x.codex_agents_md_bytes) ? esc((x.codex_agents_md_bytes / 1000).toFixed(0)) + " kB" : "Unknown"}</span></li></ul>
  <h3>How numbers are derived</h3><ul class="kv">${Object.keys(names).map(k => `<li><span>${names[k]}</span><span>${esc(me[k] == null ? "Unknown" : me[k])}</span></li>`).join("")}</ul>
  <p class="muted tiny">Evidence: Measured is counted from logs, Estimate is modelled, Unverified is not yet checked. Generated ${esc(D.generated_at || "Unknown")}.</p>`;
}

/* ---------- boot ---------- */
function build() { M = model(); hero(); stack(); more(); const w = D.window || {}; $("#win").textContent = w.from && w.to ? `${fd(w.from)} to ${fd(w.to)}` : ""; }

document.addEventListener("click", e => {
  const t = e.target.closest("button"); if (!t || t.disabled) return;
  const d = t.dataset;
  if (d.pick) { const c = t.closest("[data-id]"); if (c) choose(c.dataset.id, d.pick); }
  else if (d.tog) choose2(d.tog);
  else if (d.go != null) go(+d.go);
  else if (d.undo) act("/api/undo", { id: d.undo }, () => "Undone");
  else if (d.act === "review") { S.view = "review"; go(Math.min(S.i, Math.max(0, M.review.length - 1))); }
  else if (d.act === "hero") { S.view = "hero"; sync(); window.scrollTo(0, 0); }
  else if (d.act === "prev") go(S.i - 1);
  else if (d.act === "next") go(S.i + 1);
  else if (d.act === "confirm") { const ids = picked().map(c => c.id); if (ids.length) act("/api/apply", { ids }, n => `Applied ${n} fix${n === 1 ? "" : "es"}`); }
  else if (d.act === "undoall") act("/api/undo-all", {}, n => `Undone ${n}`);
  else if (t.id === "mode") flip();
});
function choose2(id) { S.pick[id] = S.pick[id] === "apply" ? "skip" : (TOKEN ? "apply" : "skip"); sync(); }
document.addEventListener("keydown", e => {
  if (e.metaKey || e.ctrlKey || e.altKey || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  if (S.view === "hero" && !wide()) return;
  const n = M.review.length, c = M.review[S.i];
  if (e.key === "ArrowRight") { go(S.i + 1); e.preventDefault(); }
  else if (e.key === "ArrowLeft") { go(S.i - 1); e.preventDefault(); }
  else if (c && (e.key === "a" || e.key === "A")) choose(c.id, "apply");
  else if (c && (e.key === "s" || e.key === "S")) choose(c.id, "skip");
  else return;
  if (S.i > n) S.i = n;
});

/* theme: follows the system, toggle stored in localStorage */
const eff = () => document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
function paintMode() { $("#mode").innerHTML = eff() === "dark" ? "&#9728;&#65039;" : "&#9790;"; $("#mode").title = eff() === "dark" ? "Switch to light" : "Switch to dark"; }
function flip() { const t = eff() === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = t; try { localStorage.setItem("retro-theme", t); } catch (e) { /* private mode */ } paintMode(); }
try { const t = localStorage.getItem("retro-theme"); if (t === "dark" || t === "light") document.documentElement.dataset.theme = t; } catch (e) { /* ignore */ }
paintMode();
if (!TOKEN) $("#ro").hidden = false;
build(); sync();
