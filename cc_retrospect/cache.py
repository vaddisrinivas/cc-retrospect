"""cc-retrospect cache — Session cache management and live state."""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path

from cc_retrospect.config import Config
from cc_retrospect.models import SessionSummary, LiveSessionState
from cc_retrospect.parsers import iter_jsonl, analyze_session

logger = logging.getLogger("cc_retrospect")


def _atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON atomically using temp file + os.replace to avoid corruption."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, suffix='.tmp', encoding='utf-8') as f:
        json.dump(data, f, indent=2)
        temp_path = f.name
    try:
        os.replace(temp_path, path)
    except OSError:
        Path(temp_path).unlink(missing_ok=True)
        raise


def _is_valid_session_id(session_id: str) -> bool:
    """Validate session ID format."""
    return bool(re.match(r'^[a-zA-Z0-9_-]{1,128}$', session_id))


HOOK_PARSE_V = -1  # marks provisional rows written by the stop hook


def load_all_sessions(config: Config, project_filter: str | None = None, harness: str = "all") -> list[SessionSummary]:
    """harness: "all" | "claude" | "codex". Cache lines without a harness field load as claude."""
    from cc_retrospect.parsers import iter_project_sessions, iter_codex_sessions, analyze_codex_session, codex_session_key
    from cc_retrospect.utils import display_project

    from cc_retrospect.parsers import PARSE_V

    cache_path = config.data_dir / "sessions.jsonl"
    cached: dict[tuple[str, str], SessionSummary] = {}
    dirty = False  # duplicates or stale-parser rows on disk: rewrite compacted
    stale = False  # rows from an older parser may hold message-id claims the sidecar no longer matches
    if cache_path.exists():
        for entry in iter_jsonl(cache_path):
            try:
                s = SessionSummary.model_validate(entry)
            except (ValueError, json.JSONDecodeError) as e:
                logger.debug("Skipping malformed cache entry: %s", e)
                dirty = True
                continue
            if s.parse_v == HOOK_PARSE_V:
                dirty = True  # stop-hook row (one file, no cross-file dedupe): drop so this load re-parses it
                continue
            if s.parse_v < PARSE_V or not s.src:
                dirty = stale = True  # written by an older parser: drop so it is re-parsed
                continue
            if (s.harness, s.src) in cached:
                dirty = True
            cached[(s.harness, s.src)] = s
    # Claude message id -> owning transcript (resumed and sub-agent files repeat ids; the first file owns them),
    # persisted beside the cache so incremental loads dedupe against cached sessions. A file re-parsed later
    # still counts its own ids. No sidecar, or a stale cache: re-parse every Claude file.
    ids_path = config.data_dir / "claimed_msgs.txt"
    owner: dict[str, str] = {}
    if ids_path.exists() and not stale:
        owner = dict(ln.split(" ", 1) for ln in ids_path.read_text(encoding="utf-8").splitlines() if " " in ln)
    ids_mode = "a" if owner else "w"
    if not owner:
        dirty = dirty or any(h == "claude" for h, _ in cached)
        cached = {k: v for k, v in cached.items() if k[0] != "claude"}
    new_ids: list[str] = []

    def claimer(src: str):
        def claim(mid: str) -> bool:
            if mid not in owner:
                owner[mid] = src; new_ids.append(f"{mid} {src}")
            return owner[mid] == src
        return claim

    sessions, new_summaries = [], []
    claude_paths = iter_project_sessions(config.claude_dir) if harness in ("all", "claude") else ()
    for proj_name, jsonl_path in claude_paths:
        summary = cached.get(("claude", jsonl_path.stem))
        if summary is None:
            summary = analyze_session(jsonl_path, proj_name, config, claim=claimer(jsonl_path.stem))
            cached[("claude", summary.src)] = summary
            new_summaries.append(summary)
        if project_filter and project_filter.lower() not in display_project(proj_name).lower():
            continue  # parsed first: the id dedupe depends on file order, not on the filter
        sessions.append(summary)
    codex_paths = iter_codex_sessions(config.codex_sessions_dir) if harness in ("all", "codex") else ()
    for jsonl_path in codex_paths:
        key = codex_session_key(jsonl_path)
        summary = cached.get(("codex", key))
        if summary is None:
            summary = analyze_codex_session(jsonl_path, config)
            if summary is None:
                continue
            cached[("codex", key)] = summary
            new_summaries.append(summary)
        if project_filter and project_filter.lower() not in display_project(summary.project).lower():
            continue
        sessions.append(summary)
    if dirty:
        config.data_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=config.data_dir, delete=False, suffix=".tmp", encoding="utf-8") as f:
            for s in cached.values(): f.write(s.model_dump_json() + "\n")
            tmp = f.name
        os.replace(tmp, cache_path)
    elif new_summaries:
        config.data_dir.mkdir(parents=True, exist_ok=True)
        with open(cache_path, "a", encoding="utf-8") as f:
            for s in new_summaries: f.write(s.model_dump_json() + "\n")
    if new_ids:
        config.data_dir.mkdir(parents=True, exist_ok=True)
        with open(ids_path, ids_mode, encoding="utf-8") as f:
            f.write("\n".join(new_ids) + "\n")
        os.chmod(ids_path, 0o600)  # message ids + file stems: same privacy as sessions.jsonl
    return sessions


# --- Live session state ---

def _live_state_path(config: Config) -> Path:
    return config.data_dir / "live_session.json"


def _init_live_state(config: Config) -> None:
    config.data_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(_live_state_path(config), LiveSessionState().model_dump())


def _load_live_state(config: Config) -> LiveSessionState:
    path = _live_state_path(config)
    if path.exists():
        try: return LiveSessionState.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValueError, json.JSONDecodeError, OSError) as e: logger.debug("Failed to load live state: %s", e)
    return LiveSessionState()


def _save_live_state(config: Config, state) -> None:
    if isinstance(state, dict):
        state = LiveSessionState(**{k: v for k, v in state.items() if k in LiveSessionState.model_fields})
    try:
        _atomic_write_json(_live_state_path(config), state.model_dump())
    except OSError as e:
        logger.debug("Could not write live state: %s", e)
