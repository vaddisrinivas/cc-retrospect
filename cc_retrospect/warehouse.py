"""Local SQLite warehouse of tool calls, built from Claude Code and Codex transcripts.

Privacy contract: only hashes (per-install random salt), counts, an allow-listed command `shape`,
relative seconds and an ISO week are stored. No raw commands, arguments, paths, messages or project names.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from cc_retrospect.readonly import is_readonly_cmds
from cc_retrospect.parsers import (
    ForkReplay, analyze_codex_session, analyze_session, codex_session_key, iter_codex_sessions, iter_jsonl,
    iter_project_sessions,
)

SCHEMA_VERSION = 6  # 2: parent_hash, replay skipped; 3: Codex session key for .zst; 4: msgs dedupe, unpriced_tokens; 5: is_readonly; 6: rtk subcommand in shape, is_rtk
DDL = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE files(path_hash TEXT PRIMARY KEY, mtime_ns INTEGER, size INTEGER, session_id_hash TEXT);
CREATE TABLE sessions(session_id_hash TEXT PRIMARY KEY, agent TEXT, model TEXT, n_calls INTEGER,
  cost_usd REAL, started_week TEXT, is_subagent INTEGER, parent_hash TEXT, unpriced_tokens INTEGER,
  total_tokens INTEGER);
CREATE TABLE msgs(msg_hash TEXT PRIMARY KEY, session_id_hash TEXT);
CREATE INDEX msgs_session ON msgs(session_id_hash);
CREATE TABLE calls(session_id_hash TEXT, seq INTEGER, agent TEXT, tool TEXT, shape TEXT, is_poll INTEGER,
  is_read INTEGER, read_path_hash TEXT, is_reread INTEGER, is_dump INTEGER, failed INTEGER,
  out_tokens_est INTEGER, ctx_tokens INTEGER, t_rel_s INTEGER, is_subagent INTEGER, sig TEXT,
  is_readonly INTEGER, is_rtk INTEGER);
CREATE INDEX calls_session ON calls(session_id_hash, seq);
"""

# --- hashing -----------------------------------------------------------------

def hasher(data_dir: Path):
    """H(kind, value) -> 16 hex chars, sha256 over a per-install salt (<data_dir>/salt, 0600, never exported)."""
    p = Path(data_dir) / "salt"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    salt = p.read_text().strip()
    return lambda kind, value: hashlib.sha256(f"{salt}\0{kind}\0{value}".encode()).hexdigest()[:16]


# --- shape (allow-list redaction) ----------------------------------------------

_FLAG = re.compile(r"^-{1,2}[A-Za-z][\w-]{0,24}$")
_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
_CMDS = frozenset(
    "adb awk bash bat bun cargo cat cd chmod cp curl cut date diff docker du echo env fd file find gh git go "
    "gradle grep head jq kill ln ls make mkdir mv node nl npm npx open pgrep pip pnpm ps pwd python python3 "
    "rg rm rsync rtk ruff sed security sh sleep sort ssh stat tail tar tee test touch tree uv wc which xargs yarn zsh"
    .split())


def shape_of(cmd: str | None) -> str:
    """Command skeleton: known command basename + bare flags; every other token (or any quoted, escaped,
    $-expanded or heredoc content) becomes <A>. Segments split on | & ; and newline are joined by ' | '."""
    if not cmd:
        return ""
    body, *rest = cmd.split("<<", 1)
    segs: list[list[tuple[str, bool]]] = [[]]
    tok: list[str] = []
    taint, q, i = False, "", 0

    def end_tok() -> None:
        nonlocal tok, taint
        if tok or taint:
            segs[-1].append(("".join(tok), taint))
        tok, taint = [], False

    while i < len(body):
        c = body[i]
        if q:
            if c == "\\" and q == '"':
                i += 1
            elif c == q:
                q = ""
        elif c in "'\"`":
            q, taint = c, True
        elif c == "\\":
            taint, i = True, i + 1
        elif c == "$":
            taint = True
        elif c.isspace() and c != "\n":
            end_tok()
        elif c in "|&;\n()":
            end_tok()
            if segs[-1]:
                segs.append([])
        else:
            tok.append(c)
        i += 1
    end_tok()
    out = []
    for seg in segs[:6]:
        while seg and not seg[0][1] and _ASSIGN.match(seg[0][0]):
            seg = seg[1:]
        if not seg:
            continue
        names = []
        for n, (t, tainted) in enumerate(seg[:16]):
            if n == 0:
                base = t.rsplit("/", 1)[-1]
                names.append(base if not tainted and base in _CMDS else "<A>")
            elif names[0] == "rtk" and not tainted and (n == 1 and (t in _CMDS or t == "proxy") or n == 2 and t in _CMDS and names[1] == "proxy"):
                names.append(t)  # rtk wraps a known command: keep which one (allow-list only)
            else:
                names.append(t if not tainted and _FLAG.match(t) else "<A>")
        out.append(" ".join(a for j, a in enumerate(names) if not (a == "<A>" and j and names[j - 1] == "<A>")))
    shape = " | ".join(out) + (" <A>" if rest else "")
    return shape[:200]


