# cc-retrospect

[![Tests](https://github.com/vaddisrinivas/cc-retrospect/actions/workflows/test.yml/badge.svg)](https://github.com/vaddisrinivas/cc-retrospect/actions/workflows/test.yml)
[![CI](https://github.com/vaddisrinivas/cc-retrospect/actions/workflows/ci.yml/badge.svg)](https://github.com/vaddisrinivas/cc-retrospect/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)

**Find out where your Claude Code and Codex sessions waste time and tokens, then fix it with one click and an undo.**

cc-retrospect reads the session logs your AI coding agent already writes, finds waste (polling, whole-file reads, repeated commands, risky deletes, config drift, oversized startup context), and builds one local HTML report. Each suggested fix is backed up and verified before it is applied, and every fix can be undone. Nothing leaves your machine.

[Site](https://cc-retrospect.thetechcruise.com/) · [Research: Hungry Harnesses](https://cc-retrospect.thetechcruise.com/research.html) · [Changelog](CHANGELOG.md)

![The cc-retrospect inbox view: waste found, fixes ready to apply](site/img/view-inbox.png)

## Why

In a study of 612,050 AI coding agent tool calls ([Hungry Harnesses: Claude Code vs Codex](https://cc-retrospect.thetechcruise.com/research.html)):

- 612,050 tool calls analysed (measured).
- Polling (`sleep`, empty checks, wait loops) is 13.7% of calls (measured).
- About 30% of agent time is spent waiting (estimate).

Most of it is fixable with a rule in `CLAUDE.md` or `AGENTS.md`, a hook, or a config change. cc-retrospect shows which ones, and applies them if you say so.

## Features

- **Waste detection** for Claude Code and Codex: polling, whole-file reads, repeated commands, risky deletes, GNU-only flags on macOS, config drift, large startup context.
- **Token usage and cost tracking** by project, model and day.
- **One report, five views**, written as a single self-contained HTML file.
- **Apply and undo** suggested fixes through a localhost server with a per-run token. A verified backup comes first.
- **Share card** with totals and fix names only (no paths, projects or prompts).
- **Opt-in tool-call guard**: a PreToolUse hook that blocks or asks before known-bad calls. Off by default.
- **Scheduled runs**: prints or installs a weekly job (launchd, systemd user timer, or cron text).
- **Passive hooks** for session recap, spend alerts and compaction nudges.
- **CLAUDE.md and AGENTS.md parity**: previews an `AGENTS.md` generated from your `CLAUDE.md`.

## The five views

The same data, five layouts. `inbox` is the default.

| View | Best for |
|------|----------|
| `inbox` | Working through fixes one by one (default) |
| `editorial` | Reading the story of a period |
| `command` | Dense, keyboard-friendly overview |
| `cards` | Quick scan and screenshots |
| `classic` | The original v4 report layout |

Every run writes all five as `ui-<name>.html` and a view switcher links them. Pick the landing view with `--ui NAME` or `REPORT__UI`.

## Privacy and safety

- Reads only `~/.claude/projects/` and Codex `<codex_home>/sessions`, the JSONL files the tools already write.
- No telemetry and no external services. The report server binds to `127.0.0.1` and requires a per-run token on every change.
- A report never changes files on its own. `APPLY__AUTO_LOW_RISK` defaults to `false`; you opt in.
- Every apply makes a verified backup in `~/.cc-retrospect/backups/<timestamp>-<id>/`. `undo` restores it.
- The guard is off until you set `GUARD__ENABLED=true`.
- `make privacy` fails if personal names, home paths, emails or private IPs enter the repo.

## Install

Claude Code:

```
/plugin marketplace add vaddisrinivas/cc-retrospect
/plugin install cc-retrospect@cc-retrospect
```

Hooks register automatically. Needs Python 3.10+.

<details>
<summary>Git clone (alternative)</summary>

```bash
git clone https://github.com/vaddisrinivas/cc-retrospect ~/.claude/plugins/cc-retrospect
cd ~/.claude/plugins/cc-retrospect && pip install -e .
```
</details>

Codex: the repo carries `.codex-plugin/plugin.json` and `.agents/plugins/marketplace.json` ([plugin format](https://developers.openai.com/codex/plugins/build)). Codex plugin hooks only apply to manually installed plugins in the desktop app, so install the guard through `$CODEX_HOME/hooks.json` instead: `uv run python scripts/dispatch.py apply guard-codex-home`.

## Quick start

In Claude Code:

```
/cc-retrospect:report
```

Or from a shell in the plugin directory:

```bash
uv run python scripts/dispatch.py report                  # build, then serve on 127.0.0.1 until Ctrl-C
uv run python scripts/dispatch.py report --no-serve       # build only; prints the saved HTML path
uv run python scripts/dispatch.py report --harness codex  # claude | codex | all
uv run python scripts/dispatch.py report --ui editorial   # inbox | editorial | command | cards | classic
uv run python scripts/dispatch.py report --port 9000     # default 8737: http://127.0.0.1:8737/
```

Reports are saved to `~/.cc-retrospect/reports/<timestamp>/`. Other report flags: `--open`, `--notify`, `--markdown` (legacy text report), `--json`, `--project`, `--days`.

Apply, undo, schedule, parity:

```bash
uv run python scripts/dispatch.py apply guard-claude      # change ids: cc_retrospect/data/changes.json
uv run python scripts/dispatch.py undo guard-claude       # restores the verified backup
uv run python scripts/dispatch.py schedule print          # weekly report job; install needs --yes
uv run python scripts/dispatch.py parity                  # AGENTS.md from CLAUDE.md, diff only; --write goes through apply
```

Change ids: `guard-claude`, `guard-codex`, `guard-codex-home`, `rules-generator`, `skills-parity`, `uv-frozen`, `git-fsmonitor`, `git-delta`.

## Commands

| Command | What it does |
|---------|--------------|
| `/cc-retrospect:report` | Build the report (Claude Code + Codex); `--ui`, `--harness`, `--no-serve` |
| `/cc-retrospect:apply` | Apply a suggested change by id |
| `/cc-retrospect:undo` | Undo it from the backup |
| `/cc-retrospect:schedule` | Print or install the recurring report |
| `/cc-retrospect:parity` | Preview `AGENTS.md` generated from `CLAUDE.md` |
| `/cc-retrospect:cost` | Cost by project, model, time |
| `/cc-retrospect:waste` | Token waste detection |
| `/cc-retrospect:habits` | Usage patterns, peak hours, tool usage |
| `/cc-retrospect:health` | Session discipline, frustration patterns |
| `/cc-retrospect:compare` | This week vs last week |
| `/cc-retrospect:trends` | Weekly trend tracking |
| `/cc-retrospect:savings` | Per-habit savings projections |
| `/cc-retrospect:model` | Model efficiency analysis |
| `/cc-retrospect:tips` | Context-aware tips |
| `/cc-retrospect:digest` | Yesterday's summary |
| `/cc-retrospect:weekly` | Weekly Agent Review and rules to add |
| `/cc-retrospect:chains` | Tool chain patterns |
| `/cc-retrospect:toolcalls` | Tool call history |
| `/cc-retrospect:learn` | Generate `STYLE.md` from your history |
| `/cc-retrospect:export` | JSON export of all sessions |
| `/cc-retrospect:doctor` | Install, hook, report and cache health |
| `/cc-retrospect:status` | Plugin health check |
| `/cc-retrospect:config` | Show config values |
| `/cc-retrospect:hints` | Show hint settings |
| `/cc-retrospect:all` | All analyzers as combined JSON |
| `/cc-retrospect:warehouse` | Build the local tool-call warehouse (sqlite, redacted, 0600) |
| `/cc-retrospect:findings` | Run the research findings on it, with confidence intervals; `--json` |
| `/cc-retrospect:reset` | Clear cache, force re-scan |
| `/cc-retrospect:uninstall` | Remove hooks |
| `/cc-retrospect:dashboard` | Deprecated alias of `report` |

The `/cc-retrospect` skill adds Claude reasoning on top of the same data. Full flags: [docs/commands.md](docs/commands.md).

### Passive hooks

| Hook | What it does |
|------|--------------|
| Stop | Cache cost, tokens and tools; track daily spend; log waste flags |
| SessionStart | Last-session recap, daily digest, tips if thresholds are exceeded |
| PreToolUse | Warn on GitHub WebFetch (use `gh`), Agent for simple searches, Bash chains; runs the opt-in guard |
| PostToolUse | Compaction nudge at 150+/300+ calls, model nudge |
| UserPromptSubmit | Detect mega-pastes (over 1000 chars) |
| PreCompact / PostCompact | Log compaction and tokens freed |

### Guard (opt-in, default off)

Set `GUARD__ENABLED=true` in `~/.cc-retrospect/config.env`. Rules: H1 wide `sed -n` ranges and `cat` of large files (deny), H2 sleep and polling (deny), H3 repeated inline scripts, H4 `rm -rf` (ask; deny on Codex), H5 GNU-only flags on macOS, H6 repeated `git status`, H7 Codex polling (empty `write_stdin`, short `wait_agent`; deny), H8 identical retry after a failure (deny once), H9 rules prefix and default model for sub-agents, plus a loop breaker. Commands inside Codex JS exec cells are checked too. Toggle each with `GUARD__H1` to `GUARD__H9`. After-call hooks add failure hints, an early warning, a split nudge at 150k context, cost alerts, a handoff file across compaction, a done-claim check and a once-per-run hint when 3 read-only calls in a row could be batched (`GUARD__BATCH_HINT`, `GUARD__BATCH_RUN`). Opt-in `EXPERIMENT__*` arms randomize reminders, terse replies and rtk per session; see [docs/configuration.md](docs/configuration.md).

### Reproduce the research

`/cc-retrospect:warehouse` then `/cc-retrospect:findings` rerun the analysis behind the [research page](https://cc-retrospect.thetechcruise.com/research.html) on your own logs, locally: poll share, re-reads, whole-file dumps, cost concentration, sub-agent share, failures by context size, retry after failure, unpriced share and runs of read-only calls that could be batched. Commands are stored as allow-listed shapes (command plus flags), paths as salted hashes; nothing leaves the machine. Claude Code keeps transcripts 30 days by default (`cleanupPeriodDays`), so raise that to analyse longer periods. The page's waiting-time share, context-layer size and compression what-ifs came from separate one-off measurements and are not in `findings` yet.

## Configuration

Override in `~/.cc-retrospect/config.env` (the `CC_RETROSPECT_` prefix also works). Full list: [docs/configuration.md](docs/configuration.md).

```env
THRESHOLDS__DAILY_COST_WARNING=75.0
HINTS__SESSION_START=true
GUARD__ENABLED=false
APPLY__AUTO_LOW_RISK=false
REPORT__UI=inbox
HARNESS__CODEX_HOME=
FILTER__EXCLUDE_ENTRYPOINTS=["cc-retrospect","cc-later"]
```

## FAQ

**Does it send my sessions anywhere?** No. It reads local logs and writes to `~/.cc-retrospect/`. The server listens on `127.0.0.1` only.

**Will it change my files?** Only when you press Apply in the report or run `apply`, or if you set `APPLY__AUTO_LOW_RISK=true`. Each change is backed up first and `undo` restores it.

**Does it work with Codex?** Yes. Codex sessions are read from `HARNESS__CODEX_HOME`, else `$CODEX_HOME`, else `~/.codex`. Use `--harness claude|codex|all`.

**What does the share card contain?** Totals and fix names only. No paths, project names or prompts.

**Where is the old dashboard?** Removed in 4.0.0. `/cc-retrospect:dashboard` still runs `report`.

**Something looks wrong.** Run `/cc-retrospect:doctor` and see [docs/troubleshooting.md](docs/troubleshooting.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/development.md](docs/development.md). Run `make test`, `make lint` and `make privacy` before a pull request.

## Documentation

[Commands](docs/commands.md) · [Configuration](docs/configuration.md) · [Architecture](docs/architecture.md) · [Troubleshooting](docs/troubleshooting.md) · [Development](docs/development.md)

## License

[MIT](LICENSE)
