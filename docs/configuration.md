# Configuration

## Config file

Create `~/.cc-retrospect/config.env` to override defaults. Keys use `__` as the nested field delimiter and are not prefixed:

```env
# Pricing ($/MTok) — update when rates change
PRICING__OPUS__INPUT_PER_MTOK=5.0
PRICING__OPUS__OUTPUT_PER_MTOK=25.0

# Thresholds
THRESHOLDS__LONG_SESSION_MINUTES=120
THRESHOLDS__MAX_SUBAGENTS_PER_SESSION=10
THRESHOLDS__DAILY_COST_WARNING=500

# Inline hints (true/false)
HINTS__SESSION_START=true
HINTS__AUTO_LEARN=true
```

Order of precedence: values passed in code, then process environment variables, then `config.env`.

- Process environment variables need the prefix `CC_RETROSPECT_` (for example `CC_RETROSPECT_HINTS__SESSION_START=false`). Unprefixed variables in your shell are ignored on purpose: shell env files used to override pricing by accident.
- Lists and dicts are JSON: `FILTER__EXCLUDE_PROJECTS=["scratch","tmp"]`, `PROJECT_OVERRIDES={"myapp":{"daily_cost_warning":200}}`.
- `DATA_DIR` (default `~/.cc-retrospect`) and `CLAUDE_DIR` (default `~/.claude`) move where cc-retrospect writes and where it reads Claude Code logs. Codex logs come from `HARNESS__CODEX_HOME`, else `$CODEX_HOME`, else `~/.codex`.
- Every key and its default is listed in the [reference table](#reference-all-keys) below and in `scripts/default_config.env`. Both are generated from `cc_retrospect/config.py` by `scripts/gen_config_docs.py`.

## Guard, apply, schedule, Codex

```env
# Report view: inbox | editorial | command | cards | classic (CLI: report --ui NAME)
REPORT__UI=inbox

# Opt-in PreToolUse guard (default off). Rules h1..h6 each default on once enabled.
GUARD__ENABLED=true
GUARD__H4=false          # e.g. turn off the rm -rf rule
GUARD__H1=deny           # or a mode: warn | ask | deny | off (true = the rule's own mode, false = off)

# Apply low-risk suggested changes automatically after each report.
# Default false: `report` never changes any file outside ~/.cc-retrospect unless this is true.
APPLY__AUTO_LOW_RISK=false

# Scheduled report (schedule.py): weekday 0-6 (0 = Sunday, 1 = Monday), local time.
# SCHEDULE__DAILY=true runs every day. (SCHEDULE__CADENCE is not read.)
SCHEDULE__WEEKDAY=1
SCHEDULE__HOUR=9
SCHEDULE__MINUTE=0
SCHEDULE__DAILY=false

# Where Codex sessions live: <codex_home>/sessions. Empty = $CODEX_HOME, then ~/.codex
HARNESS__CODEX_HOME=
```

Guard rules: H1 single-file shell reads, H2 sleep/polling loops (deny), H3 repeated inline scripts, H4 `rm -rf` (ask; Codex has no ask, so deny), H5 GNU-only flags on macOS, H6 repeated `git status`. A loop breaker denies the Nth identical consecutive command.

Batch hint (PostToolUse, warn only, never blocks): after `GUARD__BATCH_RUN` (default 3) consecutive read-only calls (Read/Grep/Glob/LS, or shell commands made only of rg, grep, ls, cat, head, tail, wc, find, git log/show/diff/status, sed -n, nl, stat, file, tree, fd with no redirect, tee, `sed -i` or `find -delete/-exec`; Codex exec cells included) it adds one reminder per run to batch independent reads. Calls issued in parallel in one Claude message are not counted as a run. `GUARD__BATCH_HINT=off` disables it.

Codex exec cells: a JS cell that calls `tools.exec_command({cmd: "..."})` gets the same shell rules (h1, h2, h4, h5, h8, h3/h6 state, loop breaker) on every embedded `cmd` (string, template literal or argv array); denials are prefixed with the rule, e.g. `[h1]`. Unparseable source is allowed.

Experiment arms (opt-in, needs `GUARD__ENABLED=true`): `EXPERIMENT__ENABLED=true` assigns each session, on its first hook call, an on/off flag per arm in `EXPERIMENT__ARMS` (default `reminders,caveman,rtk`; arms not listed stay off), seeded by the session id, and appends one line `{"v":1,"session_id","ts","arm":{"reminders","caveman","rtk"}}` to `<data_dir>/experiments.jsonl` (never twice per session). `reminders`: the short rules text is injected every `EXPERIMENT__REMINDER_EVERY` (default 30) tool calls. `caveman`: the first call adds "Reply tersely: short bullets, no filler, keep code/paths exact." `rtk`: a plain `ls|find|rg|grep|git|cat` command (no pipes, redirects, `&&`) is rewritten to `rtk <cmd>` when `rtk` is on PATH. Disabled = no behaviour change.

Each rule takes `true` (its own mode: H1 warn, H2 deny, H3 warn, H4 ask, H5 warn, H6 warn), `false` (off) or a mode: `warn` adds a note, `ask` asks the user (Codex has no ask, so deny), `deny` blocks the call, `off` skips the rule. An unknown mode string is rejected at load.

Adaptive escalations: when a change is applied but its finding still costs at least 5 hours, the report offers a stricter step (risk `medium`, evidence `estimate`): `guard-strict-reads` (H1 to deny), `guard-strict-heredoc` (H3 to deny) and `guard-strict-polls` (H2 to deny). Each sets `GUARD__ENABLED=true` and the rule to `deny` in `~/.cc-retrospect/config.env` (written through a symlink if that file is one; the target is backed up and `undo` restores it byte for byte). Denied calls block the agent, so undo if it gets in the way. Codex stdin and agent polls (`write_stdin`, `wait`) are not covered: the Codex hook is wired for Bash and `apply_patch` only.

Automatic apply: with `APPLY__AUTO_LOW_RISK=true`, every `report` run applies each change with risk `low` that is not manual, not already in effect, and not previously failed or reverted. With the default (`false`) the report only proposes; nothing is changed until you press Apply in the report or run `dispatch.py apply <id>`.

To wire the guard: `dispatch.py apply guard-claude` (Claude settings), `dispatch.py apply guard-codex` (Codex hooks) or `dispatch.py apply guard-codex-home` (`$CODEX_HOME/hooks.json`). Each makes a verified backup and records the post-apply checksum; `dispatch.py undo <id>` restores it, or reports a conflict (HTTP 409 in the report UI) when a later change touched the same file. Undo later changes first, or use Undo all (reverse order).

## Magic Create

The `MAGIC_CREATE__*` keys (`SAVE_DIR`, `MODEL`, `TIMEOUT_SECONDS`, `MAX_CALLS`) are kept from v3 but are not read by v4: the local report server does not enable `/api/magic`, so the report's Magic Create tab only builds a prompt you can download.

## Verify config

```
/cc-retrospect:config
/cc-retrospect:config --json
```

## Keys that are not read

Checked against the code (2026-12): these keys load but no code path uses them yet.

| Key | Note |
|---|---|
| `THRESHOLDS__MAX_CLAUDEMD_BYTES` | no reader |
| `SCHEDULE__CADENCE` | schedule uses `DAILY`, `WEEKDAY`, `HOUR`, `MINUTE` |
| `MAGIC_CREATE__*` | see above |
| `PROJECT_OVERRIDES` | `Config.get_threshold()` exists and is tested, but no command calls it |

## Reference: all keys

<!-- config-ref:begin (generated by scripts/gen_config_docs.py) -->

| Key (config.env) | Default |
|---|---|
| `PRICING__OPUS__INPUT_PER_MTOK` | `5.0` |
| `PRICING__OPUS__OUTPUT_PER_MTOK` | `25.0` |
| `PRICING__OPUS__CACHE_CREATE_PER_MTOK` | `6.25` |
| `PRICING__OPUS__CACHE_READ_PER_MTOK` | `0.5` |
| `PRICING__SONNET__INPUT_PER_MTOK` | `3.0` |
| `PRICING__SONNET__OUTPUT_PER_MTOK` | `15.0` |
| `PRICING__SONNET__CACHE_CREATE_PER_MTOK` | `3.75` |
| `PRICING__SONNET__CACHE_READ_PER_MTOK` | `0.3` |
| `PRICING__HAIKU__INPUT_PER_MTOK` | `1.0` |
| `PRICING__HAIKU__OUTPUT_PER_MTOK` | `5.0` |
| `PRICING__HAIKU__CACHE_CREATE_PER_MTOK` | `1.25` |
| `PRICING__HAIKU__CACHE_READ_PER_MTOK` | `0.1` |
| `PRICING__MODELS` | `(built-in table)` |
| `PRICING__OPENAI_MODELS` | `(built-in table)` |
| `THRESHOLDS__LONG_SESSION_MINUTES` | `90` |
| `THRESHOLDS__LONG_SESSION_MESSAGES` | `150` |
| `THRESHOLDS__MEGA_PROMPT_CHARS` | `1000` |
| `THRESHOLDS__MEGA_PROMPT_VERY_LONG_CHARS` | `3000` |
| `THRESHOLDS__MEGA_PROMPT_NEWLINE_DENSITY` | `0.02` |
| `THRESHOLDS__MAX_SUBAGENTS_PER_SESSION` | `8` |
| `THRESHOLDS__MAX_CLAUDEMD_BYTES` | `50000` |
| `THRESHOLDS__TOOL_CHAIN_THRESHOLD` | `5` |
| `THRESHOLDS__DAILY_COST_WARNING` | `400.0` |
| `THRESHOLDS__COST_TIP_THRESHOLD` | `50.0` |
| `THRESHOLDS__FRUSTRATION_TIP_THRESHOLD` | `3` |
| `THRESHOLDS__COMPACT_NUDGE_FIRST` | `30` |
| `THRESHOLDS__COMPACT_NUDGE_SECOND` | `60` |
| `THRESHOLDS__LEARN_REFRESH_INTERVAL` | `30` |
| `THRESHOLDS__FRUSTRATION_KEYWORDS` | `["again", "ugh", "still broken", "not working", "wrong", "try again", "that's wrong", "no ", "still not", "wtf", "come on", "seriously", "sigh", "nope"]` |
| `THRESHOLDS__WASTE_WEBFETCH_DOMAINS` | `["github.com", "api.github.com"]` |
| `HINTS__SESSION_START` | `true` |
| `HINTS__PRE_TOOL` | `true` |
| `HINTS__POST_TOOL` | `true` |
| `HINTS__USER_PROMPT` | `true` |
| `HINTS__DAILY_HEALTH` | `true` |
| `HINTS__DAILY_DIGEST` | `true` |
| `HINTS__WASTE_ON_STOP` | `true` |
| `HINTS__AUTO_LEARN` | `true` |
| `HINTS__WASTE_TO_LATER` | `false` |
| `HINTS__AUTO_COMPACT` | `true` |
| `HINTS__MODEL_NUDGE` | `true` |
| `HINTS__DIGEST_ON_START` | `false` |
| `MESSAGES__PREFIX` | `[cc-retrospect]` |
| `MESSAGES__TIP_LONG_SESSION` | `Tip: Start fresh more often — your last ran {duration}.` |
| `MESSAGES__TIP_MODEL_SONNET` | `Tip: Consider /model sonnet (last session: {cost}).` |
| `MESSAGES__TIP_FRUSTRATION` | `Tip: When stuck, /clear and restate — iterating grows context and cost.` |
| `MESSAGES__TIP_SUBAGENT_OVERUSE` | `Tip: Use Grep/Read instead of spawning Agent for simple lookups.` |
| `MESSAGES__HEALTH_LONG_SESSIONS` | `Health: {count} long sessions in last 3 days (avg {avg_duration}).` |
| `MESSAGES__HEALTH_COST_VELOCITY` | `Health: Averaging {daily_cost}/day. Projected monthly: {monthly_cost}.` |
| `MESSAGES__HEALTH_NO_DATA` | `Health: No session data found — Stop hook may not be firing.` |
| `MESSAGES__DIGEST_SUMMARY` | `Yesterday: {count} sessions, {cost}, {frustrations} frustrations, {subagents} subagents, {compactions} compactions.` |
| `MESSAGES__DIGEST_MODEL_TIP` | `Model tip: {cost} spent on Opus for simple tasks — try /model sonnet.` |
| `MESSAGES__BUDGET_ALERT` | `Budget alert: {cost} spent today (threshold: {threshold}).` |
| `MESSAGES__BUDGET_WARNING` | `Budget warning: {cost} spent today (threshold: {threshold}).` |
| `MESSAGES__BUDGET_CRITICAL` | `BUDGET CRITICAL: {cost} spent today (threshold: {threshold}). Consider pausing.` |
| `MESSAGES__BUDGET_SEVERE` | `BUDGET SEVERE: {cost} spent today (threshold: {threshold}). Strongly recommend stopping.` |
| `MESSAGES__HINT_WEBFETCH_GITHUB` | `Consider using `gh` CLI instead of WebFetch for {domain} — structured output, fewer tokens.` |
| `MESSAGES__HINT_AGENT_SIMPLE` | `This looks like a simple search — try Grep or Glob directly to save a subagent spawn.` |
| `MESSAGES__HINT_BASH_CHAIN` | `Multiple consecutive Bash calls — consider combining with && or writing a script.` |
| `MESSAGES__HINT_COMPACT_FIRST` | `Session at {count}+ tool calls. Context is growing expensive — consider /compact or starting fresh.` |
| `MESSAGES__HINT_COMPACT_SECOND` | `⚠️ Session at {count}+ tool calls. You MUST run /compact now before continuing. Context bloat is wasting tokens on every message.` |
| `MESSAGES__HINT_SUBAGENT_LIMIT` | `You've spawned {count} subagents this session. Each loads the full system context. Try Grep/Read for simple lookups.` |
| `MESSAGES__HINT_MEGA_PASTE` | `Large paste detected ({chars} chars). Consider writing to a temp file and referencing it — saves tokens on every future turn.` |
| `MESSAGES__HINT_MEGA_LONG` | `Very long prompt ({chars} chars). This inflates conversation history. Consider using a file reference.` |
| `MESSAGES__WASTE_WEBFETCH` | `{count} WebFetch→GitHub (use gh CLI)` |
| `MESSAGES__WASTE_TOOL_CHAINS` | `{count} repetitive tool chains` |
| `MESSAGES__WASTE_MEGA_PROMPTS` | `{count} oversized prompts` |
| `MESSAGES__WASTE_DUP_READS` | `{count} duplicate read chains` |
| `MESSAGES__WELCOME_WITH_DATA` | `Welcome! Found {count} sessions ({cost}). Run /cc-retrospect:analyze for a full report.` |
| `MESSAGES__WELCOME_NO_DATA` | `Welcome! No session data yet. Hooks will start tracking automatically.` |
| `FILTER__EXCLUDE_PROJECTS` | `[]` |
| `FILTER__EXCLUDE_ENTRYPOINTS` | `["cc-retrospect", "cc-later"]` |
| `FILTER__EXCLUDE_SESSIONS_SHORTER_THAN` | `0` |
| `BUDGET__WARNING__THRESHOLD` | `100.0` |
| `BUDGET__WARNING__MESSAGE` | (empty) |
| `BUDGET__CRITICAL__THRESHOLD` | `300.0` |
| `BUDGET__CRITICAL__MESSAGE` | (empty) |
| `BUDGET__SEVERE__THRESHOLD` | `500.0` |
| `BUDGET__SEVERE__MESSAGE` | (empty) |
| `SCRIPTS__ON_SESSION_END` | `[]` |
| `SCRIPTS__ON_SESSION_START` | `[]` |
| `SCRIPTS__ON_BUDGET_ALERT` | `[]` |
| `SCRIPTS__ON_WASTE_DETECTED` | `[]` |
| `SCRIPTS__ON_COMPACTION` | `[]` |
| `SCRIPTS__TIMEOUT_SECONDS` | `5` |
| `NOTIFY__ENABLED` | `true` |
| `NOTIFY__USE_CLAUDE` | `true` |
| `NOTIFY__MODEL` | `haiku` |
| `NOTIFY__USE_API_KEY` | `false` |
| `NOTIFY__COOLDOWN_MINUTES` | `60` |
| `NOTIFY__BUDGET` | `true` |
| `NOTIFY__WASTE` | `true` |
| `NOTIFY__WASTE_MIN_SESSION_COST` | `5.0` |
| `STYLE__ENABLED_RULES` | `["core_style", "corrections", "approvals", "mega_paste", "frustration", "compression"]` |
| `STYLE__CUSTOM_RULES` | `[]` |
| `STYLE__CORRECTION_THRESHOLD` | `10` |
| `STYLE__FRUSTRATION_THRESHOLD` | `3.0` |
| `STYLE__MEGA_PCT_THRESHOLD` | `10.0` |
| `STYLE__TEMPLATE_PATH` | (empty) |
| `MAGIC_CREATE__SAVE_DIR` | `~/.claude/plugins/generated_scripts` |
| `MAGIC_CREATE__MODEL` | (empty) |
| `MAGIC_CREATE__TIMEOUT_SECONDS` | `120` |
| `MAGIC_CREATE__MAX_CALLS` | `60` |
| `GUARD__ENABLED` | `false` |
| `GUARD__H1` | `true` |
| `GUARD__H2` | `true` |
| `GUARD__H3` | `true` |
| `GUARD__H4` | `true` |
| `GUARD__H5` | `true` |
| `GUARD__H6` | `true` |
| `GUARD__H7` | `true` |
| `GUARD__H8` | `true` |
| `GUARD__H9` | `true` |
| `GUARD__FAIL_HINT` | `true` |
| `GUARD__EARLY_WARN` | `true` |
| `GUARD__CTX_NUDGE` | `true` |
| `GUARD__COST_ALERT` | `true` |
| `GUARD__DONE_PROOF` | `true` |
| `GUARD__CORRECTION` | `true` |
| `GUARD__HANDOFF` | `true` |
| `GUARD__BATCH_HINT` | `true` |
| `GUARD__POLL_MS` | `300000` |
| `GUARD__EARLY_CALL` | `40` |
| `GUARD__CTX_TOKENS` | `150000` |
| `GUARD__COST_EVERY` | `25` |
| `GUARD__COST_ALERTS` | `25,75,150` |
| `GUARD__BATCH_RUN` | `3` |
| `EXPERIMENT__ENABLED` | `false` |
| `EXPERIMENT__ARMS` | `reminders,caveman,rtk` |
| `EXPERIMENT__REMINDER_EVERY` | `30` |
| `APPLY__AUTO_LOW_RISK` | `false` |
| `SCHEDULE__CADENCE` | `weekly` |
| `SCHEDULE__WEEKDAY` | `1` |
| `SCHEDULE__HOUR` | `9` |
| `SCHEDULE__MINUTE` | `0` |
| `SCHEDULE__DAILY` | `false` |
| `HARNESS__CODEX_HOME` | (empty) |
| `REPORT__UI` | `inbox` |
| `REPORT__PORT` | `8737` |
| `PROJECT_OVERRIDES` | `{}` |
| `DATA_DIR` | `~/.cc-retrospect` |
| `CLAUDE_DIR` | `~/.claude` |

<!-- config-ref:end -->

## Logging

For internal diagnostics on stderr:

```env
CC_RETROSPECT_LOG_LEVEL=DEBUG
```

## Custom analyzers

Drop a `.py` file in `~/.cc-retrospect/analyzers/`:

```python
class MyAnalyzer:
    name = "my-check"
    description = "Flag sessions over budget"

    def analyze(self, sessions, config):
        from cc_retrospect.core import AnalysisResult, Recommendation
        over = [s for s in sessions if s.total_cost > 200]
        recs = [Recommendation(severity="warning", description=f"{len(over)} sessions over $200")]
        return AnalysisResult(title="Budget", recommendations=recs)
```

Auto-discovered and included in `/cc-retrospect:report`.

## Message strings

All user-facing strings are configurable via `MESSAGES__<KEY>` in config.env. Run `/cc-retrospect:config --json` and look at the `messages` section to see all available keys and their defaults.
