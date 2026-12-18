# Changelog

All notable changes to cc-retrospect.

## 4.0.0 (2026-12-16)

A hands-free retrospective for Claude Code and Codex: one local report, fixes you can apply and undo, and a public site with the research behind it.

**Added**
- Year in review: `wrapped.html`, a full-screen tap-through story (volume, Claude Code vs Codex, rhythm, toolbox, time sink, agent personality, fixes) ending in a shareable 1080x1920 story PNG and 1200x630 card PNG. Totals, tool names and model names only; linked from every view's footer.
- Codex ingest reads compressed rollouts (`rollout-*.jsonl.zst`): Python 3.14+ stdlib `compression.zstd`, else the `zstd` binary; with neither, they are skipped with one warning that gives the count.
- Five report views: `inbox` (default), `editorial`, `command`, `cards` and `classic`. Pick one with `report --ui NAME` or `REPORT__UI`. Every run writes all five as `ui-<name>.html`, linked by a view switcher.
- Share card: totals and fix names only (no paths, projects or prompts), with Open Graph meta tags on every view.
- Codex ingest: Codex sessions are read alongside Claude Code (`--harness claude|codex|all`; `HARNESS__CODEX_HOME`, else `$CODEX_HOME`, else `~/.codex`).
- Report schema v1 (`cc_retrospect/data/report.v1.schema.json`) and one self-contained HTML report in `~/.cc-retrospect/reports/<timestamp>/`, served on 127.0.0.1 with a per-run token and Proceed/Undo per change.
- `apply <id>` and `undo <id>`: suggested changes with verified backups in `~/.cc-retrospect/backups/<timestamp>-<id>/`.
- Auto-apply is off by default: `APPLY__AUTO_LOW_RISK=false`, so a report never changes files unless you opt in.
- Opt-in guard (`GUARD__ENABLED`, default off): rules H1-H6 plus a loop breaker, for Claude Code (PreToolUse hook) and Codex (`$CODEX_HOME/hooks.json` via `apply guard-codex` or `guard-codex-home`).
- `schedule print|install --yes`: launchd, systemd user timer or cron text for a weekly report.
- `parity`: `AGENTS.md` generated from `CLAUDE.md` as a diff preview; `--write` goes through apply.
- Site on GitHub Pages and the research "Hungry Harnesses: Claude Code vs Codex in 612,050 tool calls".
- Codex plugin manifest (`.codex-plugin/plugin.json`) and marketplace entry (`.agents/plugins/marketplace.json`).
- `tests/test_no_private.py` and `make privacy`: fail on personal names, home paths, emails and private IPs in tracked and untracked files, including `site/` and `demo-assets/`.

**Changed**
- `report` builds the v4 report; the old text report is `report --markdown`.
- README, package keywords and plugin manifests rewritten for discovery.

**Removed**
- The dashboard (`dashboard.py`, `dashboard_server.py`, `dashboard_template.html`, `gif.worker.js`, port 7731 and its HTTP API). `/cc-retrospect:dashboard` stays as a deprecated alias that runs `report`.
- `doctor --json` drops `dashboard_url` and `dashboard_online`; it adds `reports_dir` and `report_count`. `status` prints a `Reports:` line instead of `Dashboard:`.

**Compatible**
- `~/.cc-retrospect/config.env` keys and `sessions.jsonl` are unchanged and still read.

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
