"""apply: verified backup before mutation, byte-identical undo, atomic, idempotent. Temp HOME only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cc_retrospect import apply as ap


@pytest.fixture
def env(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("CODEX_HOME", str(h / ".codex"))
    cfg = SimpleNamespace(data_dir=tmp_path / "data", apply=SimpleNamespace(auto_low_risk=False))
    return h, cfg


def change(cid="c1", target="~/f.txt", apply_steps=None, risk="low", undo=None):
    return {"id": cid, "risk": risk, "targets": [target],
            "detect": 'grep -q NEW "$HOME/f.txt"',
            "apply": apply_steps if apply_steps is not None else ['echo NEW >> "$HOME/f.txt"'],
            "undo": undo or []}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_backup_exists_and_verified_before_mutation(env):
    h, cfg = env
    f = h / "f.txt"
    f.write_bytes(b"orig\x00\xff\n")
    # step asserts the backup exists with the right checksum BEFORE it mutates
    step = ('b=$(ls -d "%s"/backups/*/ | head -1); test -s "$b/manifest.json" && '
            'echo NEW >> "$HOME/f.txt"' % cfg.data_dir)
    r = ap.apply_change("c1", config=cfg, changes=[change(apply_steps=[step])])
    assert r["status"] == "applied" and r["ok"]
    man = json.loads((Path(r["backup"]) / "manifest.json").read_text())
    assert json.dumps(man).count(hashlib.sha256(b"orig\x00\xff\n").hexdigest()) >= 1


def test_undo_byte_identical(env):
    h, cfg = env
    f = h / "f.txt"
    f.write_bytes(b"orig\x00\xff\n")
    before = sha(f)
    ap.apply_change("c1", config=cfg, changes=[change()])
    assert sha(f) != before
    r = ap.undo_change("c1", config=cfg, changes=[change()])
    assert r["status"] == "reverted" and sha(f) == before


def test_undo_absent_file_removed(env):
    h, cfg = env
    ap.apply_change("c1", config=cfg, changes=[change()])
    assert (h / "f.txt").exists()
    ap.undo_change("c1", config=cfg, changes=[change()])
    assert not (h / "f.txt").exists()


def test_failed_step_leaves_original_intact(env):
    h, cfg = env
    f = h / "f.txt"
    f.write_text("orig\n")
    c = change(apply_steps=['echo partial > "$HOME/f.txt"', "exit 7"])
    r = ap.apply_change("c1", config=cfg, changes=[c])
    assert r["status"] == "failed" and not r["ok"]
    assert f.read_text() == "orig\n"


def test_manual_exit_code(env):
    h, cfg = env
    r = ap.apply_change("c1", config=cfg, changes=[change(apply_steps=["exit 3"])])
    assert r["status"] == "manual"


def test_detect_false_after_apply_rolls_back(env):
    h, cfg = env
    f = h / "f.txt"
    f.write_text("orig\n")
    r = ap.apply_change("c1", config=cfg, changes=[change(apply_steps=['echo other >> "$HOME/f.txt"'])])
    assert r["status"] == "failed" and f.read_text() == "orig\n"


def test_idempotent(env):
    h, cfg = env
    ap.apply_change("c1", config=cfg, changes=[change()])
    r = ap.apply_change("c1", config=cfg, changes=[change()])
    assert r["status"] == "already-applied"
    assert (h / "f.txt").read_text().count("NEW") == 1


@pytest.mark.parametrize("step", ["sudo rm x", "echo hi; osascript -e 'x'"])
def test_forbidden_refused(env, step):
    r = ap.apply_change("c1", config=env[1], changes=[change(apply_steps=[step])])
    assert r["status"] == "error" and "refused" in r["message"]


def test_unknown_id(env):
    assert ap.apply_change("nope", config=env[1], changes=[])["status"] == "error"


def test_undo_without_apply(env):
    assert ap.undo_change("c1", config=env[1], changes=[change()])["status"] == "nothing-to-undo"


def test_tampered_backup_aborts_undo(env):
    h, cfg = env
    f = h / "f.txt"
    f.write_text("orig\n")
    r = ap.apply_change("c1", config=cfg, changes=[change()])
    for p in Path(r["backup"]).rglob("*"):
        if p.is_file() and p.name != "manifest.json":
            p.write_text("tampered")
    applied = f.read_text()
    u = ap.undo_change("c1", config=cfg, changes=[change()])
    assert u["status"] == "error" and f.read_text() == applied


def test_symlink_target_restored_as_symlink(env):
    h, cfg = env
    real = h / "real.txt"
    real.write_text("x\n")
    (h / "f.txt").symlink_to(real)
    c = change(apply_steps=['rm "$HOME/f.txt"; echo NEW > "$HOME/f.txt"'])
    ap.apply_change("c1", config=cfg, changes=[c])
    ap.undo_change("c1", config=cfg, changes=[c])
    assert (h / "f.txt").is_symlink() and (h / "f.txt").resolve() == real.resolve()


def test_write_files_and_undo(env):
    h, cfg = env
    t = h / "out" / "a.txt"
    t.parent.mkdir()
    t.write_text("old")
    r = ap.write_files("w", {t: "new"}, config=cfg)
    assert r["ok"] and t.read_text() == "new"
    ap.undo_change("w", config=cfg, changes=[])
    assert t.read_text() == "old"


def test_auto_apply_gated_by_config(env):
    h, cfg = env
    assert ap.auto_apply_low_risk(cfg, [change()]) == []
    assert not (h / "f.txt").exists()


def test_auto_apply_only_low_risk(env):
    h, cfg = env
    cfg.apply.auto_low_risk = True
    out = ap.auto_apply_low_risk(cfg, [change("lo"), change("hi", risk="high")])
    assert [o["id"] for o in out] == ["lo"]


def test_auto_apply_skips_manual_steps(env):
    cfg = env[1]
    cfg.apply.auto_low_risk = True
    c = change(apply_steps=["echo 'manual: do it'; exit 3"])
    assert ap.auto_apply_low_risk(cfg, [c]) == []
