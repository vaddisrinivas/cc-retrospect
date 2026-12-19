"""One definition of "read-only call", shared by the live batch hint (posthook.py) and the warehouse (is_readonly).

A shell command is read-only when every segment (split on ; && || | and newlines, outside quotes) starts with a
known reader and nothing writes: no output redirect (2>/dev/null and 2>&1 are fine), no tee, no `sed -i`, no
`find -delete/-exec`. Claude's Read/Grep/Glob/LS tools are read-only by name.
"""
from __future__ import annotations

import re

TOOLS = {"Read", "Grep", "Glob", "LS"}
WORDS = {"rg", "grep", "ls", "cat", "head", "tail", "wc", "find", "stat", "file", "tree", "fd", "nl"}
GIT = {"log", "show", "diff", "status"}
RX_SAFE_REDIR = re.compile(r"\d?>\s*/dev/null|\d>&\d|&>\s*/dev/null")
RX_RTK = re.compile(r"^\s*rtk\s+(?:proxy\s+)?")


def _segments(cmd: str) -> list[str]:
    """Split on ; && || | newline outside single/double quotes."""
    segs, cur, q, i = [], [], "", 0
    while i < len(cmd):
        ch = cmd[i]
        if q:
            if ch == "\\" and q == '"' and i + 1 < len(cmd):
                cur.append(ch + cmd[i + 1])
                i += 2
                continue
            if ch == q:
                q = ""
        elif ch in "'\"":
            q = ch
        elif ch in ";|&\n" and not (ch == "&" and (cmd[i - 1:i] == ">" or cmd[i + 1:i + 2] == ">")):
            segs.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    segs.append("".join(cur))
    return [s.strip() for s in segs if s.strip()]


def _unquoted(s: str) -> str:
    return re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", "''", s)


def is_readonly_cmd(cmd: str | None) -> bool:
    cmd = RX_RTK.sub("", cmd or "").strip()
    if not cmd:
        return False
    plain = RX_SAFE_REDIR.sub("", _unquoted(cmd))
    if ">" in plain or re.search(r"\btee\b", plain):
        return False
    segs = _segments(cmd)
    for seg in segs:
        words = _unquoted(RX_SAFE_REDIR.sub("", seg)).split()
        if not words:
            return False
        w = words[0].rsplit("/", 1)[-1]
        if w == "git":
            rest = [x for x in words[1:] if x != "--no-pager"]
            if rest[:1] == ["-C"]:
                rest = rest[2:]
            if not rest or rest[0] not in GIT:
                return False
        elif w == "sed":
            if "-n" not in words[1:2] or any(re.match(r"-\w*i", x) or x.startswith("--in-place") for x in words[1:]):
                return False
        elif w not in WORDS:
            return False
        elif w == "find" and any(x in ("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint") for x in words):
            return False
    return bool(segs)


def is_readonly_cmds(cmds: list[str]) -> bool:
    """True when there is at least one command and all are read-only (a Codex exec cell can hold several)."""
    return bool(cmds) and all(is_readonly_cmd(c) for c in cmds)
