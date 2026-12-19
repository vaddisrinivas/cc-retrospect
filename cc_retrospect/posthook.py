"""Post/session hooks (Claude Code + Codex), companion to guard.py. Same config (config.guard.*), same state file.

PostToolUse / PostToolUseFailure: fail_hint (once per failure streak), early_warn, ctx_nudge, cost_alert, plus
  bookkeeping (call count, polls, edited/read files, plan step, unproven-edit flag, last failed command for guard h8).
SessionStart(source=compact): inject the handoff written by PreCompact.   PreCompact: write the handoff file.
Stop: done_proof (block once when a done claim has no check after the last edit).   UserPromptSubmit: correction.
Modes: off disables; warn injects context; deny/ask also block where the event can (Stop). A crash never blocks.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cc_retrospect import experiment as X  # noqa: E402
from cc_retrospect import guard as G  # noqa: E402
from cc_retrospect.readonly import TOOLS as RO_TOOLS  # noqa: E402
from cc_retrospect.readonly import is_readonly_cmd, is_readonly_cmds  # noqa: E402

SHAPES = Path(__file__).parent / "data" / "failure_shapes.json"
PROOF_HINT = ("screenshot", "browser", "computer", "playwright")
DONE = re.compile(r"\b(done|fixed|works|working now|passes|passing|all (?:tests )?(?:green|pass)|implemented|"
                  r"complete[d]?|verified|ready)\b", re.I)
CORRECTION = re.compile(r"^\s*(?:no|nope|wrong)\b[\s,.!]|\bnot what\b|\bi said\b|\bagain\s*\?|\bthat'?s not\b|"
                        r"\bthat is not\b|\bwrong\b", re.I)
SOFT_EXIT1 = re.compile(r"^(?:\S*/)?(?:rg|grep|egrep|diff|cmp|test|\[|git\s+diff)\b")
EXIT_RE = re.compile(r"Process exited with code (-?\d+)|^Exit code:? (-?\d+)|\"exit_code\":\s*(-?\d+)", re.M)


def _tail_lines(path, size: int = 262_144) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(0, end - size))
            raw = f.read().decode("utf-8", "replace").splitlines()
        return raw[1:] if end > size else raw
    except OSError:
        return []


def last_ctx_tokens(path) -> int:
    """input + cache_read + cache_creation of the last assistant message in the transcript tail."""
    for line in reversed(_tail_lines(path)):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        u = (o.get("message") or {}).get("usage") if o.get("type") == "assistant" else None
        if isinstance(u, dict):
            return int(u.get("input_tokens", 0)) + int(u.get("cache_read_input_tokens", 0)) \
                + int(u.get("cache_creation_input_tokens", 0))
    return 0


def last_assistant_text(path) -> str:
    for line in reversed(_tail_lines(path)):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if o.get("type") == "assistant":
            c = (o.get("message") or {}).get("content")
            if isinstance(c, list):
                t = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
                if t:
                    return t
    return ""


def session_cost(path, st: dict, pricing) -> float:
    """Incremental session $: reads only lines after st['cost_off']; one message.id counted once (max per field)."""
    from cc_retrospect.parsers import compute_cost, extract_usage
    c = st.setdefault("cost", {"off": 0, "usd": 0.0, "id": "", "rec": None})
    try:
        with open(path, "rb") as f:
            f.seek(c["off"])
            data = f.read()
    except OSError:
        return c["usd"]
    end = data.rfind(b"\n") + 1  # only complete lines; a half-written tail is re-read next time
    for line in data[:end].splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        rec = extract_usage(o, "")
        if rec is None:
            continue
        mid = (o.get("message") or {}).get("id") or o.get("uuid", "")
        if mid and mid == c["id"] and c["rec"]:
            prev = type(rec)(**c["rec"])
            for k in ("input_tokens", "output_tokens", "cache_creation_tokens", "cache_read_tokens"):
                setattr(rec, k, max(getattr(rec, k), getattr(prev, k)))
            c["usd"] += compute_cost(rec, pricing) - compute_cost(prev, pricing)
        else:
            c["usd"] += compute_cost(rec, pricing)
        c["id"], c["rec"] = mid, rec.model_dump() if hasattr(rec, "model_dump") else rec.__dict__
    c["off"] += end
    return c["usd"]


def _text(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, default=str)[:4000] if v is not None else ""


def failure(d: dict, event: str, cmd: str) -> tuple[bool, str]:
    """(failed, error text). Claude: PostToolUseFailure / is_error / exit code; Codex: 'Process exited with code N'."""
    if event == "PostToolUseFailure":
        return True, _text(d.get("error") or d.get("tool_response"))
    tr = d.get("tool_response", d.get("tool_output"))
    text, code = _text(tr), 0
    if isinstance(tr, dict):
        if tr.get("is_error") or tr.get("isError"):
            return True, text
        for k in ("exit_code", "exitCode", "returncode"):
            if isinstance(tr.get(k), int) and tr[k]:
                code = tr[k]
    m = EXIT_RE.search(text[:400])
    if m and not code:
        code = int(next(g for g in m.groups() if g is not None))
    if code == 1 and SOFT_EXIT1.match(cmd):
        return False, ""  # no match / diff found is a signal, not a mistake
    return bool(code), text


def shape_hint(text: str) -> str:
    try:
        for s in json.loads(SHAPES.read_text())["shapes"]:
            if re.search(s["match"], text):
                return s["hint"]
    except (OSError, ValueError, KeyError, re.error):
        pass
    return ""


def _paths(base: str, ti) -> list[str]:
    if isinstance(ti, dict):
        p = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
        if isinstance(p, str):
            return [p]
        ti = " ".join(str(v) for v in ti.values())
    return re.findall(r"\*\*\* (?:Update|Add|Delete) File: (\S+)", ti) if isinstance(ti, str) else []


def _push(st: dict, key: str, items: list[str], cap: int = 40) -> None:
    cur = st.setdefault(key, [])
    for i in items:
        if i in cur:
            cur.remove(i)
        cur.append(i)
    del cur[:-cap]


BATCH_MSG = ("{n} read-only calls in a row: batch independent reads into one call (parallel tool calls / one exec cell / "
             "one shell line with ;) - but keep a search and the read of its result sequential.")


def _distinct_messages(path, n: int) -> int | None:
    """Distinct assistant message ids among the last n tool_use blocks in the transcript tail (None = unknown).
    Parallel tool calls share one message id and arrive as separate PostToolUse events."""
    ids: list[str] = []
    for line in _tail_lines(path):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        m = o.get("message") if o.get("type") == "assistant" else None
        if isinstance(m, dict) and isinstance(m.get("content"), list):
            ids += [m.get("id") or o.get("uuid", "")] * sum(1 for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use")
    return len(set(ids[-n:])) if len(ids) >= n else None


def _read_only(d: dict, base: str, tool: str, cmd: str) -> bool:
    if base in RO_TOOLS:
        return True
    if base == "exec":
        return is_readonly_cmds(G.exec_cmds(d.get("tool_input")))
    return (base in G.SHELL_TOOLS or tool.endswith("exec_command")) and is_readonly_cmd(cmd)


def batch_hint(d: dict, cfg: dict, st: dict, base: str, tool: str, cmd: str) -> list[str]:
    """Count consecutive read-only calls; hint once per run at batch_run, unless they were parallel calls of one message."""
    if cfg.get("batch_hint") == "off":
        return []
    if not _read_only(d, base, tool, cmd):
        st["ro_run"], st["ro_hinted"] = 0, False
        return []
    st["ro_run"] = st.get("ro_run", 0) + 1
    need = max(2, int(cfg.get("batch_run", 3)))
    if st["ro_run"] < need or st.get("ro_hinted"):
        return []
    tp = d.get("transcript_path")
    if tp and (_distinct_messages(tp, need) or need) < need:
        return []  # already batched by the model
    st["ro_hinted"] = True
    return [BATCH_MSG.format(n=st["ro_run"])]


def post_tool(d: dict, cfg: dict, st: dict, event: str, pricing) -> list[str]:
    tool = d.get("tool_name") or ""
    base = re.split(r"[.:/]|__", tool)[-1]
    ti = d.get("tool_input")
    cmd = G.command_of(d)
    st["n"] = st.get("n", 0) + 1
    if base in G.EDIT_TOOLS:
        st["unproven"] = True
        st["edits"] = st.get("edits", 0) + 1
        _push(st, "edited", _paths(base, ti))
    elif base == "Read":
        _push(st, "read", _paths(base, ti))
    elif base in G.SHELL_TOOLS or tool.endswith("exec_command") or any(h in tool.lower() for h in PROOF_HINT):
        st["unproven"] = False
    if base in ("TodoWrite", "update_plan"):
        items = (ti or {}).get("todos") or (ti or {}).get("plan") or [] if isinstance(ti, dict) else []
        for it in items:
            if isinstance(it, dict) and it.get("status") == "in_progress":
                st["plan"] = str(it.get("content") or it.get("step") or "")[:200]
    if base in G.POLL_TOOLS or (cmd and (G.h2(cmd, {}) or re.search(r"\bsleep\s+\d", cmd))):
        st["polls"] = st.get("polls", 0) + 1
    out: list[str] = batch_hint(d, cfg, st, base, tool, cmd)
    bad, text = failure(d, event, cmd)
    if bad:
        if cmd:
            st["last_failed"] = hashlib.md5(cmd.encode()).hexdigest()
        if cfg.get("fail_hint") != "off" and not st.get("fail_hinted"):
            hint = shape_hint(text)
            out.append("Last call failed: read the error, state the cause, change the diagnostic; don't retry unchanged."
                       + (f" Likely shape: {hint}" if hint else ""))
        st["fail_hinted"] = True
    else:
        st["fail_hinted"] = False
        if cmd:
            st.pop("last_failed", None)
    n = st["n"]
    if cfg.get("early_warn") != "off" and n == int(cfg.get("early_call", 40)) and st.get("polls", 0) >= 1 and st.get("edits", 0) >= 1:
        out.append("Early warning: this session pattern goes bad 67% of the time; write a plan/handoff and stop polling.")
    tp = d.get("transcript_path")
    if tp and cfg.get("ctx_nudge") != "off" and not st.get("ctx_nudged") and n % 5 == 0:
        if last_ctx_tokens(tp) > int(cfg.get("ctx_tokens", 150_000)):
            st["ctx_nudged"] = True
            out.append("Context >150k: write handoff (files changed, step, next), then /clear or new session.")
    if tp and cfg.get("cost_alert") != "off" and n % int(cfg.get("cost_every", 25)) == 0:
        usd = session_cost(tp, st, pricing)
        marks = cfg.get("cost_alerts") or []
        marks = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", marks)] if isinstance(marks, str) else marks
        due = [t for t in sorted(marks) if usd >= t and t not in st.setdefault("cost_fired", [])]
        if due:
            st["cost_fired"].extend(due)
            out.append(f"Session at ${usd:,.0f}: consider splitting/handoff; check model.")
    return out


def handoff_md(sid: str, st: dict) -> str:
    def bullets(k):
        return "\n".join(f"- {p}" for p in st.get(k, [])[-25:]) or "- (none)"
    usd = (st.get("cost") or {}).get("usd", 0.0)
    return (f"# Handoff {sid} ({time.strftime('%F %T')})\n\nPlan step: {st.get('plan') or 'unknown'}\n"
            f"Calls: {st.get('n', 0)}, edits: {st.get('edits', 0)}, session cost so far: ${usd:,.2f}\n\n"
            f"## Files edited\n{bullets('edited')}\n\n## Files read\n{bullets('read')}\n")


def _experiment_ctx(d: dict, exp: dict, st: dict, data_dir, sid: str, event: str) -> list[str]:
    """Experiment arms (opt-in): caveman line on the session's first call, short rules text every `every` tool calls."""
    from cc_retrospect import experiment as X
    arm, out = X.assign(data_dir, sid, exp), []
    if arm["caveman"] and not st.get("cav"):
        st["cav"] = True
        out.append(X.CAVEMAN)
    if arm["reminders"] and event.startswith("PostToolUse") and st.get("n", 0) and st["n"] % exp["every"] == 0:
        out.append(X.reminder())
    return out


