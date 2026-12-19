"""Experiment arms: assignment log, effects, off = no change (hermetic: tmp data_dir)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cc_retrospect import experiment as X  # noqa: E402
from cc_retrospect import guard, posthook  # noqa: E402
from cc_retrospect.config import Config  # noqa: E402

ON = {"enabled": True, "arms": "reminders,caveman,rtk", "reminder_every": 3}


def cfg(tmp, **exp):
    return SimpleNamespace(data_dir=tmp, guard={"enabled": True}, experiment={**ON, **exp})


def test_assign_logs_once_with_schema(tmp_path):
    exp = X.settings(cfg(tmp_path))
    a = X.assign(tmp_path, "sess-1", exp)
    assert X.assign(tmp_path, "sess-1", exp) == a
    X.assign(tmp_path, "sess-2", exp)
    rows = [json.loads(x) for x in (tmp_path / "experiments.jsonl").read_text().splitlines()]
    assert [r["session_id"] for r in rows] == ["sess-1", "sess-2"] and rows[0]["v"] == 1 and rows[0]["ts"]
    assert set(rows[0]["arm"]) == {"reminders", "caveman", "rtk"} and rows[0]["arm"] == a


def test_assign_deterministic_and_unlisted_arm_off(tmp_path, tmp_path_factory):
    exp = X.settings(cfg(tmp_path))
    other = tmp_path_factory.mktemp("o")
    assert X.assign(tmp_path, "abc", exp) == X.assign(other, "abc", exp)
    only = X.settings(cfg(tmp_path, arms="rtk"))
    assert all(not X.assign(tmp_path, f"s{i}", only)[k] for i in range(20) for k in ("reminders", "caveman"))


def test_disabled_writes_nothing_and_changes_nothing(tmp_path):
    c = SimpleNamespace(data_dir=tmp_path, guard={"enabled": True})
    assert guard.check({"session_id": "s", "tool_name": "Bash", "tool_input": {"command": "ls"}}, c) is None
    assert not (tmp_path / "experiments.jsonl").exists()
    g = guard.settings(c)
    assert posthook.run({"session_id": "s", "tool_name": "Grep", "tool_input": {}}, g, tmp_path, Config().pricing,
                        X.settings(c)) is None and not (tmp_path / "experiments.jsonl").exists()


def test_post_effects_caveman_first_call_and_reminders_every_n(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "assign", lambda *a: {"reminders": True, "caveman": True, "rtk": False})
    c = cfg(tmp_path)
    g, exp = guard.settings(c), X.settings(c)
    outs = [posthook.run({"session_id": "s", "tool_name": "Grep", "tool_input": {}}, g, tmp_path, Config().pricing, exp)
            for _ in range(6)]
    txt = [o["hookSpecificOutput"]["additionalContext"] if o else "" for o in outs]
    assert X.CAVEMAN in txt[0] and X.CAVEMAN not in "".join(txt[1:])
    assert "[rules]" in txt[2] and "[rules]" in txt[5] and txt[1] == txt[3] == txt[4] == ""


def test_rtk_rewrite_rules(monkeypatch):
    monkeypatch.setattr(X.shutil, "which", lambda n: "/bin/rtk")
    ti = {"command": "git status", "description": "d"}
    assert X.rtk_rewrite({"tool_input": ti}) == {"command": "rtk git status", "description": "d"}
    for bad in ("git log | head", "ls > f", "ls && pwd", "make", "cat a; cat b"):
        assert X.rtk_rewrite({"tool_input": {"command": bad}}) is None
    monkeypatch.setattr(X.shutil, "which", lambda n: None)
    assert X.rtk_rewrite({"tool_input": ti}) is None


def test_guard_rtk_arm_updates_input(tmp_path, monkeypatch):
    monkeypatch.setattr(X.shutil, "which", lambda n: "/bin/rtk")
    monkeypatch.setattr(X, "assign", lambda *a: {"reminders": False, "caveman": False, "rtk": True})
    o = guard.check({"session_id": "s", "tool_name": "Bash", "tool_input": {"command": "rg foo", "timeout": 5}}, cfg(tmp_path))
    assert o["permissionDecision"] == "allow" and o["updatedInput"] == {"command": "rtk rg foo", "timeout": 5}
    monkeypatch.setattr(X, "assign", lambda *a: {"reminders": False, "caveman": False, "rtk": False})
    assert guard.check({"session_id": "s2", "tool_name": "Bash", "tool_input": {"command": "rg foo"}}, cfg(tmp_path)) is None


@pytest.mark.skipif(not shutil.which("rtk"), reason="rtk not installed")
def test_rtk_arm_real_binary(tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_text("hello\n")
    monkeypatch.setattr(X, "assign", lambda *a: {"reminders": False, "caveman": False, "rtk": True})
    for cmd in ("ls", "cat a.txt", "grep hello a.txt", "rg hello .", "find . -name a.txt"):
        o = guard.check({"session_id": "s", "tool_name": "Bash", "tool_input": {"command": cmd}}, cfg(tmp_path))
        new = o["updatedInput"]["command"]
        assert new == f"rtk {cmd}"
        r = subprocess.run(new, shell=True, cwd=tmp_path, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        assert r.returncode == 0 and r.stdout.strip(), (new, r.stderr)
