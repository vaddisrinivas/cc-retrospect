"""Codex rollout parsing ($CODEX_HOME/sessions/**/rollout-*.jsonl); re-exported from cc_retrospect.parsers."""
from __future__ import annotations

import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterator

from cc_retrospect.config import Config, ModelPricing
from cc_retrospect.models import SessionSummary, ToolCall
from cc_retrospect.parsers import PARSE_V, iter_jsonl, zstd_backend

logger = logging.getLogger("cc_retrospect")

_CODEX_SHELL_TOOLS = {"exec_command", "shell", "local_shell", "exec", "shell_command", "container.exec"}


codex_skipped_zst = 0  # .zst rollouts skipped by the last iter_codex_sessions call (no decoder)


def iter_codex_sessions(sessions_dir: Path) -> Iterator[Path]:
    """Yield rollout-*.jsonl and rollout-*.jsonl.zst; one file per rollout, .jsonl preferred."""
    global codex_skipped_zst
    codex_skipped_zst = 0
    if not sessions_dir.is_dir():
        return
    chosen: dict[str, Path] = {}
    for pattern in ("rollout-*.jsonl.zst", "rollout-*.jsonl"):  # plain overwrites zst
        for p in sessions_dir.rglob(pattern):
            if p.is_file():
                chosen[str(p.parent / p.name.removesuffix(".zst"))] = p
    paths = sorted(chosen.values())
    zst = [p for p in paths if p.suffix == ".zst"]
    if zst and zstd_backend() is None:
        codex_skipped_zst = len(zst)
        logger.warning("Skipped %d compressed Codex rollouts (.jsonl.zst): need Python 3.14+ or the zstd binary",
                       len(zst))
        paths = [p for p in paths if p.suffix != ".zst"]
    yield from paths


def codex_session_key(path: Path) -> str:
    """Rollout stem ends in the session uuid (rollout-<ts>-<uuid>); fall back to the stem."""
    stem = Path(path.name.removesuffix(".zst")).stem  # rollout-*.jsonl.zst: strip both suffixes
    m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$", stem)
    return m.group(1) if m else stem


def _codex_pricing(model: str, pricing: ModelPricing):
    """Exact model id, or id + date-like suffix. None = price unknown (never guess)."""
    m = model.lower()
    for key in sorted(pricing.openai_models, key=len, reverse=True):
        if m == key or re.fullmatch(re.escape(key) + r"-\d.*", m):
            return pricing.openai_models[key]
    return None


def _codex_cost(model: str, inp: int, cached: int, out: int, pricing: ModelPricing) -> float:
    p = _codex_pricing(model, pricing)
    if p is None:
        return 0.0
    return (max(inp - cached, 0) / 1e6 * p.input_per_mtok + cached / 1e6 * p.cache_read_per_mtok
            + out / 1e6 * p.output_per_mtok)


def _codex_cmd_summary(name: str, args) -> str:
    if isinstance(args, str):
        try: args = json.loads(args)
        except (ValueError, TypeError): return args[:500]
    if isinstance(args, dict):
        cmd = args.get("cmd", args.get("command"))
        if cmd is not None and name in _CODEX_SHELL_TOOLS:
            return (" ".join(map(str, cmd)) if isinstance(cmd, list) else str(cmd))[:500]
        return json.dumps(args)[:500]
    return str(args)[:500] if args else ""


