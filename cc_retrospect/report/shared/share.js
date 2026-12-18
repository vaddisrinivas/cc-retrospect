(function () {
  "use strict";
  var doc = document;
  var bar = doc.querySelector(".ccs-bar");
  var dlg = doc.querySelector(".ccs-dlg");
  if (!bar || !dlg) return;

  function meta(n, d) {
    var m = doc.querySelector('meta[name="' + n + '"]');
    return (m && m.getAttribute("content")) || d;
  }
  var REPO = meta("retrospect-repo", "https://github.com/vaddisrinivas/cc-retrospect");
  var UI = meta("retrospect-ui", "");
  var UIS = meta("retrospect-uis", "").split(",").map(function (s) { return s.trim(); }).filter(Boolean);
  var TAG = "Free, local retrospective for Claude Code and Codex: find wasted agent time, apply fixes with undo.";
  var REPO_SHORT = "github.com/vaddisrinivas/cc-retrospect";

  var D = {};
  try { D = JSON.parse(doc.getElementById("data").textContent) || {}; } catch (e) { D = {}; }

  function fin(x) { return typeof x === "number" && isFinite(x) ? x : null; }
  function get(o, p) { for (var i = 0; i < p.length; i++) { if (o == null) return null; o = o[p[i]]; } return o; }
  function str(x) { return typeof x === "string" ? x : ""; }
  function round(x) { return Math.round(x); }
  // Precision rule: hours always show one decimal, in the card and in the text, so totals and parts agree.
  function hrs(x) { x = fin(x); return x == null ? "Unknown" : Math.abs(x) < 1e-9 ? "0 h" : Math.abs(x) < 0.05 ? "<0.1 h" : x.toFixed(1) + " h"; }
  function compact(x) {
    x = fin(x); if (x == null) return "Unknown";
    var a = Math.abs(x);
    if (a >= 1e9) return (x / 1e9).toFixed(1).replace(/\.0$/, "") + "B";
    if (a >= 1e6) return (x / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
    if (a >= 1e3) return (x / 1e3).toFixed(a >= 1e5 ? 0 : 1).replace(/\.0$/, "") + "k";
    return String(round(x));
  }
  function usd(x) { x = fin(x); return x == null ? "Unknown" : "$" + compact(x); }
  function diff(m) { var b = fin(get(D, ["metrics", m, "before"])), a = fin(get(D, ["metrics", m, "after"])); return b == null || a == null ? null : Math.max(0, b - a); }
  function nth(m) { return fin(get(D, ["metrics", m, "before"])); }
  function names() {
    var h = Array.isArray(D.harnesses) ? D.harnesses : [];
    var NAME = { claude: "Claude Code", codex: "Codex" };
    var n = h.map(function (x) { return str(x && x.id); }).filter(Boolean).map(function (s) { return NAME[s] || s.charAt(0).toUpperCase() + s.slice(1); });
    return n.length ? n.join(" + ") : "Claude Code + Codex";
  }
  // Quiet = the total possible saving is negligible (hours < 0.05, tokens < 1000, usd < 0.01); unknown is not quiet.
  function quiet() {
    var h = diff("hours"), t = diff("tokens"), u = diff("usd");
    return h != null && h < 0.05 && (t == null || t < 1e3) && (u == null || u < 0.01);
  }
  var RN = { none: 0, low: 1, medium: 2, high: 3 };
  function top3() {
    var c = Array.isArray(D.changes) ? D.changes : [];
    var q = quiet();
    var l = c.map(function (x) { return { l: str(x && x.label), h: fin(get(x, ["saving", "hours"])), r: RN[str(x && x.risk)], risk: str(x && x.risk) }; })
      .filter(function (x) { return x.l && (q || x.h != null); });
    if (q) l.sort(function (a, b) { return (a.r == null ? 9 : a.r) - (b.r == null ? 9 : b.r) || a.l.localeCompare(b.l); });
    else l.sort(function (a, b) { return b.h - a.h; });
    l.forEach(function (x) { x.neg = x.h != null && x.h < 0.05; });
    return l.slice(0, 3);
  }
  function sessions() {
    var h = Array.isArray(D.harnesses) ? D.harnesses : [], n = null;
    h.forEach(function (x) { var v = fin(x && x.sessions); if (v != null) n = (n || 0) + v; });
    return n;
  }
  function logged() { var c = nth("actions"); return (c == null ? "Unknown" : compact(c)) + " tool calls · " + hrs(nth("hours")) + " logged"; }
  function days() {
    var f = Date.parse(get(D, ["window", "from"])), t = Date.parse(get(D, ["window", "to"]));
    return isFinite(f) && isFinite(t) && t >= f ? round((t - f) / 864e5) + 1 : null;
  }
  function range() {
    var f = str(get(D, ["window", "from"])), t = str(get(D, ["window", "to"]));
    return f && t ? f + " – " + t : "Unknown period";
  }

  function texts() {
    var av = diff("hours"), tot = nth("hours"), d = days();
    if (quiet()) {
      var qc = "I audited my AI coding agents (" + names() + "): " + logged() + ", no big waste found.";
      var qs = qc + " Free, local retrospective, cc-retrospect: " + REPO;
      if (qs.length > 280) qs = qc + " cc-retrospect (free, local): " + REPO;
      var qt = top3();
      var ql = qc + "\n\nI ran cc-retrospect, a free, local, open-source retrospective for Claude Code and Codex. Setup fixes it suggests:\n" +
        (qt.length ? qt.map(function (x) { return "- " + x.l; }).join("\n") : "- (none)") +
        "\n\nIt finds wasted agent time and applies fixes with undo.\n" + REPO;
      return { short: qs, long: ql };
    }
    var core = tot != null && av != null
      ? "My AI coding agents spent " + hrs(tot) + (d ? " in " + d + " days" : "") + "; " + hrs(av) + " was avoidable."
      : "I audited my AI coding agents' time.";
    var s = core + " Found it with cc-retrospect, a free local retrospective for Claude Code + Codex: " + REPO;
    if (s.length > 280) s = core + " Found with cc-retrospect (free, local): " + REPO;
    var t = top3();
    var l = core + "\n\nI ran cc-retrospect, a free, local, open-source retrospective for Claude Code and Codex. Top fixes by estimated hours:\n" +
      (t.length ? t.map(function (x) { return "- " + x.l + ": " + hrs(x.h); }).join("\n") : "- (no fixes listed)") +
      "\n\nIt finds wasted agent time and applies fixes with undo.\n" + REPO;
    return { short: s, long: l };
  }

  // ---------- card ----------
  var FONT = 'system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';
  function rr(c, x, y, w, h, r) { c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r); c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath(); }
  function fit(c, s, w) { if (c.measureText(s).width <= w) return s; while (s.length > 1 && c.measureText(s + "…").width > w) s = s.slice(0, -1); return s + "…"; }
  function drawCard(cv) {
    var c = cv.getContext("2d"), W = 1200, H = 630;
    cv.width = W; cv.height = H;
    var bg = c.createLinearGradient(0, 0, W, H); bg.addColorStop(0, "#0a0d16"); bg.addColorStop(1, "#141a2e");
    c.fillStyle = bg; c.fillRect(0, 0, W, H);
    var g = c.createRadialGradient(240, 120, 0, 240, 120, 620); g.addColorStop(0, "rgba(124,92,255,.30)"); g.addColorStop(1, "rgba(124,92,255,0)");
    c.fillStyle = g; c.fillRect(0, 0, W, H);
    var ag = c.createLinearGradient(0, 0, 560, 0); ag.addColorStop(0, "#9b87ff"); ag.addColorStop(1, "#35d6c4");
    c.textBaseline = "alphabetic";
    // brand
    c.fillStyle = ag; c.beginPath(); c.arc(76, 76, 8, 0, 7); c.fill();
    c.fillStyle = "#e8eaf2"; c.font = "600 24px " + FONT; c.fillText("cc-retrospect", 96, 85);
    // headline
    var av = diff("hours"), Q = quiet();
    if (Q) {
      c.fillStyle = ag; c.font = "800 84px " + FONT;
      c.fillText("My AI agents,", 64, 196); c.fillText("audited", 64, 284);
      c.fillStyle = "#f3f4fa"; c.font = "600 28px " + FONT;
      c.fillText("No big waste found in this window", 68, 332);
      c.fillStyle = "#9aa3b8"; c.font = "400 24px " + FONT;
      c.fillText(fit(c, logged(), 640), 68, 372);
      c.font = "400 20px " + FONT; c.fillText(fit(c, range() + " · " + names(), 640), 68, 402);
    } else {
    c.font = "800 150px " + FONT; c.fillStyle = ag;
    var big = av == null ? "Unknown" : hrs(av);
    if (av == null) c.font = "800 96px " + FONT;
    c.fillText(big, 64, 262);
    var bw = c.measureText(big).width;
    c.fillStyle = "#f3f4fa"; c.font = "700 42px " + FONT;
    c.fillText("of agent time was avoidable", 68, 322);
    c.fillStyle = "#9aa3b8"; c.font = "400 24px " + FONT;
    var tot = nth("hours");
    c.fillText(fit(c, (tot == null ? "Unknown" : hrs(tot)) + " logged · " + names(), 640), 68, 364);
    c.font = "400 20px " + FONT; c.fillText(range(), 68, 394);
    }
    // chips
    var chips = Q ? [[compact(nth("tokens")), "tokens logged"], [usd(nth("usd")), "est. cost"], [sessions() == null ? "Unknown" : compact(sessions()), "sessions"]]
      : [[compact(diff("tokens")), "tokens avoidable"], [usd(diff("usd")), "avoidable"], [compact(diff("actions")), "calls avoidable"]];
    var x = 64;
    chips.forEach(function (ch) {
      var w = 196;
      rr(c, x, 420, w, 104, 18); c.fillStyle = "rgba(255,255,255,.06)"; c.fill(); c.strokeStyle = "rgba(255,255,255,.12)"; c.lineWidth = 1.5; c.stroke();
      c.fillStyle = "#fff"; c.font = "750 44px " + FONT; c.fillText(fit(c, ch[0], w - 32), x + 20, 476);
      c.fillStyle = "#9aa3b8"; c.font = "400 20px " + FONT; c.fillText(ch[1], x + 20, 506);
      x += w + 14;
    });
    // top fixes panel
    var px = 740, pw = 396;
    rr(c, px, 64, pw, 448, 24); c.fillStyle = "rgba(255,255,255,.05)"; c.fill(); c.strokeStyle = "rgba(255,255,255,.12)"; c.stroke();
    c.fillStyle = "#9aa3b8"; c.font = "600 18px " + FONT; c.fillText(Q ? "SETUP FIXES READY" : "TOP FIXES BY EST. HOURS", px + 32, 110);
    var t = top3();
    if (!t.length) { c.fillStyle = "#9aa3b8"; c.font = "400 24px " + FONT; c.fillText("Unknown", px + 32, 170); }
    t.forEach(function (it, i) {
      var y = 150 + i * 118;
      c.fillStyle = ag; c.font = "800 22px " + FONT; c.fillText(String(i + 1), px + 32, y + 30);
      c.fillStyle = "#f3f4fa"; c.font = "600 28px " + FONT; c.fillText(fit(c, it.l, pw - 110), px + 66, y + 30);
      if (Q || it.neg) { c.fillStyle = "#35d6c4"; c.font = "700 30px " + FONT; c.fillText("Setup", px + 66, y + 76); if (it.risk) { var sw = c.measureText("Setup").width; c.fillStyle = "#9aa3b8"; c.font = "400 22px " + FONT; c.fillText((it.risk === "none" ? "no" : it.risk) + " risk", px + 66 + sw + 14, y + 76); } }
      else { c.fillStyle = "#35d6c4"; c.font = "750 36px " + FONT; c.fillText("est. −" + hrs(it.h), px + 66, y + 76); }
      if (i < t.length - 1) { c.fillStyle = "rgba(255,255,255,.09)"; c.fillRect(px + 32, y + 96, pw - 64, 1.5); }
    });
    // footer
    c.fillStyle = "#9aa3b8"; c.font = "400 22px " + FONT; c.fillText("cc-retrospect · free, local, open source", 64, 574);
    c.textAlign = "right"; c.fillStyle = "#e8eaf2"; c.font = "600 22px " + FONT; c.fillText(REPO_SHORT, W - 64, 574); c.textAlign = "left";
  }

  // ---------- shell wiring ----------
  doc.body.classList.add("ccs-pad");
  var q = function (s, r) { return (r || dlg).querySelector(s); };
  var repoA = bar.querySelector("[data-ccs-repo]"); repoA.setAttribute("href", REPO);
  bar.querySelector("[data-ccs-tagline]").textContent = TAG;
  var nav = bar.querySelector("[data-ccs-views]");
  UIS.forEach(function (u) {
    var a = doc.createElement("a"); a.href = "ui-" + u + ".html"; a.textContent = u;
    if (u === UI) a.setAttribute("aria-current", "page");
    nav.appendChild(a);
  });
  if (UIS.length < 2) nav.hidden = true;

  var cv = q("canvas"), ta = q(".ccs-ta"), count = q("[data-ccs-count]"), toast = q("[data-ccs-toast]");
  var gtoast = doc.querySelector("[data-ccs-gtoast]");
  var T = texts(), cur = "short", openBtn = bar.querySelector("[data-ccs-open]"), timer;
  // Toast shows inside the dialog while it is open (top layer), else in a page-level toast.
  function say(m) {
    var t = dlg.open ? toast : gtoast;
    [toast, gtoast].forEach(function (x) { x.classList.remove("ccs-on"); });
    t.textContent = m; t.classList.add("ccs-on"); clearTimeout(timer); timer = setTimeout(function () { t.classList.remove("ccs-on"); }, 2400);
  }
  function setTab(k) {
    T[cur] = ta.value; cur = k;
    dlg.querySelectorAll("[data-ccs-tab]").forEach(function (b) { var on = b.getAttribute("data-ccs-tab") === k; b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1; });
    ta.value = T[k]; ta.setAttribute("aria-labelledby", "ccs-t-" + k); upd();
  }
  function upd() { count.textContent = cur === "short" ? ta.value.length + " / 280" : ""; }
  dlg.querySelectorAll("[data-ccs-tab]").forEach(function (b) {
    b.addEventListener("click", function () { setTab(b.getAttribute("data-ccs-tab")); });
    b.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") { var k = cur === "short" ? "long" : "short"; setTab(k); q('[data-ccs-tab="' + k + '"]').focus(); e.preventDefault(); }
    });
  });
  ta.addEventListener("input", upd);

  function url() { return REPO; }
  var intents = [
    ["X", function () { return "https://x.com/intent/post?text=" + encodeURIComponent(ta.value); }],
    ["Bluesky", function () { return "https://bsky.app/intent/compose?text=" + encodeURIComponent(ta.value); }],
    ["LinkedIn", function () { return "https://www.linkedin.com/sharing/share-offsite/?url=" + encodeURIComponent(url()); }],
    ["Reddit", function () { return "https://www.reddit.com/submit?url=" + encodeURIComponent(url()) + "&title=" + encodeURIComponent(title()); }],
    ["Hacker News", function () { return "https://news.ycombinator.com/submitlink?u=" + encodeURIComponent(url()) + "&t=" + encodeURIComponent(title()); }]
  ];
  function title() { var av = diff("hours"); if (quiet()) return "My AI agents, audited (cc-retrospect)"; return av == null ? "cc-retrospect: find wasted AI agent time" : hrs(av) + " of my AI agent time was avoidable (cc-retrospect)"; }
  var box = q("[data-ccs-intents]");
  var links = intents.map(function (it) {
    var a = doc.createElement("a"); a.className = "ccs-btn"; a.target = "_blank"; a.rel = "noopener noreferrer"; a.textContent = it[0]; a.href = it[1]();
    box.appendChild(a); return [a, it[1]];
  });
  function refresh() { links.forEach(function (l) { l[0].href = l[1](); }); }
  ta.addEventListener("input", refresh);

  function blob() { return new Promise(function (res) { cv.toBlob(res, "image/png"); }); }
  var btnNative = q('[data-ccs-act="native"]'), btnImg = q('[data-ccs-act="image"]');
  if (navigator.share) btnNative.hidden = false;
  if (navigator.clipboard && window.ClipboardItem && navigator.clipboard.write) btnImg.hidden = false;
  function copyText(s) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(s);
    return new Promise(function (ok, no) { ta.select(); try { doc.execCommand("copy") ? ok() : no(); } catch (e) { no(e); } });
  }
  var acts = {
    text: function () { return copyText(ta.value).then(function () { say("Text copied"); }, function () { say("Copy failed. Select the text and copy manually."); }); },
    image: function () {
      return navigator.clipboard.write([new ClipboardItem({ "image/png": blob() })]).then(function () { say("Image copied"); }, function () { say("Image copy blocked. Use Download PNG."); });
    },
    png: function () {
      return blob().then(function (b) {
        var u = URL.createObjectURL(b), a = doc.createElement("a"); a.href = u; a.download = "cc-retrospect-share.png";
        doc.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 4000); say("PNG downloaded");
      });
    },
    native: function () {
      return blob().then(function (b) {
        var f = new File([b], "cc-retrospect-share.png", { type: "image/png" });
        var p = navigator.canShare && navigator.canShare({ files: [f] }) ? { files: [f], text: ta.value } : { text: ta.value, url: url() };
        return navigator.share(p);
      }).catch(function (e) { if (e && e.name !== "AbortError") say("Share unavailable here"); });
    }
  };
  dlg.querySelectorAll("[data-ccs-act]").forEach(function (b) { b.addEventListener("click", function () { acts[b.getAttribute("data-ccs-act")](); }); });

  function open() {
    try { drawCard(cv); } catch (e) { say("Card unavailable"); }
    cur = "short"; T = texts(); ta.value = T.short; setTab("short"); refresh();
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    ta.focus({ preventScroll: true });
  }
  openBtn.addEventListener("click", open);
  dlg.addEventListener("close", function () { openBtn.focus(); });
  dlg.addEventListener("click", function (e) { var r = dlg.getBoundingClientRect(); if (e.target === dlg && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)) dlg.close(); });

  window.CCShare = { drawCard: drawCard, texts: texts, open: open };
})();
