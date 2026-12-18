"""Map SessionSummary lists into a report.v1 dict (findings, metrics, changes, context).

Everything here is an ESTIMATE: hours come from the idle gap after each call (capped),
headline tokens and USD are session totals (USD = API-equivalent money from config pricing); savings are per-call estimates. Unpriced sessions are counted, never $0.
"""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from cc_retrospect.config import Config

CAP_SECONDS = 600
DAILY_DAYS = 90
SHELL_TOOLS = {"exec_command", "Bash", "shell", "bash", "local_shell", "shell_command"}
HARNESSES = ("claude", "codex")
_CMD_RE = re.compile(r'"(?:command|cmd)"\s*:\s*"((?:[^"\\]|\\.)*)')
_ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")


def _harness_of(s) -> str:
    h = getattr(s, "harness", "claude")
    return h if h in HARNESSES else "claude"


def _command(input_summary: str) -> str:
    """Shell command text from a (possibly truncated) JSON input dump; '' if none."""
    try:
        data = json.loads(input_summary)
    except (ValueError, TypeError):
        m = _CMD_RE.search(input_summary or "")
        if not m:
            return ""
        try:
            return json.loads('"' + m.group(1) + '"')
        except ValueError:
            return m.group(1)
    if isinstance(data, dict):
        c = data.get("command", data.get("cmd", ""))
        return " ".join(map(str, c)) if isinstance(c, list) else str(c or "")
    return ""


def call_key(name: str, input_summary: str) -> tuple[str, str]:
    """(key, raw command). Key is a command family for shell tools, else the tool name."""
    if name not in SHELL_TOOLS:
        return name, ""
    cmd = _command(input_summary).strip()
    seg = cmd
    while True:  # strip leading `cd X &&`
        m = re.match(r"cd\s+\S+\s*(?:&&|;)\s*(.*)", seg, re.S)
        if not m:
            break
        seg = m.group(1)
    toks = seg.split()
    while toks and _ENV_RE.match(toks[0]):
        toks = toks[1:]
    if not toks:
        return "shell", cmd
    word = os.path.basename(toks[0])
    if word == "git":
        rest, i = toks[1:], 0
        while i < len(rest) and rest[i].startswith("-"):
            i += 2 if rest[i] in ("-C", "-c") else 1
        return ("git " + rest[i] if i < len(rest) else "git"), cmd
    if word == "sed":
        flag = next((t for t in toks[1:] if t.startswith("-")), "")
        return (f"sed {flag}" if flag else "sed"), cmd
    if word in ("python", "python3", "node") and ("<<" in seg or (len(toks) > 1 and toks[1] == "-")):
        return f"{word} -(stdin)", cmd
    return word, cmd


def _ts(v: str) -> datetime | None:
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _price(config: Config, session) -> float | None:
    """Input USD per Mtok for the session's dominant model; None if unknown."""
    bd = getattr(session, "model_breakdown", None) or {}
    if not bd:
        return None
    model = max(bd, key=lambda m: bd[m])
    p = config.pricing
    best = max((k for k in p.models if model.startswith(k)), key=len, default=None)
    if best:
        return p.models[best].input_per_mtok
    best = max((k for k in p.openai_models if model == k or model.startswith(k + "-")), key=len, default=None)
    if best:
        return p.openai_models[best].input_per_mtok
    for fam in ("opus", "sonnet", "haiku"):
        if fam in model:
            return getattr(p, fam).input_per_mtok
    return None


def _session_totals(s) -> dict:
    """Session-level usage. input/output/cache_write are 'billed' tokens; cache_read is reported apart.
    usd is the parser's API-equivalent cost; None when nothing could be priced (never a silent $0)."""
    inp, out, cw, cr = s.total_input_tokens, s.total_output_tokens, s.total_cache_creation_tokens, s.total_cache_read_tokens
    billed = inp + out + cw
    unpriced = getattr(s, "unpriced_tokens", 0) or 0
    if billed + cr == 0:
        usd, partial = 0.0, False
    elif s.total_cost > 0:
        usd, partial = s.total_cost, unpriced > 0
    else:
        usd, partial = None, True
    return {"tokens": billed, "cache_read": cr, "usd": usd, "partial": partial}


def _classify(defs: list[dict], key: str, cmd: str) -> str | None:
    for d in defs:
        if "keys" in d and re.search(d["keys"], key):
            return d["id"]
        if "cmd" in d and cmd and re.search(d["cmd"], cmd):
            return d["id"]
    return None


def _new() -> dict:
    return {"calls": 0, "hours": 0.0, "tokens": 0.0, "usd": 0.0, "daily": defaultdict(float), "keys": defaultdict(int)}


