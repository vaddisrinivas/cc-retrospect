"""Report builder: synthetic sessions -> validated report with hand-computed counts."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import make_synth  # noqa: E402

from cc_retrospect import pipeline, report_builder, schema_v1  # noqa: E402
from cc_retrospect.config import default_config  # noqa: E402

NOW = datetime(2026, 1, 12, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def report(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return report_builder.build_report_dict(make_synth.make_sessions(), default_config(), pipeline.load_changes(), pipeline.load_finding_defs(), now=NOW)


def _f(r, fid):
    return next(f for f in r["findings"] if f["id"] == fid)


def test_validates_both_ways(report):
    assert schema_v1.validate(report) == []
    js = pytest.importorskip("jsonschema")
    js.Draft202012Validator(json.loads(schema_v1.SCHEMA_PATH.read_text())).validate(report)


# Hand-computed from make_synth: every finding call has a full 360s gap = 0.1h.
@pytest.mark.parametrize("fid,calls,hours,harness", [
    ("poll-sleep", 3, 0.3, "claude"),
    ("repeat-git-status", 6, 0.6, "both"),
    ("reads-dumps", 3, 0.3, "claude"),
    ("safety-destructive", 1, 0.1, "claude"),
    ("repeat-inline-script", 2, 0.2, "claude"),
    ("poll-agents", 5, 0.5, "codex"),
    ("repeat-plan", 1, 0.1, "codex"),
    ("config-git", 2, 0.2, "codex"),
    ("waste-webfetch-github", 3, 0.0, "claude"),
    ("repeat-tool-chains", 6, 0.0, "claude"),
])
def test_finding_counts(report, fid, calls, hours, harness):
    f = _f(report, fid)
    assert (f["calls"], f["est_hours"], f["harness"]) == (calls, hours, harness)


def test_no_unexpected_findings(report):
    assert len(report["findings"]) == 10


def test_harness_totals_and_tokens(report):
    h = {x["id"]: x for x in report["harnesses"]}
    assert (h["claude"]["calls"], h["claude"]["sessions"], h["claude"]["est_hours"]) == (15, 1, 1.4)
    assert (h["codex"]["calls"], h["codex"]["est_hours"]) == (11, 1.0)
    # session-level totals (input+output+cache write), cache read reported apart; unpriced codex stays unknown, never $0
    assert h["claude"]["est_tokens"] == 1_500_000 and h["claude"]["cache_read_tokens"] == 5_000_000
    assert h["claude"]["est_usd"] == 12.5
    assert h["codex"]["est_tokens"] == 500_000 and h["codex"]["est_usd"] == 0.0
    assert report["metrics"]["tokens"]["before"] == 2_000_000 and report["metrics"]["usd"]["before"] == 12.5
    assert "1 session(s) had no known price" in report["method"]["usd"]


def test_metrics_after_subtracts_normalized_savings(report):
    m = report["metrics"]
    assert (m["hours"]["before"], m["actions"]["before"]) == (2.4, 26)
    # guard-claude 0.60h + guard-codex 0.06h + git-fsmonitor 0.04h; actions 6.0 + 0.6 + 0.4
    assert m["hours"]["after"] == 1.7
    assert m["actions"]["after"] == 19


def test_changes_load_and_status():
    ch = pipeline.load_changes()
    assert len([c for c in ch if "when" not in c]) == 8  # escalations (with `when`) are counted in test_escalation.py
    assert all(len(c["label"]) <= 24 for c in ch)
    ids = {f["id"] for f in pipeline.load_finding_defs()}
    assert all(set(c.get("saves", {})) <= ids for c in ch)


def test_status_from_detect_and_state(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    r = report_builder.build_report_dict(
        make_synth.make_sessions(), default_config(), pipeline.load_changes(), pipeline.load_finding_defs(), now=NOW,
        detect_fn=lambda c: c["id"] == "git-fsmonitor", state_fn=lambda i: "failed" if i == "guard-codex" else None,
    )
    st = {c["id"]: c["status"] for c in r["changes"]}
    assert (st["git-fsmonitor"], st["guard-codex"], st["guard-claude"]) == ("applied", "failed", "proposed")
    assert r["metrics"]["hours"]["after"] == 1.76  # guard-codex (failed) no longer counted: 2.4 - 0.60 - 0.04


def test_reverted_change_is_offered_again(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    r = report_builder.build_report_dict(
        make_synth.make_sessions(), default_config(), pipeline.load_changes(), pipeline.load_finding_defs(), now=NOW,
        detect_fn=lambda c: False, state_fn=lambda i: "reverted" if i == "guard-codex" else None,
    )
    c = next(c for c in r["changes"] if c["id"] == "guard-codex")
    assert c["status"] == "reverted" and c["saving"]["hours"] > 0 and not c["undoable"]


def test_empty_sessions_validate(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    r = report_builder.build_report_dict([], default_config(), pipeline.load_changes(), pipeline.load_finding_defs(), now=NOW)
    assert schema_v1.validate(r) == []
    assert r["findings"] == [] and r["window"] == {"from": "2026-01-12", "to": "2026-01-12"}


def test_context_reads_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "CLAUDE.md").write_text("x" * 400)
    assert report_builder.build_context() == {"claude_user_tokens": 100}


@pytest.mark.parametrize("name,inp,key", [
    ("Bash", {"command": "cd /a && FOO=1 git -C /b status"}, "git status"),
    ("Bash", {"command": "sed -n '1,5p' f"}, "sed -n"),
    ("Bash", {"command": "python3 - <<EOF\nx\nEOF"}, "python3 -(stdin)"),
    ("exec_command", {"cmd": ["sleep", "3"]}, "sleep"),
    ("Read", {"file_path": "f"}, "Read"),
])
def test_call_key(name, inp, key):
    assert report_builder.call_key(name, json.dumps(inp))[0] == key


def test_call_key_truncated_json():
    assert report_builder.call_key("Bash", '{"command": "git status && ls -la /very/lo')[0] == "git status"


def test_build_report_and_write(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    r = pipeline.build_report(default_config(), sessions=make_synth.make_sessions())
    assert schema_v1.validate(r) == []
    only = pipeline.build_report(default_config(), harness="codex", sessions=make_synth.make_sessions())
    assert [h["id"] for h in only["harnesses"]] == ["codex"]
    p = pipeline.write_report(r, tmp_path / "out")
    assert p.name == "report.json" and json.loads(p.read_text()) == r
    assert not list((tmp_path / "out").glob("*.tmp"))


def test_build_report_rejects_invalid(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(report_builder, "build_report_dict", lambda *a, **k: {"version": "1.0.0"})
    monkeypatch.setattr(pipeline, "build_report_dict", lambda *a, **k: {"version": "1.0.0"})
    with pytest.raises(ValueError, match="invalid report"):
        pipeline.build_report(default_config(), sessions=[])


def test_diary_days_unknown_price_is_null_not_zero(report):
    days = report["extras"]["diary"]["days"]
    assert set(days) == {"2026-01-10", "2026-01-11"}
    assert days["2026-01-11"]["cost"] is None and days["2026-01-11"]["unpriced_sessions"] == 1  # codex, unknown model
    assert days["2026-01-11"]["cost_tier"] is None
    d = days["2026-01-10"]
    assert d["cost"] == 12.5 and d["unpriced_sessions"] == 0 and d["session_count"] == 1  # priced model
    assert d["top_tools"] == [] and d["top_projects"] == [["proj-a", 12.5]]


def test_diary_cost_sums_priced_sessions(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    ss = make_synth.make_sessions()
    ss[0].total_cost = 12.345
    ss[1].total_cost = 99.0
    d = report_builder.build_diary_days(ss, default_config())
    assert d["2026-01-10"]["cost"] == 12.35 and d["2026-01-10"]["cost_tier"] == "active"
    assert d["2026-01-11"]["cost"] is None


@pytest.mark.parametrize("raw,want", [
    ("-Users-alice-Projects-proxy", "proxy"),
    ("-home-bob-Documents-notes-app", "notes-app"),
    ("-Users-alice-tools", "tools"),
    ("-Users-alice", "home"),
    ("plain-project", "plain-project"),
])
def test_short_project_strips_home_prefix(raw, want):
    assert report_builder._short_project(raw) == want


def test_diary_top_projects_have_no_home_prefix(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    sessions = make_synth.make_sessions()
    for s in sessions:
        s.project = "-Users-alice-Projects-proxy"
    days = report_builder.build_diary_days(sessions, default_config())
    names = {p[0] for d in days.values() for p in d["top_projects"]}
    assert names == {"proxy"}
