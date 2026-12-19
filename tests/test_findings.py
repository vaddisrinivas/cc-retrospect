"""Findings: SQL-as-data rendering, n-too-small path, bootstrap, experiments join."""
from __future__ import annotations

import json

from cc_retrospect import findings
from cc_retrospect.commands import run_findings, run_warehouse
from cc_retrospect.warehouse import build, hasher
from tests.test_warehouse import SID, cfg  # noqa: F401  (fixture)


def test_headers_parse():
    fs = findings.load_findings()
    assert len(fs) >= 10 and all(f["min_n"] > 0 and f["label"] in ("measured", "estimate") for f in fs)


def test_bootstrap_deterministic_and_brackets():
    lo, hi = findings.bootstrap_ci(30, 100)
    assert (lo, hi) == findings.bootstrap_ci(30, 100)
    assert lo < 0.3 < hi


def test_findings_render_n_too_small(cfg, capsys):  # noqa: F811
    assert run_findings({}, config=cfg) == 1  # no warehouse yet
    assert run_warehouse({}, config=cfg) == 0
    assert run_findings({}, config=cfg) == 0
    out = capsys.readouterr().out
    assert "Poll share of calls" in out and "n too small" in out
    assert "experiment" not in out.lower()  # no experiments.jsonl, no arms


def test_findings_rate_with_ci(cfg, tmp_path):  # noqa: F811
    build(cfg)
    d = tmp_path / "sql"
    d.mkdir()
    (d / "p.sql").write_text("-- title: polls\n-- label: measured\n-- min_n: 1\n"
                             "SELECT agent AS label, SUM(is_poll) AS k, COUNT(*) AS n FROM calls GROUP BY agent;\n")
    fs = findings.load_findings(d)
    assert fs[0]["min_n"] == 1
    old, findings.SQL_DIR = findings.SQL_DIR, d
    try:
        text = findings.run(cfg).render_markdown()
    finally:
        findings.SQL_DIR = old
    assert "| claude" in text and "12.5% [" in text and "n=8" in text


def test_experiments_join(cfg, capsys):  # noqa: F811
    build(cfg)
    (cfg.data_dir / "experiments.jsonl").write_text(
        json.dumps({"v": 1, "session_id": SID, "ts": "2026-01-05T10:00:00Z", "arm": {"reminders": True, "caveman": False, "rtk": False}}) + "\n"
        + "not json\n")
    text = findings.run(cfg).render_markdown()
    assert "reminders=1 caveman=0 rtk=0" in text and "n too small (n=1" in text
    H = hasher(cfg.data_dir)
    assert H("session", SID) == H("session", SID) != H("session", "other")
