# Changelog

All notable changes to cc-retrospect.

## 4.1.0 (2026-12-21)

Accurate costs, deterministic waste hooks, and a local tool-call warehouse anyone can rerun the research on.

**Fixed**
- Codex cost was overstated about 26×: forked rollouts replayed the parent's token counts. Replayed history is now skipped (index below the sub-agent history start and the fork-time timestamp), and the first token count after a fork is a baseline only.
- Claude Code usage is counted once per `message.id`, also across transcript files (`claimed_msgs.txt` sidecar, mode 0600). Parser version 4, so cached sessions are re-parsed.
- `.jsonl.zst` Codex session keys.
- The share of tokens with no known price is shown instead of silently counted as zero; added gpt-5.6 and 6.x prices.

**Added**
- Guard rules H7–H9 and a stricter H1. H1: wide `sed -n` ranges and `cat` of files over 200 lines. H7: short or consecutive empty polls (Codex `write_stdin`, `wait_agent`, exec cells). H8: an identical retry right after a failure. H9: sub-agent briefs get the rules block and a default model. Each rule is `warn | ask | deny | off`; the guard stays opt-in (`GUARD__ENABLED`).
- Guard reads the commands inside Codex exec cells. Opt-in experiment arms (`EXPERIMENT__ENABLED`) for A/B-testing rules.
- After-call and session hooks (`posthook.py`):
  - a hint per failure shape;
  - an early warning at call 40;
  - a nudge past 150k context;
  - incremental cost alerts;
  - a handoff written before compaction and re-injected after;
  - a check on "done" claims at stop;
  - a re-plan cue when the user corrects.
- Batching hint (`GUARD__BATCH_HINT`, `GUARD__BATCH_RUN`, default 3): one hint per run of read-only calls that could have been one call. It never blocks.
- `/cc-retrospect:warehouse` builds `~/.cc-retrospect/warehouse.sqlite` (mode 0600, schema 6): one row per tool call, allow-listed command shapes, salted hashes, no paths or text.
- `/cc-retrospect:findings` runs one SQL file per finding with bootstrap intervals: polling, re-reads, dumps, cost concentration, sub-agents, context, read batching, and rtk follow-up reads. A finding file can set `-- max_rows:`.
- rtk-wrapped commands keep their subcommand in shapes (`rtk grep <A>`) and are flagged `is_rtk`.

**Changed**
- CI pins ruff 0.15.9; the smoke test uses the project venv.
- Site: the "Hungry Harnesses" research page is corrected and extended, with an infographic, a share card, the MCMC check, batching, rtk and a hooks-on comparison against the full year.

**Compatible**
- Config keys from 4.0.0 still work. The warehouse is a local file rebuilt by `/cc-retrospect:warehouse`, so its new schema needs no migration.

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