# --- classification (runs on raw text in memory only) ---------------------------

RX_SLEEP = re.compile(r"(?:^|[;&|(\s])sleep\s+\d")
RX_OTHER = re.compile(
    r"^\s*(?:ssh|scp|rsync|adb|sftp)\b|\btailscale\b|\bgit\s+(?:-C\s+\S+\s+)?(?:push|pull|fetch|clone|remote)\b|\bgh\s+\w+"
    r"|\b(?:pytest|vitest|jest|mocha|cargo test|go test|tsc|eslint|ruff|mypy|xcodebuild|gradlew?)\b"
    r"|\b(?:npm|pnpm|yarn|make|just)\s+(?:run\s+)?(?:test|lint|typecheck|build)\b")
RX_READ = re.compile(
    r"^\s*(?:cd\s+\S+\s*(?:&&|;)\s*)?(?:cat|head|tail|nl|bat|less|ls|rg|grep|fd|find|tree|wc|stat|file|pwd|which|echo|printf"
    r"|sed\s+-n|awk|jq|git\s+(?:-C\s+\S+\s+)?(?:status|diff|log|show|branch|rev-parse|ls-files|blame))\b")
RX_RTK = re.compile(r"^\s*rtk\s+(?:proxy\s+)?")
RX_CD = re.compile(r"^\s*cd\s+\S+\s*(?:&&|;)\s*")
RX_JSSTR = re.compile(r'"((?:[^"\\\n]|\\.)*)"')
RX_CMDLIKE = re.compile(r"^\s*(?:rtk\s+(?:proxy\s+)?)?(?:cd\s+\S+\s*(?:&&|;)\s*)?[A-Za-z][\w.+-]*\s")
RX_RANGE = re.compile(r"(\d+),(\d+)p")
_TOOLRE = re.compile(r"^[A-Za-z][\w.]{0,28}$")


def exec_cmds(raw: str) -> list[str]:
    """Command strings inside a Codex `exec` JS cell (tools.exec_command({cmd: "..."}) and helpers)."""
    out = []
    for m in RX_JSSTR.finditer(raw or ""):
        try:
            lit = json.loads('"' + m.group(1) + '"')
        except ValueError:
            continue
        if " " in lit.strip() and RX_CMDLIKE.match(lit) and not lit.startswith(("/", ".", "~")):
            out.append(lit)
    return out


def _kind(cmd: str) -> str:
    c = RX_RTK.sub("", cmd or "")
    if RX_SLEEP.search(c):
        return "poll"
    if RX_OTHER.search(c):
        return "other"
    return "read" if RX_READ.match(c) else "other"


def _read_target(cmd: str) -> tuple[str | None, bool]:
    """(file read, whole-file dump?) for cat/head/tail/nl/bat/less/sed -n 'A,Bp'."""
    c = RX_CD.sub("", RX_RTK.sub("", cmd))
    c = re.split(r"\s*(?:\|\||\||&&|;|>|<)", c, maxsplit=1)[0]
    try:
        t = shlex.split(c)
    except ValueError:
        t = c.split()
    if not t:
        return None, False
    name, args = t[0].rsplit("/", 1)[-1], [a for a in t[1:] if not a.startswith("-")]
    if name == "sed" and len(args) >= 2:
        m = RX_RANGE.fullmatch(args[0])
        return args[-1], bool(m and int(m.group(1)) <= 1 and int(m.group(2)) >= 200)
    if name in ("cat", "nl", "bat", "less") and args:
        return args[-1], True
    if name in ("head", "tail") and args:
        return args[-1], False
    return None, False


