"""Render a v1 report dict into one self-contained offline index.html."""
from __future__ import annotations

import html as _html
import json
import logging
import os
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

REPO = "https://github.com/vaddisrinivas/cc-retrospect"
TAGLINE = "Free, local retrospective for Claude Code and Codex: find wasted agent time, apply fixes with undo."
OG_IMAGE = "https://raw.githubusercontent.com/vaddisrinivas/cc-retrospect/main/demo-assets/og-card.png"
UIS = ("inbox", "editorial", "command", "cards", "classic")
DEFAULT_UI = "inbox"

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
VARIANTS = HERE / "variants"
SHARED = HERE / "shared"
_MARKS = ("/*CSS*/", "/*ECHARTS*/", "/*JS*/", "/*DATA*/")


def _blob(report: dict) -> str:
    """JSON safe to embed in a <script> element."""
    s = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    return s.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, suffix=".tmp", encoding="utf-8") as f:
        f.write(text)
        tmp = f.name
    try:
        os.replace(tmp, path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read(name: str, ui: str = DEFAULT_UI) -> str:
    """Read an asset; variants/<ui>/<name> wins over assets/<name>."""
    p = VARIANTS / ui / name
    return (p if ui != "classic" and p.is_file() else ASSETS / name).read_text(encoding="utf-8")


def _shared(name: str) -> str:
    p = SHARED / name
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _quiet(report: dict, hours_saved: float) -> bool:
    """Same 'negligible' rule as the views and share card: <0.05 h, <1000 tokens, <$0.01."""
    m = report.get("metrics") or {}

    def delta(k: str) -> float:
        try:
            v = (_num(m[k]["before"]) or 0) - (_num(m[k]["after"]) or 0)
        except (KeyError, TypeError):
            return 0.0
        return v

    return hours_saved < 0.05 and delta("tokens") < 1000 and delta("usd") < 0.01


def _og(report: dict) -> tuple[str, str]:
    """(title, description) for social cards; generic when hours metrics are missing."""
    try:
        h = report["metrics"]["hours"]
        before, after = _num(h["before"]), _num(h["after"])
    except (KeyError, TypeError):
        before = after = None
    if before is None or after is None:
        return "cc-retrospect: agent retrospective", TAGLINE
    w = report.get("window")
    w = w if isinstance(w, dict) else {}
    start, end = w.get("from"), w.get("to")
    span = f" {start} to {end}" if start and end else ""
    if _quiet(report, before - after):
        return (
            "My AI agents, audited · cc-retrospect",
            f"Claude Code + Codex retrospective: {before:.1f} h logged{span}, no big waste found. {TAGLINE}",
        )
    avoid = f"{before - after:.1f}"
    return (
        f"{avoid} h of agent time was avoidable \u00b7 cc-retrospect",
        f"Claude Code + Codex retrospective: {before:.1f} h logged{span}, {avoid} h avoidable. {TAGLINE}",
    )


def _fill(text: str, vals: dict[str, str]) -> str:
    for k, v in vals.items():
        text = text.replace("{{" + k + "}}", _html.escape(v, quote=True))
    return text


def _page(report: dict, ui: str, blob: str) -> str:
    html = _read("template.html", ui)
    title, desc = _og(report)
    vals = {"OG_TITLE": title, "OG_DESC": desc, "REPO": REPO, "UI": ui, "UIS": ",".join(UIS), "OG_IMAGE": OG_IMAGE}
    head = _fill(_shared("head.html"), vals)
    tail = ""
    if (_shared("share.css") or _shared("shell.html") or _shared("share.js")):
        tail = _fill(f"<style>{_shared('share.css')}</style>{_shared('shell.html')}<script>{_shared('share.js')}</script>", vals)
    if head and "</head>" in html:
        i = html.index("</head>")
        html = html[:i] + head + html[i:]
    if tail and "</body>" in html:
        i = html.rindex("</body>")
        html = html[:i] + tail + html[i:]
    # Lazy parts: a template without a marker never loads (or ships) that asset.
    return _expand(html, {
        "/*CSS*/": lambda: _read("report.css", ui),
        "/*ECHARTS*/": lambda: _read("echarts.min.js", ui),
        "/*JS*/": lambda: _read("report.js", ui) + "\n" + _read("extras.js", ui),
        "/*DATA*/": lambda: blob,
    })


def _expand(html: str, makers: dict) -> str:
    """Single pass over the template so substituted content is never rescanned."""
    out, i = [], 0
    while i < len(html):
        hit = next((m for m in _MARKS if html.startswith(m, i)), None)
        if hit:
            out.append(makers[hit]())
            i += len(hit)
        else:
            j = min((k for k in (html.find(m, i) for m in _MARKS) if k >= 0), default=len(html))
            out.append(html[i:j])
            i = j
    return "".join(out)


def _wrapped_data(report: dict) -> dict:
    """Allowlist copy of the report for the year-in-review story: totals, tool and model names only.

    Projects, paths, notes, session lists and finding targets never reach wrapped.html.
    """
    def pick(d, keys):
        return {k: d[k] for k in keys if isinstance(d, dict) and k in d}

    def rows(v):
        return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []

    def pairs(v):
        return [p[:2] for p in v if isinstance(p, list) and len(p) >= 2] if isinstance(v, list) else []

    harnesses = [
        dict(pick(h, ("id", "calls", "sessions", "est_hours", "est_tokens", "est_usd")),
             daily=[pick(d, ("date", "calls", "est_hours", "est_tokens")) for d in rows(h.get("daily"))])
        for h in rows(report.get("harnesses"))
    ]
    changes = [dict(pick(c, ("status",)), saving=pick(c.get("saving"), ("hours", "tokens", "usd", "actions"))) for c in rows(report.get("changes"))]
    days_in = (((report.get("extras") or {}).get("diary") or {}).get("days")) or {}
    days = {
        str(k): dict(pick(v, ("cost", "session_count", "duration_minutes")),
                     top_tools=pairs(v.get("top_tools")), top_models=pairs(v.get("top_models")))
        for k, v in days_in.items() if isinstance(v, dict)
    } if isinstance(days_in, dict) else {}
    return {
        "window": pick(report.get("window"), ("from", "to")),
        "harnesses": harnesses,
        "findings": [pick(f, ("id", "label", "category", "calls", "est_hours")) for f in rows(report.get("findings"))],
        "changes": changes,
        "metrics": report.get("metrics") if isinstance(report.get("metrics"), dict) else {},
        "extras": {"diary": {"days": days}},
    }


def _wrapped_page(report: dict) -> str:
    html = _shared("wrapped.html")
    vals = {
        "OG_TITLE": "My year with AI coding agents \u00b7 cc-retrospect",
        "OG_DESC": "Tool calls, estimated agent hours, top tools and an agent personality from my Claude Code and Codex logs. " + TAGLINE,
        "REPO": REPO, "UI": "wrapped", "UIS": ",".join(UIS), "OG_IMAGE": OG_IMAGE,
    }
    head = _fill(_shared("head.html"), vals)
    if head and "</head>" in html:
        i = html.index("</head>")
        html = html[:i] + head + html[i:]
    return _expand(html, {
        "/*CSS*/": lambda: _shared("wrapped.css"),
        "/*JS*/": lambda: _shared("wrapped.js"),
        "/*DATA*/": lambda: _blob(_wrapped_data(report)),
    })


def render(report: dict, out_dir: Path, ui: str = DEFAULT_UI) -> Path:
    """Write index.html (chosen ui), ui-<name>.html for every ui, wrapped.html (year in review), report.json and VENDOR.md; return index.html.

    The `{{TOKEN}}` placeholder is left in the meta tag; the server fills it per run.
    """
    out_dir = Path(out_dir)
    if ui not in UIS:
        log.warning("unknown report ui %r; using %r", ui, DEFAULT_UI)
        ui = DEFAULT_UI
    blob = _blob(report)
    pages = {name: _page(report, name, blob) for name in UIS}
    for name, text in pages.items():
        _atomic_write(out_dir / f"ui-{name}.html", text)
    index = out_dir / "index.html"
    _atomic_write(index, pages[ui])
    _atomic_write(out_dir / "wrapped.html", _wrapped_page(report))
    _atomic_write(out_dir / "report.json", json.dumps(report, indent=2, ensure_ascii=False))
    _atomic_write(out_dir / "VENDOR.md", _read("VENDOR.md", "classic"))
    return index
