# Changelog

All notable changes to cc-retrospect.

## 3.2.0 — 2026-12-04

- Notifications: new `cc_retrospect/notify.py`. Budget-tier and waste (session ≥ $5) alerts are built in, worded by
  `claude -p --model haiku` (no tools, no plugins, subscription login), template fallback, 1h backoff on failure,
  per-key cooldown, detached so hooks never block. Log: `~/.cc-retrospect/notifications.jsonl`.
  Config: `NOTIFY__ENABLED`, `NOTIFY__USE_CLAUDE`, `NOTIFY__MODEL`, `NOTIFY__USE_API_KEY`, `NOTIFY__COOLDOWN_MINUTES`,
  `NOTIFY__BUDGET`, `NOTIFY__WASTE`, `NOTIFY__WASTE_MIN_SESSION_COST`.
- `notify:` scripts go through the same notifier (cooldown + log).

## 3.1.0 — 2026-12-04

- Fix: hooks ran under bare `python3`, which may lack deps (`pydantic_settings`) and fail silently. Hooks now run via `uv run --project "${CLAUDE_PLUGIN_ROOT}"`.
- Fix: hook `timeout` is in seconds in current Claude Code; values were in ms (e.g. 15000 → ~4h). Converted.
- Fix: unprefixed shell env vars (`PRICING__*`, `HINTS__*`) no longer override config; use `CC_RETROSPECT_` prefix for env overrides.
- Pricing: per-model prices for Opus 5.5, Sonnet 5/5.5, Haiku 5.5, Fable/Mythos 5.x (`pricing.models`, longest prefix wins).
- plugin.json: `engines.claude-code >= 2.1.300`; quoted `${CLAUDE_PLUGIN_ROOT}`.
- Tests: real-data tests no longer assume 100+ local sessions.

## v3.0.0

### Added
- Agent Diary v2 dashboard: calendar filters, week/month summaries, richer daily notes, best session, avoid-tomorrow note, and share/export card.
- `/cc-retrospect:weekly`: weekly agent review with spend, time, habit signals, and three rules suitable for `CLAUDE.md` or `AGENTS.md`.
- `/cc-retrospect:doctor`: install and runtime health check for hooks, dashboard, config, cache, and command files.
- Tool call history browser and `/cc-retrospect:toolcalls`.
- Magic Create script generator from selected tool calls.
- STYLE.md live sync and configurable learning rules.
- Chain pattern analysis, command palette, profile card exports, and five themes.

### Changed
- Package version is now stable `3.0.0`.
- Dashboard status surfaces install confidence signals: dashboard URL, cache size, hook manifest, and Claude settings references.
- Core implementation is split into focused modules, with `core.py` kept as a compatibility shim.

### Docs
- README now highlights Agent Diary v2, Weekly Review, and Doctor.
- Old audit/refactor planning notes moved to `docs/archive/`.

## v2.x

- Token tracking and waste detection.
- Cost breakdowns by model and project.
- Daily digest and health checks.
- Compaction tracking.
- Weekly trends.
