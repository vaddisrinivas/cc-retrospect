#!/usr/bin/env python3
"""cc-retrospect unified dispatcher.

Usage:
  Hooks (receive JSON on stdin):
    python3 dispatch.py stop_hook
    python3 dispatch.py session_start_hook
    python3 dispatch.py pre_tool_use
    python3 dispatch.py post_tool_use
    python3 dispatch.py pre_compact
    python3 dispatch.py post_compact
    python3 dispatch.py user_prompt

  Commands (no stdin, optional flags):
    python3 dispatch.py cost [--help] [--json] [--project NAME] [--days N] [--verbose]
    python3 dispatch.py reset
    python3 dispatch.py config [--json]
    python3 dispatch.py trends --backfill
    python3 dispatch.py status
    python3 dispatch.py report [--harness H] [--days N] [--ui NAME] [--no-serve] [--open] [--notify] [--markdown]
    python3 dispatch.py apply <id> | undo <id>
    python3 dispatch.py schedule [print|install --yes]
    python3 dispatch.py parity [--write] [--source P] [--target P]
    echo '{...}' | python3 dispatch.py guard      # opt-in PreToolUse guard
    python3 dispatch.py warehouse | findings [--json]
    python3 dispatch.py doctor
    python3 dispatch.py weekly
    python3 dispatch.py [--help] [--version]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if os.environ.get("CC_NOTIFY_NESTED") and len(sys.argv) > 1 and sys.argv[1].endswith(("_hook", "_tool_use", "user_prompt", "_compact")):
    sys.exit(0)  # inside our own `claude -p` notification call: stay silent

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from cc_retrospect.core import (
    run_cost, run_habits, run_health, run_tips,
    run_compare, run_waste, run_hints,
    run_savings, run_model_efficiency, run_digest, run_weekly,
    run_status, run_doctor, run_export, run_trends, run_learn,
    run_reset, run_config, run_uninstall, run_all, run_dashboard, run_chains, run_toolcalls,
    run_stop_hook, run_session_start_hook,
    run_pre_tool_use, run_post_tool_use,
    run_pre_compact, run_post_compact, run_user_prompt,
)
from cc_retrospect.commands import (
    run_handsfree_report, run_apply, run_undo, run_schedule, run_parity, run_guard,
    run_warehouse, run_findings,
)

_DISPATCH = {
    # Hooks (read stdin)
    "stop_hook": run_stop_hook,
    "session_start_hook": run_session_start_hook,
    "pre_tool_use": run_pre_tool_use,
    "post_tool_use": run_post_tool_use,
    "pre_compact": run_pre_compact,
    "post_compact": run_post_compact,
    "user_prompt": run_user_prompt,
    # Commands (no stdin)
    "cost": run_cost,
    "habits": run_habits,
    "health": run_health,
    "tips": run_tips,
    "report": run_handsfree_report,
    "compare": run_compare,
    "waste": run_waste,
    "hints": run_hints,
    "savings": run_savings,
    "model": run_model_efficiency,
    "digest": run_digest,
    "weekly": run_weekly,
    "status": run_status,
    "doctor": run_doctor,
    "export": run_export,
    "trends": run_trends,
    "learn": run_learn,
    "reset": run_reset,
    "config": run_config,
    "uninstall": run_uninstall,
    "all": run_all,
    "dashboard": run_dashboard,
    "chains": run_chains,
    "toolcalls": run_toolcalls,
    "apply": run_apply,
    "undo": run_undo,
    "schedule": run_schedule,
    "parity": run_parity,
    "guard": run_guard,
    "warehouse": run_warehouse,
    "findings": run_findings,
}

_HOOKS = {"stop_hook", "session_start_hook", "pre_tool_use", "post_tool_use", "pre_compact", "post_compact", "user_prompt", "guard"}


def _read_payload() -> dict:
    try:
        raw = sys.stdin.read().strip()
    except (OSError, ValueError):
        return {}
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


_HARNESSES = ("claude", "codex", "all")
_UIS = ("inbox", "editorial", "command", "cards", "classic")
_BOOL = {"--json": "json", "--backfill": "backfill", "--verbose": "verbose", "--errors": "errors_only",
         "--no-serve": "no_serve", "--notify": "notify", "--markdown": "markdown", "--write": "write",
         "--yes": "yes", "--open": "open"}
_VALUE = ("--project", "--days", "--exclude", "--tool", "--harness", "--source", "--target", "--ui", "--port")
FLAGS_HELP = (
    "Flags: --help, --json, --project NAME, --days N, --verbose, --exclude PATTERN, --backfill (trends), "
    "--tool NAME and --errors (toolcalls), report: --harness claude|codex|all --ui inbox|editorial|command|cards|classic "
    "--no-serve --open --notify --markdown, parity: --source P --target P --write, schedule install: --yes"
)


class FlagError(ValueError):
    pass


def _parse_cli_flags(args: list[str] | None = None) -> dict:
    """Parse flags from argv (after the command). Raises FlagError on unknown flags or bad values."""
    payload: dict = {}
    args = sys.argv[2:] if args is None else args
    i = 0
    while i < len(args):
        a = args[i]
        if a in _BOOL:
            payload[_BOOL[a]] = True
            if a == "--verbose":
                os.environ["CC_RETROSPECT_LOG_LEVEL"] = "DEBUG"
        elif a in _VALUE:
            if i + 1 >= len(args):
                raise FlagError(f"{a} needs a value")
            v = args[i + 1]
            i += 1
            if a == "--days":
                if not v.isdigit() or int(v) < 1:
                    raise FlagError(f"--days needs a positive integer, got {v!r}")
                payload["days"] = int(v)
            elif a == "--port":
                if not v.isdigit() or int(v) > 65535:
                    raise FlagError(f"--port needs 0-65535, got {v!r}")
                payload["port"] = int(v)
            elif a == "--harness" and v not in _HARNESSES:
                raise FlagError(f"--harness must be one of {'|'.join(_HARNESSES)}, got {v!r}")
            elif a == "--ui" and v not in _UIS:
                raise FlagError(f"--ui must be one of {'|'.join(_UIS)}, got {v!r}")
            else:
                payload[a[2:]] = v
        elif a.startswith("--"):
            raise FlagError(f"unknown flag {a}")
        else:
            payload.setdefault("args", []).append(a)
        i += 1
    return payload


def _command_help(cmd: str) -> str:
    doc = (_DISPATCH[cmd].__doc__ or "").strip().splitlines()
    return f"Usage: dispatch.py {cmd} [flags]\n{doc[0] if doc else ''}\n{FLAGS_HELP}"


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in ("--help", "-h"):
        print(f"Usage: dispatch.py <{'|'.join(sorted(_DISPATCH))}>")
        print(FLAGS_HELP)
        return 0 if len(sys.argv) >= 2 else 1

    cmd = sys.argv[1]

    if cmd == "--version":
        from cc_retrospect import __version__
        print(f"cc-retrospect {__version__}")
        return 0

    if cmd not in _DISPATCH:
        print(f"Usage: dispatch.py <{'|'.join(sorted(_DISPATCH))}>" , file=sys.stderr)
        return 1

    if any(a in ("--help", "-h") for a in sys.argv[2:]):
        print(_command_help(cmd))  # never run the command: reset/uninstall must not fire on --help
        return 0

    if cmd in _HOOKS:
        payload = _read_payload()
    else:
        try:
            payload = _parse_cli_flags()
        except FlagError as e:
            print(f"dispatch.py {cmd}: {e}", file=sys.stderr)
            return 2
    return _DISPATCH[cmd](payload)


if __name__ == "__main__":
    raise SystemExit(main())
