(function () {
  "use strict";
  var doc = document;
  function meta(n, d) { var m = doc.querySelector('meta[name="' + n + '"]'); return (m && m.getAttribute("content")) || d; }
  var REPO = meta("retrospect-repo", "https://github.com/vaddisrinivas/cc-retrospect");
  var REPO_SHORT = REPO.replace(/^https?:\/\//, "");
  var FONT = 'system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';
  var slidesEl = doc.getElementById("slides");

  var D = null;
  try { D = JSON.parse(doc.getElementById("data").textContent); } catch (e) { slidesEl.textContent = "This report data could not be read."; return; }
  D = D || {};

  // ---------- helpers: every string reaches the DOM through textContent ----------
  function fin(x) { return typeof x === "number" && isFinite(x) ? x : null; }
  function arr(x) { return Array.isArray(x) ? x : []; }
  function str(x) { return typeof x === "string" ? x : ""; }
  function h(tag, cls, text, kids) {
    var e = doc.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    arr(kids).forEach(function (k) { if (k) e.appendChild(k); });
    return e;
  }
  function plural(n, w) { return n + " " + w + (n === 1 ? "" : "s"); }
  function comma(n) { return Math.round(n).toLocaleString("en-US"); }
  function compact(n) {
    var a = Math.abs(n);
    if (a >= 1e9) return (n / 1e9).toFixed(a >= 1e10 ? 0 : 1).replace(/\.0$/, "") + "B";
    if (a >= 1e6) return (n / 1e6).toFixed(a >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "M";
    if (a >= 1e4) return Math.round(n / 1e3) + "K";
    return comma(n);
  }
  function hours(n, one) { return one || n < 100 ? n.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : comma(n); }
  var FMT = {
    i: comma, c: compact, h: function (n) { return hours(n); }, h1: function (n) { return hours(n, true); },
    u: function (n) { return "$" + (n < 100 ? n.toFixed(2).replace(/\.00$/, "") : compact(n)); }
  };
  function num(cls, v, f, unit, est) {
    var e = h("div", cls), n = h("span", "cnt", FMT[f](v));
    n.setAttribute("data-v", v); n.setAttribute("data-f", f);
    e.appendChild(n);
    if (unit) e.appendChild(doc.createTextNode(unit));
    if (est) e.appendChild(h("span", "est", "est."));
    return e;
  }
  function dayNum(s) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(str(s)); return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) / 864e5 : null; }
  function dayDate(n) { return new Date(n * 864e5); }
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function shortDay(n) { var d = dayDate(n); return MON[d.getUTCMonth()] + " " + d.getUTCDate(); }
  function longMonth(key) {
    var d = new Date(Date.UTC(+key.slice(0, 4), +key.slice(5, 7) - 1, 1));
    return d.toLocaleString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
  }

  // ---------- model: aggregates only ----------
  var HN = { claude: "Claude Code", codex: "Codex" };
  var hs = arr(D.harnesses).filter(function (x) { return x && typeof x === "object"; });
  function sumKey(k) { var s = null; hs.forEach(function (x) { var v = fin(x[k]); if (v != null) s = (s || 0) + v; }); return s; }
  var M = { calls: sumKey("calls"), sessions: sumKey("sessions"), hours: sumKey("est_hours"), tokens: sumKey("est_tokens"), usd: sumKey("est_usd") };
  if (M.calls == null) M.calls = fin(((D.metrics || {}).actions || {}).before);
  if (M.hours == null) M.hours = fin(((D.metrics || {}).hours || {}).before);

  var byDate = {};
  hs.forEach(function (x) {
    arr(x.daily).forEach(function (d) {
      var n = dayNum(d && d.date), c = fin(d && d.calls);
      if (n == null || c == null) return;
      byDate[n] = (byDate[n] || 0) + c;
    });
  });
  var active = Object.keys(byDate).map(Number).filter(function (n) { return byDate[n] > 0; }).sort(function (a, b) { return a - b; });
  M.active = active.length;
  M.busyDay = null; active.forEach(function (n) { if (M.busyDay == null || byDate[n] > byDate[M.busyDay]) M.busyDay = n; });
  var months = {};
  active.forEach(function (n) { var d = dayDate(n), k = d.getUTCFullYear() + "-" + ("0" + (d.getUTCMonth() + 1)).slice(-2); months[k] = (months[k] || 0) + byDate[n]; });
  M.busyMonth = null; Object.keys(months).sort().forEach(function (k) { if (!M.busyMonth || months[k] > months[M.busyMonth]) M.busyMonth = k; });
  M.streak = 0; var run = 0;
  active.forEach(function (n, i) { run = i && n === active[i - 1] + 1 ? run + 1 : 1; if (run > M.streak) M.streak = run; });

  var win = D.window || {};
  M.from = dayNum(win.from) != null ? dayNum(win.from) : active[0];
  M.to = dayNum(win.to) != null ? dayNum(win.to) : active[active.length - 1];
  function range() {
    if (M.from == null || M.to == null) return "";
    var a = dayDate(M.from), b = dayDate(M.to), y = b.getUTCFullYear();
    return shortDay(M.from) + (a.getUTCFullYear() === y ? "" : ", " + a.getUTCFullYear()) + " – " + shortDay(M.to) + ", " + y;
  }

  var tools = {}, models = {}, toolDays = 0;
  var diary = (((D.extras || {}).diary || {}).days) || {};
  Object.keys(diary).forEach(function (k) {
    var d = diary[k] || {}, any = false;
    arr(d.top_tools).forEach(function (p) { if (str(p[0]) && fin(p[1]) != null) { tools[p[0]] = (tools[p[0]] || 0) + p[1]; any = true; } });
    arr(d.top_models).forEach(function (p) { if (str(p[0]) && fin(p[1]) != null) models[p[0]] = (models[p[0]] || 0) + p[1]; });
    if (any) toolDays++;
  });
  function top(o, n) { return Object.keys(o).map(function (k) { return [k, o[k]]; }).sort(function (a, b) { return b[1] - a[1] || (a[0] < b[0] ? -1 : 1); }).slice(0, n); }
  M.tools = top(tools, 5); M.model = top(models, 1)[0] || null; M.toolDays = toolDays;

  var split = hs.filter(function (x) { return fin(x.calls) > 0; }).map(function (x) {
    return { id: str(x.id), name: HN[x.id] || str(x.id) || "Other", calls: x.calls, hours: fin(x.est_hours) || 0 };
  }).sort(function (a, b) { return (a.id === "claude" ? 0 : a.id === "codex" ? 1 : 2) - (b.id === "claude" ? 0 : b.id === "codex" ? 1 : 2) || b.calls - a.calls; });
  var COL = { claude: "#ff9a70", codex: "#6ea3ff" }, CLS = { claude: "cl", codex: "cx" };
  var sumCalls = split.reduce(function (s, x) { return s + x.calls; }, 0), sumHours = split.reduce(function (s, x) { return s + x.hours; }, 0);
  // Verdict rule: 60% or more of calls in Claude Code or Codex names that harness; otherwise "bilingual".
  M.verdict = null;
  if (split.length >= 2) {
    var lead = split.slice().sort(function (a, b) { return b.calls - a.calls; })[0];
    M.verdict = lead.calls / sumCalls >= 0.6 && HN[lead.id] ? lead.name : "bilingual";
  }

  var finds = arr(D.findings).filter(function (f) { return f && fin(f.est_hours) != null && str(f.label); }).sort(function (a, b) { return b.est_hours - a.est_hours; });
  M.sink = finds.length && finds[0].est_hours >= 0.05 ? finds[0] : null;
  var wasteH = finds.reduce(function (s, f) { return s + f.est_hours; }, 0);
  var changes = arr(D.changes).filter(function (c) { return c && typeof c === "object"; });
  M.applied = changes.filter(function (c) { return c.status === "applied"; }).length;
  M.proj = changes.filter(function (c) { return c.status === "applied"; }).reduce(function (s, c) { return s + (fin((c.saving || {}).hours) || 0); }, 0);
  M.back = changes.filter(function (c) { return c.status !== "applied"; }).reduce(function (s, c) { return s + (fin((c.saving || {}).hours) || 0); }, 0);

  // Personality rule, in order: (1) waste under 5% of agent hours -> Speedrunner;
  // (2) otherwise the category of the biggest time sink picks the type; (3) unknown category -> Explorer.
  // There is no hour-of-day data, so there is no Night Owl.
  var TYPES = {
    polling: ["The Waiter", "Patient to a fault. Your agents check, wait and check again, and you let them."],
    reads: ["The Re-reader", "You like the whole book every time. Thorough, if a little slow."],
    repeats: ["The Loop Artist", "If it worked once, why not nine more times? Commitment to the bit."],
    safety: ["The Daredevil", "rm and friends are on first-name terms with you. Keep the backups close."],
    config: ["The Tinkerer", "Your config is a living thing, and you keep feeding it."],
    tools: ["The Toolsmith", "Every tool gets a turn, even when one would do."],
    context: ["The Packrat", "You pack the whole backpack for every trip. Cosy, but heavy."]
  };
  var SPEED = ["The Speedrunner", "Barely any waste. Your agents mostly just ship."], EXPLORER = ["The Explorer", "No clear habit stands out. You mix it up."];
  M.persona = null;
  if (M.calls != null && (M.sink || finds.length)) {
    if (!M.sink || (M.hours && wasteH / M.hours < 0.05)) M.persona = SPEED;
    else M.persona = TYPES[str(M.sink.category)] || EXPLORER;
  }

  var SINK = {
    polling: ["waiting on polls.", "Checking whether it is done, again and again."], reads: ["re-reading whole files.", "Narrow reads would have done the job."],
    repeats: ["running the same thing again.", "The result was already on screen."], safety: ["risky commands and their fallout.", "Worth a guard."],
    config: ["config drift.", "Small edits that kept moving."], tools: ["reaching for the wrong tool.", "A better tool was one call away."],
    context: ["a heavy startup context.", "Every session paid for it."]
  };

  // ---------- slides ----------
  var S = [];
  function slide(g, label, build) { S.push({ g: g, label: label, build: build }); }
  function kick(t) { return h("p", "kick", t); }

  if (M.calls != null) slide(1, "Intro", function () {
    var t = h("h2", null, null, [h("em", null, range() || "Your year")]);
    t.appendChild(doc.createTextNode(" with your AI coding agents"));
    return [kick("Year in review"), t, num("big", M.calls, "i"), h("p", "sub", "tool calls, counted from your local logs."), h("p", "fine hint", "Tap, swipe or press \u2192 to continue")];
  });
  if (M.sessions != null || M.hours != null || M.tokens != null || M.usd != null) slide(2, "Volume", function () {
    var cs = h("div", "cards");
    function card(v, f, lab, e) { cs.appendChild(h("div", "card", null, [num("mid", v, f, "", e), h("div", "lab", lab)])); }
    if (M.sessions != null) card(M.sessions, "i", "sessions", false);
    if (M.hours != null) card(M.hours, "h", "hours of agent time", true);
    if (M.tokens != null) card(M.tokens, "c", "tokens", true);
    if (M.usd != null) card(M.usd, "u", "API-equivalent", true);
    return [kick("The volume"), h("h2", null, "That is a lot of agent work."), cs,
      h("p", "fine", "Hours and tokens are estimates. The dollar figure is what the same tokens would cost at API prices, not what you paid.")];
  });
  if (M.verdict) slide(3, "Claude Code vs Codex", function () {
    function bar(key, total) {
      var d = h("div", "split");
      split.forEach(function (x, i) { var s = h("span", CLS[x.id] || "ot"); s.style.setProperty("--w", (total ? 100 * x[key] / total : 0).toFixed(1) + "%"); d.appendChild(s); });
      return d;
    }
    function legend(key, total) {
      var l = h("div", "legend");
      split.forEach(function (x, i) {
        var dot = h("i"); dot.style.background = COL[x.id] || "#b79cff";
        l.appendChild(h("div", null, null, [dot, doc.createTextNode(x.name + " "), h("span", null, (total ? Math.round(100 * x[key] / total) : 0) + "%")]));
      });
      return l;
    }
    var vt = M.verdict === "bilingual" ? "You’re a bilingual developer." : "You’re a " + M.verdict + " developer.";
    var out = [kick("Claude Code vs Codex"), h("h2", null, vt), h("p", "sub", "Share of tool calls"), bar("calls", sumCalls), legend("calls", sumCalls)];
    if (sumHours > 0) out.push(h("p", "sub", "Share of agent hours (est.)"), bar("hours", sumHours), legend("hours", sumHours));
    return out;
  });
  if (active.length) slide(4, "Rhythm", function () {
    var f = h("div", "facts");
    f.appendChild(h("div", "card", null, [h("div", "lab", "Busiest day"), h("div", "val", shortDay(M.busyDay) + " · " + comma(byDate[M.busyDay]) + " calls")]));
    if (M.busyMonth) f.appendChild(h("div", "card", null, [h("div", "lab", "Busiest month"), h("div", "val", longMonth(M.busyMonth).split(" ")[0])]));
    f.appendChild(h("div", "card", null, [h("div", "lab", "Longest streak"), h("div", "val", plural(M.streak, "day"))]));
    return [kick("Your rhythm"), h("h2", null, "You showed up " + plural(M.active, "day") + "."), f, heatStrip()];
  });
  if (M.tools.length || M.model) slide(5, "Toolbox", function () {
    var out = [kick("Your toolbox"), h("h2", null, M.tools.length ? "These tools did the work." : "Your model of choice.")];
    if (M.tools.length) {
      var ul = h("ol", "rank"), mx = M.tools[0][1];
      M.tools.forEach(function (t, i) {
        var li = h("li", null, null, [h("span", "n", String(i + 1)), h("span", "nm", null, [h("span", null, t[0]), h("small", null, comma(t[1]) + " calls")])]);
        var b = h("div", "bar", null, [h("b")]); b.firstChild.style.setProperty("--w", (100 * t[1] / mx).toFixed(1) + "%");
        li.appendChild(b); ul.appendChild(li);
      });
      out.push(ul, h("p", "fine", "Counted across " + plural(M.toolDays, "day") + " with tool detail."));
    }
    if (M.model) out.push(h("p", "chip", "Top model: " + M.model[0]));
    return out;
  });
  if (M.sink) slide(6, "Biggest time sink", function () {
    var s = SINK[str(M.sink.category)] || [M.sink.label.toLowerCase() + ".", "Worth a look."];
    var out = [kick("Biggest time sink"), h("p", "sub", "You spent about"), num("big", M.sink.est_hours, "h1", " h", true), h("h2", null, s[0]), h("p", "sub", s[1])];
    if (fin(M.sink.calls) != null) out.push(h("p", "fine", comma(M.sink.calls) + " calls in “" + M.sink.label + "”. Hours are estimates."));
    return out;
  });
  if (M.persona) slide(7, "Your agent personality", function () {
    var why = M.persona === SPEED ? "Waste is under 5% of your agent hours." : M.sink ? "Your biggest time sink: " + M.sink.label.toLowerCase() + "." : "";
    return [kick("Your agent personality"), h("p", "persona", M.persona[0]), h("p", "sub", M.persona[1]), h("p", "fine", why)];
  });
  if (changes.length) slide(8, "Fixes", function () {
    var out = [kick("Fixes"), h("h2", null, M.applied ? M.applied + (M.applied === 1 ? " fix" : " fixes") + " applied." : "No fixes applied yet.")];
    if (M.back >= 0.05) out.push(num(M.back >= 100 ? "big lg" : "big", M.back, "h1", " h", true), h("p", "sub", "possible if you apply the rest (estimate)."));
    else if (M.proj < 0.05) out.push(h("p", "sub", "Nothing big left on the table. Your setup is already lean."));
    if (M.proj >= 0.05 && M.back >= 0.05) out.push(h("p", "sub", "Fixes in place: about " + FMT.h1(M.proj) + " h projected (estimate, not yet re-measured)."));
    else if (M.proj >= 0.05) out.push(num(M.proj >= 100 ? "big lg" : "big", M.proj, "h1", " h", true), h("p", "sub", "projected. All recommended fixes are in place (estimate, not yet re-measured). The next report shows whether the waste actually dropped."));
    return out;
  });

  // ---------- summary + share ----------
  function tiles() {
    var t = [];
    if (M.sessions != null) t.push({ l: "Sessions", v: comma(M.sessions) });
    if (M.hours != null) t.push({ l: "Agent hours", v: hours(M.hours), e: 1 });
    if (M.tokens != null) t.push({ l: "Tokens", v: compact(M.tokens), e: 1 });
    if (M.usd != null) t.push({ l: "API-equivalent", v: FMT.u(M.usd), e: 1 });
    if (M.streak) t.push({ l: "Longest streak", v: plural(M.streak, "day") });
    if (M.busyDay != null) t.push({ l: "Busiest day", v: shortDay(M.busyDay) });
    return t.slice(0, 6);
  }
  function verdictText() { return !M.verdict ? "" : M.verdict === "bilingual" ? "I’m a bilingual developer" : "I’m a " + M.verdict + " developer"; }
  // Post: link first, then add the most important sentences while the total stays within 280 characters.
  function post() {
    var parts = ["My year with AI coding agents: " + comma(M.calls) + " tool calls" + (M.hours != null ? ", ~" + hours(M.hours) + " h of agent time (est.)" : "") + ".",
      verdictText() ? verdictText() + "." : "", M.persona ? "Agent personality: " + M.persona[0] + "." : ""].filter(Boolean);
    var s = REPO;
    for (var i = parts.length - 1; i >= 0; i--) if ((parts[i] + " " + s).length <= 280) s = parts[i] + " " + s;
    return s;
  }
  var toastEl;
  function say(m) { if (toastEl) toastEl.textContent = m; }
  function save(b, name) {
    var u = URL.createObjectURL(b), a = doc.createElement("a"); a.href = u; a.download = name;
    doc.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 4000);
  }
  function sharePng(kind, name) {
    return render(kind).then(function (b) {
      var f = new File([b], name, { type: "image/png" });
      if (navigator.canShare && navigator.canShare({ files: [f] })) {
        return navigator.share({ files: [f], text: post() }).catch(function (e) { if (e && e.name !== "AbortError") say("Share unavailable here"); });
      }
      save(b, name); say("PNG downloaded");
    });
  }
  function btn(label, cls, fn) { var b = h("button", "btn " + cls, label); b.type = "button"; b.addEventListener("click", fn); return b; }
  if (M.calls != null) slide(9, "Summary", function () {
    var cs = h("div", "cards");
    tiles().forEach(function (t) {
      var v = h("div", "mid", t.v); if (t.e) v.appendChild(h("span", "est", "est."));
      cs.appendChild(h("div", "card", null, [v, h("div", "lab", t.l)]));
    });
    toastEl = h("p", "toast"); toastEl.setAttribute("role", "status");
    var acts = h("div", "acts"); acts.setAttribute("data-nox", "");
    acts.appendChild(btn("Share story", "pri", function () { sharePng("story", "cc-retrospect-story.png"); }));
    acts.appendChild(btn("Share card", "", function () { sharePng("card", "cc-retrospect-card.png"); }));
    acts.appendChild(btn("Copy text", "", function () {
      var t = post();
      (navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(t) : Promise.reject(new Error("no clipboard")))
        .then(function () { say("Text copied"); }, function () { say("Copy blocked. Select the text yourself: " + t); });
    }));
    acts.appendChild(btn("Download", "", function () { render("story").then(function (b) { save(b, "cc-retrospect-story.png"); say("Story PNG downloaded"); }); }));
    var out = [kick("Your year, in one card"), h("h2", null, M.persona ? M.persona[0] : "Your year"), cs];
    if (M.verdict) out.push(h("p", "sub", verdictText() + "."));
    out.push(acts, toastEl, h("p", "note", "Only totals, tool names and model names. No projects, paths or prompts."));
    return out;
  });

  function heatSpan() {
    var end = M.to != null ? M.to : active[active.length - 1], start = Math.max(M.from != null ? M.from : active[0], end - 364);
    return { start: start, end: end, dow: dayDate(start).getUTCDay() };
  }
  function heatStrip() {
    var s = heatSpan(), cols = Math.ceil((s.end - s.start + 1 + s.dow) / 7), P = 12;
    var vals = []; for (var n = s.start; n <= s.end; n++) if (byDate[n] > 0) vals.push(byDate[n]);
    vals.sort(function (a, b) { return a - b; });
    function lvl(v) { if (!(v > 0)) return 0; var r = vals.indexOf(v) / Math.max(1, vals.length - 1); return r < 0.25 ? 1 : r < 0.5 ? 2 : r < 0.8 ? 3 : 4; }
    var ns = "http://www.w3.org/2000/svg", svg = doc.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 " + (cols * P - 2) + " " + (7 * P - 2)); svg.setAttribute("class", "heat"); svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Calls per day heat map, " + plural(M.active, "active day"));
    svg.style.maxWidth = Math.min(100, cols * 14) + "%";
    for (var d = s.start; d <= s.end; d++) {
      var i = d - s.start + s.dow, r = doc.createElementNS(ns, "rect"), l = lvl(byDate[d]);
      r.setAttribute("x", Math.floor(i / 7) * P); r.setAttribute("y", (i % 7) * P); r.setAttribute("width", P - 2); r.setAttribute("height", P - 2); r.setAttribute("rx", 2.6);
      if (l) r.setAttribute("class", "l" + l);
      svg.appendChild(r);
    }
    return svg;
  }

  // ---------- canvas PNGs ----------
  function rr(c, x, y, w, hh, r) { c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + hh, r); c.arcTo(x + w, y + hh, x, y + hh, r); c.arcTo(x, y + hh, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath(); }
  function fit(c, s, w) { if (c.measureText(s).width <= w) return s; while (s.length > 1 && c.measureText(s + "…").width > w) s = s.slice(0, -1); return s + "…"; }
  function txt(c, s, x, y, font, col, w, al) { c.font = font; c.fillStyle = col; c.textAlign = al || "left"; c.fillText(w ? fit(c, s, w) : s, x, y); c.textAlign = "left"; }
  function wrap(c, s, x, y, w, lh) {
    var line = "";
    s.split(" ").forEach(function (word) { var t = line ? line + " " + word : word; if (c.measureText(t).width > w && line) { c.fillText(line, x, y); y += lh; line = word; } else line = t; });
    c.fillText(line, x, y); return y + lh;
  }
  function bg(c, W, H) {
    var g = c.createLinearGradient(0, 0, W * 0.4, H); g.addColorStop(0, "#2a0f6b"); g.addColorStop(0.55, "#150a3a"); g.addColorStop(1, "#0a0716");
    c.fillStyle = g; c.fillRect(0, 0, W, H);
    [[0, 0, 0.7, "rgba(155,77,255,.7)"], [W, H, 0.65, "rgba(255,61,154,.55)"]].forEach(function (b) {
      var rg = c.createRadialGradient(b[0], b[1], 0, b[0], b[1], Math.max(W, H) * b[2]); rg.addColorStop(0, b[3]); rg.addColorStop(1, "rgba(0,0,0,0)");
      c.fillStyle = rg; c.fillRect(0, 0, W, H);
    });
  }
  function splitBar(c, x, y, w, hh) {
    c.fillStyle = "rgba(255,255,255,.14)"; rr(c, x, y, w, hh, hh / 2); c.fill();
    c.save(); rr(c, x, y, w, hh, hh / 2); c.clip();
    var px = x; split.forEach(function (s, i) { var sw = w * s.calls / sumCalls; c.fillStyle = COL[s.id] || "#b79cff"; c.fillRect(px, y, sw, hh); px += sw; });
    c.restore();
  }
  function miniHeat(c, x, y, w, hh) {
    if (!active.length) return;
    var s = heatSpan(), cols = Math.ceil((s.end - s.start + 1 + s.dow) / 7), p = Math.min(hh / 7, w / cols), mx = 0;
    for (var n = s.start; n <= s.end; n++) mx = Math.max(mx, byDate[n] || 0);
    var ox = x + (w - cols * p) / 2;
    for (var d = s.start; d <= s.end; d++) {
      var i = d - s.start + s.dow, v = byDate[d] || 0;
      c.fillStyle = v > 0 ? "rgba(255,255,255," + (0.35 + 0.65 * v / mx).toFixed(2) + ")" : "rgba(255,255,255,.12)";
      rr(c, ox + Math.floor(i / 7) * p, y + (i % 7) * p, p - 2, p - 2, 2); c.fill();
    }
  }
  function tileBox(c, t, x, y, w, hh, f) {
    c.fillStyle = "rgba(255,255,255,.12)"; rr(c, x, y, w, hh, hh * 0.16); c.fill(); c.strokeStyle = "rgba(255,255,255,.22)"; c.lineWidth = 2; c.stroke();
    var pad = hh * 0.14;
    txt(c, t.v, x + pad, y + hh * 0.58, "900 " + Math.round(hh * 0.34 * f) + "px " + FONT, "#fff", w - 2 * pad);
    if (t.e) txt(c, "est.", x + w - pad, y + hh * 0.24, "700 " + Math.round(hh * 0.12) + "px " + FONT, "rgba(255,255,255,.88)", 0, "right");
    txt(c, t.l.toUpperCase(), x + pad, y + hh * 0.84, "700 " + Math.round(hh * 0.115) + "px " + FONT, "rgba(255,255,255,.88)", w - 2 * pad);
  }
  function drawStory(c, W, H) {
    bg(c, W, H);
    txt(c, "cc-retrospect", 72, 100, "800 40px " + FONT, "#fff");
    txt(c, range(), W - 72, 100, "600 34px " + FONT, "rgba(255,255,255,.85)", 520, "right");
    txt(c, "MY YEAR WITH", 72, 232, "800 38px " + FONT, "rgba(255,255,255,.9)");
    txt(c, "AI CODING AGENTS", 72, 316, "900 84px " + FONT, "#fff", W - 144);
    txt(c, comma(M.calls), 72, 540, "900 220px " + FONT, "#fff", W - 144);
    txt(c, "tool calls", 76, 612, "700 52px " + FONT, "rgba(255,255,255,.92)");
    var t = tiles(), tw = (W - 144 - 30) / 2, th = 176, gap = 26, y0 = 672;
    t.forEach(function (it, i) { tileBox(c, it, 72 + (i % 2) * (tw + 30), y0 + Math.floor(i / 2) * (th + gap), tw, th, 1.15); });
    var y = y0 + Math.ceil(t.length / 2) * (th + gap) + 10;
    if (M.verdict) {
      txt(c, "CLAUDE CODE VS CODEX (CALLS)", 72, y + 28, "800 27px " + FONT, "rgba(255,255,255,.9)"); splitBar(c, 72, y + 44, W - 144, 36);
      txt(c, verdictText(), 72, y + 140, "900 58px " + FONT, "#fff", W - 144); y += 170;
    }
    if (M.persona) { txt(c, M.persona[0], 72, y + 80, "900 92px " + FONT, "#fff", W - 144); c.font = "500 34px " + FONT; c.fillStyle = "rgba(255,255,255,.92)"; y = wrap(c, M.persona[1], 72, y + 134, W - 144, 44); }
    miniHeat(c, 72, y + 8, W - 144, 84);
    txt(c, "Only totals, tool names and model names. est. = estimate.", 72, H - 92, "500 27px " + FONT, "rgba(255,255,255,.85)", W - 144);
    txt(c, REPO_SHORT, 72, H - 48, "700 32px " + FONT, "#fff", W - 144);
  }
  function drawCard(c, W, H) {
    bg(c, W, H);
    txt(c, "cc-retrospect", 56, 78, "800 30px " + FONT, "#fff");
    txt(c, "MY YEAR WITH AI CODING AGENTS", 56, 150, "800 24px " + FONT, "rgba(255,255,255,.9)", 520);
    txt(c, comma(M.calls), 52, 290, "900 150px " + FONT, "#fff", 540);
    txt(c, "tool calls", 58, 350, "700 40px " + FONT, "rgba(255,255,255,.92)");
    txt(c, range(), 58, 392, "600 24px " + FONT, "rgba(255,255,255,.85)", 520);
    if (M.persona) { txt(c, M.persona[0], 56, 462, "900 54px " + FONT, "#fff", 520); c.font = "500 24px " + FONT; c.fillStyle = "rgba(255,255,255,.92)"; wrap(c, M.persona[1], 56, 502, 500, 32); }
    var t = tiles(), tw = 232, th = 108, x0 = W - 56 - 2 * tw - 20, gy = 56;
    t.forEach(function (it, i) { tileBox(c, it, x0 + (i % 2) * (tw + 20), gy + Math.floor(i / 2) * (th + 16), tw, th, 0.95); });
    var by = gy + 3 * (th + 16) + 8;
    if (M.verdict) { splitBar(c, x0, by, 2 * tw + 20, 24); txt(c, verdictText(), x0, by + 64, "800 28px " + FONT, "#fff", 2 * tw + 20); }
    txt(c, REPO_SHORT, 56, H - 30, "700 22px " + FONT, "#fff", 500);
    txt(c, "est. = estimate. Totals only.", W - 56, H - 30, "500 22px " + FONT, "rgba(255,255,255,.85)", 480, "right");
  }
  function render(kind) {
    var cv = doc.createElement("canvas"), st = kind === "story"; cv.width = st ? 1080 : 1200; cv.height = st ? 1920 : 630;
    (st ? drawStory : drawCard)(cv.getContext("2d"), cv.width, cv.height);
    return new Promise(function (ok, no) { cv.toBlob(function (b) { b ? ok(b) : no(new Error("png failed")); }, "image/png"); });
  }

  // ---------- stage, navigation, motion ----------
  var qs = new URLSearchParams(location.search), idx = -1, DUR = 6000;
  // ?slide=N pins a slide and renders it still (no count-up or rise-in), for screenshots and deep links.
  var reduce = qs.has("slide") || (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  var stage = doc.getElementById("stage"), bars = doc.getElementById("bars"), live = doc.getElementById("live"), backdrop = doc.getElementById("backdrop");
  var ppBtn = doc.getElementById("pp"), prevBtn = doc.getElementById("prev"), nextBtn = doc.getElementById("next");
  if (reduce) doc.documentElement.classList.add("still");
  var auto = !reduce && !qs.has("slide") && qs.get("auto") !== "0", holding = false, hover = false, elapsed = 0, last = null;

  if (!S.length) {
    var empty = h("section", "slide on", null, [h("h2", null, "Not enough data yet."), h("p", "sub", "Run a report after a few sessions and come back.")]);
    empty.setAttribute("data-g", "1"); backdrop.setAttribute("data-g", "1"); slidesEl.appendChild(empty); return;
  }

  var els = S.map(function (s, i) {
    var sec = h("section", "slide" + (s.g === 9 ? " sum" : "")); sec.setAttribute("data-g", s.g);
    sec.setAttribute("aria-label", s.label + ", " + (i + 1) + " of " + S.length);
    s.build().forEach(function (k, j) { k.style.setProperty("--i", j); sec.appendChild(k); });
    var pe = sec.querySelector(".persona");
    if (pe) sec.insertBefore(h("h2", "sr", pe.textContent), pe);
    slidesEl.appendChild(sec); bars.appendChild(h("i", null, null, [h("b")]));
    return sec;
  });

  function setPP() {
    ppBtn.setAttribute("aria-pressed", auto ? "false" : "true"); ppBtn.setAttribute("aria-label", auto ? "Pause auto-advance" : "Play auto-advance");
    ppBtn.innerHTML = auto ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14M16 5v14" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>' : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5l11 7-11 7z" fill="currentColor"/></svg>';
  }
  function count(root, n) {
    root.querySelectorAll(".cnt").forEach(function (e) {
      var v = +e.getAttribute("data-v"), f = FMT[e.getAttribute("data-f")], t0 = null;
      if (reduce) { e.textContent = f(v); return; }
      e.textContent = f(0);
      requestAnimationFrame(function step(ts) {
        if (t0 == null) t0 = ts;
        var p = Math.min(1, (ts - t0) / 1100);
        e.textContent = f(p < 1 && idx === n ? v * (1 - Math.pow(1 - p, 3)) : v);
        if (p < 1 && idx === n) requestAnimationFrame(step);
      });
    });
  }
  function segs() {
    bars.childNodes.forEach(function (b, i) { b.classList.toggle("done", i < idx || (!auto && i === idx)); b.firstChild.style.transform = i === idx && auto ? "scaleX(" + Math.min(1, elapsed / DUR).toFixed(3) + ")" : ""; });
  }
  function go(n, silent) {
    n = Math.max(0, Math.min(S.length - 1, n));
    if (n === idx) return;
    els.forEach(function (e, i) { e.classList.toggle("on", i === n); e.setAttribute("aria-hidden", i === n ? "false" : "true"); });
    idx = n; elapsed = 0; last = null; segs();
    backdrop.setAttribute("data-g", S[n].g);
    prevBtn.disabled = n === 0; nextBtn.disabled = n === S.length - 1;
    count(els[n], n);
    if (!silent) live.textContent = els[n].querySelector("h2").textContent + " (" + (n + 1) + " of " + S.length + ")";
  }
  function tick(ts) {
    requestAnimationFrame(tick);
    if (last == null) last = ts;
    var dt = ts - last; last = ts;
    if (!auto || holding || hover || doc.hidden || idx >= S.length - 1) return;
    elapsed += dt; segs();
    if (elapsed >= DUR) go(idx + 1);
  }
  function close() { location.href = "index.html"; }

  var start = parseInt(qs.get("slide"), 10);
  go(start >= 1 && start <= S.length ? start - 1 : 0, true);
  setPP();
  if (!reduce) requestAnimationFrame(tick);

  prevBtn.addEventListener("click", function () { go(idx - 1); });
  nextBtn.addEventListener("click", function () { go(idx + 1); });
  doc.getElementById("close").addEventListener("click", close);
  ppBtn.addEventListener("click", function () { auto = !auto; setPP(); segs(); });
  stage.addEventListener("mouseenter", function () { hover = true; });
  stage.addEventListener("mouseleave", function () { hover = false; });
  var down = null, holdT = 0;
  stage.addEventListener("pointerdown", function (e) {
    if (e.target.closest("button, a, textarea, [data-nox]")) return;
    down = { x: e.clientX, y: e.clientY, t: Date.now() }; clearTimeout(holdT); holdT = setTimeout(function () { holding = true; }, 220);
  });
  function release(e, cancel) {
    clearTimeout(holdT); holding = false;
    if (!down || cancel) { down = null; return; }
    var dx = e.clientX - down.x, dy = e.clientY - down.y, dt = Date.now() - down.t, r = stage.getBoundingClientRect(); down = null;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.2) return go(dx < 0 ? idx + 1 : idx - 1);
    if (dt < 220 && Math.abs(dx) < 12 && Math.abs(dy) < 12) go((e.clientX - r.left) < r.width * 0.33 ? idx - 1 : idx + 1);
  }
  stage.addEventListener("pointerup", function (e) { release(e, false); });
  stage.addEventListener("pointercancel", function (e) { release(e, true); });
  doc.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    var onCtl = e.target.closest && e.target.closest("button, a, textarea");
    if (e.key === "ArrowRight") go(idx + 1);
    else if (e.key === "ArrowLeft") go(idx - 1);
    else if (e.key === " " && !onCtl) { e.preventDefault(); go(idx + 1); }
    else if (e.key === "Escape") close();
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(S.length - 1);
  });

  window.CCWrapped = { story: function () { return render("story"); }, card: function () { return render("card"); }, post: post, slides: S.length };
})();
