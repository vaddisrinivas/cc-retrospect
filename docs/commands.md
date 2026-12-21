# Commands & Skills

## Automatic hooks

These fire silently — no commands needed.

| Hook | When | What it does |
|---|---|---|
| **Stop** | Session ends | Caches session summary (cost, tokens, tools, frustration) |
| **SessionStart** | Session begins | Shows last-session recap + daily digest on first session of new day |
| **PreToolUse** | Before WebFetch/Agent/Bash | Warns: GitHub URL → use `gh`, simple search → use Grep, Bash chain → combine. Also runs the opt-in guard (rules H1-H6, loop breaker) when `GUARD__ENABLED=true` (default off) |
| **PostToolUse** | After every tool | Nudges `/compact` at 150+ calls, warns on subagent overuse |
| **UserPromptSubmit** | Before prompt sent | Warns on oversized pastes (>1000 chars with high newline density) |
| **PreCompact** | Before compaction | Logs compaction event |
| **PostCompact** | After compaction | Logs tokens freed |

## Commands

The analysis commands (`cost`, `habits`, `health`, `waste`, `tips`, `compare`, `savings`, `model`, `digest`, `weekly`, `chains`, `toolcalls`, `export`, `all`) take `--json` for structured output, `--project NAME` to filter by project and `--days N` to scope to recent days. `apply`, `undo` and `doctor` also take `--json`. Every command takes `--help`, which prints usage and runs nothing.

| Command | What it does |
|---|---|
| `/cc-retrospect:cost` | Cost by project, model, and time period. What-if Sonnet savings. |
| `/cc-retrospect:dashboard` | Deprecated alias of `report` (prints a deprecation note, then runs it) |
| `/cc-retrospect:habits` | Session lengths, peak hours, tool usage, frustration signals |
| `/cc-retrospect:health` | Long sessions, subagent overuse, cost velocity, cache hit rate |
| `/cc-retrospect:waste` | WebFetch to GitHub, tool chains, oversized prompts, model mismatch |
| `/cc-retrospect:tips` | 1-3 actionable tips from your most recent session |
| `/cc-retrospect:compare` | This week vs last week |
| `/cc-retrospect:savings` | Per-habit savings projections with actual $/month from your data |
| `/cc-retrospect:model` | Model efficiency — which sessions wasted Opus on simple tasks |
| `/cc-retrospect:digest` | Yesterday's full digest with model + savings analysis |
| `/cc-retrospect:weekly` | Weekly Agent Review: spend, habits, and rules to add to CLAUDE.md/AGENTS.md |
| `/cc-retrospect:doctor` | Install doctor: hooks, reports, config, cache, command files |
| `/cc-retrospect:chains` | Tool chain patterns ranked by frequency and depth |
| `/cc-retrospect:toolcalls` | Tool call history. `--tool NAME` keeps one tool, `--errors` keeps failed calls only. Default window: 7 days. |
| `/cc-retrospect:trends` | Weekly trend tracking. Use `--backfill` to seed from historical data. |
| `/cc-retrospect:learn` | Analyze your messages, generate STYLE.md + LEARNINGS.md |
| `/cc-retrospect:report` | v4 report (Claude + Codex): one self-contained HTML in `~/.cc-retrospect/reports/<timestamp>/`, served on 127.0.0.1 with Apply/Undo per suggested change. Flags: `--harness claude\|codex\|all`, `--no-serve`, `--open`, `--notify`, `--port N` (default 8737, `REPORT__PORT`; busy falls back to a free port), `--ui inbox\|editorial\|command\|cards\|classic` (default `inbox`; every view is also written as `ui-<name>.html`), `--markdown` (legacy text report), `--days N`. `--harness`, `--ui` and `--days` are checked: a bad value exits 2. `report` only writes under `~/.cc-retrospect/reports/` and never changes your config files unless `APPLY__AUTO_LOW_RISK=true` ([configuration](configuration.md)). |
| `/cc-retrospect:apply <id>` | Apply one suggested change (e.g. `guard-claude`, `guard-codex`, `guard-codex-home`, `rules-generator`, `skills-parity`, `uv-frozen`, `git-fsmonitor`, `git-delta`; escalations `guard-strict-reads`, `guard-strict-heredoc`, `guard-strict-polls`, offered only when a guard is applied and its finding still costs 5 h or more). Verified backup first. Exit 0 when applied or already in effect; exit 1 on an unknown id, a failed step (rolled back) or a manual change (`rules-generator` prints what to run instead of editing). |
| `/cc-retrospect:undo <id>` | Restore the backup made by `apply` (`~/.cc-retrospect/backups/<timestamp>-<id>/`). Exit 0 when restored or when there is nothing to undo; exit 1 on an unknown id or a conflict (a later change edited the same file; undo that one first). `parity --write` is undone with `undo parity-agents-md`, `schedule install --yes` with `undo schedule`. |
| `/cc-retrospect:schedule` | `print` shows the recurring `report --harness all --notify` job (launchd plist on macOS, systemd user timer on Linux, cron line otherwise); `install --yes` writes it through apply (backed up, undoable). Default: weekly, Monday 09:00. Cron is print-only. |
| `/cc-retrospect:parity` | Diff preview of an AGENTS.md generated from CLAUDE.md. `--write` goes through apply. `--source P`, `--target P` override paths. |
| `/cc-retrospect:warehouse` | Build or refresh `~/.cc-retrospect/warehouse.sqlite` (stdlib `sqlite3`) from `~/.claude/projects/**/*.jsonl` and Codex `sessions/**/rollout-*.jsonl`. Incremental by file mtime, atomic replace. Tables `meta` (`schema_version=4`), `sessions` (with `unpriced_tokens`, `total_tokens`), `msgs` (salted Claude message-id hashes), `calls`. Claude usage is deduped globally by message id: the first transcript to claim an id counts it, so resumed and sub-agent files do not double-count. Codex replayed parent history (rows in the fork-time burst, bounded by `subagent_history_start_ordinal` when present) is not counted. Models with no public price stay unpriced (cost $0, tokens in `unpriced_tokens`). Stores only salted hashes, counts, an allow-listed command `shape` (command name and bare flags, every other token `<A>`), seconds from session start and an ISO week; never raw commands, paths, messages or project names. The salt lives in `~/.cc-retrospect/salt` (mode 0600) and is never exported. Delete the file to rebuild. Run: `python3 scripts/dispatch.py warehouse`. |
| `/cc-retrospect:findings` | Run every `cc_retrospect/data/findings/*.sql` against the warehouse (poll, re-read and whole-file-dump shares, cost concentration, sub-agent cost share, unpriced token share by model (cost lines exclude unpriced models), failure rate by context size, identical retries, and rtk-vs-plain follow-up full reads: an association confounded by model and time, with a within-session variant) with bootstrap 95% CIs and `n`; below a query's `min_n` it prints "n too small". A finding is a `.sql` file with header comments `-- title:`, `-- label: measured\|estimate`, `-- min_n:`; return `label, k, n` for a rate or `label, value, n` for a mean. If `~/.cc-retrospect/experiments.jsonl` exists (one `{"v":1,"session_id":"...","ts":"...","arm":{"reminders":true,"caveman":false,"rtk":false}}` per line), per-arm cost, failure rate and calls per session are added. `--json` for JSON. Run: `python3 scripts/dispatch.py findings`. |
| `/cc-retrospect:export` | Dump all session data as JSON (pipeable) |
| `/cc-retrospect:status` | Plugin health check — verify install, data, dependencies |
| `/cc-retrospect:config` | Show current config values, verify overrides are loading |
| `/cc-retrospect:hints` | Show which inline hints are enabled and how to toggle them |
| `/cc-retrospect:reset` | Clear all cached data (sessions, state, trends). Forces full re-scan. |
| `/cc-retrospect:uninstall` | Remove hooks and plugin registration from settings.json |

