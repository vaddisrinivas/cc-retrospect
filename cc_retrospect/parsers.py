"""cc-retrospect parsers — JSONL reading, usage extraction, session analysis."""
from __future__ import annotations

import importlib
import json
import logging
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

from cc_retrospect.config import Config, ModelPricing
from cc_retrospect.models import UsageRecord, SessionSummary, ToolCall

logger = logging.getLogger("cc_retrospect")


def zstd_backend() -> str | None:
    """How .zst rollouts can be read: "stdlib" (Python 3.14+), "cli" (zstd binary) or None."""
    try:
        importlib.import_module("compression.zstd")
        return "stdlib"
    except ImportError:
        return "cli" if shutil.which("zstd") else None


@contextmanager
def _open_text_lines(path: Path):
    """Yield a line iterator over a text file; .zst is decompressed as a stream."""
    if path.suffix != ".zst":
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            yield f
        return
    backend = zstd_backend()
    if backend == "stdlib":
        import compression.zstd as zstd
        with zstd.open(path, "rt", encoding="utf-8", errors="replace") as f:
            yield f
    elif backend == "cli":
        proc = subprocess.Popen(["zstd", "-dc", "--quiet", str(path)], stdout=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace")
        out = proc.stdout
        assert out is not None  # stdout=PIPE
        try:
            yield out
        finally:
            out.close()
            if proc.poll() is None:
                proc.kill()
            if proc.wait() not in (0, -9):
                logger.warning("zstd exited with %s reading a compressed file", proc.returncode)
    else:
        raise OSError("no zstd support (need Python 3.14+ or the zstd binary)")


def iter_jsonl(path: Path) -> Iterator[dict]:
    if not path.exists():
        return
    try:
        with _open_text_lines(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as e:
                    logger.debug("Skipping malformed JSONL line in %s: %s", path, e)
    except (OSError, EOFError) as e:
        logger.debug("Cannot read %s: %s", path, e)


def iter_project_sessions(claude_dir: Path) -> Iterator[tuple[str, Path]]:
    projects_dir = claude_dir / "projects"
    if not projects_dir.is_dir():
        return
    for project_dir in sorted(projects_dir.iterdir()):
        if not project_dir.is_dir():
            continue
        for item in sorted(project_dir.iterdir()):
            if item.suffix == ".jsonl" and item.is_file():
                yield project_dir.name, item
            elif item.is_dir() and item.name != "memory":
                for sub_dir in [item, item / "subagents"]:
                    if sub_dir.is_dir():
                        for sub in sorted(sub_dir.iterdir()):
                            if sub.suffix == ".jsonl" and sub.is_file():
                                yield project_dir.name, sub


PARSE_V = 3  # bump when parsing/pricing changes so cached rows are re-parsed
_NO_MODEL = ("", "unknown", "<synthetic>")


_TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_creation_tokens", "cache_read_tokens")


def extract_usage(entry: dict, project: str) -> UsageRecord | None:
    if entry.get("type") != "assistant":
        return None
    msg = entry.get("message", {})
    if not isinstance(msg, dict):
        return None
    usage = msg.get("usage")
    if not usage or not isinstance(usage, dict):
        return None
    return UsageRecord(
        timestamp=entry.get("timestamp", ""), session_id=entry.get("sessionId", ""),
        project=project, model=msg.get("model") or "unknown",
        input_tokens=usage.get("input_tokens", 0), output_tokens=usage.get("output_tokens", 0),
        cache_creation_tokens=usage.get("cache_creation_input_tokens", 0),
        cache_read_tokens=usage.get("cache_read_input_tokens", 0),
        entrypoint=entry.get("entrypoint", ""), cwd=entry.get("cwd", ""),
        git_branch=entry.get("gitBranch", ""),
    )


def _pricing_for_model(model_str: str, pricing: ModelPricing):
    """Get pricing config for a model, with support for full model names."""
    m = model_str.lower()
    # Exact per-model prices first (longest prefix wins)
    for key in sorted(pricing.models, key=len, reverse=True):
        if m.startswith(key):
            return pricing.models[key]
    # Family tiers
    if "claude-opus" in m or "claude-3-opus" in m or "claude-4" in m:
        return pricing.opus
    if "claude-sonnet" in m or "claude-3-sonnet" in m:
        return pricing.sonnet
    if "claude-haiku" in m or "claude-3-haiku" in m:
        return pricing.haiku
    # Fallback to substring matching
    if "sonnet" in m: return pricing.sonnet
    if "haiku" in m: return pricing.haiku
    # Log debug for test/synthetic models, default to opus (conservative)
    if m and not m.startswith("<"):  # Don't warn on test models like <synthetic>
        if m not in ("opus", "gpt-4", "gpt-3.5"):  # known non-Claude models
            logger.debug("Unknown model string: %s, defaulting to Opus pricing", model_str)
    return pricing.opus


def compute_cost(rec: UsageRecord, pricing: ModelPricing) -> float:
    p = _pricing_for_model(rec.model, pricing)
    return (rec.input_tokens / 1e6 * p.input_per_mtok + rec.output_tokens / 1e6 * p.output_per_mtok
            + rec.cache_creation_tokens / 1e6 * p.cache_create_per_mtok
            + rec.cache_read_tokens / 1e6 * p.cache_read_per_mtok)


def analyze_session(jsonl_path: Path, project: str, config: Config) -> SessionSummary:

    session_id = first_ts = last_ts = entrypoint = cwd = git_branch = ""
    msg_count = user_count = assistant_count = total_input = total_output = 0
    total_cache_create = total_cache_read = subagent_count = mega_count = frust_count = 0
    total_cost = 0.0
    unpriced = 0
    last_model = ""
    pending_unmodeled: list[UsageRecord] = []
    seen_usage: dict[str, UsageRecord] = {}  # message.id -> max usage counted so far
    model_costs: dict[str, float] = defaultdict(float)
    tool_counts: Counter = Counter()
    frust_words: Counter = Counter()
    webfetch_domains: Counter = Counter()
    prev_tool: str | None = None
    chain_length = 0
    chain_records: list[tuple[str, int]] = []
    tool_calls: list[ToolCall] = []
    pending_tool_inputs: dict[str, ToolCall] = {}
    keywords = [k.lower() for k in config.thresholds.frustration_keywords]

    for entry in iter_jsonl(jsonl_path):
        ts = entry.get("timestamp", "")
        if ts:
            if not first_ts: first_ts = ts
            last_ts = ts
        if not session_id: session_id = entry.get("sessionId", "")
        entry_type = entry.get("type", "")

        if entry_type == "user":
            user_count += 1; msg_count += 1
            content = entry.get("message", {}).get("content", "")
            if isinstance(content, list):
                content = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
            if isinstance(content, str):
                if len(content) > config.thresholds.mega_prompt_chars: mega_count += 1
                if len(content) < 100:
                    cl = content.lower().strip()
                    for kw in keywords:
                        if kw in cl:
                            frust_count += 1; frust_words[kw.strip()] += 1; break

        elif entry_type == "assistant":
            assistant_count += 1; msg_count += 1
            if not entrypoint: entrypoint = entry.get("entrypoint", "")
            if not cwd: cwd = entry.get("cwd", "")
            if not git_branch: git_branch = entry.get("gitBranch", "")
            rec = extract_usage(entry, project)
            mid = (entry.get("message") or {}).get("id") if rec else None
            if rec and mid:
                # Claude Code writes one line per content block, each repeating the message's usage:
                # count each message once, adding only growth beyond what was already counted.
                prev = seen_usage.get(mid)
                if prev is None:
                    seen_usage[mid] = rec.model_copy()
                else:
                    grew = False
                    for f in _TOKEN_FIELDS:
                        new, old = getattr(rec, f), getattr(prev, f)
                        setattr(rec, f, max(new - old, 0))
                        if new > old:
                            setattr(prev, f, new); grew = True
                    if not grew:
                        rec = None
            if rec:
                total_input += rec.input_tokens; total_output += rec.output_tokens
                total_cache_create += rec.cache_creation_tokens; total_cache_read += rec.cache_read_tokens
                if rec.model in _NO_MODEL:
                    if last_model:
                        rec.model = last_model
                    else:
                        pending_unmodeled.append(rec)
                        rec = None
                else:
                    last_model = rec.model
                    for p in pending_unmodeled:  # earlier messages with no model take the first real one
                        p.model = last_model
                        c0 = compute_cost(p, config.pricing); total_cost += c0; model_costs[p.model] += c0
                    pending_unmodeled = []
            if rec:
                cost = compute_cost(rec, config.pricing); total_cost += cost; model_costs[rec.model] += cost
            for block in entry.get("message", {}).get("content", []):
                if not isinstance(block, dict): continue
                block_type = block.get("type")
                if block_type == "tool_use":
                    tool_name = block.get("name", "unknown")
                    tool_counts[tool_name] += 1
                    if tool_name == "Agent": subagent_count += 1
                    if tool_name == "WebFetch":
                        url = block.get("input", {}).get("url", "") if isinstance(block.get("input"), dict) else ""
                        if url:
                            try:
                                domain = urlparse(url).netloc
                                if domain: webfetch_domains[domain] += 1
                            except (ValueError, AttributeError) as e:
                                logger.warning("urlparse failed for %s: %s", url, e)
                    if tool_name == prev_tool:
                        chain_length += 1
                    else:
                        if prev_tool and chain_length >= 2: chain_records.append((prev_tool, chain_length))
                        prev_tool = tool_name; chain_length = 1
                    block_id = block.get("id", "")
                    input_data = block.get("input", {})
                    input_summary = json.dumps(input_data)[:500] if input_data else ""
                    tc = ToolCall(name=tool_name, input_summary=input_summary, ts=ts)
                    tool_calls.append(tc)
                    if block_id:
                        pending_tool_inputs[block_id] = tc
                elif block_type == "tool_result":
                    tool_use_id = block.get("tool_use_id", "")
                    if tool_use_id and tool_use_id in pending_tool_inputs:
                        tc = pending_tool_inputs.pop(tool_use_id)
                        content = block.get("content", "")
                        if isinstance(content, list):
                            content = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
                        tc.output_snippet = str(content)[:300] if content else ""
                        tc.is_error = bool(block.get("is_error", False))

    for p in pending_unmodeled:  # session never named a model: unpriced, never guessed
        unpriced += p.input_tokens + p.output_tokens + p.cache_creation_tokens + p.cache_read_tokens
    if prev_tool and chain_length >= 2: chain_records.append((prev_tool, chain_length))
    duration = 0.0
    if first_ts and last_ts:
        try:
            t1 = datetime.fromisoformat(first_ts.replace("Z", "+00:00"))
            t2 = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
            duration = max(0, (t2 - t1).total_seconds() / 60)
        except (ValueError, TypeError) as e:
            logger.debug("Could not parse timestamps in %s: %s", jsonl_path, e)

    return SessionSummary(
        session_id=session_id or jsonl_path.stem, project=project,
        start_ts=first_ts, end_ts=last_ts, duration_minutes=duration,
        message_count=msg_count, user_message_count=user_count, assistant_message_count=assistant_count,
        total_input_tokens=total_input, total_output_tokens=total_output,
        total_cache_creation_tokens=total_cache_create, total_cache_read_tokens=total_cache_read,
        total_cost=total_cost, model_breakdown=dict(model_costs), tool_counts=dict(tool_counts),
        tool_chains=chain_records, subagent_count=subagent_count,
        mega_prompt_count=mega_count, frustration_count=frust_count,
        frustration_words=dict(frust_words), webfetch_domains=dict(webfetch_domains),
        tool_calls=tool_calls,
        entrypoint=entrypoint, cwd=cwd, git_branch=git_branch,
        unpriced_tokens=unpriced, parse_v=PARSE_V, src=jsonl_path.stem,
    )


# --- Codex rollouts ($CODEX_HOME/sessions/**/rollout-*.jsonl) ---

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

    replay_until = 0  # forked/sub-agent rollouts start with a replay of the parent's history: not this session's work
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

        if etype == "session_meta":
            replay_until = int(payload.get("subagent_history_start_ordinal") or 0)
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
        elif idx < replay_until and etype in ("event_msg", "response_item"):
            if ptype == "token_count":  # keep the counter baseline so the child's own deltas start from it
                info = payload.get("info")
                tot = info.get("total_token_usage") if isinstance(info, dict) else None
                if isinstance(tot, dict):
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