class ForkReplay:
    """Replayed parent history at the head of a Codex rollout (sub-agent spawns and forks).

    The fork writes the parent's rows in one burst stamped with the fork time (session_meta timestamp);
    own work has later timestamps. `subagent_history_start_ordinal` marks the burst's end in sub-agent
    rollouts, but it can equal the whole file's row count while own rows follow, and vscode rollouts carry it
    on files full of own work. So a row is replay only if its index is below the ordinal (when there is one)
    AND it still carries the fork-time timestamp (+1 s). A fork with `forked_from_id` and no ordinal is the
    burst alone; if no token_count sits inside it, the first token_count is the parent's cumulative baseline.
    """

    def __init__(self) -> None:
        self.ordinal = 0
        self.fork_only = self.in_burst = self.burst_tc = self.done = False
        self.t0: float | None = None

    @staticmethod
    def _epoch(ts: str) -> float | None:
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except (ValueError, AttributeError):
            return None

    def meta(self, payload: dict, ts: str) -> None:
        self.ordinal = int(payload.get("subagent_history_start_ordinal") or 0)
        self.fork_only = bool(payload.get("forked_from_id")) and not self.ordinal
        self.t0 = self._epoch(ts) if (self.ordinal or self.fork_only) else None
        self.in_burst = self.t0 is not None

    def tick(self, ts: str) -> None:
        if self.in_burst and ts and self.t0 is not None:
            e = self._epoch(ts)
            if e is not None and e > self.t0 + 1:
                self.in_burst = False

    def replaying(self, idx: int) -> bool:
        return self.in_burst and (not self.ordinal or idx < self.ordinal)

    def baseline_only(self) -> bool:
        """True for the first own-looking token_count of a marker-less fork when the burst held none."""
        if not self.fork_only or self.done:
            return False
        self.done = True
        return not self.burst_tc