#### Year in review (`wrapped.html`)

`report` also writes `wrapped.html` next to `index.html` (served at `/wrapped.html`, linked from every view's footer as "Year in review"). It is a full-screen story: tap or swipe, use the arrow keys or space, press Esc to return to the report. Slides without data are skipped. It ends with a summary card and actions: Share story (1080x1920 PNG), Share card (1200x630 PNG), Copy text (280 characters or fewer, with the repo link) and Download. Native share with files is used when the browser supports it. Hours, tokens and dollars are estimates and labelled "est."; the dollar figure is API-equivalent, not what you paid. Only totals, tool names and model names are embedded: no projects, paths or prompts. `wrapped.html?slide=N` opens slide N without animation.

### Flags

Exit codes: 0 success, 1 failure (unknown command, `apply`/`undo` could not finish, missing source for `parity`, bad `schedule` argument), 2 invalid flag value or unknown flag.

```bash
# JSON output (pipeable)
/cc-retrospect:cost --json

# Filter to one project
/cc-retrospect:waste --project myapp

# Last 7 days only
/cc-retrospect:savings --days 7

# Combine
/cc-retrospect:cost --project myapp --days 30 --json
```

## Skills

Skills use Claude's reasoning to analyze patterns that numbers alone can't capture.

| Skill | What it does |
|---|---|
| `/cc-retrospect:analyze` | Full retrospective: cost + habits + health + waste + model efficiency + plan mode opportunities + volatile hotspots |
| `/cc-retrospect:profile` | Behavioral analysis of your communication style. Generates a STYLE.md you can drop into `~/.claude/`. |
| `/cc-retrospect:cleanup` | Scans `~/.claude/` for disk waste (stale subagent logs, failed telemetry, old sessions). Asks before deleting. |

### Hybrid skills

These run the precision command first, then Claude interprets the results with project-specific reasoning:

| Skill | What it does |
|---|---|
| `/cc-retrospect:waste-analysis` | Deep waste analysis — names worst projects, explains why each pattern costs money |
| `/cc-retrospect:savings-analysis` | Prioritizes savings by impact, explains the math behind each recommendation |
| `/cc-retrospect:model-analysis` | Per-project model routing table — which projects need Opus vs Sonnet |
| `/cc-retrospect:health-analysis` | Correlates frustration with time of day, grades each project A-D |
| `/cc-retrospect:digest-analysis` | Morning briefing — was yesterday better or worse? One specific action for today. |
