"""Batch hint (posthook) and read_batching finding: hermetic, temp data dir, no network."""
from __future__ import annotations

import sqlite3

import pytest

from cc_retrospect import findings, posthook
from cc_retrospect.readonly import is_readonly_cmd
from cc_retrospect.warehouse import DDL

CFG = {"batch_hint": "warn", "batch_run": 3, "fail_hint": "off", "early_warn": "off", "ctx_nudge": "off",
       "cost_alert": "off"}


@pytest.fixture
def post(tmp_path):
    def _post(tool, ti, sid="s1", **cfg):
        d = {"session_id": sid, "tool_name": tool, "tool_input": ti, "tool_response": "ok"}
        out = posthook.run(d, {**CFG, **cfg}, tmp_path)
        return out["hookSpecificOutput"]["additionalContext"] if out else ""
    return _post


def read(post, **kw):
    return post("Read", {"file_path": "/x/a.py"}, **kw)


def test_fires_at_third_read_once_per_run(post):
    assert read(post) == "" and read(post) == ""
    assert "3 read-only calls in a row" in read(post)
    assert read(post) == "" and read(post) == ""


def test_edit_resets_run(post):
    read(post), read(post)
    post("Edit", {"file_path": "/x/a.py"})
    assert read(post) == "" and read(post) == ""
    assert "3 read-only" in read(post)
    post("Edit", {"file_path": "/x/a.py"})  # a new run may hint again
    read(post), read(post)
    assert "3 read-only" in read(post)


@pytest.mark.parametrize("c", ["sed -i 's/a/b/' f", "echo hi > out.txt", "find . -name x -delete", "ls | tee f",
                               "find . -exec rm {} +", "git push", "npm test"])
def test_not_readonly(c):
    assert not is_readonly_cmd(c)


@pytest.mark.parametrize("c", ["rg -n foo | head", "git log --oneline; git status", "sed -n '1,5p' f", "ls 2>/dev/null"])
def test_readonly(c):
    assert is_readonly_cmd(c)


def test_mutating_shell_never_counts(post):
    for _ in range(4):
        assert post("Bash", {"command": "sed -i '' 's/a/b/' f"}) == ""


def test_shell_reads_count(post):
    post("Bash", {"command": "rg -n a src"}), post("Grep", {"pattern": "a"})
    assert "3 read-only" in post("Bash", {"command": "ls; cat a"})


def test_codex_exec_cell_with_two_rg_counts(post):
    cell = 'const a = await tools.exec_command({cmd: "rg -n foo src"}); const b = await tools.exec_command({cmd: "rg -n bar src"});'
    post("exec", cell), post("exec", cell)
    assert "3 read-only" in post("exec", cell)


def test_mode_off_silent(post):
    assert all(read(post, batch_hint="off") == "" for _ in range(5))


def test_parallel_calls_in_one_message_not_counted(tmp_path):
    import json
    tp = tmp_path / "t.jsonl"
    tp.write_text(json.dumps({"type": "assistant", "message": {"id": "m1", "content": [
        {"type": "tool_use", "id": f"u{i}", "name": "Read", "input": {}} for i in range(3)]}}) + "\n")
    out = [posthook.run({"session_id": "p", "tool_name": "Read", "tool_input": {"file_path": "/a"}, "tool_response": "ok",
                         "transcript_path": str(tp)}, CFG, tmp_path) for _ in range(3)]
    assert out == [None, None, None]


def test_finding_share_and_savings():
    con = sqlite3.connect(":memory:")
    con.executescript(DDL)
    # claude session: R R E R R R  -> runs of 2 and 3: 5 calls in runs, saved 3 of 6; codex: R E R -> none
    for agent, sid, ros in (("claude", "a", [1, 1, 0, 1, 1, 1]), ("codex", "b", [1, 0, 1])):
        con.executemany("INSERT INTO calls(session_id_hash, seq, agent, is_readonly) VALUES(?,?,?,?)",
                        [(sid, i, agent, r) for i, r in enumerate(ros)])
    f = next(x for x in findings.load_findings() if x["id"] == "read_batching")
    assert f["label"] == "measured" and f["min_n"] > 0
    rows = {r[0]: r[1:] for r in con.execute(f["sql"])}
    assert rows["claude: calls in read-only runs"] == (5, 6)
    assert rows["claude: round trips saved if batched"] == (3, 6)
    assert rows["codex: calls in read-only runs"] == (0, 3)
    assert rows["codex: round trips saved if batched"] == (0, 3)