class _Rows:
    """Accumulates call rows for one transcript; hashes paths/signatures, tracks re-reads."""

    def __init__(self, H, agent: str, sub: bool) -> None:
        self.H, self.agent, self.sub = H, agent, sub
        self.rows: list[dict] = []
        self.t0: float | None = None
        self.read: set[str] = set()

    def tick(self, ts: float | None) -> None:
        if ts and self.t0 is None:
            self.t0 = ts

    def add(self, tool: str, shape: str, sig_src: str, ts: float | None, ctx: int | None, *, poll=False,
            read=False, path: str | None = None, dump=False, sub: bool | None = None, ro=False, rtk=False) -> dict:
        ph = self.H("path", path) if path else None
        row = dict(seq=len(self.rows), tool=tool if _TOOLRE.match(tool) else "other", shape=shape, is_poll=int(poll),
                   is_read=int(read), read_path_hash=ph, is_reread=int(bool(read and ph and ph in self.read)),
                   is_dump=int(dump), failed=0, out_tokens_est=0, ctx_tokens=ctx,
                   t_rel_s=int(ts - self.t0) if ts and self.t0 else None,
                   is_subagent=int(self.sub if sub is None else sub), sig=self.H("sig", f"{tool}\0{sig_src}"),
                   is_readonly=int(ro), is_rtk=int(rtk))
        if read and ph:
            self.read.add(ph)
        self.rows.append(row)
        return row

    def edited(self, path: str | None) -> None:
        if path:
            self.read.discard(self.H("path", path))

    def shell(self, tool: str, cmds: list[str], sig_src: str, ts, ctx, **kw) -> dict:
        kinds = [_kind(c) for c in cmds]
        poll = "poll" in kinds
        read = bool(cmds) and all(k == "read" for k in kinds)
        pick = next((c for c, k in zip(cmds, kinds) if k == ("read" if read else "other")), cmds[0] if cmds else None)
        path, dump = _read_target(pick) if read and pick else (None, False)
        return self.add(tool, shape_of(pick), sig_src, ts, ctx, poll=poll, read=read, path=path, dump=dump,
                        ro=is_readonly_cmds(cmds), rtk=bool(pick and RX_RTK.match(pick)), **kw)


def _ts(s) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _week(t0: float | None) -> str:
    return datetime.fromtimestamp(t0, timezone.utc).strftime("%G-W%V") if t0 else ""


def _text(body) -> str:
    if isinstance(body, str):
        return body
    if isinstance(body, list):
        return "".join(x.get("text", "") for x in body if isinstance(x, dict))
    return ""


# --- parsers ---------------------------------------------------------------------

_CLAUDE_POLL = {"BashOutput", "TaskOutput", "KillShell", "TaskStop"}
_CLAUDE_EDIT = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def parse_claude(path: Path, H) -> tuple[_Rows, str]:
    sub = "subagents" in path.parts
    r, models, pend = _Rows(H, "claude", sub), Counter(), {}
    for e in iter_jsonl(path):
        ts = _ts(e.get("timestamp"))
        r.tick(ts)
        msg = e.get("message")
        if not isinstance(msg, dict) or not isinstance(msg.get("content"), list):
            continue
        c = msg["content"]
        if e.get("type") == "assistant":
            m = msg.get("model") or ""
            if m and not m.startswith("<"):
                models[m] += 1
            u = msg.get("usage") or {}
            ctx = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            for b in c:
                if not (isinstance(b, dict) and b.get("type") == "tool_use"):
                    continue
                name = b.get("name", "")
                inp: dict = b["input"] if isinstance(b.get("input"), dict) else {}
                tool = "mcp" if name.startswith("mcp__") else name
                side = bool(e.get("isSidechain")) or sub
                sig = json.dumps(inp, sort_keys=True, default=str)
                fp = inp.get("file_path") or inp.get("notebook_path")
                if name == "Bash":
                    row = r.shell(tool, [str(inp.get("command") or "")], sig, ts, ctx, sub=side)
                elif name == "Read":
                    row = r.add(tool, "Read", sig, ts, ctx, read=True, path=fp, dump=not (inp.get("offset") or inp.get("limit")), sub=side, ro=True)
                elif name in ("Grep", "Glob", "LS"):
                    row = r.add(tool, name, sig, ts, ctx, read=True, sub=side, ro=True)
                else:
                    row = r.add(tool, tool if tool == "mcp" else name, sig, ts, ctx, poll=name in _CLAUDE_POLL, sub=side)
                    if name in _CLAUDE_EDIT:
                        r.edited(fp)
                pend[b.get("id")] = row
        elif e.get("type") == "user":
            for b in c:
                row = pend.get(b.get("tool_use_id")) if isinstance(b, dict) and b.get("type") == "tool_result" else None
                if row is not None:
                    row["failed"] = int(bool(b.get("is_error")))
                    row["out_tokens_est"] = len(_text(b.get("content"))) // 4
    return r, (models.most_common(1)[0][0] if models else "unknown")


