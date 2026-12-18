"""Render tests: offline, token placeholder, schema-valid synthetic fixture."""
import copy
import json
import re
from pathlib import Path

import pytest

from cc_retrospect.report import render
from cc_retrospect import schema_v1

FIX = Path(__file__).parent / "fixtures" / "report_synth.json"


@pytest.fixture(scope="module")
def report():
    return json.loads(FIX.read_text(encoding="utf-8"))


@pytest.fixture()
def html(report, tmp_path):
    return render(report, tmp_path).read_text(encoding="utf-8")


def test_fixture_is_schema_valid_without_extras(report):
    r = copy.deepcopy(report)
    r.pop("extras")
    assert schema_v1.validate(r) == []


def test_outputs_written(report, tmp_path):
    idx = render(report, tmp_path)
    assert idx == tmp_path / "index.html"
    assert (tmp_path / "VENDOR.md").read_text().count("Apache-2.0") >= 1
    assert json.loads((tmp_path / "report.json").read_text())["version"] == "1.0.0"


def test_no_external_urls(html):
    # inlined ECharts carries licence/doc URLs in comments and strings; check loaded resources only
    assert not re.search(r"""<(?:script|link|img|iframe|source)\b[^>]*\b(?:src|href)\s*=\s*["']?(?:https?:)?//""", html, re.I)
    assert not re.search(r"""url\(\s*["']?(?:https?:)?//""", html, re.I)
    assert not re.search(r"@import", html)


def test_token_placeholder_present_once_in_meta(html):
    assert html.count('<meta name="retrospect-token" content="{{TOKEN}}">') == 1
    assert "{{TOKEN}}" not in html.replace('content="{{TOKEN}}"', "")


def test_markers_all_replaced(html):
    assert "/*CSS*/" not in html and "/*DATA*/" not in html and "/*ECHARTS*/" not in html


def test_data_blob_roundtrips_and_escapes(report, tmp_path):
    r = copy.deepcopy(report)
    r["method"]["time"] = "</script><b>x "
    html = render(r, tmp_path).read_text(encoding="utf-8")
    blob = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1)
    assert json.loads(blob)["method"]["time"] == r["method"]["time"]
    assert " " not in blob


def test_no_stray_equals_heading_glyph(html):
    shell = html.split("<script", 1)[0]
    assert not re.search(r"<h2[^>]*>\s*=", shell)
    assets = Path(__file__).parent.parent / "cc_retrospect" / "report" / "assets"
    for f in ("report.js", "extras.js"):
        assert '"eq"' not in (assets / f).read_text(encoding="utf-8")


def test_honest_wording_and_no_sankey(report, tmp_path):
    html = render(report, tmp_path, ui="classic").read_text(encoding="utf-8")
    assert 'id="sankey"' not in html and 'type:"sankey"' not in html
    assert "could be avoided" in html and "No new changes to review." in html
    assert "Previously undone" in html and "Not yet measured after applying" in html
    assert "Read-only report." in html and "Fix flow" not in html
    assert 'was <s>' not in html


UIS = ("inbox", "editorial", "command", "cards", "classic")


@pytest.mark.parametrize("ui", UIS)
def test_each_ui_renders_without_markers(report, tmp_path, ui):
    html = render(report, tmp_path, ui=ui).read_text(encoding="utf-8")
    for m in ("/*CSS*/", "/*JS*/", "/*DATA*/", "/*ECHARTS*/"):
        assert m not in html
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == (tmp_path / f"ui-{ui}.html").read_text(encoding="utf-8")


def test_all_ui_files_written(report, tmp_path):
    render(report, tmp_path, ui="cards")
    assert all((tmp_path / f"ui-{u}.html").is_file() for u in UIS)


def test_unknown_ui_falls_back_to_inbox(report, tmp_path, caplog):
    with caplog.at_level("WARNING"):
        render(report, tmp_path, ui="nope")
    assert "unknown report ui" in caplog.text
    assert (tmp_path / "index.html").read_text(encoding="utf-8") == (tmp_path / "ui-inbox.html").read_text(encoding="utf-8")


def test_only_token_placeholder_remains(report, tmp_path):
    render(report, tmp_path)
    for u in UIS:
        left = re.findall(r"\{\{[A-Z_]+\}\}", (tmp_path / f"ui-{u}.html").read_text(encoding="utf-8"))
        assert set(left) <= {"{{TOKEN}}"}


