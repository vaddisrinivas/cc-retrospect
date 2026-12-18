"""Generate a Codex AGENTS.md from a Claude CLAUDE.md (resolving `@imports`), preview as a unified diff.

Writes go only through apply.write_files (verified backup + undo). Default is preview.
"""
from __future__ import annotations

import difflib
import os
import re
from pathlib import Path

from cc_retrospect import apply as _apply

CHANGE_ID = "parity-agents-md"
HEADER = "<!-- Generated from CLAUDE.md by cc-retrospect parity. Do not edit by hand; edit the source and regenerate. -->\n\n"
IMPORT = re.compile(r"^\s*@(\S+)\s*$")
MAX_DEPTH = 5


def _expand(base: Path, ref: str) -> Path:
    p = Path(os.path.expanduser(ref))
    return p if p.is_absolute() else base.parent / p


def _resolve(path: Path, seen: tuple, depth: int) -> str:
    out, fenced = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else IMPORT.match(line)
        if not m:
            out.append(line)
            continue
        target = _expand(path, m.group(1))
        if depth >= MAX_DEPTH or target.resolve() in seen:
            out.append(f"<!-- import skipped (cycle/depth): {m.group(1)} -->")
        elif not target.is_file():
            out.append(f"<!-- import not found: {m.group(1)} -->")
        else:
            out.append(_resolve(target, seen + (target.resolve(),), depth + 1).rstrip("\n"))
    return "\n".join(out) + "\n"


def generate(source: Path) -> str:
    """AGENTS.md text for `source` (CLAUDE.md) with `@path` import lines inlined."""
    source = Path(source)
    return HEADER + _resolve(source, (source.resolve(),), 0)


def default_paths(config) -> tuple[Path, Path]:
    claude_dir = Path(getattr(config, "claude_dir", None) or Path(_apply.home()) / ".claude")
    codex = Path(_apply._env()["CODEX_HOME"])
    return claude_dir / "CLAUDE.md", codex / "AGENTS.md"


def diff(source: Path, target: Path) -> str:
    """Unified diff target -> generated. Empty string when already in sync."""
    new = generate(source)
    old = Path(target).read_text(encoding="utf-8") if Path(target).is_file() else ""
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), str(target), f"{target} (generated)"))


def write(source: Path, target: Path, *, config) -> dict:
    """Back up target, write the generated file atomically. Undo: apply.undo_change(CHANGE_ID)."""
    return _apply.write_files(CHANGE_ID, {Path(target): generate(source)}, config=config)