_CODEX_SHELL = {"exec_command", "shell", "shell_command", "local_shell"}


def parse_codex(path: Path, H) -> tuple[_Rows, str, bool, str]:
    r, model, ctx, pend, sub, parent = _Rows(H, "codex", False), "unknown", None, {}, False, ""
    fork = ForkReplay()
    for idx, e in enumerate(iter_jsonl(path)):
        ts, pl = _ts(e.get("timestamp")), e.get("payload")
        fork.tick(e.get("timestamp") or "")
        r.tick(ts)
        if not isinstance(pl, dict):
            continue
        t, pt = e.get("type"), pl.get("type")
        if t == "session_meta":
            src = pl.get("source")
            r.sub = sub = isinstance(src, dict)
            spawn = ((src.get("subagent") or {}).get("thread_spawn") or {}) if isinstance(src, dict) else {}
            parent = str(pl.get("parent_thread_id") or spawn.get("parent_thread_id") or "")
            fork.meta(pl, e.get("timestamp") or "")
        elif t == "turn_context":
            model = str(pl.get("model") or model)
        elif t == "event_msg" and pt == "token_count":
            info = pl.get("info")
            last = info.get("last_token_usage") if isinstance(info, dict) else None
            if isinstance(last, dict) and last.get("input_tokens"):
                ctx = int(last["input_tokens"])
        elif fork.replaying(idx) and t in ("event_msg", "response_item") and pt != "token_count":
            continue
        elif t == "event_msg" and pt == "exec_command_end":
            row = pend.get(str(pl.get("call_id")))
            if row is not None and pl.get("exit_code") not in (0, None):
                row["failed"] = 1
        elif t != "response_item":
            continue
        elif pt in ("function_call", "custom_tool_call", "local_shell_call"):
            name = str(pl.get("name") or ("local_shell" if pt == "local_shell_call" else "unknown"))
            raw = pl.get("input") if pt == "custom_tool_call" else pl.get("arguments", pl.get("action"))
            if pt == "function_call" and isinstance(raw, str):
                try:
                    raw = json.loads(raw)
                except ValueError:
                    raw = {}
            sig = raw if isinstance(raw, str) else json.dumps(raw, sort_keys=True, default=str)
            if name == "exec" and isinstance(raw, str):
                row = r.shell("exec", exec_cmds(raw), sig, ts, ctx)
            elif name in _CODEX_SHELL and isinstance(raw, dict):
                cmd = raw.get("cmd") or raw.get("command")
                row = r.shell(name, [" ".join(map(str, cmd)) if isinstance(cmd, list) else str(cmd or "")], sig, ts, ctx)
            elif name == "write_stdin" and isinstance(raw, dict):
                row = r.add(name, "write_stdin <EMPTY>" if not raw.get("chars") else "write_stdin <CHARS>", sig, ts, ctx, poll=not raw.get("chars"))
            else:
                row = r.add(name, name, sig, ts, ctx, poll=name in ("wait", "wait_agent"))
                if name == "apply_patch":
                    for p in re.findall(r"\*\*\* (?:Update|Add) File: (.+)", sig):
                        r.edited(p.strip())
            pend[str(pl.get("call_id"))] = row
        elif pt in ("function_call_output", "custom_tool_call_output"):
            row = pend.get(str(pl.get("call_id")))
            if row is not None:
                txt = _text(pl.get("output"))
                m = re.search(r"Process exited with code (\d+)", txt)
                row["failed"] |= int(bool(m and m.group(1) != "0") or txt.startswith(("Script failed", "aborted"))
                                     or bool(re.match(r"Exit code: [1-9]", txt)))
                row["out_tokens_est"] = len(txt) // 4
    return r, model, sub, parent


# --- build -----------------------------------------------------------------------

