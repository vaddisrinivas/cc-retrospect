"""Tests for cc_retrospect.notify (no real notifications or claude calls)."""
from __future__ import annotations

import json

import pytest

from cc_retrospect import notify


@pytest.fixture
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "deliver", lambda title, msg, **kw: calls.append((title, msg)) or True)
    return calls


def _job(tmp_path, **kw):
    job = {"app": "cc-retrospect", "title": "cc-retrospect", "fallback": "template text",
           "state_dir": str(tmp_path), "key": "k", "facts": {"x": 1}, "cooldown_minutes": 30,
           "use_claude": True, "model": "haiku"}
    job.update(kw)
    return job


def test_claude_wording_used(tmp_path, sent, monkeypatch):
    monkeypatch.setattr(notify, "compose_with_claude", lambda *a, **k: "Switch to Sonnet: $42 today")
    r = notify.run(_job(tmp_path))
    assert r["source"] == "claude" and sent == [("cc-retrospect", "Switch to Sonnet: $42 today")]
    log = [json.loads(l) for l in (tmp_path / "notifications.jsonl").read_text().splitlines()]
    assert log[0]["source"] == "claude"


def test_fallback_and_backoff(tmp_path, sent, monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "compose_with_claude", lambda *a, **k: calls.append(1) or None)
    assert notify.run(_job(tmp_path, key="a"))["source"] == "template"
    notify.run(_job(tmp_path, key="b"))
    assert len(calls) == 1  # backed off after first failure
    assert [m for _, m in sent] == ["template text", "template text"]


def test_cooldown(tmp_path, sent, monkeypatch):
    monkeypatch.setattr(notify, "compose_with_claude", lambda *a, **k: None)
    notify.run(_job(tmp_path, use_claude=False))
    assert notify.run(_job(tmp_path, use_claude=False))["reason"] == "cooldown"
    assert len(sent) == 1


def test_nested_guard(tmp_path, monkeypatch):
    monkeypatch.setenv(notify.NESTED_ENV, "1")
    assert notify.send("a", "t", "f", state_dir=tmp_path, wait=True) is None


def test_clean_truncates():
    assert len(notify._clean("x" * 500)) == notify.MAX_CHARS
    assert notify._clean('  "hi\nthere"  ') == "hi there"


def test_compose_rejects_auth_errors(monkeypatch):
    class R:
        returncode = 0
        stdout = "Not logged in · Please run /login"
    monkeypatch.setattr(notify.shutil, "which", lambda _: "/bin/claude")
    monkeypatch.setattr(notify.subprocess, "run", lambda *a, **k: R())
    assert notify.compose_with_claude("x", {}, "f") is None


def test_compose_strips_api_key_by_default(monkeypatch):
    seen = {}
    class R:
        returncode = 0
        stdout = "Fine line"
    def fake_run(cmd, **kw):
        seen.update(kw["env"]); seen["cmd"] = cmd
        return R()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(notify.shutil, "which", lambda _: "/bin/claude")
    monkeypatch.setattr(notify.subprocess, "run", fake_run)
    assert notify.compose_with_claude("x", {}, "f") == "Fine line"
    assert "ANTHROPIC_API_KEY" not in seen and seen[notify.NESTED_ENV] == "1"
    assert "--tools" in seen["cmd"] and "--setting-sources" in seen["cmd"]