def test_og_title_computed_and_escaped():
    mod = __import__("cc_retrospect.report.render", fromlist=["x"])
    rep = {"metrics": {"hours": {"before": 270, "after": 152.4}}, "window": {"from": "2026-01-01", "to": "2026-01-30"}}
    t, d = mod._og(rep)
    assert t == "117.6 h of agent time was avoidable · cc-retrospect"
    assert d.startswith("Claude Code + Codex retrospective: 270.0 h logged 2026-01-01 to 2026-01-30, 117.6 h avoidable. ")
    assert mod._og({"metrics": {"hours": {"before": "x", "after": 1}}}) == ("cc-retrospect: agent retrospective", mod.TAGLINE)
    assert mod._og({}) == ("cc-retrospect: agent retrospective", mod.TAGLINE)
    assert mod._fill("{{OG_TITLE}}", {"OG_TITLE": "<script>"}) == "&lt;script&gt;"


def test_og_quiet_report_never_says_zero_hours_avoidable():
    mod = __import__("cc_retrospect.report.render", fromlist=["x"])
    m = {"hours": {"before": 0.44, "after": 0.44}, "tokens": {"before": 2074630, "after": 2074627},
         "usd": {"before": 19.97, "after": 19.97}}
    t, d = mod._og({"metrics": m, "window": {"from": "2026-04-06", "to": "2026-12-15"}})
    assert t == "My AI agents, audited · cc-retrospect"
    assert "no big waste found" in d and "0.0 h avoidable" not in d
    m["tokens"]["after"] = 0  # a real token saving keeps the hours headline
    assert mod._og({"metrics": m})[0].endswith("h of agent time was avoidable · cc-retrospect")


def test_shared_head_injected_and_escaped(report, tmp_path, monkeypatch):
    mod = __import__("cc_retrospect.report.render", fromlist=["x"])
    sh = tmp_path / "shared"
    sh.mkdir()
    (sh / "head.html").write_text('<meta property="og:title" content="{{OG_TITLE}}"><meta name="u" content="{{UI}}">')
    (sh / "share.js").write_text("var ccs=1;")
    monkeypatch.setattr(mod, "SHARED", sh)
    r = copy.deepcopy(report)
    r["metrics"]["hours"]["before"] = 10
    out = tmp_path / "o"
    html = mod.render(r, out, ui="editorial").read_text(encoding="utf-8")
    head = html.split("</head>", 1)[0]
    assert 'og:title" content="' in head and "<script>" not in head.split("og:title", 1)[1].split(">", 1)[0]
    assert 'name="u" content="editorial"' in head
    assert html.rindex("var ccs=1;") < html.rindex("</body>")


def test_missing_shared_dir_is_ignored(report, tmp_path, monkeypatch):
    mod = __import__("cc_retrospect.report.render", fromlist=["x"])
    monkeypatch.setattr(mod, "SHARED", tmp_path / "absent")
    assert mod.render(report, tmp_path / "o").is_file()


def test_config_default_ui_is_inbox():
    from cc_retrospect.config import Config
    assert Config().report.ui == "inbox"


def test_views_never_claim_unmeasured_hours_as_fact():
    """Savings are estimates; no view may say they were won back, reclaimed or saved."""
    root = Path(render.__globals__["HERE"])
    banned = re.compile(r"won back|reclaimed|hours saved|Every recommended fix is applied|can be won back|\$\{[^}]*\}[^`]{0,12} back\b")
    files = [*root.glob("variants/*/report.js"), *root.glob("shared/*.js"), root / "assets" / "report.js"]
    assert files
    hits = [f"{f.name}: {m.group(0)}" for f in files for m in banned.finditer(f.read_text(encoding="utf-8"))]
    assert hits == []


def test_every_view_renders_change_why_through_esc():
    """Optional change.why (escalation reason) must be shown in each view and escaped."""
    root = Path(render.__globals__["HERE"])
    files = [*root.glob("variants/*/report.js"), root / "assets" / "report.js"]
    assert len(files) == 5
    for f in files:
        src = f.read_text(encoding="utf-8")
        assert re.search(r"esc\(\s*c\.why\s*\)", src), f"{f.parent.name}: c.why not passed through esc()"
        assert not re.search(r"\$\{\s*c\.why\s*\}", src), f"{f.parent.name}: raw c.why interpolation"


def test_inbox_default_selection_excludes_medium_and_high_risk():
    src = (Path(render.__globals__["HERE"]) / "variants" / "inbox" / "report.js").read_text(encoding="utf-8")
    assert re.search(r'AUTO=c=>c\.risk==="low"\|\|c\.risk==="none"', src)
    assert '!=="high"' not in src