def run(d: dict, cfg: dict, data_dir, pricing=None, exp: dict | None = None) -> dict | None:
    """Return the full hook stdout object for payload d (event from hook_event_name; Codex default PostToolUse)."""
    event = d.get("hook_event_name") or "PostToolUse"
    sid = "".join(c for c in str(d.get("session_id", "x")) if c.isalnum() or c in "-_")[:80]
    sfile = Path(data_dir) / "guard" / "session" / f"{sid}.json"
    st = G._load(sfile, {})
    ctx: list[str] = []
    out: dict | None = None
    if event in ("PostToolUse", "PostToolUseFailure"):
        ctx = post_tool(d, cfg, st, event, pricing)
    elif event == "UserPromptSubmit":
        st["unproven"] = False
        if cfg.get("correction") != "off" and CORRECTION.search(str(d.get("prompt") or "")[:400]):
            ctx = ["Correction: restate the ask in one line, say what changes, re-plan before editing."]
    elif event == "PreCompact":
        if cfg.get("handoff") != "off":
            hp = Path(data_dir) / "handoff" / f"{sid}.md"
            hp.parent.mkdir(parents=True, exist_ok=True)
            hp.write_text(handoff_md(sid, st))
    elif event == "SessionStart":
        hp = Path(data_dir) / "handoff" / f"{sid}.md"
        if cfg.get("handoff") != "off" and d.get("source") == "compact" and hp.is_file():
            ctx = ["Read this handoff, not whole sources; re-read only files you will edit, narrowly.\n"
                   + hp.read_text()[:4000]]
    elif event == "Stop":
        mode = cfg.get("done_proof")
        if mode != "off" and not d.get("stop_hook_active") and st.get("unproven"):
            text = d.get("last_assistant_message") or last_assistant_text(d.get("transcript_path"))
            if DONE.search(str(text)):
                msg = "Show proof: run the check and paste its output."
                st["unproven"] = False  # block once per edit streak
                G._save(sfile, st)
                if mode in ("deny", "ask"):
                    return {"decision": "block", "reason": msg}
                return {"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": msg}}
    if exp and exp.get("enabled") and event in ("PostToolUse", "PostToolUseFailure", "UserPromptSubmit", "SessionStart"):
        ctx += _experiment_ctx(d, exp, st, data_dir, sid, event)
    G._save(sfile, st)
    if ctx:
        name = event if event in ("PostToolUseFailure", "UserPromptSubmit", "SessionStart") else "PostToolUse"
        out = {"hookSpecificOutput": {"hookEventName": name, "additionalContext": " ".join(ctx)}}
    return out


def main() -> int:
    """Hook entry (stdin = hook JSON). Always exits 0; any error is logged to <data_dir>/guard/errors.log."""
    config = None
    try:
        from cc_retrospect.config import load_config
        config = load_config()
        cfg = G.settings(config)
        if cfg.get("enabled"):
            out = run(json.load(sys.stdin), cfg, config.data_dir, config.pricing, X.settings(config))
            if out:
                print(json.dumps(out))
    except Exception as e:  # noqa: BLE001 - a hook must never break the host tool
        if config is not None:
            G._log_err(Path(config.data_dir) / "guard", "posthook", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
