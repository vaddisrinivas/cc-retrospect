"""Regression tests for the v4 real-data E2E fixes. Synthetic data, temp HOME, no network."""
from __future__ import annotations

import hashlib
import inspect
import json
import subprocess
from datetime import datetime, timezone
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from cc_retrospect import apply as ap
from cc_retrospect import commands, report_builder
from cc_retrospect.cache import load_all_sessions
from cc_retrospect.config import Config, default_config
from cc_retrospect.parsers import analyze_codex_session, analyze_session
from cc_retrospect.report import render, serve
from cc_retrospect.schema_v1 import validate

sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
import make_synth  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent


@pytest.fixture
def env(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("CODEX_HOME", str(h / ".codex"))
    cfg = SimpleNamespace(data_dir=tmp_path / "data", apply=SimpleNamespace(auto_low_risk=False))
    return h, cfg


def _chg(cid, line):
    return {"id": cid, "risk": "low", "targets": ["~/s.json"], "detect": f'grep -q {line} "$HOME/s.json"',
            "apply": [f'echo {line} >> "$HOME/s.json"'], "undo": []}


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# bug 1: stale snapshot / LIFO
def test_undo_conflict_then_lifo_restores_original(env):
    h, cfg = env
    f = h / "s.json"
    f.write_bytes(b"orig\n")
    orig = _sha(f)
    cs = [_chg("A", "AAA"), _chg("B", "BBB")]
    assert ap.apply_change("A", config=cfg, changes=cs)["ok"]
    assert ap.apply_change("B", config=cfg, changes=cs)["ok"]
    r = ap.undo_change("A", config=cfg, changes=cs)
    assert r["ok"] is False and r["status"] == "conflict" and r["blocking"] == ["B"]
    assert "BBB" in f.read_text() and "AAA" in f.read_text()  # untouched by the refused undo
    assert ap.undo_change("B", config=cfg, changes=cs)["status"] == "reverted"
    assert ap.undo_change("A", config=cfg, changes=cs)["status"] == "reverted"
    assert _sha(f) == orig


def test_undo_all_is_lifo(env):
    h, cfg = env
    f = h / "s.json"
    f.write_bytes(b"orig\n")
    orig = _sha(f)
    cs = [_chg("A", "AAA"), _chg("B", "BBB")]
    for c in ("A", "B"):
        ap.apply_change(c, config=cfg, changes=cs)
    rs = ap.undo_all(cfg, cs)
    assert [r["id"] for r in rs] == ["B", "A"] and all(r["ok"] for r in rs)
    assert _sha(f) == orig


# bug 3: failure reason
def test_failure_reason_has_rc_and_stderr_tail_capped(env):
    h, cfg = env
    (h / "s.json").write_text("x")
    c = _chg("F", "ZZZ")
    c["apply"] = ["python3 -c \"import sys; sys.stderr.write('E'*2000+'TAILMARK'); sys.exit(7)\""]
    r = ap.apply_change("F", config=cfg, changes=[c])
    info = ap.info_of(cfg, "F")
    assert r["ok"] is False and r["status"] == "failed"
    assert info["status"] == "failed" and info["rc"] == 7 and "TAILMARK" in info["reason"]
    assert len(info["reason"]) < 700


def test_rc3_is_manual_not_failed(env):
    h, cfg = env
    (h / "s.json").write_text("x")
    c = _chg("M", "ZZZ")
    c["apply"] = ["echo do-it-by-hand >&2; exit 3"]
    r = ap.apply_change("M", config=cfg, changes=[c])
    assert r["status"] == "manual" and ap.info_of(cfg, "M")["status"] == "manual"


# bug 4: skills-parity is a no-op on missing/empty codex skills dir
@pytest.mark.parametrize("make_dir", [False, True])
def test_skills_parity_noop(tmp_path, make_dir):
    changes = json.loads((ROOT / "cc_retrospect/data/changes.json").read_text())
    ch = next(c for c in changes["changes"] if c["id"] == "skills-parity") if "changes" in changes else None
    if ch is None:
        ch = next(c for c in changes["findings"] if c["id"] == "skills-parity")
    home = tmp_path / "h"
    (home / ".claude").mkdir(parents=True)
    ch_home = tmp_path / "cx"
    if make_dir:
        (ch_home / "skills").mkdir(parents=True)
    env = {"HOME": str(home), "CODEX_HOME": str(ch_home), "PATH": "/usr/bin:/bin"}
    for step in [ch["detect"], *ch["apply"]]:
        r = subprocess.run(["sh", "-c", step], env=env, capture_output=True, text=True)
        assert r.returncode == 0, (step, r.stderr)


def test_skills_parity_links_missing_skill(tmp_path):
    changes = json.loads((ROOT / "cc_retrospect/data/changes.json").read_text())
    pool = changes.get("changes", []) + changes.get("findings", [])
    ch = next(c for c in pool if c["id"] == "skills-parity")
    home, cx = tmp_path / "h", tmp_path / "cx"
    (home / ".claude").mkdir(parents=True)
    (cx / "skills" / "foo").mkdir(parents=True)
    env = {"HOME": str(home), "CODEX_HOME": str(cx), "PATH": "/usr/bin:/bin"}
    assert subprocess.run(["sh", "-c", ch["detect"]], env=env).returncode != 0
    for s in ch["apply"]:
        assert subprocess.run(["sh", "-c", s], env=env).returncode == 0
    assert (home / ".claude/skills/foo").exists()
    assert subprocess.run(["sh", "-c", ch["detect"]], env=env).returncode == 0


def _build():
    from cc_retrospect import pipeline
    return report_builder.build_report_dict(make_synth.make_sessions(), default_config(), pipeline.load_changes(),
                                            pipeline.load_finding_defs(), now=datetime(2026, 2, 1, tzinfo=timezone.utc))


# bugs 5/6/7: session totals, unpriced noted, categories
def test_headline_uses_session_totals_and_notes_unpriced(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    r = _build()
    assert r["metrics"]["tokens"]["before"] == 2_000_000  # in+out+cache write, cache read apart
    assert r["metrics"]["usd"]["before"] == 12.5
    assert r["metrics"]["usd"]["after"] <= r["metrics"]["usd"]["before"]
    assert "no known price" in r["method"]["usd"] and "cache-read" in r["method"]["tokens"].lower()
    assert validate(r) is None or validate(r) == []


def test_categories_nonempty_per_harness(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    r = _build()
    for h in r["harnesses"]:
        assert h["categories"] and sum(c["value"] for c in h["categories"]) > 0


def test_claude_missing_model_borrows_last_model(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    lines = [
        {"type": "user", "message": {"role": "user", "content": "hi"}, "timestamp": "2026-04-05T10:00:00Z", "sessionId": "s1", "cwd": "/w"},
        {"type": "assistant", "message": {"model": "claude-opus-4-6", "id": "m1", "role": "assistant", "content": [{"type": "text", "text": "a"}], "usage": {"input_tokens": 1000, "output_tokens": 10}}, "timestamp": "2026-04-05T10:00:05Z", "sessionId": "s1"},
        {"type": "assistant", "message": {"id": "m2", "role": "assistant", "content": [{"type": "text", "text": "b"}], "usage": {"input_tokens": 1000, "output_tokens": 10}}, "timestamp": "2026-04-05T10:00:06Z", "sessionId": "s1"},
    ]
    p = tmp_path / "s1.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in lines))
    cfg = Config(_env_file=None, data_dir=tmp_path / "d", claude_dir=tmp_path / "c")
    s = analyze_session(p, "w", cfg)
    one = s.total_cost
    assert s.unpriced_tokens == 0 and one > 0
    assert s.total_input_tokens == 2000


def test_codex_early_token_count_priced_when_model_appears(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    src = next((FIX / "codex").rglob("rollout-*.jsonl")).read_text().splitlines()
    tc = next(ln for ln in src if '"total_token_usage"' in ln)
    rest = [ln for ln in src if ln != tc]
    # token_count first, turn_context (model) afterwards
    f = tmp_path / "rollout-x-00000000-0000-4000-8000-000000000009.jsonl"
    f.write_text("\n".join([rest[0], tc, *rest[1:]]))
    cfg = Config(_env_file=None, data_dir=tmp_path / "d", claude_dir=tmp_path / "c")
    s = analyze_codex_session(f, cfg)
    assert s.total_cost > 0 and s.unpriced_tokens == 0


# bug 10: cache dedupe
def test_second_load_does_not_grow_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    proj = tmp_path / "claude" / "projects" / "-w"
    proj.mkdir(parents=True)
    (proj / "a.jsonl").write_text((FIX / "sample_session.jsonl").read_text())
    cfg = Config(_env_file=None, data_dir=tmp_path / "data", claude_dir=tmp_path / "claude")
    a = load_all_sessions(cfg)
    cp = tmp_path / "data" / "sessions.jsonl"
    n1 = len(cp.read_text().splitlines())
    b = load_all_sessions(cfg)
    assert len(cp.read_text().splitlines()) == n1 and len(a) == len(b)
    cp.write_text(cp.read_text() * 3)  # duplicated rows get compacted
    load_all_sessions(cfg)
    assert len(cp.read_text().splitlines()) == n1


# bug 12: no ImportError fallback
def test_handsfree_has_no_importerror_fallback():
    src = inspect.getsource(commands.run_handsfree_report)
    assert "ImportError" not in src


# bug 13: guard hook command works as a script in a temp HOME
def test_guard_script_hook_command(tmp_path):
    home = tmp_path / "h"
    (home / ".cc-retrospect").mkdir(parents=True)
    (home / ".cc-retrospect" / "config.env").write_text("GUARD__ENABLED=true\n")
    payload = {"tool_name": "Bash", "tool_input": {"command": "sleep 30"}, "session_id": "t"}
    r = subprocess.run([sys.executable, str(ROOT / "cc_retrospect/guard.py")], input=json.dumps(payload),
                       capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"  # h2 denies (docs/configuration.md); the config bool must not downgrade it
    assert "polling" in out["hookSpecificOutput"]["permissionDecisionReason"].lower()


# bug 15: schedule config fields
def test_schedule_config_fields_feed_settings():
    sc = default_config().schedule
    assert (sc.weekday, sc.hour, sc.minute) == (1, 9, 0)
    cfg = Config(_env_file=None, schedule={"weekday": 3, "hour": 7, "minute": 15})
    assert (cfg.schedule.weekday, cfg.schedule.hour, cfg.schedule.minute) == (3, 7, 15)


# schema: new statuses + reason
def test_schema_accepts_new_statuses():
    rep = json.loads((FIX / "report_synth.json").read_text())
    for st in ("reverted", "failed", "manual", "conflict"):
        rep["changes"][0]["status"] = st
        rep["changes"][0]["reason"] = "why"
        assert not validate(rep)


# serve: 409 on conflict, undo-all, stderr log
def test_serve_conflict_409_undo_all_and_log(tmp_path, monkeypatch, capsys):
    import urllib.error
    import urllib.request
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    rep = json.loads((FIX / "report_synth.json").read_text())
    out = tmp_path / "o"
    render(rep, out)
    cid = rep["changes"][0]["id"]

    def undo(c):
        return {"ok": False, "status": "conflict", "reason": "file changed", "blocking": ["later"]}

    server, url, token = serve(out, apply_fn=lambda c: {"ok": True}, undo_fn=undo,
                               undo_all_fn=lambda: [{"id": cid, "ok": True, "status": "reverted"}])

    def post(path, body):
        r = urllib.request.Request(url.rstrip("/") + path, data=json.dumps(body).encode(),
                                   headers={"X-Retrospect-Token": token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    try:
        code, j = post("/api/undo", {"id": cid})
        assert code == 409 and j["results"][0]["status"] == "conflict" and j["results"][0]["blocking"] == ["later"]
        code, j = post("/api/undo-all", {})
        assert code == 200 and j["results"][0]["status"] == "reverted"
    finally:
        server.shutdown()
        server.server_close()
    err = capsys.readouterr().err
    assert f"id={cid}" in err and "status=conflict" in err


def test_undo_all_skips_detected_not_applied_and_report_flags_undoable(env):
    h, cfg = env
    f = h / "s.json"
    f.write_bytes(b"orig\nPRE\n")
    cs = [_chg("A", "AAA"), _chg("P", "PRE")]  # P already present: detected, never applied by us
    assert ap.apply_change("A", config=cfg, changes=cs)["ok"]
    assert ap.apply_change("P", config=cfg, changes=cs)["status"] == "already-applied"
    assert ap.info_of(cfg, "A").get("backup") and not ap.info_of(cfg, "P").get("backup")
    rs = ap.undo_all(cfg, cs)
    assert [r["id"] for r in rs] == ["A"]
    assert "PRE" in f.read_text()
