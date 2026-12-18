"""Slash commands, the skill and hooks must run dispatch.py inside the plugin's own env.

A bare `python3 .../dispatch.py` uses the system interpreter, which usually lacks pydantic
and fails with ModuleNotFoundError on a fresh machine.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = 'uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python "${CLAUDE_PLUGIN_ROOT}/scripts/dispatch.py"'
BARE = re.compile(r"\bpython3?\s+\"?\$\{CLAUDE_PLUGIN_ROOT\}")


def _docs() -> list[Path]:
    return sorted((ROOT / "commands").glob("*.md")) + [ROOT / "skills" / "cc-retrospect" / "SKILL.md"]


def test_commands_and_skill_use_plugin_env():
    bad = [f"{p.relative_to(ROOT)}:{n}" for p in _docs()
           for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
           if "dispatch.py" in line and "${CLAUDE_PLUGIN_ROOT}" in line and UV not in line]
    assert not bad, f"dispatch.py run outside the plugin env: {bad}"


def test_no_bare_python_on_plugin_root():
    hits = [f"{p.relative_to(ROOT)}:{n}" for p in _docs()
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if BARE.search(line) and "uv run" not in line]
    assert not hits, hits


def test_hooks_use_plugin_env():
    cmds = [h["command"] for groups in json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"].values()
            for g in groups for h in g["hooks"] if "dispatch.py" in h.get("command", "")]
    assert cmds and all(c.startswith('uv run --quiet --project "${CLAUDE_PLUGIN_ROOT}" python ') for c in cmds)
