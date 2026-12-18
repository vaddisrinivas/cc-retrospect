"""Hermetic guard tests (ported from the 66-case suite): temp data dir, no network, no real HOME."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cc_retrospect import guard  # noqa: E402


@pytest.fixture
def run(tmp_path):
    def _run(cmd, sid="s1", tool="Bash", codex=False, cfg=None):
        config = SimpleNamespace(data_dir=tmp_path, guard={"enabled": True, **(cfg or {})})
        d = {"session_id": sid, "tool_name": tool, "tool_input": {"command": cmd}}
        if codex:
            d.update(turn_id="t1", hook_event_name="PreToolUse", model="gpt", permission_mode="default")
        return guard.check(d, config) or {}
    return _run


def warn(o, tag):
    return tag in o.get("additionalContext", "") and "permissionDecision" not in o


def quiet(o, tag):
    return tag not in o.get("additionalContext", "") and "permissionDecision" not in o


def dec(o):
    return o.get("permissionDecision")


@pytest.mark.parametrize("c", ["sed -n '1,400p' foo.py", "sed -n '10,$p' foo.py", "nl foo.py", "cat foo.py",
                               "sed -n '1,900p' foo.py | head -500"])
def test_h1_denies_wide(run, c, tmp_path, monkeypatch):
    (tmp_path / "foo.py").write_text("x\n" * 300)
    monkeypatch.chdir(tmp_path)
    assert dec(run(c)) == "deny" and "rg -n" in run(c, sid="s2")["permissionDecisionReason"]


@pytest.mark.parametrize("c", ["cat foo.py | head", "cat <<EOF\nx\nEOF", "sed -n '1,4p' f > out", "cat a b", "sed -n '1,40p' foo.py",
     "sed -n '1,400p' foo.py | head -50", "cat missing.py"])
def test_h1_negative(run, c):
    assert quiet(run(c), "h1")


def test_h1_codex(run, tmp_path, monkeypatch):
    (tmp_path / "foo.py").write_text("x\n" * 300)
    monkeypatch.chdir(tmp_path)
    assert dec(run("cat foo.py", codex=True)) == "deny"


@pytest.mark.parametrize("c", ["sleep 6", "sleep 5 && echo hi", "until test -f x; do sleep 1; done",
                               "while pgrep -f job; do :; done", "while true; do sleep 1; done"])
def test_h2_denies(run, c):
    o = run(c)
    assert dec(o) == "deny" and "run_in_background" in o["permissionDecisionReason"]


def test_h2_codex(run):
    assert dec(run("sleep 6", codex=True)) == "deny"


@pytest.mark.parametrize("c", ["sleep 1", "echo sleep 6", "ls", "cat > f <<'EOF'\nwhile x; do sleep 9; done\nEOF"])
def test_h2_negative(run, c):
    assert dec(run(c)) is None


BODY = "python3 - <<'PY'\nprint(1)\nPY"


def test_h3_first_quiet(run):
    assert run(BODY) == {}


def test_h3_second_warns(run):
    run(BODY)
    assert warn(run(BODY), "h3")


def test_h3_other_session_quiet(run):
    run(BODY, sid="c1")
    assert run(BODY, sid="c2") == {}


def test_h3_different_body_quiet(run):
    run(BODY)
    assert run(BODY.replace("1", "2")) == {}


def test_h3_node_e_repeat(run):
    run("node -e 'console.log(1)'")
    assert warn(run("node -e 'console.log(1)'", cfg={"loop_breaker": "off"}), "h3")


def test_h3_codex(run):
    run(BODY)
    assert warn(run(BODY, codex=True), "h3")


@pytest.mark.parametrize("c", ["rm -rf build", "rm -fr x", "rm -r -f x", "git reset --hard HEAD", "git clean -fd",
                               "git add -A", "git add .", "git push --force origin x", "git push -f",
                               "git checkout -- f.py"])
def test_h4_asks(run, c):
    assert dec(run(c)) == "ask"


def test_h4_codex_ask_becomes_deny(run):
    assert dec(run("rm -rf build", codex=True)) == "deny"


@pytest.mark.parametrize("c", ["rm file", "rm -r dir", "git add a.py", "git push --force-with-lease",
                               "git checkout main", "rm -rf x # guard-ok"])
def test_h4_negative(run, c):
    assert dec(run(c)) is None


@pytest.mark.parametrize("c", ["sed -i 's/a/b/' f", "timeout 5 ls", "readlink -f x", "grep -P 'a' f",
                               "date -d yesterday", "stat -c %s f"])
def test_h5_warns(run, c):
    assert warn(run(c), "h5")


@pytest.mark.parametrize("c", ["sed -i '' 's/a/b/' f", "gtimeout 5 ls", "readlink x", "grep -E a f",
                               "date +%s", "stat -f %z f"])
def test_h5_negative(run, c):
    assert quiet(run(c), "h5")


def test_h5_codex(run):
    assert warn(run("timeout 5 ls", codex=True), "h5")


@pytest.mark.parametrize("k", range(3))
def test_h6_first_three_quiet(run, k):
    assert all(run(f"git status -{i}", sid="f1") == {} for i in range(k + 1))


def test_h6_fourth_warns(run):
    for k in range(3):
        run(f"git status -{k}", sid="f1")
    assert warn(run("git status --short", sid="f1"), "h6")


def test_h6_reset_by_edit(run):
    for k in range(3):
        run(f"git status -{k}", sid="f1")
    run("x", sid="f1", tool="Edit")
    assert run("git status -z", sid="f1") == {}


def test_h6_reset_by_apply_patch_codex(run):
    for k in range(3):
        run(f"git status -{k}", sid="f2", codex=True)
    run("x", sid="f2", tool="apply_patch", codex=True)
    assert run("git status -z", sid="f2", codex=True) == {}


def test_config_off(run):
    assert run("sleep 9", cfg={"h2": "off"}) == {}


def test_config_h2_warn(run):
    assert warn(run("sleep 9", cfg={"h2": "warn"}), "h2")


def test_loop_breaker_denies_third(run):
    assert [dec(run("echo x")) for _ in range(3)][-1] == "deny"


def test_non_shell_tool_ignored(run):
    assert run("sleep 9", tool="Read") == {}


def test_codex_argv_list_command(run):
    o = run(["bash", "-lc", "sleep 9"], codex=True)
    assert dec(o) == "deny"


def test_garbage_stdin_exits_zero(tmp_path):
    p = subprocess.run([sys.executable, str(ROOT / "cc_retrospect" / "guard.py")], input="nope",
                       capture_output=True, text=True, env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})
    assert p.returncode == 0


def test_disabled_by_default(tmp_path):
    config = SimpleNamespace(data_dir=tmp_path)  # no guard attr
    d = {"session_id": "s", "tool_name": "Bash", "tool_input": {"command": "sleep 9"}}
    assert guard.check(d, config) is None


def test_pre_tool_use_hook_emits_guard_deny(tmp_path, capsys):
    from cc_retrospect.config import Config
    from cc_retrospect.hooks import run_pre_tool_use
    cfg = Config(data_dir=tmp_path, claude_dir=tmp_path / ".claude")
    object.__setattr__(cfg, "guard", {"enabled": True})
    run_pre_tool_use({"session_id": "s", "tool_name": "Bash", "tool_input": {"command": "sleep 9"}}, config=cfg)
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"


def test_config_bools_map_to_rule_modes(tmp_path):
    """GUARD__H2=true keeps h2's own mode (deny); GUARD__H4=false switches the rule off (docs/configuration.md)."""
    from cc_retrospect.config import Config
    from cc_retrospect.guard import check

    def run(**guard):
        c = Config(data_dir=tmp_path, claude_dir=tmp_path, guard={"enabled": True, **guard}, _env_file=None)
        return check({"tool_name": "Bash", "session_id": "s", "tool_input": {"command": CMD}}, c)

    CMD = "sleep 30"
    assert run()["permissionDecision"] == "deny"  # default bool True -> h2 mode "deny", not a warning
    assert run(h2=False) is None  # h2 off
    CMD = "rm -rf build"
    assert run()["permissionDecision"] == "ask"
    assert run(h4=False) is None
