"""Adaptive escalations: `when` gating, guard modes, apply/undo through a symlinked config.env, consistent totals. Temp HOME only."""
from __future__ import annotations

import json
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from cc_retrospect import apply as ap
from cc_retrospect import guard, pipeline, report_builder, schema_v1
from cc_retrospect.config import Config, default_config
from cc_retrospect.models import SessionSummary, ToolCall

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
BASE = {"claude": "guard-claude", "codex": "guard-codex"}
STRICT = {"guard-strict-reads": "reads-dumps", "guard-strict-heredoc": "repeat-inline-script", "guard-strict-polls": "poll-sleep"}
CMD = {"reads-dumps": "cat foo.py", "repeat-inline-script": "python3 - <<EOF\nprint(1)\nEOF", "poll-sleep": "sleep 30"}


def sess(harness: str, fid: str, n: int, gap: int = 600) -> SessionSummary:
    """n calls of one waste kind, `gap` seconds apart (each call's idle gap = its hours)."""
    name = "Bash" if harness == "claude" else "exec_command"
    calls = [ToolCall(name=name, ts=(NOW + timedelta(seconds=i * gap)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                      input_summary=json.dumps({"command": CMD[fid]}), output_snippet="") for i in range(n)]
    return SessionSummary(session_id=f"{harness}-{fid}", project="p", harness=harness, start_ts=calls[0].ts, tool_calls=calls)


def build(sessions, applied=(), state=None):
    return report_builder.build_report_dict(
        sessions, default_config(), pipeline.load_changes(), pipeline.load_finding_defs(), now=NOW,
        detect_fn=lambda c: c["id"] in applied, state_fn=lambda i: (state or {}).get(i))


def ids(r):
    return {c["id"]: c for c in r["changes"]}


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    return tmp_path


def test_catalogue_entries_are_wellformed():
    esc = [c for c in pipeline.load_changes() if "when" in c]
    assert {c["id"] for c in esc} == set(STRICT)
    fids = {f["id"] for f in pipeline.load_finding_defs()}
    for c in esc:
        assert c["risk"] == "medium" and c["evidence"] == "estimate" and len(c["label"]) <= 24
        assert c["when"]["finding"] in c["saves"] and c["when"]["finding"] in fids and c["when"]["min_hours"] > 0
        assert set(c["when"]["applied"]) <= {x["id"] for x in pipeline.load_changes()}


def test_hidden_without_applied_base():
    r = build([sess("claude", "reads-dumps", 40)])  # 40 calls x 10 min = ~6.5 h, but guard-claude only proposed
    assert not set(STRICT) & set(ids(r))


def test_hidden_when_finding_is_small():
    r = build([sess("claude", "reads-dumps", 3)], applied={"guard-claude"})
    assert "guard-strict-reads" not in ids(r)


@pytest.mark.parametrize("sid,fid", STRICT.items())
def test_shown_when_met(sid, fid):
    r = build([sess("claude", fid, 40)], applied={"guard-claude"})
    c = ids(r)[sid]
    assert c["status"] == "proposed" and c["harness"] == ["claude"] and c["risk"] == "medium"
    assert c["saving"]["hours"] > 0 and re.search(r"~\d+ h\b", c["why"]) and "{" not in c["why"]
    assert schema_v1.validate(r) == []


def test_harness_narrowed_to_base_coverage():
    ss = [sess("claude", "reads-dumps", 40), sess("codex", "reads-dumps", 40)]
    assert ids(build(ss, applied={"guard-claude"}))["guard-strict-reads"]["harness"] == ["claude"]
    assert ids(build(ss, applied={"guard-claude", "guard-codex"}))["guard-strict-reads"]["harness"] == ["claude", "codex"]
    codex_only = build([sess("claude", "reads-dumps", 40)], applied={"guard-codex"})  # codex covered, but no codex hours
    assert "guard-strict-reads" not in ids(codex_only)


def test_applied_escalation_stays_visible_to_undo():
    r = build([sess("claude", "reads-dumps", 3)], applied={"guard-strict-reads"})
    assert ids(r)["guard-strict-reads"]["status"] == "applied"


@pytest.mark.parametrize("applied", [(), ("guard-claude",), ("guard-claude", "guard-strict-reads", "guard-strict-polls")])
def test_totals_stay_consistent(applied):
    ss = [sess("claude", f, 80) for f in STRICT.values()] + [sess("codex", "reads-dumps", 80)]
    r = build(ss, applied=set(applied))
    m = r["metrics"]["hours"]
    counted = sum(c["saving"]["hours"] for c in r["changes"] if c["status"] in ("applied", "proposed", "reverted"))
    assert m["before"] - m["after"] == pytest.approx(counted, abs=0.05 * len(r["changes"]))
    assert counted <= m["before"] + 0.05 * len(r["changes"])


def test_no_double_counting_on_one_finding():
    r = build([sess("claude", "reads-dumps", 80)], applied={"guard-claude", "guard-strict-reads"})
    hrs = next(f["est_hours"] for f in r["findings"] if f["id"] == "reads-dumps")
    saved = sum(c["saving"]["hours"] for c in r["changes"])
    assert saved == pytest.approx(0.7 * hrs, abs=0.05) and r["metrics"]["hours"]["after"] == pytest.approx(r["metrics"]["hours"]["before"] - saved, abs=0.02)


def test_escalation_adds_on_top_of_base_not_instead():
    ss = [sess("claude", "reads-dumps", 80)]
    r = build(ss, applied={"guard-claude"})
    hrs = next(f["est_hours"] for f in r["findings"] if f["id"] == "reads-dumps")
    assert ids(r)["guard-claude"]["saving"]["hours"] == pytest.approx(0.3 * hrs, abs=0.02)
    assert ids(r)["guard-strict-reads"]["saving"]["hours"] == pytest.approx(0.4 * hrs, abs=0.02)


# --- guard modes ---

def _guard(tmp_path, **g):
    cfg = Config(data_dir=tmp_path / "d", guard={"enabled": True, **g}, _env_file=None)
    return lambda cmd: guard.check({"tool_name": "Bash", "tool_input": {"command": cmd}, "session_id": uuid.uuid4().hex}, cfg) or {}


@pytest.mark.parametrize("val,want", [(True, "deny"), (False, "off"), ("deny", "deny"), ("warn", "warn"), ("ask", "ask"), ("off", "off")])
def test_guard_modes_parse(tmp_path, val, want):
    cfg = Config(data_dir=tmp_path, guard={"h1": val}, _env_file=None)
    assert guard.settings(cfg)["h1"] == want


def test_guard_mode_from_env_strings(tmp_path):
    f = tmp_path / "c.env"
    f.write_text("GUARD__H1=deny\nGUARD__H2=false\nGUARD__H3=true\n")
    s = guard.settings(Config(_env_file=str(f)))
    assert (s["h1"], s["h2"], s["h3"]) == ("deny", "off", "warn")


def test_guard_rejects_unknown_mode(tmp_path):
    with pytest.raises(ValueError):
        Config(data_dir=tmp_path, guard={"h1": "block"}, _env_file=None)


def test_deny_really_denies(tmp_path):
    big = tmp_path / "big.py"
    big.write_text("x\n" * 300)
    assert _guard(tmp_path, h1="deny")(f"cat {big}")["permissionDecision"] == "deny"
    assert _guard(tmp_path)(f"cat {big}")["permissionDecision"] == "deny"  # default = deny
    assert "permissionDecision" not in _guard(tmp_path, h1="warn")(f"cat {big}")
    assert _guard(tmp_path, h1=False)(f"cat {big}") == {}


# --- apply / undo through a symlinked config.env ---

def _cfg(tmp_path):
    return SimpleNamespace(data_dir=tmp_path / "data", apply=SimpleNamespace(auto_low_risk=False))


def _setup(home: Path, content: bytes = b"# mine\nPRICING__X=1\nGUARD__H1=warn\n"):
    real = home / "dotfiles" / "ccr.env"
    real.parent.mkdir()
    real.write_bytes(content)
    real.chmod(0o600)
    (home / ".cc-retrospect").mkdir()
    (home / ".cc-retrospect" / "config.env").symlink_to(real)
    return real


def test_apply_writes_through_symlink_and_undo_restores_bytes(home):
    real, link = _setup(home), home / ".cc-retrospect" / "config.env"
    before = real.read_bytes()
    cfg = _cfg(home)
    assert not ap.detect(next(c for c in pipeline.load_changes() if c["id"] == "guard-strict-reads"))
    r = ap.apply_change("guard-strict-reads", config=cfg)
    assert r["status"] == "applied" and r["ok"], r
    assert link.is_symlink() and link.resolve() == real.resolve()
    text = real.read_text()
    assert "GUARD__H1=deny" in text and "GUARD__ENABLED=true" in text and "GUARD__H1=warn" not in text
    assert text.startswith("# mine\nPRICING__X=1\n") and real.stat().st_mode & 0o777 == 0o600
    assert ap.apply_change("guard-strict-reads", config=cfg)["status"] == "already-applied"
    u = ap.undo_change("guard-strict-reads", config=cfg)
    assert u["status"] == "reverted", u
    assert real.read_bytes() == before and link.is_symlink() and link.resolve() == real.resolve()


def test_apply_without_existing_config_then_undo_removes_it(home):
    cfg = _cfg(home)
    assert ap.apply_change("guard-strict-polls", config=cfg)["status"] == "applied"
    p = home / ".cc-retrospect" / "config.env"
    assert "GUARD__H2=deny" in p.read_text()
    assert ap.undo_change("guard-strict-polls", config=cfg)["status"] == "reverted"
    assert not p.exists()


def test_two_escalations_share_the_file_and_undo_lifo(home):
    real = _setup(home)
    before, cfg = real.read_bytes(), _cfg(home)
    for cid in ("guard-strict-reads", "guard-strict-heredoc"):
        assert ap.apply_change(cid, config=cfg)["ok"]
    assert ap.undo_change("guard-strict-reads", config=cfg)["status"] == "conflict"
    assert [r["status"] for r in ap.undo_all(cfg)] == ["reverted", "reverted"]
    assert real.read_bytes() == before


def test_set_env_keeps_unrelated_lines_and_dedups(home):
    p = home / "e.env"
    p.write_text("A=1\n# GUARD__H1=warn\nGUARD__H1=warn\nGUARD__H1=ask\nB=2")
    ap.set_env(p, {"GUARD__H1": "deny", "NEW": "x"})
    assert p.read_text() == "A=1\n# GUARD__H1=warn\nGUARD__H1=deny\nB=2\nNEW=x\n"


def test_cli_entry_points(home):
    import subprocess
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "PYTHONPATH": str(Path(ap.CC_DIR).parent)}
    run = lambda *a: subprocess.run([sys.executable, "-m", "cc_retrospect.apply", *a], env=env, capture_output=True, text=True)  # noqa: E731
    assert run("guard-is", "enabled=true", "h1=deny").returncode == 1
    assert run("setenv", "GUARD__ENABLED=true", "GUARD__H1=deny").returncode == 0
    assert run("guard-is", "enabled=true", "h1=deny").returncode == 0
    assert run("bogus").returncode == 2
