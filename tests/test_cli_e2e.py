"""End-to-end CLI tests: every command in a temp HOME, flag validation, and the real report server."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DISPATCH = ROOT / "scripts" / "dispatch.py"
FIX = ROOT / "tests" / "fixtures"
NEEDS_JQ = pytest.mark.skipif(shutil.which("jq") is None, reason="apply steps shell out to jq")

sys.path.insert(0, str(ROOT / "scripts"))
import dispatch  # noqa: E402


def make_home(tmp_path: Path) -> Path:
    """Synthetic HOME: three Claude Code sessions, one Codex rollout, a CLAUDE.md, empty settings."""
    h = tmp_path / "home"
    (h / ".claude" / "projects" / "-tmp-proj-a").mkdir(parents=True)
    (h / ".claude" / "projects" / "-tmp-proj-b").mkdir(parents=True)
    (h / ".codex" / "sessions" / "2026" / "01" / "02").mkdir(parents=True)
    shutil.copy(FIX / "sample_session.jsonl", h / ".claude/projects/-tmp-proj-a/s1.jsonl")
    shutil.copy(FIX / "bash_chain_session.jsonl", h / ".claude/projects/-tmp-proj-a/s2.jsonl")
    shutil.copy(FIX / "high_cost_session.jsonl", h / ".claude/projects/-tmp-proj-b/s3.jsonl")
    for f in (FIX / "codex").rglob("rollout-*.jsonl"):
        shutil.copy(f, h / ".codex/sessions/2026/01/02" / f.name)
    (h / ".claude" / "CLAUDE.md").write_text("# Rules\n- be terse\n", encoding="utf-8")
    (h / ".claude" / "settings.json").write_text("{}\n", encoding="utf-8")
    return h


def env_for(h: Path, tmp_path: Path, **extra) -> dict:
    """Env with HOME/CODEX_HOME moved and inert claude/osascript/launchctl shims first on PATH."""
    shim = tmp_path / "shim"
    shim.mkdir(exist_ok=True)
    for b in ("claude", "osascript", "launchctl", "systemctl", "notify-send"):
        p = shim / b
        p.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        p.chmod(0o755)
    e = {k: v for k, v in os.environ.items() if not k.startswith("CC_RETROSPECT_")}
    e.update(HOME=str(h), CODEX_HOME=str(h / ".codex"), PATH=f"{shim}:{e['PATH']}", **extra)
    e.pop("CLAUDE_CONFIG_DIR", None)
    return e


def run(h: Path, tmp_path: Path, *args: str, stdin: str = "", **extra) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(DISPATCH), *args], input=stdin, capture_output=True, text=True,
                          env=env_for(h, tmp_path, **extra), timeout=60, cwd=tmp_path)


def tree_hash(root: Path, skip: str = ".cc-retrospect") -> dict:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and skip not in p.relative_to(root).parts}


@pytest.fixture
def home(tmp_path):
    return make_home(tmp_path)


# --- --help never runs the command -------------------------------------------------------------

@pytest.mark.parametrize("cmd", sorted(dispatch._DISPATCH))
def test_help_exits_zero_and_changes_nothing(cmd, home, tmp_path):
    (home / ".cc-retrospect").mkdir()
    (home / ".cc-retrospect" / "sessions.jsonl").write_text("keep\n", encoding="utf-8")
    before = tree_hash(home, skip="no-skip")
    r = run(home, tmp_path, cmd, "--help")
    assert r.returncode == 0, r.stderr
    assert f"dispatch.py {cmd}" in r.stdout
    assert tree_hash(home, skip="no-skip") == before  # reset/uninstall/report did not run


def test_top_level_help_and_version(home, tmp_path):
    assert run(home, tmp_path, "--help").returncode == 0
    r = run(home, tmp_path, "--version")
    assert r.returncode == 0 and r.stdout.startswith("cc-retrospect ")
    assert run(home, tmp_path, "nope").returncode == 1
    assert run(home, tmp_path).returncode == 1


# --- flag validation -------------------------------------------------------------------------

@pytest.mark.parametrize("args", [
    ["report", "--no-serve", "--harness", "bogus"],
    ["report", "--no-serve", "--ui", "bogus"],
    ["report", "--no-serve", "--days", "abc"],
    ["report", "--no-serve", "--days", "0"],
    ["report", "--no-serve", "--port", "abc"],
    ["report", "--no-serve", "--port", "70000"],
    ["cost", "--bogus"],
    ["cost", "--days"],
])
def test_bad_flags_exit_2_and_run_nothing(args, home, tmp_path):
    r = run(home, tmp_path, *args)
    assert r.returncode == 2 and r.stderr.startswith("dispatch.py ")
    assert not (home / ".cc-retrospect" / "reports").exists()


def test_parse_flags_values():
    p = dispatch._parse_cli_flags(["--days", "7", "--ui", "cards", "--harness", "codex", "--tool", "Bash", "--errors", "x", "--no-serve"])
    assert p == {"days": 7, "ui": "cards", "harness": "codex", "tool": "Bash", "errors_only": True, "args": ["x"], "no_serve": True}
    assert dispatch._parse_cli_flags(["--port", "9001"]) == {"port": 9001}


# --- every command, synthetic HOME, nothing outside it ---------------------------------------

ANALYSIS = "cost habits health waste tips compare savings model digest weekly chains toolcalls export all trends hints status doctor config".split()


@pytest.mark.parametrize("cmd", ANALYSIS)
def test_analysis_commands_exit_zero(cmd, home, tmp_path):
    r = run(home, tmp_path, cmd)
    assert r.returncode == 0, r.stderr
    r = run(home, tmp_path, cmd, "--days", "30", "--project", "proj")
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("cmd", ["cost", "chains", "toolcalls", "export", "all", "doctor", "config"])
def test_json_output_parses(cmd, home, tmp_path):
    r = run(home, tmp_path, cmd, "--json", "--days", "3650")
    assert r.returncode == 0, r.stderr
    json.loads(r.stdout)


def test_toolcalls_filters(home, tmp_path):
    allrows = json.loads(run(home, tmp_path, "toolcalls", "--json", "--days", "3650").stdout)
    assert allrows
    bash = json.loads(run(home, tmp_path, "toolcalls", "--json", "--days", "3650", "--tool", "bash").stdout)
    assert bash and all(r["tool"].lower() == "bash" for r in bash) and len(bash) < len(allrows)
    errs = json.loads(run(home, tmp_path, "toolcalls", "--json", "--days", "3650", "--errors").stdout)
    assert all(r["error"] for r in errs) and len(errs) < len(allrows)


def test_hooks_read_stdin_and_exit_zero(home, tmp_path):
    payload = json.dumps({"session_id": "abc", "cwd": "/tmp/x", "tool_name": "Bash", "tool_input": {"command": "ls"}, "prompt": "hi"})
    for hook in ("stop_hook", "session_start_hook", "pre_tool_use", "post_tool_use", "pre_compact", "post_compact", "user_prompt", "guard"):
        assert run(home, tmp_path, hook, stdin=payload).returncode == 0, hook
        assert run(home, tmp_path, hook, stdin="not json").returncode == 0, hook


@pytest.mark.parametrize("harness,expect", [("all", ["claude", "codex"]), ("claude", ["claude"]), ("codex", ["codex"])])
def test_report_harness_filter(harness, expect, home, tmp_path):
    r = run(home, tmp_path, "report", "--no-serve", "--harness", harness)
    assert r.returncode == 0, r.stderr
    out = next((home / ".cc-retrospect" / "reports").iterdir())
    rep = json.loads((out / "report.json").read_text())
    assert sorted(h["id"] for h in rep["harnesses"]) == expect
    assert sorted(p.name for p in out.glob("ui-*.html")) == [f"ui-{u}.html" for u in sorted(("inbox", "editorial", "command", "cards", "classic"))]
    assert (out / "index.html").is_file()


@pytest.mark.parametrize("ui", ["inbox", "editorial", "command", "cards", "classic"])
def test_report_ui_choice_sets_index(ui, home, tmp_path):
    assert run(home, tmp_path, "report", "--no-serve", "--ui", ui).returncode == 0
    out = next((home / ".cc-retrospect" / "reports").iterdir())
    assert (out / "index.html").read_text() == (out / f"ui-{ui}.html").read_text()


def test_report_markdown_and_empty_home(tmp_path):
    h = tmp_path / "empty"
    h.mkdir()
    for args in (["report", "--no-serve"], ["report", "--no-serve", "--markdown"], ["report", "--no-serve", "--harness", "codex"],
                 ["status"], ["doctor"], ["cost"], ["learn"], ["schedule"], ["export"]):
        r = run(h, tmp_path, *args)
        assert r.returncode == 0, (args, r.stderr)


def test_report_never_touches_config_files_by_default(home, tmp_path):
    before = tree_hash(home)
    assert run(home, tmp_path, "report", "--no-serve", "--harness", "all").returncode == 0
    assert tree_hash(home) == before
    assert not (home / ".cc-retrospect" / "apply_state.json").exists()


@NEEDS_JQ
def test_auto_low_risk_is_the_only_way_report_changes_files(home, tmp_path):
    before = tree_hash(home)
    r = run(home, tmp_path, "report", "--no-serve", CC_RETROSPECT_APPLY__AUTO_LOW_RISK="true")
    assert r.returncode == 0, r.stderr
    assert "auto-applied" in r.stdout
    assert tree_hash(home) != before
    assert (home / ".cc-retrospect" / "backups").is_dir()


# --- apply / undo / schedule / parity ----------------------------------------------------------

@NEEDS_JQ
def test_apply_on_clean_home_without_dot_claude_then_undo(tmp_path):
    h = tmp_path / "bare"
    h.mkdir()
    r = run(h, tmp_path, "apply", "uv-frozen")
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((h / ".claude" / "settings.json").read_text())["env"]["UV_FROZEN"] == "1"
    assert run(h, tmp_path, "apply", "uv-frozen").returncode == 0  # already in effect
    r = run(h, tmp_path, "undo", "uv-frozen", "--json")
    assert r.returncode == 0 and json.loads(r.stdout)["status"] == "reverted"
    assert not (h / ".claude" / "settings.json").exists()  # absent before, absent after


@NEEDS_JQ
@pytest.mark.parametrize("cid", ["guard-claude", "guard-codex", "guard-codex-home", "skills-parity", "uv-frozen"])
def test_apply_undo_restores_bytes(cid, home, tmp_path):
    before = tree_hash(home)
    r = run(home, tmp_path, "apply", cid)
    assert r.returncode == 0, r.stdout + r.stderr
    assert run(home, tmp_path, "undo", cid).returncode == 0
    after = tree_hash(home)
    assert {k: v for k, v in after.items() if k in before} == before


def test_apply_errors_and_manual(home, tmp_path):
    assert run(home, tmp_path, "apply").returncode == 1
    assert run(home, tmp_path, "undo").returncode == 1
    r = run(home, tmp_path, "apply", "no-such-id")
    assert r.returncode == 1 and "unknown change id" in r.stdout
    r = run(home, tmp_path, "apply", "rules-generator", "--json")
    assert r.returncode == 1 and json.loads(r.stdout)["status"] == "manual"
    r = run(home, tmp_path, "undo", "no-such-id")
    assert r.returncode == 1 and "unknown change id" in r.stdout  # a typo must not look like success
    r = run(home, tmp_path, "undo", "uv-frozen")  # known id, never applied
    assert r.returncode == 0 and "nothing-to-undo" in r.stdout


def test_schedule_print_install_dry_run_and_bad_arg(home, tmp_path):
    r = run(home, tmp_path, "schedule")
    assert r.returncode == 0 and "report" in r.stdout and "--harness" in r.stdout
    r = run(home, tmp_path, "schedule", "install")
    assert r.returncode == 0 and "dry run" in r.stderr
    assert not (home / "Library").exists() and not (home / ".config" / "systemd").exists()
    assert run(home, tmp_path, "schedule", "bogus").returncode == 1


def test_parity_preview_write_and_missing_source(home, tmp_path):
    r = run(home, tmp_path, "parity")
    assert r.returncode == 0 and "be terse" in r.stdout
    target = home / ".codex" / "AGENTS.md"
    assert not target.exists()
    assert run(home, tmp_path, "parity", "--write").returncode == 0
    assert "be terse" in target.read_text()
    assert run(home, tmp_path, "parity").stdout.strip() == "in sync"
    assert run(home, tmp_path, "undo", "parity-agents-md").returncode == 0  # parity --write goes through apply: undoable
    assert not target.exists()
    r = run(home, tmp_path, "parity", "--source", str(tmp_path / "missing.md"))
    assert r.returncode == 1 and "source not found" in r.stderr


def test_reset_and_uninstall_touch_only_their_files(home, tmp_path):
    settings = home / ".claude" / "settings.json"
    settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 /x/cc-retrospect/scripts/dispatch.py stop_hook"}]}]}, "theme": "dark"}))
    assert run(home, tmp_path, "uninstall").returncode == 0
    d = json.loads(settings.read_text())
    assert d.get("theme") == "dark" and "Stop" not in d.get("hooks", {})
    assert run(home, tmp_path, "reset").returncode == 0


# --- the real report server --------------------------------------------------------------------

class Server:
    def __init__(self, home: Path, tmp_path: Path):
        self.log = tmp_path / "server.log"
        self.proc = subprocess.Popen([sys.executable, str(DISPATCH), "report", "--harness", "all"],
                                     env=env_for(home, tmp_path), stdout=self.log.open("w"), stderr=subprocess.STDOUT, cwd=tmp_path)
        self.url = ""
        for _ in range(150):
            m = re.search(r"Serving (http://\S+)", self.log.read_text())
            if m:
                self.url = m.group(1)
                break
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        assert self.url, self.log.read_text()

    def req(self, path, method="GET", body=None, token=None, host=None, raw=None):
        h = {}
        if token:
            h["X-Retrospect-Token"] = token
        if host:
            h["Host"] = host
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        rq = urllib.request.Request(self.url.rstrip("/") + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(rq, timeout=20) as f:
                return f.status, f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def stop(self):
        self.proc.terminate()  # by our own handle only
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@NEEDS_JQ
def test_server_flow_apply_undo_conflict_and_guards(home, tmp_path):
    settings = home / ".claude" / "settings.json"
    sha = lambda: hashlib.sha256(settings.read_bytes()).hexdigest()  # noqa: E731
    s0 = sha()
    srv = Server(home, tmp_path)
    try:
        st, page = srv.req("/")
        assert st == 200
        tok = re.search(r'name="retrospect-token" content="([^"]+)"', page.decode()).group(1)
        for ui in ("inbox", "editorial", "command", "cards", "classic"):
            st, b = srv.req(f"/ui-{ui}.html")
            assert st == 200 and b"{{TOKEN}}" not in b and tok.encode() in b
        assert srv.req("/report.json")[0] == 200
        assert srv.req("/nope")[0] == 404
        # guards
        assert srv.req("/api/apply", "POST", {"id": "uv-frozen"})[0] == 403
        assert srv.req("/api/apply", "POST", {"id": "uv-frozen"}, token="bad")[0] == 403
        assert srv.req("/api/apply", "POST", {"id": "uv-frozen"}, token=tok, host="evil.example")[0] == 403
        assert srv.req("/", host="evil.example")[0] == 403
        assert srv.req("/api/apply", "POST", token=tok, raw=b"x" * 70000)[0] == 413
        assert srv.req("/api/apply", "POST", token=tok, raw=b"{nope")[0] == 400
        assert srv.req("/api/apply", "POST", {"id": "zzz"}, token=tok)[0] == 400
        assert sha() == s0  # none of the above changed a file
        # apply, undo: bytes restored
        st, b = srv.req("/api/apply", "POST", {"id": "uv-frozen"}, token=tok)
        assert st == 200 and json.loads(b)["results"][0]["status"] == "applied"
        assert sha() != s0 and "UV_FROZEN" in settings.read_text()
        st, b = srv.req("/api/undo", "POST", {"id": "uv-frozen"}, token=tok)
        assert st == 200 and json.loads(b)["results"][0]["status"] == "reverted"
        assert sha() == s0
        # conflict: two changes edit settings.json; undoing the older one first is refused
        st, b = srv.req("/api/apply", "POST", {"ids": ["guard-claude", "uv-frozen"]}, token=tok)
        assert st == 200
        st, b = srv.req("/api/undo", "POST", {"id": "guard-claude"}, token=tok)
        res = json.loads(b)["results"][0]
        assert st == 409 and res["status"] == "conflict" and res["blocking"] == ["uv-frozen"]
        st, b = srv.req("/api/undo-all", "POST", {}, token=tok)
        assert st == 200 and [r["id"] for r in json.loads(b)["results"]] == ["uv-frozen", "guard-claude"]
        assert sha() == s0
        assert json.loads(srv.req("/api/undo-all", "POST", {}, token=tok)[1])["results"] == []
        assert srv.req("/")[0] == 200  # still serving after re-render
    finally:
        srv.stop()
    assert srv.proc.returncode is not None