def _add(acc: dict, hours: float, tokens: float, usd: float, day: str, key: str) -> None:
    acc["calls"] += 1
    acc["hours"] += hours
    acc["tokens"] += tokens
    acc["usd"] += usd
    acc["daily"][day] += hours
    acc["keys"][key] += 1


def _tail_days(d: dict, n: int = DAILY_DAYS) -> list[str]:
    return sorted(d)[-n:]


_HOME_PREFIX = re.compile(r"^-(?:Users|home)-[^-]+(?:-|$)(?:(?:Projects|Documents)-)?")


def _short_project(name: str) -> str:
    """Drop an encoded home-dir prefix ("-Users-x-Projects-app" -> "app") so reports carry no account names."""
    return _HOME_PREFIX.sub("", name or "") or "home"


def _hours(fnd: dict, fid: str, harnesses: list[str]) -> float:
    return sum(fnd.get(fid, {}).get(h, {}).get("hours", 0.0) for h in harnesses)


def _escalations(rows: list, fnd: dict) -> list:
    """Drop escalation entries (those with `when`) whose condition is unmet; narrow shown ones to the harnesses their base covers.

    when = {applied: [ids], finding: id, min_hours: N}: some base change is applied and the finding still costs
    >= N hours on the harnesses that base covers. An escalation already applied stays visible so it can be undone.
    Its saves are the extra fraction on top of the base, so the per-(finding, harness) cover sum stays <= 1: no double counting.
    """
    covered = {c["id"]: set(c["harness"]) for c, st, _r, _u in rows if st == "applied"}
    out = []
    for row in rows:
        c, st = row[0], row[1]
        w = c.get("when")
        if not w:
            out.append(row)
            continue
        bases = [w["applied"]] if isinstance(w["applied"], str) else w["applied"]
        eff = [h for h in c["harness"] if any(h in covered.get(b, ()) for b in bases)]
        if eff and _hours(fnd, w["finding"], eff) >= w["min_hours"]:
            out.append(({**c, "harness": eff}, *row[1:]))
        elif st == "applied":
            out.append(row)
    return out


def build_diary_days(sessions: list, config: Config) -> dict:
    """extras.diary.days from sessions. cost is null when no session that day has a known model price
    (never $0 for unknown); unpriced_sessions counts the rest. Prose fields are left to the consumer."""
    by: dict[str, list] = defaultdict(list)
    for s in sessions:
        if s.start_ts:
            by[s.start_ts[:10]].append(s)
    t = config.thresholds
    out = {}
    for day in sorted(by):
        ss = by[day]
        priced = [s for s in ss if _price(config, s) is not None]
        cost = round(sum(s.total_cost for s in priced), 2) if priced else None
        proj, mod, tools = defaultdict(float), defaultdict(float), defaultdict(int)
        for s in ss:
            proj[_short_project(s.project)] += s.total_cost if s in priced else 0.0
            for m, c in s.model_breakdown.items():
                mod[m] += c
            for n, c in s.tool_counts.items():
                tools[n] += c
        tier = None
        if cost is not None:
            tier = "spike" if cost >= t.daily_cost_warning else "heavy" if cost >= t.cost_tip_threshold else "active" if cost >= 10 else "calm"
        top = lambda d, n: [[k, round(v, 2)] for k, v in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]  # noqa: E731
        out[day] = {
            "cost": cost, "unpriced_sessions": len(ss) - len(priced), "session_count": len(ss),
            "duration_minutes": round(sum(s.duration_minutes for s in ss), 1), "cost_tier": tier,
            "frustrations": sum(s.frustration_count for s in ss), "messages": sum(s.message_count for s in ss),
            "subagents": sum(s.subagent_count for s in ss),
            "top_projects": top(proj, 3), "top_models": top(mod, 3), "top_tools": [[k, v] for k, v in sorted(tools.items(), key=lambda kv: (-kv[1], kv[0]))[:5]],
        }
    return out


def build_context() -> dict:
    ctx: dict = {}
    cdir = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    for fp, k, div in ((cdir / "CLAUDE.md", "claude_user_tokens", 4), (codex / "AGENTS.md", "codex_agents_md_bytes", 1)):
        try:
            n = fp.stat().st_size
        except OSError:
            continue
        if n:
            ctx[k] = n // div
    return ctx


