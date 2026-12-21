"""rtk follow-up-read finding on a tiny synthetic warehouse, plus rtk shape/flag parsing and privacy."""
from __future__ import annotations

import sqlite3


from cc_retrospect.findings import load_findings
from cc_retrospect.warehouse import DDL, build, shape_of
from tests.test_warehouse import U, _w, cfg  # noqa: F401  (cfg fixture)

FIND = next(f for f in load_findings() if f["id"] == "rtk_followup_reads")


def _db(rows):
    con = sqlite3.connect(":memory:")
    con.executescript(DDL)
    for s, seq, shape, rtk, dump, ph in rows:
        con.execute("INSERT INTO calls(session_id_hash, seq, agent, tool, shape, is_read, read_path_hash, is_dump, is_rtk)"
                    " VALUES(?,?,?,?,?,?,?,?,?)", (s, seq, "codex", "exec", shape, int(bool(ph)), ph, dump, rtk))
    return con


def _rate(con):
    return {label: (k, n) for label, k, n in con.execute(FIND["sql"]).fetchall()}


def _synthetic():
    rows = []

    def sess(s, spec):
        rows.extend((s, i, sh, rtk, dump, ph) for i, (sh, rtk, dump, ph) in enumerate(spec))

    R, P, F, D = "rtk grep <A>", "grep <A>", "echo <A>", "sed -n <A>"
    sess("A", [(R, 1, 0, None), (F, 0, 0, None), (D, 0, 1, None)] + [(F, 0, 0, None)] * 7 + [(R, 1, 0, None)] + [(F, 0, 0, None)] * 4)
    sess("B", [(P, 0, 0, None)] + [(F, 0, 0, None)] * 3 + [(D, 0, 1, None)] + [(F, 0, 0, None)] * 5
             + [(P, 0, 0, None), (D, 0, 1, None)] + [(F, 0, 0, None)] * 7 + [(P, 0, 0, None)] + [(F, 0, 0, None)] * 4)
    sess("C", [(R, 1, 0, None), (D, 0, 1, None)] + [(F, 0, 0, None)] * 3 + [(P, 0, 0, None)] + [(F, 0, 0, None)] * 3 + [("grep <A> | head <A>", 0, 0, None)])
    sess("E", [("grep <A> | head <A>", 0, 0, None), (D, 0, 1, None)])
    sess("D", [("rtk cat <A>", 1, 1, "X"), (F, 0, 0, None), ("sed -n <A>", 0, 0, "X")])
    return _db(rows)


def test_followup_rate_both_arms_and_within_session():
    r = _rate(_synthetic())
    assert r["codex all sessions grep: rtk followed by full read"] == (2, 3)
    assert r["codex all sessions grep: plain followed by full read"] == (2, 6)
    assert r["codex all sessions grep: eligible followed by full read"] == (1, 4)  # piped greps excluded
    assert r["codex within-session grep: rtk (vs plain) followed by full read"] == (1, 1)
    assert r["codex within-session grep: plain (vs plain) followed by full read"] == (0, 2)
    assert r["codex within-session grep: rtk (vs eligible) followed by full read"] == (1, 1)
    assert r["codex within-session grep: eligible (vs eligible) followed by full read"] == (0, 1)
    assert r["codex all sessions all families: rtk followed by full read"][1] == 4  # grep x3 + cat x1
    assert r["codex rtk read re-read without rtk within 3 calls"] == (1, 1)


def test_shape_keeps_rtk_subcommand_only_if_known():
    assert shape_of("rtk grep -n 'secret thing' /private/dir") == "rtk grep -n <A>"
    assert shape_of("rtk git status") == "rtk git <A>"
    assert shape_of("rtk proxy cat file.txt") == "rtk proxy cat <A>"
    assert shape_of('rtk "evilsub" x') == "rtk <A>"
    assert shape_of("rtk deploy-acme x") == "rtk <A>"


def test_is_rtk_flag_and_privacy(tmp_path, monkeypatch):
    from cc_retrospect.config import Config
    monkeypatch.setenv("HOME", str(tmp_path))
    sid = "22222222-2222-4222-8222-222222222222"
    cmds = [f"rtk grep -n 'secret thing' {U}/app/src", f"rtk cat {U}/app/a.py", "grep foo x"]
    rows = []
    for i, c in enumerate(cmds):
        rows.append({"type": "assistant", "timestamp": f"2026-01-05T10:00:{i:02d}Z", "sessionId": sid, "message": {
            "id": f"m{i}", "model": "claude-sonnet-4-5", "usage": {"input_tokens": 1, "output_tokens": 1},
            "content": [{"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"command": c}}]}})
    _w(tmp_path / "claude" / "projects" / "p" / f"{sid}.jsonl", rows)
    cfg_ = Config(_env_file=None, data_dir=tmp_path / "data", claude_dir=tmp_path / "claude")
    build(cfg_)
    con = sqlite3.connect(cfg_.data_dir / "warehouse.sqlite")
    got = con.execute("SELECT shape, is_rtk, is_read, is_readonly, is_dump FROM calls ORDER BY seq").fetchall()
    con.close()
    assert got == [("rtk grep -n <A>", 1, 1, 1, 0), ("rtk cat <A>", 1, 1, 1, 1), ("grep <A>", 0, 1, 1, 0)]
    blob = (cfg_.data_dir / "warehouse.sqlite").read_bytes()
    for s in (b"secret thing", U.encode(), b"someone", b"a.py", b"app/src", sid.encode()):
        assert s not in blob, s


def test_max_rows_header_overrides_default(tmp_path):
    from cc_retrospect.findings import MAX_ROWS
    (tmp_path / "a.sql").write_text("-- title: a\n-- max_rows: 40\nSELECT 1")
    (tmp_path / "b.sql").write_text("-- title: b\nSELECT 1")
    a, b = load_findings(tmp_path)
    assert (a["max_rows"], b["max_rows"]) == (40, MAX_ROWS)
    assert FIND["max_rows"] > MAX_ROWS
