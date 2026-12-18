"""parity: AGENTS.md from CLAUDE.md with @imports resolved; preview diff; write via apply with undo."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from cc_retrospect import apply as ap
from cc_retrospect import parity


@pytest.fixture
def env(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("CODEX_HOME", str(h / "codex"))
    return tmp_path, SimpleNamespace(data_dir=tmp_path / "data", claude_dir=h / ".claude")


def test_imports_inlined(env):
    t, _ = env
    (t / "a.md").write_text("AAA\n")
    (t / "CLAUDE.md").write_text("top\n@a.md\nend\n")
    out = parity.generate(t / "CLAUDE.md")
    assert "AAA" in out and "@a.md" not in out and "Do not edit" in out and out.index("top") < out.index("AAA") < out.index("end")


def test_nested_import(env):
    t, _ = env
    (t / "b.md").write_text("BBB\n")
    (t / "a.md").write_text("@b.md\n")
    (t / "CLAUDE.md").write_text("@a.md\n")
    assert "BBB" in parity.generate(t / "CLAUDE.md")


def test_cycle_terminates(env):
    t, _ = env
    (t / "a.md").write_text("A\n@b.md\n")
    (t / "b.md").write_text("B\n@a.md\n")
    (t / "CLAUDE.md").write_text("@a.md\n")
    out = parity.generate(t / "CLAUDE.md")
    assert "A" in out and "B" in out


def test_missing_import_noted(env):
    t, _ = env
    (t / "CLAUDE.md").write_text("@gone.md\n")
    assert "not found" in parity.generate(t / "CLAUDE.md")


def test_import_inside_code_fence_kept(env):
    t, _ = env
    (t / "a.md").write_text("AAA\n")
    (t / "CLAUDE.md").write_text("```\n@a.md\n```\n")
    out = parity.generate(t / "CLAUDE.md")
    assert "@a.md" in out and "AAA" not in out


def test_diff_and_sync(env):
    t, cfg = env
    (t / "CLAUDE.md").write_text("x\n")
    tgt = t / "AGENTS.md"
    assert "+x" in parity.diff(t / "CLAUDE.md", tgt)
    parity.write(t / "CLAUDE.md", tgt, config=cfg)
    assert parity.diff(t / "CLAUDE.md", tgt) == ""


def test_write_backs_up_and_undo_restores(env):
    t, cfg = env
    src, tgt = t / "CLAUDE.md", t / "home" / "codex" / "AGENTS.md"
    src.write_text("new\n")
    tgt.parent.mkdir(parents=True)
    tgt.write_bytes(b"hand written\n")
    r = parity.write(src, tgt, config=cfg)
    assert r["ok"] and r["backup"] and "new" in tgt.read_text()
    ap.undo_change(parity.CHANGE_ID, config=cfg, changes=[])
    assert tgt.read_bytes() == b"hand written\n"


def test_default_paths(env):
    _, cfg = env
    s, d = parity.default_paths(cfg)
    assert s.name == "CLAUDE.md" and d.name == "AGENTS.md" and d.parent.name == "codex"
