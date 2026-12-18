"""Year-in-review story: rendered page, privacy of the embedded data, server route, footer link."""
import json
import re
import urllib.request
from pathlib import Path

import pytest

from cc_retrospect.report import render, serve
from cc_retrospect.report.render import _wrapped_data

FIX = Path(__file__).parent / "fixtures" / "report_synth.json"


@pytest.fixture(scope="module")
def report():
    return json.loads(FIX.read_text(encoding="utf-8"))


@pytest.fixture()
def out(report, tmp_path):
    render(report, tmp_path)
    return tmp_path


def _embedded_blob(html: str) -> str:
    return re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1)


def test_render_writes_wrapped_without_leftover_markers(out):
    html = (out / "wrapped.html").read_text(encoding="utf-8")
    assert "<title>Year in review" in html and "My year with AI coding agents" in html
    for mark in ("/*CSS*/", "/*JS*/", "/*DATA*/", "/*ECHARTS*/"):
        assert mark not in html
    assert set(re.findall(r"\{\{[A-Z_]+\}\}", html)) == {"{{TOKEN}}"}
    assert 'content="https://github.com/vaddisrinivas/cc-retrospect"' in html
    assert 'property="og:title"' in html


def test_no_external_resources(out):
    html = (out / "wrapped.html").read_text(encoding="utf-8")
    assert not re.search(r"""<(?:script|link|img|iframe|source)\b[^>]*\b(?:src|href)\s*=\s*["']?(?:https?:)?//""", html, re.I)


def test_private_fields_are_not_in_the_file(report, out):
    html = (out / "wrapped.html").read_text(encoding="utf-8")
    days = report["extras"]["diary"]["days"]
    names = {p[0] for d in days.values() for p in d.get("top_projects", [])}
    names |= {s["project"] for d in days.values() for s in d.get("sessions", [])}
    notes = {n for d in days.values() for n in d.get("notes", [])}
    assert names and notes
    assert "top_projects" not in html and '"sessions":[{' not in html
    for n in names | notes:
        assert f'"{n}"' not in html
    assert "~/.example" not in html  # change targets


def test_wrapped_data_keeps_only_aggregates(report):
    d = _wrapped_data(report)
    day = next(iter(d["extras"]["diary"]["days"].values()))
    assert set(day) <= {"cost", "session_count", "duration_minutes", "top_tools", "top_models"}
    assert day["top_tools"] and day["top_models"]
    assert set(d["changes"][0]) == {"status", "saving"}
    assert "daily" in d["harnesses"][0] and "categories" not in d["harnesses"][0]


def test_wrapped_data_tolerates_missing_sections():
    d = _wrapped_data({})
    assert d["harnesses"] == [] and d["findings"] == [] and d["extras"]["diary"]["days"] == {}
    assert json.dumps(d)


def test_embedded_blob_is_valid_json(out):
    blob = json.loads(_embedded_blob((out / "wrapped.html").read_text(encoding="utf-8")).replace("<\\/", "</"))
    assert blob["window"] == {"from": "2026-01-01", "to": "2026-01-30"}


def test_story_copy_and_privacy_note_present(out):
    js = (out / "wrapped.html").read_text(encoding="utf-8")
    assert "Only totals, tool names and model names. No projects, paths or prompts." in js
    assert "Share story" in js and "Share card" in js and "Copy text" in js


def test_footer_links_to_year_in_review(out):
    for name in ("index.html", "ui-cards.html", "ui-classic.html"):
        html = (out / name).read_text(encoding="utf-8")
        assert re.search(r'<a href="wrapped.html">Year in review</a>', html), name


def test_server_serves_wrapped_with_token(report, tmp_path):
    render(report, tmp_path)
    server, url, token = serve(tmp_path, apply_fn=lambda c: {"ok": True}, undo_fn=lambda c: {"ok": True})
    try:
        with urllib.request.urlopen(url + "wrapped.html", timeout=5) as r:
            body = r.read().decode()
            assert r.status == 200 and r.headers["Content-Type"].startswith("text/html")
    finally:
        server.shutdown()
        server.server_close()
    assert token in body and "{{TOKEN}}" not in body