def build_report_dict(
    sessions: list,
    config: Config,
    changes: list[dict],
    finding_defs: list[dict],
    *,
    detect_fn: Callable[[dict], bool] | None = None,
    state_fn: Callable[[str], dict | str | None] | None = None,
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(timezone.utc)
    meta = {d["id"]: d for d in finding_defs}
    fnd: dict[str, dict[str, dict]] = defaultdict(lambda: defaultdict(_new))  # id -> harness -> acc
    har: dict[str, dict] = {h: _new() for h in HARNESSES}
    har_sessions: dict[str, int] = defaultdict(int)
    har_day: dict[str, dict[str, dict]] = {h: defaultdict(lambda: {"calls": 0, "est_hours": 0.0, "est_tokens": 0.0}) for h in HARNESSES}
    cats: dict[str, dict[str, float]] = {h: defaultdict(float) for h in HARNESSES}
    tot_h: dict[str, dict] = {h: {"tokens": 0, "cache_read": 0, "usd": 0.0} for h in HARNESSES}
    unpriced = partial = 0
    extra: dict[str, dict[str, int]] = {"waste-webfetch-github": defaultdict(int), "repeat-tool-chains": defaultdict(int)}
    dates: list[str] = []
    thr = config.thresholds

    for s in sessions:
        h = _harness_of(s)
        har_sessions[h] += 1
        price = _price(config, s)
        st = _session_totals(s)
        if st["usd"] is None:
            unpriced += 1
        elif st["partial"]:
            partial += 1
        tot_h[h]["tokens"] += st["tokens"]
        tot_h[h]["cache_read"] += st["cache_read"]
        tot_h[h]["usd"] += st["usd"] or 0.0
        if s.start_ts:
            dates.append(s.start_ts[:10])
        calls = sorted(s.tool_calls, key=lambda c: c.ts)
        stamps = [_ts(c.ts) for c in calls]
        for i, c in enumerate(calls):
            gap = 0.0
            t0, t1 = stamps[i], stamps[i + 1] if i + 1 < len(calls) else None
            if t0 is not None and t1 is not None:
                gap = min(max((t1 - t0).total_seconds(), 0.0), CAP_SECONDS)
            hours = gap / 3600
            tokens = (len(c.input_summary) + len(c.output_snippet)) / 4
            usd = tokens / 1e6 * price if price is not None else 0.0
            day = (c.ts or s.start_ts)[:10]
            key, cmd = call_key(c.name, c.input_summary)
            _add(har[h], hours, tokens, usd, day, key)
            d = har_day[h][day]
            d["calls"] += 1
            d["est_hours"] += hours
            d["est_tokens"] += tokens
            fid = _classify(finding_defs, key, cmd)
            if fid:
                _add(fnd[fid][h], hours, tokens, usd, day, key)
                cats[h][meta[fid]["category"]] += hours
            else:
                cats[h]["tools"] += hours
        for dom, n in s.webfetch_domains.items():
            if dom in thr.waste_webfetch_domains:
                extra["waste-webfetch-github"][h] += n
        for _name, n in s.tool_chains:
            if n >= thr.tool_chain_threshold:
                extra["repeat-tool-chains"][h] += n

    def hv(a: dict) -> dict:
        return {"calls": a["calls"], "est_hours": round(a["hours"], 2), "est_tokens": round(a["tokens"]), "est_usd": round(a["usd"], 2)}

    def hv_h(h: str) -> dict:
        # harness row: hours and calls are per tool call; tokens and usd are session totals
        return {**hv(har[h]), "est_tokens": tot_h[h]["tokens"], "est_usd": round(tot_h[h]["usd"], 2),
                "cache_read_tokens": tot_h[h]["cache_read"]}

    findings = []
    for fid, per in fnd.items():
        d = meta[fid]
        tot = _new()
        for a in per.values():
            for k in ("calls", "hours", "tokens", "usd"):
                tot[k] += a[k]
            for k, v in a["daily"].items():
                tot["daily"][k] += v
            for k, v in a["keys"].items():
                tot["keys"][k] += v
        findings.append({
            "id": fid, "label": d["label"][:24], "category": d["category"],
            "harness": "both" if len(per) > 1 else next(iter(per)), **hv(tot),
            "daily": [{"date": k, "value": round(tot["daily"][k], 3)} for k in _tail_days(tot["daily"])],
            "top": [{"label": k, "value": v} for k, v in sorted(tot["keys"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]],
        })
    for fid, label, cat in (("waste-webfetch-github", "WebFetch to GitHub", "tools"), ("repeat-tool-chains", "Repeated tool chains", "repeats")):
        per = extra[fid]
        if per:
            findings.append({"id": fid, "label": label, "category": cat, "harness": "both" if len(per) > 1 else next(iter(per)),
                             "calls": sum(per.values()), "est_hours": 0.0, "est_tokens": 0, "est_usd": 0.0})

    harnesses = []
    for h in HARNESSES:
        a = har[h]
        if not har_sessions[h]:
            continue
        harnesses.append({
            "id": h, "version": "unknown", "sessions": har_sessions[h], **hv_h(h),
            "daily": [{"date": k, **{m: (round(v, 3) if isinstance(v, float) else v) for m, v in har_day[h][k].items()}} for k in _tail_days(har_day[h])],
            "categories": [{"label": k, "value": round(v, 3)} for k, v in sorted(cats[h].items(), key=lambda kv: (-kv[1], kv[0]))[:8]],
        })

    # status, then normalized savings
    rows = []
    for c in changes:
        info = state_fn(c["id"]) if state_fn else None
        if isinstance(info, str):
            info = {"status": info}
        info = info or {}
        st = info.get("status")
        # reverted = back to the pre-apply state: offered again, but labelled so the UI leaves it unticked
        if st not in ("failed", "manual", "conflict"):
            st = "applied" if (detect_fn and detect_fn(c)) else ("reverted" if st == "reverted" else "proposed")
        rows.append((c, st, info.get("reason"), bool(st == "applied" and info.get("backup"))))
    rows = _escalations(rows, fnd)
    cover: dict[tuple[str, str], float] = defaultdict(float)
    for c, st, _r, _u in rows:
        if st in ("applied", "proposed", "reverted"):
            for fid, fr in c.get("saves", {}).items():
                for h in c["harness"]:
                    cover[(fid, h)] += fr
    out_changes = []
    total = {"hours": 0.0, "tokens": 0.0, "usd": 0.0, "actions": 0.0}
    for c, st, reason, undoable in rows:
        sv = {"hours": 0.0, "tokens": 0.0, "usd": 0.0, "actions": 0.0}
        for fid, fr in c.get("saves", {}).items():
            for h in c["harness"]:
                a = fnd.get(fid, {}).get(h)
                if not a:
                    continue
                f2 = fr / max(1.0, cover[(fid, h)])
                sv["hours"] += f2 * a["hours"]
                sv["tokens"] += f2 * a["tokens"]
                sv["usd"] += f2 * a["usd"]
                sv["actions"] += f2 * a["calls"]
        if st in ("applied", "proposed", "reverted"):
            for k in total:
                total[k] += sv[k]
        out_changes.append({
            "id": c["id"], "label": c["label"][:24], "mechanism": c["mechanism"], "harness": list(c["harness"]),
            "finding_ids": list(c.get("saves", {})), "targets": list(c.get("targets", [])),
            "saving": {"hours": round(sv["hours"], 2), "tokens": round(sv["tokens"]), "usd": round(sv["usd"], 2), "actions": round(sv["actions"])},
            "risk": c.get("risk", "low"), "status": st, "undoable": undoable, "evidence": c.get("evidence", "estimate"),
            **({"why": c["why"].format(hours=f"{_hours(fnd, c['when']['finding'], c['harness']):.0f}")} if c.get("why") and c.get("when") else {}),
            **({"reason": str(reason)[:500]} if reason and st in ("failed", "manual", "conflict") else {}),
        })

    b = {"hours": sum(a["hours"] for a in har.values()), "tokens": float(sum(t["tokens"] for t in tot_h.values())),
         "usd": sum(t["usd"] for t in tot_h.values()), "actions": sum(a["calls"] for a in har.values())}

    def ba(k: str, unit: str, nd: int | None) -> dict:
        before, after = b[k], max(b[k] - total[k], 0.0)
        return {"before": round(before, nd) if nd is not None else round(before), "after": round(after, nd) if nd is not None else round(after), "unit": unit}

    today = now.strftime("%Y-%m-%d")
    report = {
        "version": "1.0.0",
        "generated_at": now.replace(microsecond=0).isoformat(),
        "window": {"from": min(dates) if dates else today, "to": max(dates) if dates else today},
        "harnesses": harnesses,
        "metrics": {"hours": ba("hours", "h", 2), "tokens": ba("tokens", "tok", None), "usd": ba("usd", "USD", 2), "actions": ba("actions", "calls", None)},
        "findings": findings,
        "changes": out_changes,
        "method": {
            "time": f"ESTIMATE: idle gap after each tool call to the next call in the same session, capped at {CAP_SECONDS}s.",
            "tokens": "MEASURED from session logs: input + output + cache-write tokens summed over all sessions (cache-read tokens are reported apart as cache_read_tokens per harness). "
                      "Savings are ESTIMATES from tool-call text length / 4.",
            "usd": "ESTIMATE: API-equivalent money, each session's input, output, cache-write and cache-read tokens at the config price of the model that produced them; not what a subscription bills."
                   + (f" {unpriced} session(s) had no known price and are left out (unknown, not $0)." if unpriced else "")
                   + (f" {partial} session(s) are partly priced (lower bound)." if partial else "")
                   + " Savings are before minus the findings' attributable share.",
            "actions": "Tool calls. WebFetch-to-GitHub and repeated-tool-chain findings are counted, not timed (hours, tokens, usd = 0, unmeasured).",
        },
    }
    days = build_diary_days(sessions, config)
    if days:
        report["extras"] = {"diary": {"days": days}}
    ctx = build_context()
    if ctx:
        report["context"] = ctx
    return report
