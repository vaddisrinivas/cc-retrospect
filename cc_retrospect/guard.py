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
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch"}
POS = r"(?:^|[;&|(\n]\s*|\b(?:do|then|else)\s+)"  # command position
HEREDOC = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2)([^\n]*)\n.*?\n\s*\3\b", re.S)
LOOP = re.compile(r"\b(until|while)\b.*?\bdo\b", re.S)
DEFAULT = {"h1": "warn", "h2": "deny", "h3": "warn", "h4": "ask", "h5": "warn", "h6": "warn"}
MODES = ("warn", "ask", "deny", "off")
DEFAULTS = {"enabled": False, "loop_breaker": "block", "n": 3, **DEFAULT}


def h1(c, st):
    if re.search(r"[|<>;&`$]|<<", c):
        return None
    if re.fullmatch(r"sed\s+-n\s+(['\"]?)\d+(,\d+)?p\1\s+[^\s-]\S*|nl\s+(-\S+\s+)*[^\s-]\S*|cat\s+[^\s-]\S*", c):
        return "Single-file read via shell: use Read offset/limit (Claude) or rg -n then +-40 lines (Codex)."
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
    c = (d.get("tool_input") or {}).get("command")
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


def evaluate(d: dict, cfg: dict, data_dir) -> dict | None:
    """Return the hookSpecificOutput body (dict) for payload `d`, or None to stay silent."""
    gdir = Path(data_dir) / "guard"
    tool, cmd = d.get("tool_name"), command_of(d)
    sid = "".join(c for c in str(d.get("session_id", "x")) if c.isalnum() or c in "-_")[:80]
    sfile = gdir / "session" / f"{sid}.json"
    if tool in EDIT_TOOLS:
        st = _load(sfile, {})
        if st.get("gs"):
            st["gs"] = 0
            _save(sfile, st)
        return None
    if (tool not in SHELL_TOOLS and not (tool or "").endswith("exec_command")) or not cmd:
        return None
    mode, n = cfg.get("loop_breaker", "block"), int(cfg.get("n", 3))
    codex = "turn_id" in d
    notes, deny, ask = [], None, None
    if mode != "off":
        fp = gdir / "loop" / f"{sid}.json"
        h = hashlib.md5(cmd.encode()).hexdigest()
        hist = _load(fp, [])
        if len(hist) >= n - 1 and all(x == h for x in hist[-(n - 1):]):
            msg = (f"Loop breaker: this exact command ({cmd[:80]!r}) was already run {n - 1} times in a row. "
                   "Read the last error/output, or change approach, instead of repeating it.")
            if mode == "block":
                deny = msg
            else:
                notes.append(msg)
        _save(fp, (hist + [h])[-n:])
    st = _load(sfile, {})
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
            deny = msg
        elif rmode == "ask" and not ask:
            ask = msg
        else:
            notes.append(f"[{name}] {msg}")
    try:
        _save(sfile, st)
    except OSError as e:
        _log_err(gdir, "state", e)
    if ask and codex and not deny:
        deny, ask = ask, None
    if deny:
        return {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": deny}
    if ask:
        return {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": ask}
    if notes:
        return {"hookEventName": "PreToolUse", "additionalContext": " ".join(notes)}
    return None


def check(payload: dict, config) -> dict | None:
    """Hook entry: None when guard is disabled or silent, else the hookSpecificOutput body."""
    cfg = settings(config)
    if not cfg.get("enabled"):
        return None
    try:
        return evaluate(payload, cfg, config.data_dir)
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
