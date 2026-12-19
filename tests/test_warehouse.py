"""Warehouse: hermetic synthetic Claude + Codex transcripts; privacy of the sqlite bytes."""
from __future__ import annotations

import json
import os
import sqlite3

import pytest

from cc_retrospect.config import Config
from cc_retrospect.warehouse import build, exec_cmds, shape_of

U = "/Us" "ers/someone"  # split so the repo privacy scan does not flag the fixture
SID = "11111111-1111-4111-8111-111111111111"
SECRETS = [b"Fix secret thing", b"find-generic-password", b"emulator-5554", U.encode(), b"commit -m", b"secret body"]
HEREDOC = "cat <<'EOF'\nsecret body\nEOF"
COMMIT = 'git commit -m "Fix \\"secret thing\\" now"'


def _w(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def _claude(path):
    n = [0]

    def use(tool, inp, ts):
        n[0] += 1
        uid = f"t{n[0]}"
        return uid, {"type": "assistant", "timestamp": ts, "sessionId": SID, "message": {
            "id": f"m{n[0]}", "model": "claude-sonnet-4-5",
            "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 200000},
            "content": [{"type": "tool_use", "id": uid, "name": tool, "input": inp}]}}

    def res(uid, err, ts):
        return {"type": "user", "timestamp": ts, "message": {"content": [
            {"type": "tool_result", "tool_use_id": uid, "is_error": err, "content": "x" * 40}]}}

    rows, steps = [], [
        ("Read", {"file_path": U + "/app/a.py"}, False), ("Read", {"file_path": U + "/app/a.py"}, False),
        ("Bash", {"command": COMMIT}, True), ("Bash", {"command": COMMIT}, True), ("Bash", {"command": "sleep 30"}, False),
        ("Bash", {"command": "security find-generic-password -s x"}, False),
        ("Bash", {"command": "adb -s emulator-5554 shell ls"}, False), ("Bash", {"command": HEREDOC}, False)]
    for i, (tool, inp, err) in enumerate(steps):
        uid, a = use(tool, inp, f"2026-01-05T10:00:{i:02d}Z")
        rows += [a, res(uid, err, f"2026-01-05T10:00:{i:02d}Z")]
    _w(path, rows)


def _codex(path):
    def call(n, name, args, typ="function_call"):
        key = "input" if typ == "custom_tool_call" else "arguments"
        return {"timestamp": f"2026-01-06T09:00:{n:02d}Z", "type": "response_item",
                "payload": {"type": typ, "name": name, key: args, "call_id": f"c{n}"}}

    def out(n, text, typ="function_call_output"):
        return {"timestamp": f"2026-01-06T09:00:{n:02d}Z", "type": "response_item",
                "payload": {"type": typ, "call_id": f"c{n}", "output": text}}

    cell = 'const r = await tools.exec_command({cmd: "sed -n \'1,260p\' ' + U + '/app/x.py"}); text(r);'
    _w(path, [
        {"timestamp": "2026-01-06T09:00:00Z", "type": "session_meta", "payload": {"id": "cc", "cwd": U + "/p"}},
        {"timestamp": "2026-01-06T09:00:00Z", "type": "turn_context", "payload": {"model": "gpt-5.5"}},
        call(1, "exec_command", json.dumps({"cmd": "ls -la"})), out(1, "Process exited with code 2\nOutput:\nno"),
        call(2, "exec", cell, "custom_tool_call"), out(2, "ok", "custom_tool_call_output"),
        call(3, "write_stdin", json.dumps({"session_id": 1, "chars": ""})), out(3, "still running"),
        call(4, "exec", cell, "custom_tool_call"), out(4, "Script failed: boom", "custom_tool_call_output"),
    ])


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("HOME", str(tmp_path))
    _claude(tmp_path / "claude" / "projects" / "proj" / f"{SID}.jsonl")
    _codex(tmp_path / "codex" / "sessions" / "2026" / "01" / "06" / "rollout-2026-01-06T09-00-00-aaaaaaaa-0000-4000-8000-000000000001.jsonl")
    return Config(_env_file=None, data_dir=tmp_path / "data", claude_dir=tmp_path / "claude")


def _q(cfg, sql):
    con = sqlite3.connect(cfg.data_dir / "warehouse.sqlite")
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_build_counts_and_flags(cfg):
    res = build(cfg)
    assert (res["files"], res["parsed"], res["sessions"], res["calls"]) == (2, 2, 2, 12)
    assert _q(cfg, "SELECT value FROM meta WHERE key='schema_version'") == [("5",)]
    agg = "SELECT agent, SUM(is_poll), SUM(is_read), SUM(is_reread), SUM(is_dump), SUM(failed) FROM calls GROUP BY agent"
    assert dict((r[0], r[1:]) for r in _q(cfg, agg)) == {"claude": (1, 3, 1, 2, 2), "codex": (1, 3, 1, 2, 2)}
    # the exec-cell read (sed -n '1,260p') is visible; ls is a read without a path
    assert _q(cfg, "SELECT COUNT(*) FROM calls WHERE agent='codex' AND is_read AND read_path_hash IS NOT NULL") == [(2,)]
    assert _q(cfg, "SELECT model FROM sessions WHERE agent='codex'") == [("gpt-5.5",)]
    assert _q(cfg, "SELECT MAX(ctx_tokens) FROM calls WHERE agent='claude'") == [(200010,)]
    assert _q(cfg, "SELECT started_week FROM sessions WHERE agent='claude'") == [("2026-W02",)]
    # identical retry: failed commit followed by the same commit
    assert _q(cfg, "SELECT COUNT(*) FROM (SELECT failed, sig, LEAD(sig) OVER (ORDER BY seq) n FROM calls WHERE agent='claude') WHERE failed AND n=sig") == [(1,)]


def test_no_private_strings_in_sqlite_bytes(cfg):
    build(cfg)
    blob = (cfg.data_dir / "warehouse.sqlite").read_bytes()
    for s in SECRETS + [b"someone", b"11111111-1111", b"proj"]:
        assert s not in blob, s
    assert oct(os.stat(cfg.data_dir / "salt").st_mode & 0o777) == "0o600"
    assert not list(cfg.data_dir.glob("*.tmp"))


def test_incremental(cfg):
    build(cfg)
    assert build(cfg)["parsed"] == 0
    p = next((cfg.claude_dir / "projects").rglob("*.jsonl"))
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    res = build(cfg)
    assert (res["parsed"], res["sessions"], res["calls"]) == (1, 2, 12)


@pytest.mark.parametrize("cmd,expect", [
    (COMMIT, "git <A> -m <A>"),
    ("security find-generic-password -s x", "security <A> -s <A>"),
    ("adb -s emulator-5554 shell ls", "adb -s <A>"),
    ("cd proj && rg -n foo src | head -5", "cd <A> | rg -n <A> | head <A>"),
    (HEREDOC, "cat <A>"),
    ("FOO=bar secretscript --go; echo 'a; b' ", "<A> --go | echo <A>"),
    ("git commit -m 'unterminated; evilcmd", "git <A> -m <A>"),
    ("deploy-acme --flag=val", "<A>"),
])
def test_shape_allowlist(cmd, expect):
    assert shape_of(cmd) == expect


def test_exec_cmds_extracts_inner_commands():
    assert exec_cmds('tools.exec_command({cmd: "git status"}); x("hi")') == ["git status"]


def test_warehouse_file_is_private(cfg):
    build(cfg)
    assert oct(os.stat(cfg.data_dir / "warehouse.sqlite").st_mode & 0o777) == "0o600"
    build(cfg)  # refresh path (copy of the 0600 file) stays private
    assert oct(os.stat(cfg.data_dir / "warehouse.sqlite").st_mode & 0o777) == "0o600"


def test_claude_message_counted_once_across_files(cfg, tmp_path):
    """A resumed session / sub-agent file repeats earlier message ids: usage is counted by the first file only."""
    src = tmp_path / "claude" / "projects" / "proj" / f"{SID}.jsonl"
    rows = [json.loads(line) for line in src.read_text().splitlines()]
    dup = tmp_path / "claude" / "projects" / "proj" / "22222222-2222-4222-8222-222222222222.jsonl"
    extra = {"type": "assistant", "timestamp": "2026-01-05T11:00:00Z", "sessionId": SID, "message": {
        "id": "m-new", "model": "claude-sonnet-4-5", "usage": {"input_tokens": 10, "output_tokens": 5},
        "content": [{"type": "text", "text": "hi"}]}}
    _w(dup, rows + [extra])
    build(cfg)
    q = "SELECT SUM(cost_usd), COUNT(*) FROM sessions WHERE agent='claude'"
    (both, n), = _q(cfg, q)
    dup.unlink()
    (cfg.data_dir / "warehouse.sqlite").unlink()
    build(cfg)
    (alone, _), = _q(cfg, q)
    only_new = 10 / 1e6 * 3 + 5 / 1e6 * 15  # one new message: 10 in + 5 out at Sonnet prices
    assert n == 2 and abs((both - alone) - only_new) < 1e-9


def test_unpriced_tokens_stored(cfg, tmp_path):
    p = tmp_path / "codex" / "sessions" / "2026" / "01" / "07" / "rollout-2026-01-07T09-00-00-aaaaaaaa-0000-4000-8000-000000000002.jsonl"
    tc = {"timestamp": "2026-01-07T09:00:02Z", "type": "event_msg", "payload": {"type": "token_count", "info": {
        "total_token_usage": {"input_tokens": 1000, "cached_input_tokens": 0, "output_tokens": 100}}}}
    _w(p, [{"timestamp": "2026-01-07T09:00:00Z", "type": "session_meta", "payload": {"id": "dd", "cwd": "/p"}},
           {"timestamp": "2026-01-07T09:00:01Z", "type": "turn_context", "payload": {"model": "gpt-9-nopublicprice"}}, tc])
    build(cfg)
    assert _q(cfg, "SELECT unpriced_tokens, total_tokens, cost_usd FROM sessions WHERE model='gpt-9-nopublicprice'") == [(1100, 1100, 0.0)]