def analyze_codex_session(path: Path, config: Config | None = None) -> SessionSummary | None:
    """Parse one Codex rollout into a SessionSummary (harness="codex"); None if no usable events."""
    if config is None:
        from cc_retrospect.config import default_config
        config = default_config()
    session_id = first_ts = last_ts = cwd = git_branch = model = ""
    user_count = assistant_count = mega = frust = subagents = 0
    tin = tcached = tout = 0
    prev = (0, 0, 0)
    total_cost = 0.0
    unpriced = 0
    early: list[tuple[int, int, int]] = []  # token deltas seen before any turn_context names a model
    model_costs: dict[str, float] = defaultdict(float)
    tool_counts: Counter = Counter()
    frust_words: Counter = Counter()
    chain_records: list[tuple[str, int]] = []
    prev_tool: str | None = None
    chain = 0
    tool_calls: list[ToolCall] = []
    pending: dict[str, ToolCall] = {}
    keywords = [k.lower() for k in config.thresholds.frustration_keywords]
    seen = False

    fork = ForkReplay()  # forked/sub-agent rollouts start with a replay of the parent's history: not this session's work
    for idx, entry in enumerate(iter_jsonl(path)):
        if not isinstance(entry, dict):
            continue
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            continue
        seen = True
        ts = entry.get("timestamp", "") or ""
        if isinstance(ts, str) and ts:
            first_ts = first_ts or ts
            last_ts = ts
        etype, ptype = entry.get("type"), payload.get("type")
        fork.tick(ts)

        if etype == "session_meta":
            fork.meta(payload, ts)
            session_id = session_id or str(payload.get("id", ""))
            cwd = cwd or str(payload.get("cwd", "") or "")
            g = payload.get("git")
            if isinstance(g, dict): git_branch = git_branch or str(g.get("branch", "") or "")
        elif etype == "turn_context":
            model = str(payload.get("model") or model)
            if model and early:
                for e in early:
                    c = _codex_cost(model, e[0], e[1], e[2], config.pricing)
                    total_cost += c; model_costs[model] += c
                    if _codex_pricing(model, config.pricing) is None: unpriced += e[0] + e[2]
                early = []
            cwd = cwd or str(payload.get("cwd", "") or "")
        elif fork.replaying(idx) and etype in ("event_msg", "response_item"):
            if ptype == "token_count":  # keep the counter baseline so the child's own deltas start from it
                info = payload.get("info")
                tot = info.get("total_token_usage") if isinstance(info, dict) else None
                if isinstance(tot, dict):
                    fork.burst_tc = True
                    prev = (int(tot.get("input_tokens", 0) or 0), int(tot.get("cached_input_tokens", 0) or 0),
                            int(tot.get("output_tokens", 0) or 0))
        elif etype == "event_msg":
            if ptype == "user_message":
                user_count += 1
                text = payload.get("message", "")
                if isinstance(text, str):
                    if len(text) > config.thresholds.mega_prompt_chars: mega += 1
                    if len(text) < 100:
                        cl = text.lower().strip()
                        for kw in keywords:
                            if kw in cl:
                                frust += 1; frust_words[kw.strip()] += 1; break
            elif ptype == "token_count":
                info = payload.get("info")
                tot = info.get("total_token_usage") if isinstance(info, dict) else None
                if isinstance(tot, dict):
                    cur = (int(tot.get("input_tokens", 0) or 0), int(tot.get("cached_input_tokens", 0) or 0),
                           int(tot.get("output_tokens", 0) or 0))
                    if fork.baseline_only():  # replayed parent usage: keep as the counter baseline, no cost
                        prev = cur
                        continue
                    # totals are cumulative; a drop means the counter reset, so take it whole
                    d = tuple(c - p if c >= p else c for c, p in zip(cur, prev))
                    prev = cur
                    tin += d[0]; tcached += d[1]; tout += d[2]
                    if not model:
                        early.append((d[0], d[1], d[2]))
                    else:
                        c = _codex_cost(model, d[0], d[1], d[2], config.pricing)
                        total_cost += c; model_costs[model] += c
                        if _codex_pricing(model, config.pricing) is None: unpriced += d[0] + d[2]
            elif ptype == "exec_command_end":
                tc = pending.get(str(payload.get("call_id", "")))
                if tc is not None and payload.get("exit_code") not in (0, None):
                    tc.is_error = True
        elif etype == "response_item":
            if ptype == "message" and payload.get("role") == "assistant":
                assistant_count += 1
            elif ptype in ("function_call", "custom_tool_call", "local_shell_call"):
                raw = str(payload.get("name") or ("local_shell" if ptype == "local_shell_call" else "unknown"))
                name = "Bash" if raw in _CODEX_SHELL_TOOLS else raw
                args = payload.get("arguments", payload.get("input", payload.get("action")))
                tool_counts[name] += 1
                if raw == "spawn_agent": subagents += 1
                if name == prev_tool:
                    chain += 1
                else:
                    if prev_tool and chain >= 2: chain_records.append((prev_tool, chain))
                    prev_tool, chain = name, 1
                tc = ToolCall(name=name, input_summary=_codex_cmd_summary(raw, args), ts=ts)
                tool_calls.append(tc)
                cid = str(payload.get("call_id", ""))
                if cid: pending[cid] = tc
            elif ptype in ("function_call_output", "custom_tool_call_output"):
                tc = pending.get(str(payload.get("call_id", "")))
                out = payload.get("output")
                if tc is not None and not tc.output_snippet and out:
                    tc.output_snippet = (out if isinstance(out, str) else json.dumps(out))[:300]

    if not seen:
        return None
    for e in early:  # no model ever named: unpriced, never guessed
        unpriced += e[0] + e[2]
    if prev_tool and chain >= 2: chain_records.append((prev_tool, chain))
    duration = 0.0
    if first_ts and last_ts:
        try:
            t1 = datetime.fromisoformat(first_ts.replace("Z", "+00:00"))
            t2 = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
            duration = max(0, (t2 - t1).total_seconds() / 60)
        except (ValueError, TypeError) as e:
            logger.debug("Could not parse timestamps in %s: %s", path, e)
    return SessionSummary(
        session_id=session_id or codex_session_key(path), project=cwd.replace("/", "-") if cwd else "codex",
        start_ts=first_ts, end_ts=last_ts, duration_minutes=duration,
        message_count=user_count + assistant_count, user_message_count=user_count,
        assistant_message_count=assistant_count,
        total_input_tokens=max(tin - tcached, 0), total_output_tokens=tout,
        total_cache_read_tokens=tcached,
        total_cost=total_cost, model_breakdown=dict(model_costs), tool_counts=dict(tool_counts),
        tool_chains=chain_records, subagent_count=subagents, mega_prompt_count=mega,
        frustration_count=frust, frustration_words=dict(frust_words), tool_calls=tool_calls,
        entrypoint="codex", cwd=cwd, git_branch=git_branch, harness="codex",
        unpriced_tokens=unpriced, parse_v=PARSE_V, src=codex_session_key(path),
    )
