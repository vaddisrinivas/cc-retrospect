"""Cross-file Claude dedupe through the product report path (load_all_sessions)."""
from __future__ import annotations

import json

from cc_retrospect.cache import load_all_sessions
from cc_retrospect.config import Config


def _msg(mid, ts="2026-01-05T10:00:00Z"):
    return {"type": "assistant", "timestamp": ts, "sessionId": "s", "message": {
        "id": mid, "model": "claude-sonnet-4-5", "usage": {"input_tokens": 1000, "output_tokens": 500},
        "content": [{"type": "text", "text": "x"}]}}


def _w(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def _cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "nocodex"))
    return Config(_env_file=None, data_dir=tmp_path / "data", claude_dir=tmp_path / "claude")


def test_duplicate_message_ids_counted_once(tmp_path, monkeypatch):
    proj = tmp_path / "claude" / "projects" / "p"
    _w(proj / "a.jsonl", [_msg("m1"), _msg("m2")])
    _w(proj / "b.jsonl", [_msg("m1"), _msg("m2"), _msg("m3")])  # resumed: repeats m1, m2
    cfg = _cfg(tmp_path, monkeypatch)
    out = load_all_sessions(cfg)
    assert sum(s.total_input_tokens for s in out) == 3000
    # incremental: a later file repeating cached ids is still deduped against the cache
    _w(proj / "c.jsonl", [_msg("m3"), _msg("m4")])
    out = load_all_sessions(cfg)
    assert len(out) == 3 and sum(s.total_input_tokens for s in out) == 4000


def test_cache_without_id_sidecar_is_rebuilt(tmp_path, monkeypatch):
    proj = tmp_path / "claude" / "projects" / "p"
    _w(proj / "a.jsonl", [_msg("m1")])
    _w(proj / "b.jsonl", [_msg("m1")])
    cfg = _cfg(tmp_path, monkeypatch)
    load_all_sessions(cfg)
    (cfg.data_dir / "claimed_msgs.txt").unlink()
    assert sum(s.total_input_tokens for s in load_all_sessions(cfg)) == 1000


def test_hook_row_is_reparsed_with_dedupe(tmp_path, monkeypatch):
    from cc_retrospect.hooks import run_stop_hook
    proj = tmp_path / "claude" / "projects" / "p"
    _w(proj / "a.jsonl", [_msg("m1")])
    _w(proj / "b.jsonl", [_msg("m1"), _msg("m2")])
    cfg = _cfg(tmp_path, monkeypatch)
    assert sum(s.total_input_tokens for s in load_all_sessions(cfg)) == 2000
    run_stop_hook({"session_id": "b", "cwd": "/w"}, config=cfg)  # hook row for b: single-file view (2000 alone)
    out = load_all_sessions(cfg)
    assert len(out) == 2 and sum(s.total_input_tokens for s in out) == 2000
