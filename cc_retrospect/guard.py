"""Opt-in PreToolUse guard for Claude Code and Codex (same stdin/stdout schema). Off unless config.guard.enabled.

1. Loop breaker: the Nth consecutive identical (trimmed) command in a session is denied (or warned).
2. Waste rules H1-H6: warn / deny / ask / off per rule. A crash in a rule is logged and never blocks.
Codex has no "ask" for PreToolUse, so ask is emitted as deny there (Codex payloads carry `turn_id`).
State lives under <data_dir>/guard/. Pure function `evaluate`; `check` reads config and returns the hook output.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

SHELL_TOOLS = {"Bash", "exec_command", "shell", "local_shell", "shell_command"}
AGENT_TOOLS = {"Agent", "Task", "spawn_agent"}
RULES_FILE = Path(__file__).parent / "data" / "subagent_rules.md"
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch"}
POS = r"(?:^|[;&|(\n]\s*|\b(?:do|then|else)\s+)"  # command position
HEREDOC = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2)([^\n]*)\n.*?\n\s*\3\b", re.S)
LOOP = re.compile(r"\b(until|while)\b.*?\bdo\b", re.S)
# Pre rules h1-h9 (h7 polling, h8 retry-after-fail, h9 sub-agent briefs); the rest live in posthook.py
DEFAULT = {"h1": "deny", "h2": "deny", "h3": "warn", "h4": "ask", "h5": "warn", "h6": "warn", "h7": "deny",
           "h8": "deny", "h9": "warn", "fail_hint": "warn", "early_warn": "warn", "ctx_nudge": "warn",
           "cost_alert": "warn", "done_proof": "deny", "correction": "warn", "handoff": "warn", "batch_hint": "warn"}
MODES = ("warn", "ask", "deny", "off")
DEFAULTS = {"enabled": False, "loop_breaker": "block", "n": 3, **DEFAULT, "poll_ms": 300_000, "early_call": 40,
            "ctx_tokens": 150_000, "cost_every": 25, "cost_alerts": "25,75,150", "batch_run": 3}
POLL_TOOLS = {"write_stdin", "wait_agent", "wait", "BashOutput", "TaskOutput"}
POLL_MSG = ("Polling is blocked: use one blocking poll, yield_time_ms {ms} (wait_agent timeout_ms {ms}). "
            "In a JS exec cell set the pragma // @exec: {{\"yield_time_ms\":120000}} or background + done-file.")


def _nlines(path: str, cwd: str) -> int:
    """Line count of a file (0 when missing/unreadable; huge files count as very long)."""
    f = Path(path).expanduser()
    f = f if f.is_absolute() else Path(cwd or ".") / f
    try:
        if not f.is_file():
            return 0
        return 10**9 if f.stat().st_size > 4_000_000 else f.read_bytes().count(b"\n")
    except OSError:
        return 0


def h1(c, st):
    """Wide shell reads: sed -n 'A,Bp' spans > 120 lines (or to $), cat/nl of files > 200 lines. head/tail pipes narrow."""
    cap, left = 10**9, c
    if " | " in c:
        left, _, tail = c.partition(" | ")
        m = re.fullmatch(r"(?:head|tail)(?:\s+(?:-n\s*)?-?(\d+))?(?:\s+-n\s*(\d+))?\s*", tail)
        if not m or "|" in tail:
            return None
        cap = int(m.group(1) or m.group(2) or 10)
    if re.search(r"[;&`<>|]|<<|\$\(", left):
        return None
    hint = "rg -n first, then read +-40 lines (Read offset+limit)."
    m = re.fullmatch(r"sed\s+-n\s+(['\"]?)(\d+)(?:,(\d+|\$))?p\1\s+(\S+)", left)
    if m:
        a, b = int(m.group(2)), m.group(3)
        span = 1 if b is None else (10**9 if b == "$" else int(b) - a)
        if min(span, cap) > 120:
            return f"Wide sed range ({'to end of file' if b == '$' else f'{span} lines'}): {hint}"
        return None
    m = re.fullmatch(r"(?:nl\s+(?:-\S+\s+)*|cat\s+)([^\s-]\S*)", left)
    if m and cap > 120:
        n = _nlines(m.group(1), st.get("cwd", ""))
        if n > 200:
            return f"Whole-file read of a {n if n < 10**9 else 'very large'}-line file: {hint}"
    return None


def h2(c, st):
    m = re.search(POS + r"sleep\s+(\d+(?:\.\d+)?)[smhd]?\b", c)
    if (m and float(m.group(1)) >= 5) or (LOOP.search(c) and re.search(r"\bsleep\b|\bpgrep\s+-f\b", c)):
        return ("Waiting/polling is blocked: use run_in_background or Monitor (Claude); long yield, background + done-file "
                "or a job queue wait (Codex). Never pgrep -f in a loop (matches itself).")
    return None


def h3(c, st):
    m = re.search(r"\b(?:python3?|node)\s+-\s*<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\s*\2\b", c, re.S) or \
        re.search(r"\bnode\s+-e\s+(.+)", c, re.S)
    if not m:
        return None
    body = m.group(m.lastindex) if m.lastindex else m.group(0)
    h = hashlib.md5(body.strip().encode()).hexdigest()
    seen = st.setdefault("scripts", [])
    if h in seen:
        return "Same inline script already run this session: save it as a script (uv run --script) and call that."
    seen.append(h)
    return None


def h4(c, st):
    if "guard-ok" in c:
        return None
    for m in re.finditer(POS + r"(?:sudo\s+)?rm\s+([^;&|\n]*)", c):
        fl = [t for t in m.group(1).split() if t.startswith("-")]
        j = "".join(t.lstrip("-") if not t.startswith("--") else {"--force": "f", "--recursive": "r"}.get(t, "") for t in fl)
        if "f" in j and ("r" in j or "R" in j):
            return "rm -rf is irreversible: prefer Trash, confirm target (append '# guard-ok' to bypass)."
    for pat, why in ((r"\bgit\s+(?:-C\s+\S+\s+)?reset\s+--hard", "git reset --hard"),
                     (r"\bgit\s+(?:-C\s+\S+\s+)?clean\s+-\w*f", "git clean -f"),
                     (r"\bgit\s+(?:-C\s+\S+\s+)?add\s+(?:-A|--all|\.)(?:\s|$)", "git add -A / ."),
                     (r"\bgit\s+(?:-C\s+\S+\s+)?push\b[^;&|\n]*\s(?:--force(?![-\w])|-\w*f\b)", "git push --force"),
                     (r"\bgit\s+(?:-C\s+\S+\s+)?checkout\s+(?:\S+\s+)?--(?:\s|$)", "git checkout --")):
        if re.search(pat, c):
            return f"{why} can lose work: needs the user's explicit word (append '# guard-ok' to bypass)."
    return None


GNU = ((r"\bsed\s+-i\s+(?!''|\"\")", "sed -i needs an empty suffix on macOS: sed -i '' 's/a/b/' f"),
       (POS + r"timeout\s+\d", "no GNU timeout on macOS: use gtimeout"),
       (r"\breadlink\s+-f\b", "readlink -f is GNU: use realpath or python3 -c 'import os;print(os.path.realpath(...))'"),
       (r"\bgrep\s+(?:-\w+\s+)*-\w*P", "grep -P is GNU: use rg -P or grep -E"),
       (r"\bdate\s+-d\b", "date -d is GNU: use date -j -f '%Y-%m-%d' X +FMT or date -v-1d"),
       (r"\bstat\s+-c\b", "stat -c is GNU: use stat -f '%z' (BSD format)"))


def h5(c, st):
    for pat, msg in GNU:
        if re.search(pat, c):
            return "GNU-only on macOS: " + msg
    return None


def h6(c, st):
    if re.search(r"\bgit\s+(?:-C\s+\S+\s+)?status\b", c):
        st["gs"] = st.get("gs", 0) + 1
        if st["gs"] > 3:
            return f"git status run {st['gs']}x with no edit between: run it once at start and once before commit."
    return None


RULES = (("h1", h1), ("h2", h2), ("h3", h3), ("h4", h4), ("h5", h5), ("h6", h6))


def command_of(d: dict) -> str:
    ti = d.get("tool_input")
    ti = ti if isinstance(ti, dict) else {}
    c = ti.get("command", ti.get("cmd"))
    if isinstance(c, list):  # Codex-style argv: ["bash", "-lc", "<script>"]
        c = c[-1] if len(c) >= 3 and c[1] in ("-c", "-lc") else " ".join(map(str, c))
    return (c or "").strip() if isinstance(c, str) else ""


def settings(config) -> dict:
    """Merge config.guard (pydantic model, dict or None) over DEFAULTS. Missing => disabled."""
    g = getattr(config, "guard", None)
    if g is not None and hasattr(g, "model_dump"):
        g = g.model_dump()
    out = {**DEFAULTS, **(g if isinstance(g, dict) else {})}
    for name, default in DEFAULT.items():  # config.guard.hN: true = the rule's own mode, false = off, or warn|ask|deny|off
        v = out[name]
        if isinstance(v, bool):
            out[name] = default if v else "off"
        elif v not in MODES:
            out[name] = default  # unknown mode string: fall back to the rule's own mode, never to silent off
    return out


def _load(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def _save(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.{os.getpid()}")
    tmp.write_text(json.dumps(obj))
    os.replace(tmp, p)


def _log_err(gdir: Path, rule: str, e: Exception) -> None:
    try:
        gdir.mkdir(parents=True, exist_ok=True)
        with open(gdir / "errors.log", "a") as f:
            f.write(f"{time.strftime('%FT%T')} {rule} {type(e).__name__}: {e}\n")
    except OSError:
        pass


def _deny(msg: str) -> dict:
    return {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": msg}


def _h7(d: dict, cfg: dict, st: dict, base: str) -> dict | None:
    """Codex/Claude polling: empty write_stdin / short wait / wait_agent, a 2nd consecutive empty poll, JS exec cells."""
    mode = cfg.get("h7", "deny")
    if mode == "off":
        return None
    ms = int(cfg.get("poll_ms", 300_000))
    ti = d.get("tool_input")
    msg = None
    if base == "exec":  # Codex wraps tools in a JS cell: tool_input is the source text (or {"input"|"code"|"source": text})
        src = ti if isinstance(ti, str) else " ".join(str(v) for v in (ti or {}).values()) if isinstance(ti, dict) else ""
        for m in re.finditer(r"tools\.(write_stdin|wait_agent|wait)\(\s*\{([^}]*)\}", src):
            args = m.group(2)
            y = re.search(r"(?:yield_time_ms|timeout_ms)\s*:\s*(\d+)", args)
            if m.group(1) == "write_stdin" and re.search(r"chars\s*:", args) and not re.search(r"chars\s*:\s*(['\"`])\1", args):
                continue  # real input, not a poll
            if int(y.group(1)) < ms if y else True:
                msg = POLL_MSG.format(ms=ms)
        return _poll_out(mode, msg)
    ti = ti if isinstance(ti, dict) else {}
    if base == "write_stdin" and ti.get("chars"):
        return None  # real input to the process, not a poll
    y = ti.get("timeout_ms") if base == "wait_agent" else ti.get("yield_time_ms")
    if base in ("BashOutput", "TaskOutput"):
        y = ti.get("yield_time_ms", 0)
    if not isinstance(y, (int, float)) or y < ms:
        msg = POLL_MSG.format(ms=ms)
    key = f"{d.get('turn_id', '')}|{base}|{ti.get('session_id', ti.get('cell_id', ti.get('bash_id', '')))}"
    if not msg and st.get("last_poll") == key:
        msg = "A second consecutive empty poll of the same session: do other work, or end the turn and wait for the exit notice."
    st["last_poll"] = key
    return _poll_out(mode, msg)


def _poll_out(mode: str, msg: str | None) -> dict | None:
    if not msg:
        return None
    if mode in ("deny", "ask"):
        return _deny(msg)
    return {"hookEventName": "PreToolUse", "additionalContext": f"[h7] {msg}"}


def _h9(d: dict, cfg: dict) -> dict | None:
    """Sub-agent briefs carry the house rules; default model sonnet unless the prompt asks for opus."""
    if cfg.get("h9", "warn") == "off":
        return None
    ti = dict(d.get("tool_input") or {})
    prompt = ti.get("prompt") or ti.get("message")
    if not isinstance(prompt, str):
        return None
    changed = False
    if "[rules]" not in prompt:
        try:
            rules = RULES_FILE.read_text().strip()
        except OSError:
            rules = ""
        if rules:
            ti["prompt" if "prompt" in ti else "message"] = f"{rules}\n\n{prompt}"
            changed = True
    if "model" not in ti and "opus" not in prompt.lower():
        ti["model"] = "sonnet"
        changed = True
    if not changed:
        return None
    return {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": ti,
            "permissionDecisionReason": "cc-retrospect h9: rules block + default model"}


def evaluate(d: dict, cfg: dict, data_dir) -> dict | None:
    """Return the hookSpecificOutput body (dict) for payload `d`, or None to stay silent."""
    gdir = Path(data_dir) / "guard"
    tool, cmd = d.get("tool_name") or "", command_of(d)
    base = re.split(r"[.:/]|__", tool)[-1]
    sid = "".join(c for c in str(d.get("session_id", "x")) if c.isalnum() or c in "-_")[:80]
    sfile = gdir / "session" / f"{sid}.json"
    if base in EDIT_TOOLS or tool in EDIT_TOOLS:
        st = _load(sfile, {})
        if st.get("gs"):
            st["gs"] = 0
            _save(sfile, st)
        return None
    st = _load(sfile, {})
    st["cwd"] = str(d.get("cwd") or "")
    if base in AGENT_TOOLS:
        return _h9(d, cfg)
    cmds, note = [cmd] if cmd else [], None
    if base in POLL_TOOLS or base == "exec":
        out = _h7(d, cfg, st, base)
        if base != "exec" or (out and out.get("permissionDecision")):
            _save(sfile, st)
            return out
        note, cmds = out, exec_cmds(d.get("tool_input"))  # exec cell: same shell rules on every embedded cmd
    else:
        st.pop("last_poll", None)  # "consecutive" polls only
        if (base not in SHELL_TOOLS and not tool.endswith("exec_command")) or not cmd:
            return None
    cell = base == "exec"
    deny, ask, notes = None, None, [note["additionalContext"]] if note else []
    for c in cmds:
        dn, ak, nt = _shell(c, cfg, st, gdir, sid, cell)
        deny, ask, notes = deny or dn, ask or ak, notes + nt
    try:
        _save(sfile, st)
    except OSError as e:
        _log_err(gdir, "state", e)
    if ask and "turn_id" in d and not deny:
        deny, ask = ask, None
    if deny:
        return {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": deny}
    if ask:
        return {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": ask}
    if notes:
        return {"hookEventName": "PreToolUse", "additionalContext": " ".join(notes)}
    return None


def _shell(cmd: str, cfg: dict, st: dict, gdir: Path, sid: str, cell: bool = False):
    """Shell rules h1-h8 + loop breaker on one command -> (deny msg, ask msg, notes). In exec cells messages name the rule."""
    mode, n = cfg.get("loop_breaker", "block"), int(cfg.get("n", 3))
    notes, deny, ask = [], None, None

    def tag(name, msg):
        return f"[{name}] {msg}" if cell else msg
    h = hashlib.md5(cmd.encode()).hexdigest()
    if cfg.get("h8", "deny") != "off" and st.get("last_failed") == h:
        st.pop("last_failed")  # deny once: the agent is told, a deliberate retry may follow
        msg = "This exact command just failed: read the error, state the cause, change the command before retrying."
        if cfg.get("h8", "deny") in ("deny", "ask"):
            deny = tag("h8", msg)
        else:
            notes.append(f"[h8] {msg}")
    if mode != "off":
        fp = gdir / "loop" / f"{sid}.json"
        hist = _load(fp, [])
        if len(hist) >= n - 1 and all(x == h for x in hist[-(n - 1):]):
            msg = (f"Loop breaker: this exact command ({cmd[:80]!r}) was already run {n - 1} times in a row. "
                   "Read the last error/output, or change approach, instead of repeating it.")
            if mode == "block":
                deny = deny or msg
            else:
                notes.append(msg)
        _save(fp, (hist + [h])[-n:])
    for name, fn in RULES:
        rmode = cfg.get(name, DEFAULT[name])
        if rmode == "off":
            continue
        try:  # heredoc bodies are data (files being written), not commands; only h3 inspects them
            msg = fn(cmd if name == "h3" else HEREDOC.sub(r"\1\4", cmd), st)
        except Exception as e:  # a buggy rule must never block the user's tool call
            _log_err(gdir, name, e)
            continue
        if not msg:
            continue
        if rmode == "deny" and not deny:
            deny = tag(name, msg)
        elif rmode == "ask" and not ask:
            ask = tag(name, msg)
        else:
            notes.append(f"[{name}] {msg}")
    return deny, ask, notes


_JSSTR = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1""", re.S)
_JSESC = {"n": "\n", "t": "\t", "r": "\r"}


