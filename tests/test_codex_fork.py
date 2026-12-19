"""Forked Codex sub-agent rollouts replay the parent's history; only the child's own usage is its cost."""
from __future__ import annotations

import json
import sqlite3

from cc_retrospect.config import Config, default_config
from cc_retrospect.parsers import analyze_codex_session
from cc_retrospect.warehouse import build

PARENT = "00000000-0000-4000-8000-0000000000aa"
CHILD = "00000000-0000-4000-8000-0000000000bb"


def _tc(i, inp, cached, out):
    t = {"input_tokens": inp, "cached_input_tokens": cached, "output_tokens": out, "total_tokens": inp + out}
    return {"timestamp": f"2026-01-02T10:00:{i:02d}Z", "type": "event_msg",
            "payload": {"type": "token_count", "info": {"total_token_usage": t, "last_token_usage": {"input_tokens": 5}}}}


def _call(i):
    return {"timestamp": f"2026-01-02T10:00:{i:02d}Z", "type": "response_item", "payload": {
        "type": "function_call", "name": "exec_command", "arguments": json.dumps({"cmd": "pwd"}), "call_id": f"c{i}"}}


def _burst(row):  # replayed rows are written together, stamped with the fork time
    return {**row, "timestamp": "2026-01-02T10:00:00Z"}


def _meta(sid, extra):
    return {"timestamp": "2026-01-02T10:00:00Z", "type": "session_meta", "payload": {"id": sid, "cwd": "/w", **extra}}


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def _child_rows(restart=False):
    spawn = {"subagent": {"thread_spawn": {"parent_thread_id": PARENT}}}
    replay = [_burst(r) for r in (_tc(1, 1_000_000, 400_000, 100_000), _call(2), _tc(3, 1_000_000, 400_000, 100_000),
                                  _tc(4, 2_000_000, 900_000, 300_000))]
    own = _tc(8, 50_000, 0, 10_000) if restart else _tc(8, 2_100_000, 900_000, 310_000)
    return [_meta(CHILD, {"source": spawn, "parent_thread_id": PARENT, "forked_from_id": PARENT,
                          "subagent_history_start_ordinal": 2 + len(replay)}),
            {"timestamp": "2026-01-02T10:00:00Z", "type": "turn_context", "payload": {"model": "gpt-5.5"}},
            *replay, _call(7), own]


def test_replayed_history_not_counted(tmp_path):
    p = tmp_path / f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl"
    _write(p, _child_rows())
    s = analyze_codex_session(p, default_config())
    assert s and (s.total_input_tokens, s.total_output_tokens) == (100_000, 10_000)  # own delta only
    assert s.tool_counts == {"Bash": 1}  # the replayed call is not this session's


def test_counter_restart_after_replay_counts_whole(tmp_path):
    p = tmp_path / f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl"
    _write(p, _child_rows(restart=True))
    s = analyze_codex_session(p, default_config())
    assert s and (s.total_input_tokens, s.total_output_tokens) == (50_000, 10_000)


def test_warehouse_parent_hash_and_rollup(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    day = tmp_path / "codex" / "sessions" / "2026" / "01" / "02"
    _write(day / f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl", _child_rows())
    _write(day / f"rollout-2026-01-02T10-00-00-{PARENT}.jsonl",
           [_meta(PARENT, {"source": "vscode"}), {"timestamp": "2026-01-02T10:00:00Z", "type": "turn_context", "payload": {"model": "gpt-5.5"}},
            _call(2), _tc(3, 1_000_000, 400_000, 100_000)])
    cfg = Config(_env_file=None, data_dir=tmp_path / "data", claude_dir=tmp_path / "claude")
    build(cfg)
    con = sqlite3.connect(cfg.data_dir / "warehouse.sqlite")
    rows = con.execute("SELECT is_subagent, parent_hash IS NOT NULL, n_calls FROM sessions ORDER BY is_subagent").fetchall()
    assert rows == [(0, 0, 1), (1, 1, 1)]  # child: parent linked, replayed call dropped
    assert con.execute("SELECT COUNT(*) FROM sessions c JOIN sessions p ON c.parent_hash = p.session_id_hash").fetchone() == (1,)


def test_session_key_strips_zst():
    from pathlib import Path

    from cc_retrospect.parsers import codex_session_key
    assert codex_session_key(Path(f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl.zst")) == CHILD
    assert codex_session_key(Path(f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl")) == CHILD


def _plain(sid, source, extra, rows):
    return [_meta(sid, {"source": source, **extra}), {"timestamp": "2026-01-02T10:00:00Z", "type": "turn_context",
                                                       "payload": {"model": "gpt-5.5"}}, *rows]


def test_vscode_ordinal_is_not_replay(tmp_path):
    """vscode rollouts carry an ordinal equal to their row count while holding their own work: count it."""
    p = tmp_path / f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl"
    rows = [_tc(5, 100_000, 0, 10_000), _call(6), _tc(7, 200_000, 0, 30_000)]
    _write(p, _plain(CHILD, "vscode", {"subagent_history_start_ordinal": 5}, rows))
    s = analyze_codex_session(p, default_config())
    assert s and (s.total_input_tokens, s.total_output_tokens) == (200_000, 30_000) and s.tool_counts == {"Bash": 1}


def test_ordinal_equal_to_row_count_keeps_own_rows(tmp_path):
    """Ordinal == file length but rows after the burst carry later timestamps: that is own work."""
    p = tmp_path / f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl"
    spawn = {"subagent": {"thread_spawn": {"parent_thread_id": PARENT}}}
    rows = [_burst(_tc(0, 1_000_000, 0, 100_000)), _burst(_call(0)), _tc(8, 1_050_000, 0, 120_000)]
    _write(p, _plain(CHILD, spawn, {"subagent_history_start_ordinal": 5}, rows))  # 2 head rows + 3 = 5 = len
    s = analyze_codex_session(p, default_config())
    assert s and (s.total_input_tokens, s.total_output_tokens) == (50_000, 20_000) and s.tool_counts == {}


def test_fork_without_ordinal_first_total_is_baseline(tmp_path):
    p = tmp_path / f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl"
    late = {"timestamp": "2026-01-02T10:00:09Z"}
    rows = [{**_call(5), **late}, {**_tc(6, 5_000_000, 0, 500_000), **late}, {**_tc(7, 5_100_000, 0, 510_000), **late}]
    _write(p, _plain(CHILD, "vscode", {"forked_from_id": PARENT}, rows))
    s = analyze_codex_session(p, default_config())
    assert s and (s.total_input_tokens, s.total_output_tokens) == (100_000, 10_000)


def test_fork_without_ordinal_replay_burst(tmp_path):
    """Token totals written inside the fork-time burst are the parent's counter; own usage starts after it."""
    p = tmp_path / f"rollout-2026-01-02T10-00-00-{CHILD}.jsonl"
    late = lambda r, s: {**r, "timestamp": f"2026-01-02T10:00:{s:02d}Z"}  # noqa: E731
    rows = [_tc(0, 1_000_000, 0, 100_000), _tc(0, 2_000_000, 0, 200_000), late(_tc(0, 2_100_000, 0, 210_000), 9)]
    _write(p, _plain(CHILD, "vscode", {"forked_from_id": PARENT}, rows))
    s = analyze_codex_session(p, default_config())
    assert s and (s.total_input_tokens, s.total_output_tokens) == (100_000, 10_000)