_CALL_COLS = ("seq", "tool", "shape", "is_poll", "is_read", "read_path_hash", "is_reread", "is_dump", "failed",
              "out_tokens_est", "ctx_tokens", "t_rel_s", "is_subagent", "sig", "is_readonly", "is_rtk")


def _store(con, H, agent: str, sid: str, r: _Rows, model: str, cost: float, sub: bool, parent: str = "",
           unpriced: int = 0, total_tokens: int = 0) -> str:
    sh = H("session", sid)
    con.execute("DELETE FROM calls WHERE session_id_hash=?", (sh,))
    con.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?,?,?,?,?,?,?)",
                (sh, agent, model, len(r.rows), round(cost, 6), _week(r.t0), int(sub), H("session", parent) if parent else None, int(unpriced), int(total_tokens)))
    con.executemany(f"INSERT INTO calls VALUES({','.join('?' * (len(_CALL_COLS) + 2))})",
                    [(sh, row["seq"], agent, *[row[k] for k in _CALL_COLS[1:]]) for row in r.rows])
    return sh


def _tokens(s) -> int:
    return sum(getattr(s, f, 0) or 0 for f in ("total_input_tokens", "total_output_tokens",
                                               "total_cache_creation_tokens", "total_cache_read_tokens"))


def _claimer(con, H, sh: str):
    """Global dedupe of Claude usage by message id: the first transcript to claim an id counts it."""
    con.execute("DELETE FROM msgs WHERE session_id_hash=?", (sh,))

    def claim(mid: str) -> bool:
        h = H("msg", mid)
        con.execute("INSERT OR IGNORE INTO msgs VALUES(?,?)", (h, sh))
        return con.execute("SELECT session_id_hash FROM msgs WHERE msg_hash=?", (h,)).fetchone()[0] == sh
    return claim


def build(config) -> dict:
    """Create or refresh <data_dir>/warehouse.sqlite (incremental by file mtime+size; atomic replace)."""
    data_dir = Path(config.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    H, db = hasher(data_dir), data_dir / "warehouse.sqlite"
    tmp = db.with_name("warehouse.sqlite.tmp")
    tmp.unlink(missing_ok=True)
    if db.exists():
        shutil.copy2(db, tmp)
    else:
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))  # never world-readable, even mid-build
    os.chmod(tmp, 0o600)
    con = sqlite3.connect(tmp)
    try:
        ver = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    except sqlite3.OperationalError:
        ver = None
    if not ver or ver[0] != str(SCHEMA_VERSION):
        con.close()
        tmp.unlink(missing_ok=True)
        os.close(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        con = sqlite3.connect(tmp)
        con.executescript(DDL)
        con.execute("INSERT INTO meta VALUES('schema_version',?)", (str(SCHEMA_VERSION),))
    known = {row[0]: row[1:] for row in con.execute("SELECT path_hash, mtime_ns, size, session_id_hash FROM files")}
    sources = [("claude", p) for _, p in iter_project_sessions(Path(config.claude_dir))]
    sources += [("codex", p) for p in iter_codex_sessions(Path(config.codex_sessions_dir))]
    parsed = 0
    for agent, p in sources:
        st = p.stat()
        fh = H("file", str(p))
        if known.get(fh, (None, None))[:2] == (st.st_mtime_ns, st.st_size):
            continue
        if agent == "claude":
            r, model = parse_claude(p, H)
            sid, sub = p.stem, "subagents" in p.parts
            s = analyze_session(p, "", config, claim=_claimer(con, H, H("session", sid)))
            parent = p.parent.parent.name if p.parent.name == "subagents" else ""
        else:
            r, model, sub, parent = parse_codex(p, H)
            s, sid = analyze_codex_session(p, config), codex_session_key(p)
        sh = _store(con, H, agent, sid, r, model, getattr(s, "total_cost", 0.0) or 0.0, sub, parent,
                    getattr(s, "unpriced_tokens", 0) or 0, _tokens(s))
        con.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?)", (fh, st.st_mtime_ns, st.st_size, sh))
        parsed += 1
    con.commit()
    out = {"files": len(sources), "parsed": parsed,
           "sessions": con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
           "calls": con.execute("SELECT COUNT(*) FROM calls").fetchone()[0], "path": str(db)}
    con.close()
    os.chmod(tmp, 0o600)
    os.replace(tmp, db)
    return out