def _jsstr(m) -> str:
    return re.sub(r"\\(.)", lambda e: _JSESC.get(e.group(1), e.group(1)), m.group(2))


def exec_cmds(src) -> list[str]:
    """Every cmd passed to tools.exec_command({cmd: "..."|'...'|`...`|[argv]}) in a Codex JS exec cell source."""
    if isinstance(src, dict):
        src = " ".join(str(v) for v in src.values())
    if not isinstance(src, str):
        return []
    out = []
    for call in re.split(r"(?=tools\.exec_command\()", src)[1:]:
        m = re.search(r"\b(?:cmd|command)\s*:\s*(\[[^\]]*\]|(['\"`])(?:\\.|(?!\2).)*\2)", call, re.S)
        if not m:
            continue
        strs = [_jsstr(x) for x in _JSSTR.finditer(m.group(1))]
        if not strs:
            continue
        c = (strs[-1] if len(strs) >= 3 and strs[1] in ("-c", "-lc") else " ".join(strs)) if m.group(1)[0] == "[" else strs[0]
        if c.strip():
            out.append(c.strip())
    return out


def check(payload: dict, config) -> dict | None:
    """Hook entry: None when guard is disabled or silent, else the hookSpecificOutput body."""
    cfg = settings(config)
    if not cfg.get("enabled"):
        return None
    try:
        out = evaluate(payload, cfg, config.data_dir)
        from cc_retrospect import experiment as X
        exp = X.settings(config)
        if exp["enabled"] and not (out or {}).get("permissionDecision"):
            sid = "".join(c for c in str(payload.get("session_id", "x")) if c.isalnum() or c in "-_")[:80]
            ui = X.assign(config.data_dir, sid, exp)["rtk"] and X.rtk_rewrite(payload)
            if ui:
                out = {**(out or {}), "hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": ui,
                       "permissionDecisionReason": "cc-retrospect experiment: rtk arm"}
        return out
    except Exception as e:  # guard is advisory: never break the host tool call
        _log_err(Path(config.data_dir) / "guard", "evaluate", e)
        return None


def main() -> int:
    """Standalone hook entry (`python guard.py`, stdin = hook JSON). Always exits 0."""
    import sys
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from cc_retrospect.config import load_config
        out = check(json.load(sys.stdin), load_config())
        if out:
            print(json.dumps({"hookSpecificOutput": out}))
    except Exception:  # noqa: BLE001 - a hook must never break the host tool
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
