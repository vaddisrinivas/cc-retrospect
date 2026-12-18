"""Codex ingest: rollout parsing, pricing, CODEX_HOME root, new config keys, back-compat cache."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from cc_retrospect.cache import load_all_sessions
from cc_retrospect.config import Config
from cc_retrospect.models import SessionSummary
from cc_retrospect.parsers import analyze_codex_session

FIX = Path(__file__).parent / "fixtures"
ROLLOUT = next((FIX / "codex").rglob("rollout-*.jsonl"))


def _cfg(tmp_path, monkeypatch, **kw):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return Config(_env_file=None, data_dir=tmp_path / "data", claude_dir=tmp_path / "claude", **kw)


def test_parse_codex_rollout(tmp_path, monkeypatch):
    s = analyze_codex_session(ROLLOUT, _cfg(tmp_path, monkeypatch))
    assert s and s.harness == "codex"
    assert s.session_id == "00000000-0000-4000-8000-000000000001"
    assert s.cwd == "/work/demo" and s.git_branch == "main"
    assert s.user_message_count == 1 and s.assistant_message_count == 1
    assert s.tool_counts == {"Bash": 2, "spawn_agent": 1} and s.subagent_count == 1
    assert s.tool_calls[0].is_error and s.tool_calls[0].output_snippet.startswith("ls:")
    assert s.duration_minutes == pytest.approx(10.0)
    # cached split out of input; totals are the last cumulative value
    assert (s.total_input_tokens, s.total_cache_read_tokens, s.total_output_tokens) == (1_100_000, 900_000, 300_000)


def test_codex_cost_hand_math(tmp_path, monkeypatch):
    s = analyze_codex_session(ROLLOUT, _cfg(tmp_path, monkeypatch))
    # gpt-5.5: $5 in, $0.50 cached, $30 out per Mtok
    expected = 1.1 * 5.0 + 0.9 * 0.50 + 0.3 * 30.0
    assert s.total_cost == pytest.approx(expected)
    assert s.model_breakdown == {"gpt-5.5": pytest.approx(expected)}


def test_unknown_codex_model_costs_zero(tmp_path, monkeypatch):
    f = tmp_path / "rollout-x-00000000-0000-4000-8000-000000000002.jsonl"
    f.write_text(ROLLOUT.read_text().replace("gpt-5.5", "gpt-9-unpriced"))
    s = analyze_codex_session(f, _cfg(tmp_path, monkeypatch))
    assert s.total_cost == 0.0 and s.total_output_tokens == 300_000


def test_empty_or_garbage_returns_none(tmp_path, monkeypatch):
    f = tmp_path / "rollout-g.jsonl"
    f.write_text("nope\n[1,2]\n{\"payload\":3}\n")
    assert analyze_codex_session(f, _cfg(tmp_path, monkeypatch)) is None


def _claude_tree(tmp_path):
    proj = tmp_path / "claude" / "projects" / "-work-demo"
    proj.mkdir(parents=True)
    shutil.copy(FIX / "sample_session.jsonl", proj / "sample.jsonl")


def test_load_both_harnesses_and_filter(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    _claude_tree(tmp_path)
    home = tmp_path / "ch"
    shutil.copytree(FIX / "codex", home / "sessions")
    monkeypatch.setenv("CODEX_HOME", str(home))
    both = load_all_sessions(cfg)
    assert {s.harness for s in both} == {"claude", "codex"}
    assert [s.harness for s in load_all_sessions(cfg, harness="codex")] == ["codex"]
    assert {s.harness for s in load_all_sessions(cfg, harness="claude")} == {"claude"}
    # second load comes from cache with harness preserved
    again = load_all_sessions(cfg)
    assert sorted(s.harness for s in again) == sorted(s.harness for s in both)
    lines = (tmp_path / "data" / "sessions.jsonl").read_text().splitlines()
    assert sum('"harness":"codex"' in ln for ln in lines) == 1  # codex rows cached once, not re-appended


def test_codex_home_override_via_config(tmp_path, monkeypatch):
    other = tmp_path / "other"
    shutil.copytree(FIX / "codex", other / "sessions")
    cfg = _cfg(tmp_path, monkeypatch, harness={"codex_home": str(other)})
    assert cfg.codex_sessions_dir == other / "sessions"
    assert len(load_all_sessions(cfg, harness="codex")) == 1
    assert load_all_sessions(_cfg(tmp_path / "e", monkeypatch), harness="codex") == []


def test_new_config_env_keys(tmp_path, monkeypatch):
    env = tmp_path / "config.env"
    env.write_text("GUARD__ENABLED=true\nGUARD__H3=false\nAPPLY__AUTO_LOW_RISK=true\n"
                   "SCHEDULE__CADENCE=daily\nHARNESS__CODEX_HOME=/x/codex\n")
    c = Config(_env_file=str(env))
    assert c.guard.enabled and not c.guard.h3 and c.guard.h1
    assert c.apply.auto_low_risk and c.schedule.cadence == "daily"
    assert c.harness.codex_home == Path("/x/codex")
    d = Config(_env_file=None)
    assert not d.guard.enabled and not d.apply.auto_low_risk and d.schedule.cadence == "weekly"
    assert d.harness.codex_home is None


def test_old_cache_line_without_harness_loads(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch)
    old = SessionSummary(session_id="old1").model_dump()
    del old["harness"]
    cfg.data_dir.mkdir(parents=True)
    (cfg.data_dir / "sessions.jsonl").write_text(json.dumps(old) + "\n")
    assert SessionSummary.model_validate(old).harness == "claude"
