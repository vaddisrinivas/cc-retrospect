"""Deterministic SYNTHETIC sessions for report tests. No real data."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from cc_retrospect.models import SessionSummary, ToolCall

STEP = 360  # seconds between calls: under the 600s cap, so gaps are exact
OUT = "x" * 400_000  # fixed-length output snippet (100k est tokens per call)


def _calls(spec: list[tuple[str, dict]], start: datetime) -> list[ToolCall]:
    return [
        ToolCall(name=n, input_summary=json.dumps(i), output_snippet=OUT, ts=(start + timedelta(seconds=STEP * k)).isoformat())
        for k, (n, i) in enumerate(spec)
    ]


def _sh(c: str) -> tuple[str, dict]:
    return "Bash", {"command": c}


def claude_spec() -> list[tuple[str, dict]]:
    return (
        [_sh("sleep 5")] * 3
        + [_sh("git status")] * 4
        + [_sh("sed -n '1,200p' a.txt")] * 2
        + [_sh("cat b.txt")]
        + [_sh("rm -rf build")]
        + [_sh("python3 - <<EOF\nprint(1)\nEOF")] * 2
        + [("Read", {"file_path": "a.txt"})] * 2  # last call: gap 0, no finding
    )


def codex_spec() -> list[tuple[str, dict]]:
    return (
        [("exec_command", {"cmd": "cd /w && git status"})] * 2
        + [("write_stdin", {"chars": ""})] * 5
        + [("update_plan", {"plan": []})]
        + [("exec_command", {"cmd": "git -C /w diff"})] * 2
        + [("exec_command", {"cmd": "ls"})]  # last call
    )


def make_sessions() -> list[SessionSummary]:
    t0 = datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 1, 11, 9, 0, tzinfo=timezone.utc)
    claude = SessionSummary(
        session_id="synth-claude", project="proj-a", start_ts=t0.isoformat(), model_breakdown={"claude-opus-5-5": 1.0},
        total_input_tokens=1_000_000, total_output_tokens=200_000, total_cache_creation_tokens=300_000,
        total_cache_read_tokens=5_000_000, total_cost=12.5,
        tool_calls=_calls(claude_spec(), t0), webfetch_domains={"github.com": 3, "example.org": 1}, tool_chains=[("Bash", 6), ("Read", 2)],
    )
    codex = SessionSummary(
        session_id="synth-codex", project="proj-b", start_ts=t1.isoformat(), model_breakdown={"synthetic-unpriced": 1.0},
        total_input_tokens=400_000, total_output_tokens=100_000, total_cache_read_tokens=2_000_000, total_cost=0.0, unpriced_tokens=500_000,
        tool_calls=_calls(codex_spec(), t1),
    )
    if "harness" in SessionSummary.model_fields:
        codex.harness = "codex"
    else:  # model predates the harness field: attach it so getattr(s, "harness") works
        object.__setattr__(codex, "harness", "codex")
    return [claude, codex]


if __name__ == "__main__":
    print(json.dumps([s.model_dump() for s in make_sessions()], indent=2))
