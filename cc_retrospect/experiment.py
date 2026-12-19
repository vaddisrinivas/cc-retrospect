"""Opt-in A/B arms (EXPERIMENT__ENABLED, default off). Each session is assigned reminders/caveman/rtk on or off once,
recorded as one line in <data_dir>/experiments.jsonl: {"v":1,"session_id","ts","arm":{"reminders","caveman","rtk"}}."""
from __future__ import annotations

import json
import os
import random
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

ARMS = ("reminders", "caveman", "rtk")
RULES_FILE = Path(__file__).parent / "data" / "subagent_rules.md"
CAVEMAN = "Reply tersely: short bullets, no filler, keep code/paths exact."
RTK_OK = {"ls", "find", "rg", "grep", "git", "cat"}
RTK_BAD = re.compile(r"[|><&;`\n]|\$\(")


def settings(config) -> dict:
    raw = getattr(config, "experiment", None)
    e: dict = {}
    if isinstance(raw, dict):
        e = raw
    elif raw is not None:
        e = raw.model_dump()
    arms = e.get("arms", "reminders,caveman,rtk")
    arms = [a.strip() for a in arms.split(",")] if isinstance(arms, str) else list(arms)
    return {"enabled": bool(e.get("enabled", False)), "arms": arms, "every": int(e.get("reminder_every", 30) or 30)}


def assign(data_dir, sid: str, exp: dict) -> dict[str, bool]:
    """Arms for this session; first call appends the record, later calls read it back (never a duplicate)."""
    path = Path(data_dir) / "experiments.jsonl"
    try:
        for line in path.read_text().splitlines():
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("session_id") == sid:
                return o["arm"]
    except OSError:
        pass
    rng = random.Random(sid)  # str seed hashes via sha512: stable across processes, unlike hash()
    arm = {a: (rng.random() < 0.5 if a in exp["arms"] else False) for a in ARMS}
    rec = {"v": 1, "session_id": sid, "ts": datetime.now(timezone.utc).isoformat(), "arm": arm}
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(rec) + "\n").encode())  # one O_APPEND write: atomic for short lines
    finally:
        os.close(fd)
    return arm


def rtk_rewrite(d: dict) -> dict | None:
    """updatedInput for a plain shell call whose first word is in RTK_OK; None otherwise."""
    ti = d.get("tool_input")
    if not isinstance(ti, dict) or not isinstance(ti.get("command"), str) or not shutil.which("rtk"):
        return None
    c = ti["command"].strip()
    if not c or RTK_BAD.search(c) or c.split()[0] not in RTK_OK:
        return None
    return {**ti, "command": f"rtk {c}"}


def reminder() -> str:
    try:
        return RULES_FILE.read_text().strip()
    except OSError:
        return ""
