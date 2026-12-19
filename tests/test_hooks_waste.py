"""Hermetic tests for guard h7-h9 and posthook rules (tmp data dir, no network, no real HOME)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cc_retrospect import guard, posthook  # noqa: E402
from cc_retrospect.config import Config  # noqa: E402


@pytest.fixture
def pre(tmp_path):
    def _pre(tool, ti, sid="s1", cfg=None, **extra):
        config = SimpleNamespace(data_dir=tmp_path, guard={"enabled": True, **(cfg or {})})
        return guard.check({"session_id": sid, "tool_name": tool, "tool_input": ti, **extra}, config) or {}
    return _pre


@pytest.fixture
def post(tmp_path):
    def _post(d, cfg=None, sid="s1"):
        c = guard.settings(SimpleNamespace(guard={"enabled": True, "batch_hint": "off", **(cfg or {})}))
        return posthook.run({"session_id": sid, **d}, c, tmp_path, Config().pricing)
    return _post


def ctx(o):
    return (o or {}).get("hookSpecificOutput", {}).get("additionalContext", "")


def dec(o):
    return o.get("permissionDecision")


# ---- h7 polling -------------------------------------------------------------------------------------------
def test_h7_empty_write_stdin_short_yield_denied(pre):
    o = pre("write_stdin", {"session_id": 7, "chars": "", "yield_time_ms": 1000}, turn_id="t")
    assert dec(o) == "deny" and "300000" in o["permissionDecisionReason"]


def test_h7_long_yield_allowed_then_second_consecutive_denied(pre):
    ti = {"session_id": 7, "chars": "", "yield_time_ms": 300000}
    assert pre("write_stdin", ti, turn_id="t") == {}
    assert dec(pre("write_stdin", ti, turn_id="t")) == "deny"


def test_h7_poll_after_other_call_allowed(pre):
    ti = {"session_id": 7, "chars": "", "yield_time_ms": 300000}
    pre("write_stdin", ti, turn_id="t")
    pre("exec_command", {"cmd": "ls"}, turn_id="t")
    assert pre("write_stdin", ti, turn_id="t") == {}


def test_h7_write_stdin_with_input_is_not_a_poll(pre):
    assert pre("write_stdin", {"session_id": 7, "chars": "y\n", "yield_time_ms": 100}, turn_id="t") == {}


def test_h7_wait_agent(pre):
    assert dec(pre("wait_agent", {"timeout_ms": 60000}, turn_id="t")) == "deny"
    assert pre("wait_agent", {"timeout_ms": 300000}, sid="fresh", turn_id="t") == {}


def test_h7_js_exec_cell_mentions_pragma(pre):
    src = 'text(await tools.write_stdin({session_id:3,chars:"",yield_time_ms:1000}))'
    o = pre("exec", src, turn_id="t")
    assert dec(o) == "deny" and "@exec" in o["permissionDecisionReason"]
    ok = 'await tools.write_stdin({session_id:3,chars:"",yield_time_ms:300000}); await tools.exec_command({cmd:"ls"})'
    assert pre("exec", ok, turn_id="t") == {}


def test_h7_off_and_warn(pre):
    ti = {"timeout_ms": 1}
    assert pre("wait_agent", ti, cfg={"h7": "off"}) == {}
    o = pre("wait_agent", ti, cfg={"h7": "warn"})
    assert "permissionDecision" not in o and "h7" in o["additionalContext"]


# ---- h8 identical retry after failure ----------------------------------------------------------------------
def test_h8_denies_identical_command_after_failure_once(pre, post):
    post({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_input": {"command": "make x"},
          "error": "Exit code 2\nmake: *** No rule"})
    o = pre("Bash", {"command": "make x"})
    assert dec(o) == "deny" and "just failed" in o["permissionDecisionReason"]
    assert pre("Bash", {"command": "make x"}) == {}  # deliberate retry after the warning goes through


def test_h8_different_command_and_success_clear(pre, post):
    post({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_input": {"command": "make x"}, "error": "e"})
    assert pre("Bash", {"command": "make y"}) == {}
    post({"tool_name": "Bash", "tool_input": {"command": "make x"}, "tool_response": {"stdout": "ok"}})
    assert pre("Bash", {"command": "make x"}) == {}


# ---- h9 sub-agent briefs -----------------------------------------------------------------------------------
def test_h9_prefixes_rules_and_sets_model(pre):
    o = pre("Agent", {"prompt": "do it", "description": "d", "subagent_type": "general-purpose"})
    ui = o["updatedInput"]
    assert ui["prompt"].startswith("[rules]") and ui["prompt"].endswith("do it")
    assert ui["model"] == "sonnet" and ui["description"] == "d" and o["permissionDecision"] == "allow"
    assert len(guard.RULES_FILE.read_text().strip().splitlines()) <= 12


def test_h9_keeps_marker_model_and_opus_request(pre):
    assert pre("Task", {"prompt": "[rules] x", "model": "haiku"}) == {}
    o = pre("Agent", {"prompt": "[rules] use opus for this"})
    assert "model" not in o.get("updatedInput", {}) and o == {}
    assert "model" not in pre("Agent", {"prompt": "use opus here"})["updatedInput"]
    assert pre("Agent", {"prompt": "x"}, cfg={"h9": "off"}) == {}


# ---- post: failure hint, shapes ------------------------------------------------------------------------------
def test_fail_hint_once_per_streak_with_shape(post):
    d = {"tool_name": "Bash", "tool_input": {"command": "cat nope.txt"},
         "tool_response": {"stdout": "", "stderr": "cat: nope.txt: No such file or directory", "exit_code": 1}}
    o = post(d)
    assert "Last call failed" in ctx(o) and "pwd" in ctx(o)
    assert post({**d, "tool_input": {"command": "cat nope2.txt"}}) is None  # same streak: silent
    post({"tool_name": "Bash", "tool_input": {"command": "ls"}, "tool_response": {"stdout": "a"}})
    assert "Last call failed" in ctx(post(d))


def test_fail_detection_codex_and_soft_exit(post):
    o = post({"tool_name": "exec_command", "tool_input": {"cmd": "npm run zz"},
              "tool_response": "Chunk ID: a\nProcess exited with code 1\nOutput:\nMissing script: zz"})
    assert "Last call failed" in ctx(o)
    assert post({"tool_name": "exec_command", "tool_input": {"cmd": "rg foo"},
                 "tool_response": "Process exited with code 1\nOutput:\n"}, sid="s2") is None
    assert post({"tool_name": "Read", "tool_input": {"file_path": "/x"}, "tool_response": {"is_error": True}},
                sid="s3") is not None


def test_fail_hint_off(post):
    d = {"hook_event_name": "PostToolUseFailure", "tool_name": "Bash", "tool_input": {"command": "x"}, "error": "e"}
    assert post(d, cfg={"fail_hint": "off"}) is None


def test_failure_shapes_file_is_generic_and_valid():
    data = json.loads(posthook.SHAPES.read_text())
    assert data["shapes"] and all({"id", "match", "hint"} <= s.keys() for s in data["shapes"])
    assert "/Users" not in posthook.SHAPES.read_text()
    assert "Binary missing" in posthook.shape_hint("zsh: command not found: tsc")


# ---- post: early warning -----------------------------------------------------------------------------------
def test_early_warning_at_call_40(post):
    post({"tool_name": "write_stdin", "tool_input": {"chars": "", "yield_time_ms": 1}, "tool_response": "ok"})
    post({"tool_name": "Edit", "tool_input": {"file_path": "/a"}, "tool_response": {}})
    outs = [post({"tool_name": "Grep", "tool_input": {}, "tool_response": {}}) for _ in range(38)]
    assert all(o is None for o in outs[:-1]) and "67%" in ctx(outs[-1])  # the 40th call


def test_early_warning_needs_poll_and_edit(post):
    outs = [post({"tool_name": "Grep", "tool_input": {}, "tool_response": {}}) for _ in range(40)]
    assert all(o is None for o in outs)


# ---- post: context and cost from transcript --------------------------------------------------------------
def _line(mid, i, o, cr, cc, model="claude-sonnet-4-5"):
    return json.dumps({"type": "assistant", "uuid": mid + str(o), "message": {"id": mid, "model": model, "usage": {
        "input_tokens": i, "output_tokens": o, "cache_read_input_tokens": cr, "cache_creation_input_tokens": cc}}}) + "\n"


def test_ctx_nudge_over_150k_once(post, tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(_line("m1", 10, 5, 140_000, 20_000))
    d = {"tool_name": "Grep", "tool_input": {}, "tool_response": {}, "transcript_path": str(t)}
    outs = [post(d) for _ in range(5)]
    assert "Context >150k" in ctx(outs[-1]) and all(o is None for o in outs[:-1])
    assert all(post(d) is None for _ in range(5))  # nudged once only


def test_ctx_nudge_threshold_configurable(post, tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(_line("m1", 10, 5, 500, 0))
    d = {"tool_name": "Grep", "tool_input": {}, "tool_response": {}, "transcript_path": str(t)}
    outs = [post(d, cfg={"ctx_tokens": 100}) for _ in range(5)]
    assert "Context" in ctx(outs[-1])


def test_cost_incremental_dedupes_message_id_and_alerts(post, tmp_path):
    pr = Config().pricing
    t = tmp_path / "t.jsonl"
    # one message repeated over 3 content-block lines + one more message: counted twice, not four times
    t.write_text(_line("m1", 1_000_000, 0, 0, 0) * 3 + _line("m2", 1_000_000, 0, 0, 0))
    st: dict = {}
    usd = posthook.session_cost(t, st, pr)
    assert usd == pytest.approx(2 * pr.sonnet.input_per_mtok)
    with open(t, "a") as f:
        f.write(_line("m3", 1_000_000, 0, 0, 0))
    off_before = st["cost"]["off"]
    assert posthook.session_cost(t, st, pr) == pytest.approx(3 * pr.sonnet.input_per_mtok)
    assert st["cost"]["off"] > off_before
    d = {"tool_name": "Grep", "tool_input": {}, "tool_response": {}, "transcript_path": str(t)}
    outs = [post(d, cfg={"cost_alerts": "5, 1000", "cost_every": 5, "ctx_nudge": "off"}) for _ in range(10)]
    msgs = [ctx(o) for o in outs if o]
    assert len(msgs) == 1 and msgs[0].startswith("Session at $") and "$9" in msgs[0]  # 3 x $3 = $9; $1000 not hit


# ---- handoff (PreCompact + SessionStart compact) ---------------------------------------------------------
def test_handoff_roundtrip(post, tmp_path):
    post({"tool_name": "Edit", "tool_input": {"file_path": "/p/a.py"}, "tool_response": {}})
    post({"tool_name": "Read", "tool_input": {"file_path": "/p/b.py"}, "tool_response": {}})
    post({"tool_name": "TodoWrite", "tool_input": {"todos": [{"content": "wire hooks", "status": "in_progress"}]},
          "tool_response": {}})
    assert post({"hook_event_name": "PreCompact", "trigger": "auto"}) is None
    hp = tmp_path / "handoff" / "s1.md"
    body = hp.read_text()
    assert "/p/a.py" in body and "/p/b.py" in body and "wire hooks" in body
    o = post({"hook_event_name": "SessionStart", "source": "compact"})
    assert "Read this handoff, not whole sources" in ctx(o) and "/p/a.py" in ctx(o)
    assert post({"hook_event_name": "SessionStart", "source": "startup"}) is None


# ---- Stop: done claims need proof ---------------------------------------------------------------------------
def test_stop_blocks_unproven_done_claim_once(post):
    post({"tool_name": "Edit", "tool_input": {"file_path": "/a"}, "tool_response": {}})
    s = {"hook_event_name": "Stop", "last_assistant_message": "Fixed, all tests pass."}
    o = post(s)
    assert o["decision"] == "block" and "Show proof" in o["reason"]
    assert post(s) is None


def test_stop_respects_stop_hook_active_and_proof(post):
    post({"tool_name": "Edit", "tool_input": {"file_path": "/a"}, "tool_response": {}})
    assert post({"hook_event_name": "Stop", "stop_hook_active": True, "last_assistant_message": "Done."}) is None
    post({"tool_name": "Bash", "tool_input": {"command": "pytest"}, "tool_response": {"stdout": "1 passed"}})
    assert post({"hook_event_name": "Stop", "last_assistant_message": "Done."}) is None


def test_stop_no_claim_no_edit_and_warn_mode(post):
    post({"tool_name": "Edit", "tool_input": {"file_path": "/a"}, "tool_response": {}})
    assert post({"hook_event_name": "Stop", "last_assistant_message": "Here is the plan."}) is None
    o = post({"hook_event_name": "Stop", "last_assistant_message": "It works."}, cfg={"done_proof": "warn"})
    assert "decision" not in o and "Show proof" in ctx(o)
    assert post({"hook_event_name": "Stop", "last_assistant_message": "Done."}, sid="fresh") is None


# ---- UserPromptSubmit correction ---------------------------------------------------------------------------
@pytest.mark.parametrize("p", ["no, use sqlite", "That's not what I wanted", "I said tests first", "wrong file", "again?"])
def test_correction_cue(post, p):
    assert "Correction: restate the ask" in ctx(post({"hook_event_name": "UserPromptSubmit", "prompt": p}))


@pytest.mark.parametrize("p", ["add a button", "nothing to do here", "know the answer?"])
def test_correction_quiet(post, p):
    assert post({"hook_event_name": "UserPromptSubmit", "prompt": p}) is None


# ---- entrypoint: crash never blocks; disabled is silent -----------------------------------------------------
def run_cli(tmp_path, payload, env_extra=None):
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "CC_RETROSPECT_GUARD__ENABLED": "true", "CC_RETROSPECT_DATA_DIR": str(tmp_path / "d"),
           **(env_extra or {})}
    return subprocess.run([sys.executable, str(ROOT / "cc_retrospect" / "posthook.py")], input=payload, text=True,
                          capture_output=True, env=env, cwd=tmp_path)


def test_cli_garbage_stdin_exit_0(tmp_path):
    r = run_cli(tmp_path, "not json")
    assert r.returncode == 0 and r.stdout == ""


def test_cli_emits_json(tmp_path):
    r = run_cli(tmp_path, json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "z", "prompt": "no, wrong"}))
    assert r.returncode == 0 and "Correction" in json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    assert run_cli(tmp_path, r.stdout and json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "no"}),
                   {"CC_RETROSPECT_GUARD__ENABLED": "false"}).stdout == ""


# ---- Codex exec cells: shell rules on every embedded cmd ------------------------------------------------------
def cell(*cmds, q='"'):
    return "const r = [];\n" + "\n".join(f"r.push(await tools.exec_command({{cmd: {q}{c}{q}, yield_time_ms: 1000}}));" for c in cmds)


def test_exec_cell_wide_sed_denied_with_rule_name(pre, tmp_path):
    f = tmp_path / "big.txt"
    f.write_text("x\n" * 500)
    o = pre("exec", cell(f"sed -n '1,400p' {f}"), turn_id="t")
    assert dec(o) == "deny" and "[h1]" in o["permissionDecisionReason"]


def test_exec_cell_sleep_denied_and_quote_styles(pre):
    assert "[h2]" in pre("exec", cell("sleep 30"), turn_id="t")["permissionDecisionReason"]
    assert "[h2]" in pre("exec", cell("sleep 30", q="`"), turn_id="t")["permissionDecisionReason"]
    assert dec(pre("exec", "await tools.exec_command({cmd: 'sleep 30'})", turn_id="t")) == "deny"
    assert dec(pre("exec", 'await tools.exec_command({cmd: ["bash","-lc","sleep 30"]})', turn_id="t")) == "deny"


def test_exec_cell_benign_and_malformed_allowed(pre):
    assert pre("exec", cell("rg -n foo src", "ls"), turn_id="t") == {}
    for bad in ("tools.exec_command({cmd: 'sleep", "tools.exec_command(", "", {"x": 1}, None):
        assert pre("exec", bad, sid="m", turn_id="t") == {}


def test_exec_cell_state_h8_and_h6(pre, post):
    post({"hook_event_name": "PostToolUseFailure", "tool_name": "exec_command", "tool_input": {"cmd": "make x"}, "error": "e"})
    assert "[h8]" in pre("exec", cell("make x"), turn_id="t")["permissionDecisionReason"]
    outs = [pre("exec", cell(f"git status -{'s' * (i + 1)}"), sid="g", turn_id=f"t{i}") for i in range(4)]
    assert "[h6]" in outs[-1]["additionalContext"] and outs[0] == {}


def test_exec_cell_h4_ask_becomes_deny_on_codex(pre):
    assert dec(pre("exec", cell("rm -rf /tmp/x"), turn_id="t")) == "deny"


# ---- real entry points, subprocess, stdin JSON -------------------------------------------------------------
def hook(tmp_path, script, payload, **env):
    r = run_script(tmp_path, script, json.dumps(payload), env)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout.strip() else None


def run_script(tmp_path, script, payload, env_extra=None):
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "CC_RETROSPECT_GUARD__ENABLED": "true",
           "CC_RETROSPECT_DATA_DIR": str(tmp_path / "d"), **(env_extra or {})}
    return subprocess.run([sys.executable, str(ROOT / "cc_retrospect" / script)], input=payload, text=True,
                          capture_output=True, env=env, cwd=tmp_path)


def test_cli_guard_exec_cell_sed_deny(tmp_path):
    f = tmp_path / "big.txt"
    f.write_text("x\n" * 500)
    o = hook(tmp_path, "guard.py", {"session_id": "e", "turn_id": "t", "tool_name": "exec", "tool_input": cell(f"sed -n '1,400p' {f}")})
    assert o["hookSpecificOutput"]["permissionDecision"] == "deny" and "[h1]" in o["hookSpecificOutput"]["permissionDecisionReason"]


def test_cli_posthook_lifecycle(tmp_path):
    ph = lambda d: hook(tmp_path, "posthook.py", {"session_id": "L", **d})  # noqa: E731
    tr = tmp_path / "t.jsonl"
    tr.write_text(_line("m1", 10, 5, 140_000, 20_000))
    ph({"tool_name": "write_stdin", "tool_input": {"chars": "", "yield_time_ms": 1}, "tool_response": "ok"})
    ph({"tool_name": "Edit", "tool_input": {"file_path": "/p/a.py"}, "tool_response": {}})
    outs = [ph({"tool_name": "Grep", "tool_input": {}, "tool_response": {}, "transcript_path": str(tr)}) for _ in range(38)]
    got = " ".join(ctx(o) for o in outs if o)
    assert "67%" in ctx(outs[-1]) and "Context >150k" in got  # (a) 40th call early warning, (b) split nudge
    t2 = tmp_path / "c.jsonl"
    t2.write_text(_line("m1", 10_000_000, 0, 0, 0))
    o = hook(tmp_path, "posthook.py", {"session_id": "C", "tool_name": "Grep", "tool_input": {}, "transcript_path": str(t2)},
             CC_RETROSPECT_GUARD__COST_EVERY="1")
    assert "Session at $30" in ctx(o)  # (c) 10M input tokens at sonnet $3/M crosses $25
    assert ph({"hook_event_name": "PreCompact"}) is None and (tmp_path / "d" / "handoff" / "L.md").is_file()
    assert "/p/a.py" in ctx(ph({"hook_event_name": "SessionStart", "source": "compact"}))  # (d)
    o = ph({"hook_event_name": "Stop", "last_assistant_message": "All done, fixed."})
    assert o["decision"] == "block" and "Show proof" in o["reason"]  # (e)
