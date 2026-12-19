"""cc-retrospect commands — CLI entry points for all /commands."""
from __future__ import annotations

import json
import time
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cc_retrospect.config import Config, load_config
from cc_retrospect.cache import load_all_sessions
from cc_retrospect.analyzers import get_analyzers, CostAnalyzer, HabitsAnalyzer, HealthAnalyzer, TipsAnalyzer, WasteAnalyzer, CompareAnalyzer, SavingsAnalyzer, ModelAnalyzer, TrendAnalyzer, WeeklyReviewAnalyzer
from cc_retrospect.utils import _render, _fmt_cost, _fmt_tokens, _fmt_duration, display_project, _filter_sessions


def _get_confirmation(prompt: str) -> bool:
    """Request 'y' confirmation from TTY. Return True if TTY and user confirms, else True (non-TTY)."""
    if not sys.stdin.isatty():
        return True
    try:
        response = input(f"{prompt} [y/N]: ").strip().lower()
        return response == 'y'
    except (EOFError, KeyboardInterrupt):
        return False


def _print_progress(count: int, label: str = "items", threshold: int = 50) -> None:
    """Print progress message every `threshold` items."""
    if count % threshold == 0 and count > 0:
        print(f"Scanning... {count} {label}", file=sys.stderr)


def _format_bytes(size: int) -> str:
    """Human readable file size."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _path_status(path: Path) -> str:
    return "ok" if path.exists() else "missing"


def _doctor_snapshot(config: Config) -> dict[str, str | int | bool]:
    """Collect install and runtime health signals for status/doctor."""
    root = Path(__file__).resolve().parent.parent
    hooks_manifest = root / "hooks" / "hooks.json"
    settings_path = config.claude_dir / "settings.json"
    cache_path = config.data_dir / "sessions.jsonl"
    config_path = config.data_dir / "config.env"
    command_dir = root / "commands"
    command_files = len(list(command_dir.glob("*.md"))) if command_dir.exists() else 0
    cache_size = cache_path.stat().st_size if cache_path.exists() else 0

    settings_mentions = 0
    settings_found = settings_path.exists()
    if settings_found:
        try:
            settings_mentions = settings_path.read_text(encoding="utf-8").count("cc-retrospect")
        except OSError:
            settings_mentions = 0

    reports_dir = config.data_dir / "reports"
    report_count = len([d for d in reports_dir.iterdir() if d.is_dir()]) if reports_dir.is_dir() else 0

    return {
        "data_dir": str(config.data_dir),
        "data_dir_ok": config.data_dir.exists(),
        "config_path": str(config_path),
        "config_found": config_path.exists(),
        "claude_dir": str(config.claude_dir),
        "settings_path": str(settings_path),
        "settings_found": settings_found,
        "settings_hook_mentions": settings_mentions,
        "hooks_manifest": str(hooks_manifest),
        "hooks_manifest_ok": hooks_manifest.exists(),
        "cache_path": str(cache_path),
        "cache_size_bytes": cache_size,
        "cache_size": _format_bytes(cache_size),
        "command_files": command_files,
        "reports_dir": str(reports_dir),
        "report_count": report_count,
    }


def run_cost(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Cost breakdown by project, model, and time period."""
    payload = payload or {}
    return _render(CostAnalyzer, payload, config=config)


def run_habits(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Usage patterns: session lengths, peak hours, tool usage."""
    payload = payload or {}
    return _render(HabitsAnalyzer, payload, config=config)


def run_health(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Health checks: session length, cost velocity, cache rate."""
    payload = payload or {}
    return _render(HealthAnalyzer, payload, config=config)


def run_tips(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Context-aware tips based on recent session patterns."""
    payload = payload or {}
    return _render(TipsAnalyzer, payload, config=config)


def run_waste(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Detect token waste: GitHub fetches, tool chains, wrong model."""
    payload = payload or {}
    return _render(WasteAnalyzer, payload, config=config)


def run_compare(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Compare this week vs last week usage."""
    payload = payload or {}
    return _render(CompareAnalyzer, payload, config=config)


def run_report(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Full analysis report — runs all analyzers, saves markdown to ~/.cc-retrospect/reports/ and prints. Use for archiving or sharing. See also: run_all (JSON output only)."""
    payload = payload or {}
    config = config or load_config()
    sessions = load_all_sessions(config)
    sessions = _filter_sessions(sessions, project=payload.get("project"), days=payload.get("days"), config=config)
    now = datetime.now(timezone.utc)
    parts = [f"# cc-retrospect Report\n\nGenerated: {now.isoformat()}\n"]
    for a in get_analyzers(config):
        parts.append(a.analyze(sessions, config).render_markdown())
    report = "\n---\n\n".join(parts)
    reports_dir = config.data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"report-{now.strftime('%Y-%m-%dT%H-%M-%S')}.md"
    report_path.write_text(report, encoding="utf-8")
    print(f"Report saved to {report_path}")
    print(report)
    return 0


def run_savings(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Per-habit savings projections based on actual usage."""
    payload = payload or {}
    return _render(SavingsAnalyzer, payload, config=config)


def run_model_efficiency(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Analyze model usage efficiency and mismatches."""
    payload = payload or {}
    return _render(ModelAnalyzer, payload, config=config)


def run_weekly(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Weekly Agent Review: spend, habits, and rules for CLAUDE.md/AGENTS.md."""
    payload = payload or {}
    payload.setdefault("days", 7)
    return _render(WeeklyReviewAnalyzer, payload, config=config)


def run_digest(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Daily digest: yesterday's sessions analyzed with savings + model efficiency."""
    from cc_retrospect.hooks import _load_compactions

    payload = payload or {}
    config = config or load_config()
    sessions = load_all_sessions(config)
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    day_sessions = [s for s in sessions if s.start_ts and s.start_ts[:10] == yesterday]
    if not day_sessions:
        print(f"{config.messages.prefix} No sessions found for {yesterday}.")
        return 0
    parts = [f"## {config.messages.prefix} Daily Digest ({yesterday})", ""]
    day_cost = sum(s.total_cost for s in day_sessions)
    day_msgs = sum(s.message_count for s in day_sessions)
    day_frust = sum(s.frustration_count for s in day_sessions)
    day_subs = sum(s.subagent_count for s in day_sessions)
    compactions = _load_compactions(config, since=yesterday)
    parts.append(f"**{len(day_sessions)} sessions** | {_fmt_cost(day_cost)} | {day_msgs} msgs | {day_frust} frustrations | {day_subs} subagents | {len(compactions)} compactions")
    parts.append("")
    # Model efficiency for the day
    model_result = ModelAnalyzer().analyze(day_sessions, config)
    parts.append(model_result.render_markdown())
    # Savings for the day
    savings_result = SavingsAnalyzer().analyze(day_sessions, config)
    parts.append(savings_result.render_markdown())
    # Top 3 most expensive sessions
    expensive = sorted(day_sessions, key=lambda s: s.total_cost, reverse=True)[:3]
    if expensive:
        parts.append("### Most Expensive Sessions")
        parts.append("")
        for s in expensive:
            models = ", ".join(f"{m}: {_fmt_cost(c)}" for m, c in sorted(s.model_breakdown.items(), key=lambda x: x[1], reverse=True))
            parts.append(f"- **{display_project(s.project)}**: {_fmt_cost(s.total_cost)}, {_fmt_duration(s.duration_minutes)}, {s.message_count} msgs ({models})")
        parts.append("")
    # Compaction summary
    if compactions:
        total_freed = sum(c.get("tokens_freed", 0) for c in compactions)
        parts.append(f"### Compactions: {len(compactions)} events, {_fmt_tokens(total_freed)} tokens freed")
        parts.append("")
    print("\n".join(parts))
    return 0


def run_hints(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Show current hint/nudge configuration."""
    payload = payload or {}
    config = config or load_config()
    lines = [
        "## cc-retrospect Hint Settings", "",
        f"  session_start   {'on ' if config.hints.session_start else 'off'}  — summary at session start  (HINTS__SESSION_START)",
        f"  pre_tool        {'on ' if config.hints.pre_tool else 'off'}  — hints before tool calls     (HINTS__PRE_TOOL)",
        f"  post_tool       {'on ' if config.hints.post_tool else 'off'}  — compaction + subagent nudge (HINTS__POST_TOOL)",
        "", "To change, add to ~/.cc-retrospect/config.env:",
        "  HINTS__SESSION_START=true",
        "  HINTS__PRE_TOOL=true",
        "  HINTS__POST_TOOL=true",
    ]
    print("\n".join(lines))
    return 0


def run_status(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Plugin health check — verify install, hooks, data, deps."""
    from cc_retrospect.parsers import iter_jsonl

    payload = payload or {}
    config = config or load_config()
    doctor = _doctor_snapshot(config)
    lines = ["## cc-retrospect Status", ""]
    # Data dir
    data_exists = config.data_dir.exists()
    lines.append(f"Data directory: {config.data_dir} ({'exists' if data_exists else 'MISSING'})")
    lines.append(f"Reports: {doctor['reports_dir']} ({doctor['report_count']} saved)")
    # Session count
    cache_path = config.data_dir / "sessions.jsonl"
    session_count = 0
    if cache_path.exists():
        for _ in iter_jsonl(cache_path):
            session_count += 1
            if payload.get("verbose"):
                _print_progress(session_count, "sessions")
    if session_count == 0:
        lines.append("Cached sessions: No sessions yet")
    else:
        lines.append(f"Cached sessions: {session_count}")
    lines.append(f"Cache size: {doctor['cache_size']}")
    # Config file
    config_path = config.data_dir / "config.env"
    lines.append(f"Config file: {config_path} ({'found' if config_path.exists() else 'not found (using defaults)'})")
    lines.append(f"Hook manifest: {doctor['hooks_manifest']} ({_path_status(Path(str(doctor['hooks_manifest'])))})")
    if doctor["settings_found"]:
        lines.append(f"Claude settings: {doctor['settings_path']} ({doctor['settings_hook_mentions']} cc-retrospect references)")
    else:
        lines.append(f"Claude settings: {doctor['settings_path']} (not found)")
    # Compactions
    comp_path = config.data_dir / "compactions.jsonl"
    comp_count = sum(1 for _ in iter_jsonl(comp_path)) if comp_path.exists() else 0
    lines.append(f"Compaction events logged: {comp_count}")
    # Trends
    trends_path = config.data_dir / "trends.jsonl"
    trend_count = sum(1 for _ in iter_jsonl(trends_path)) if trends_path.exists() else 0
    lines.append(f"Weekly trend snapshots: {trend_count}")
    # Last session
    state_path = config.data_dir / "state.json"
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
            last_ts = state.get('last_ts', 'unknown')
            if last_ts != 'unknown':
                last_ts = last_ts[:16]
            lines.append(f"Last session: {last_ts} ({display_project(state.get('last_project', '?'))})")
        except (json.JSONDecodeError, OSError): pass
    # Deps
    try:
        import pydantic; lines.append(f"pydantic: {pydantic.__version__}")
    except ImportError: lines.append("pydantic: NOT INSTALLED")
    try:
        import pydantic_settings; lines.append(f"pydantic-settings: {pydantic_settings.__version__}")
    except ImportError: lines.append("pydantic-settings: NOT INSTALLED")
    lines.append("")
    print("\n".join(lines))
    return 0


def run_doctor(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Install doctor — show hook, report, config, cache, and command health."""
    payload = payload or {}
    config = config or load_config()
    snap = _doctor_snapshot(config)
    if payload.get("json"):
        print(json.dumps(snap, indent=2, default=str))
        return 0

    rows = [
        ("Data dir", f"{snap['data_dir']} ({'ok' if snap['data_dir_ok'] else 'missing'})"),
        ("Config", f"{snap['config_path']} ({'found' if snap['config_found'] else 'defaults'})"),
        ("Claude dir", str(snap["claude_dir"])),
        ("Settings", f"{snap['settings_path']} ({'found' if snap['settings_found'] else 'not found'})"),
        ("Hook refs", str(snap["settings_hook_mentions"])),
        ("Hook manifest", f"{snap['hooks_manifest']} ({'ok' if snap['hooks_manifest_ok'] else 'missing'})"),
        ("Reports", f"{snap['reports_dir']} ({snap['report_count']} saved)"),
        ("Cache", f"{snap['cache_path']} ({snap['cache_size']})"),
        ("Command files", str(snap["command_files"])),
    ]
    lines = ["## cc-retrospect Doctor", "", "| Check | Result |", "|-------|--------|"]
    lines.extend(f"| {label} | {value} |" for label, value in rows)
    lines.append("")
    if not snap["settings_found"]:
        lines.append("- [~] Claude settings.json not found. If this is a marketplace install, run status from inside Claude Code after install.")
    elif int(snap["settings_hook_mentions"]) == 0:
        lines.append("- [~] settings.json has no cc-retrospect hook references. Reinstall or run the installer.")
    if not snap["report_count"]:
        lines.append("- [i] No reports yet. Run `/cc-retrospect:report` to build one.")
    if snap["hooks_manifest_ok"] and int(snap["command_files"]) >= 20:
        lines.append("- [i] Local plugin files look present.")
    print("\n".join(lines))
    return 0


def run_export(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Export all session data as JSON to stdout."""
    payload = payload or {}
    config = config or load_config()
    sessions = load_all_sessions(config)
    print(json.dumps([s.model_dump() for s in sessions], default=str))
    return 0


def run_trends(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Weekly trend tracking with optional backfill."""
    from cc_retrospect.hooks import _backfill_trends

    payload = payload or {}
    if payload.get("backfill"):
        config = config or load_config()
        _backfill_trends(config)
        return 0
    return _render(TrendAnalyzer, payload, config=config)


def run_reset(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Clear all cached data files. Sessions are re-scanned on next command."""
    payload = payload or {}
    config = config or load_config()
    cleared = []
    files_to_clear = ("sessions.jsonl", "state.json", "live_session.json", "compactions.jsonl", "trends.jsonl")

    # Print what will be deleted
    existing = [name for name in files_to_clear if (config.data_dir / name).exists()]
    if existing:
        print(f"[cc-retrospect] Will delete: {', '.join(existing)}")
        if not _get_confirmation("Confirm deletion"):
            print("[cc-retrospect] Reset cancelled.")
            return 0

    for name in files_to_clear:
        path = config.data_dir / name
        if path.exists():
            path.unlink()
            cleared.append(name)
    if cleared:
        print(f"[cc-retrospect] Cleared: {', '.join(cleared)}")
    else:
        print("[cc-retrospect] Nothing to clear.")
    return 0


def run_config(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Show current config values (defaults + overrides from config.env)."""
    payload = payload or {}
    config = config or load_config()
    lines = ["## cc-retrospect Configuration", ""]
    config_path = config.data_dir / "config.env"
    lines.append(f"Config file: {config_path} ({'found' if config_path.exists() else 'not found — using defaults'})")
    lines.append("")
    lines.append("### Pricing ($/MTok)")
    for model_name in ("opus", "sonnet", "haiku"):
        p = getattr(config.pricing, model_name)
        lines.append(f"  {model_name}: input={p.input_per_mtok} output={p.output_per_mtok} cache_create={p.cache_create_per_mtok} cache_read={p.cache_read_per_mtok}")
    lines.append("")
    lines.append("### Thresholds")
    for field, val in config.thresholds.model_dump().items():
        if field not in ("frustration_keywords", "waste_webfetch_domains"):
            lines.append(f"  {field}: {val}")
    lines.append(f"  waste_webfetch_domains: {', '.join(config.thresholds.waste_webfetch_domains)}")
    lines.append("")
    lines.append("### Hints (which hooks produce output)")
    for field, val in config.hints.model_dump().items():
        lines.append(f"  {field}: {'on' if val else 'off'}")
    lines.append("")
    lines.append("### Data")
    lines.append(f"  data_dir: {config.data_dir}")
    lines.append(f"  claude_dir: {config.claude_dir}")
    lines.append("")
    if payload.get("json"):
        print(config.model_dump_json(indent=2))
    else:
        print("\n".join(lines))
    return 0


def run_uninstall(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Remove cc-retrospect hooks and plugin registration from settings.json."""
    payload = payload or {}
    config = config or load_config()
    settings_path = config.claude_dir / "settings.json"
    if not settings_path.exists():
        print("[cc-retrospect] No settings.json found.")
        return 0
    try:
        settings = json.loads(settings_path.read_text())
    except (json.JSONDecodeError, OSError) as e:
        print(f"[cc-retrospect] Could not read settings.json: {e}")
        return 1
    changed = False
    # Remove hooks referencing cc-retrospect
    hooks = settings.get("hooks", {})
    for event in list(hooks.keys()):
        handlers = hooks[event]
        filtered = []
        for handler in handlers:
            hook_list = handler.get("hooks", [])
            clean = [h for h in hook_list if "cc-retrospect" not in h.get("command", "") and "dispatch.py" not in h.get("command", "")]
            if clean:
                handler["hooks"] = clean
                filtered.append(handler)
            elif clean != hook_list:
                changed = True
        if filtered != handlers:
            changed = True
        if filtered:
            hooks[event] = filtered
        else:
            del hooks[event]
            changed = True
    # Remove plugin registration
    plugins = settings.get("enabledPlugins", {})
    for key in list(plugins.keys()):
        if "cc-retrospect" in key or "cc-sentinel" in key:
            del plugins[key]
            changed = True
    marketplaces = settings.get("extraKnownMarketplaces", [])
    filtered_mp = [m for m in marketplaces if "cc-retrospect" not in str(m) and "cc-sentinel" not in str(m)]
    if len(filtered_mp) != len(marketplaces):
        settings["extraKnownMarketplaces"] = filtered_mp
        changed = True
    if changed:
        settings_path.write_text(json.dumps(settings, indent=2))
        print("[cc-retrospect] Removed hooks and plugin from settings.json.")
    else:
        print("[cc-retrospect] No cc-retrospect entries found in settings.json.")
    return 0


def run_all(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Run all analyzers, output combined JSON to stdout. Use for scripting/piping. Does not save a file. See also: run_report (saves markdown, prints to terminal)."""
    payload = payload or {}
    config = config or load_config()
    sessions = load_all_sessions(config)
    sessions = _filter_sessions(sessions, project=payload.get("project"), days=payload.get("days"), config=config)
    results = {}
    for analyzer in get_analyzers(config):
        result = analyzer.analyze(sessions, config)
        results[result.title] = result.model_dump()
    try:
        from cc_retrospect.learn import analyze_user_messages
        profile = analyze_user_messages(config)
        results["user_profile"] = profile.model_dump()
    except (OSError, ValueError, ImportError):
        pass
    print(json.dumps(results, default=str, indent=2))
    return 0

def run_dashboard(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Deprecated alias: the dashboard was replaced by the v1 report."""
    print("note: `dashboard` is deprecated since 4.0.0; running `report`.", file=sys.stderr)
    return run_handsfree_report(payload, config=config)


def run_chains(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Extract tool chain patterns from recent sessions as JSON."""
    payload = payload or {}
    config = config or load_config()
    sessions = load_all_sessions(config)
    sessions = _filter_sessions(sessions, project=payload.get("project"), days=payload.get("days", 30), config=config)

    chains_data = []
    for s in sessions:
        if not s.tool_chains:
            continue
        session_chains = {
            "session_id": s.session_id,
            "project": s.project,
            "date": s.start_ts[:10] if s.start_ts else "",
            "cost": round(s.total_cost, 2),
            "chains": [{"tool": t, "length": l} for t, l in s.tool_chains],
        }
        # Include tool_calls if available (v2.9.0+)
        if hasattr(s, 'tool_calls') and s.tool_calls:
            session_chains["tool_calls"] = [
                {"name": tc.name, "input": tc.input_summary, "output": tc.output_snippet, "error": tc.is_error}
                for tc in s.tool_calls
            ]
        chains_data.append(session_chains)

    if payload.get("json"):
        print(json.dumps(chains_data, default=str, indent=2))
    else:
        # Summary mode
        from collections import Counter
        chain_counts = Counter()
        for cd in chains_data:
            for c in cd["chains"]:
                chain_counts[c["tool"]] += c["length"]

        lines = ["## Tool Chain Patterns", ""]
        lines.append(f"Analyzed {len(sessions)} sessions, found {len(chains_data)} with chains.")
        lines.append("")
        if chain_counts:
            lines.append("| Tool | Total Chain Length |")
            lines.append("|------|------------------|")
            for tool, total in chain_counts.most_common(15):
                lines.append(f"| {tool} | {total} |")
            lines.append("")

        # Top repeat offenders
        repeat_sessions = sorted(chains_data, key=lambda x: sum(c["length"] for c in x["chains"]), reverse=True)[:5]
        if repeat_sessions:
            lines.append("### Sessions with Longest Chains")
            lines.append("")
            for rs in repeat_sessions:
                top_chain = max(rs["chains"], key=lambda c: c["length"])
                lines.append(f"- **{rs['project']}** ({rs['date']}): {top_chain['tool']} x{top_chain['length']}, ${rs['cost']:.2f}")
            lines.append("")

        print("\n".join(lines))

    return 0


def run_toolcalls(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Browse tool call history across sessions. Filter by tool name, errors, project, days."""
    payload = payload or {}
    config = config or load_config()
    sessions = load_all_sessions(config)
    sessions = _filter_sessions(sessions, project=payload.get("project"), days=payload.get("days", 7), config=config)

    tool_filter = payload.get("tool")
    errors_only = payload.get("errors_only", False)

    rows = []
    for s in sessions:
        if not hasattr(s, "tool_calls") or not s.tool_calls:
            continue
        for tc in s.tool_calls:
            if tool_filter and tc.name.lower() != tool_filter.lower():
                continue
            if errors_only and not tc.is_error:
                continue
            rows.append({
                "session_id": s.session_id[:8],
                "project": s.project,
                "date": s.start_ts[:10] if s.start_ts else "",
                "tool": tc.name,
                "input": tc.input_summary,
                "output": tc.output_snippet,
                "error": tc.is_error,
                "ts": tc.ts,
            })

    # Sort newest first
    rows.sort(key=lambda r: r["ts"] or "", reverse=True)

    if payload.get("json"):
        print(json.dumps(rows, default=str, indent=2))
        return 0

    if not rows:
        print("No tool calls found for the given filters.")
        return 0

    lines = [f"## Tool Call History ({len(rows)} calls, last {payload.get('days', 7)} days)", ""]
    if tool_filter:
        lines.append(f"Filter: tool={tool_filter}")
    if errors_only:
        lines.append("Filter: errors only")
    lines.append("")
    lines.append("| Date | Project | Tool | Input | Error |")
    lines.append("|------|---------|------|-------|-------|")
    for r in rows[:100]:
        err = "YES" if r["error"] else ""
        inp = (r["input"] or "")[:60].replace("|", "/")
        lines.append(f"| {r['date']} | {r['project']} | {r['tool']} | {inp} | {err} |")
    if len(rows) > 100:
        lines.append(f"\n_(showing 100 of {len(rows)})_")
    print("\n".join(lines))
    return 0


# ---------------------------------------------------------------------------
# Hands-free (v4): report / apply / undo / schedule / parity / guard
# ---------------------------------------------------------------------------

def _out(payload: dict, result) -> None:
    print(json.dumps(result, indent=1) if payload.get("json") else
          (result if isinstance(result, str) else "\n".join(f"{k}: {v}" for k, v in result.items() if v not in (None, ""))))


def run_handsfree_report(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Build the hands-free report, write it, optionally serve it and notify. `--markdown` runs the legacy report."""
    payload = payload or {}
    if payload.get("markdown"):
        return run_report(payload, config=config)
    config = config or load_config()
    from cc_retrospect import apply as _apply
    from cc_retrospect import pipeline
    harness = payload.get("harness", "all")
    report = pipeline.build_report(config, harness=harness, days=payload.get("days"))
    out_dir = config.data_dir / "reports" / time.strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    pipeline.write_report(report, out_dir)
    from cc_retrospect.report.render import render as _render_html
    from cc_retrospect.report.serve import serve as _serve
    ui = payload.get("ui") or config.report.ui
    html = _render_html(report, out_dir, ui)
    print(f"Report saved to {html}")
    changes = pipeline.load_changes()
    for r in _apply.auto_apply_low_risk(config, changes):
        print(f"auto-applied {r['id']}: {r['status']}")
    if payload.get("notify"):
        from cc_retrospect.hooks import _send_notification
        n = len(report.get("findings", [])) if isinstance(report, dict) else 0
        _send_notification(config, "report", f"cc-retrospect report ready: {n} findings", {"findings": n, "path": str(html)}, use_claude=False)
    if payload.get("no_serve"):
        return 0
    server, url, _token = _serve(
        out_dir,
        apply_fn=lambda cid: _apply.apply_change(cid, config=config, changes=changes),
        undo_fn=lambda cid: _apply.undo_change(cid, config=config, changes=changes),
        undo_all_fn=lambda: _apply.undo_all(config, changes),
        ui=ui,
        port=int(payload.get("port", config.report.port)),
        open_browser=bool(payload.get("open")),
    )
    print(f"Serving {url}  (Ctrl-C to stop)", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


def _change_cmd(payload: dict, config: Config | None, fn_name: str) -> int:
    config = config or load_config()
    ids = payload.get("args") or []
    if not ids:
        print(f"usage: dispatch.py {fn_name.split('_')[0]} <change-id>", file=sys.stderr)
        return 1
    from cc_retrospect import apply as _apply
    res = getattr(_apply, fn_name)(ids[0], config=config)
    _out(payload, res)
    return 0 if res["ok"] else 1


def run_apply(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Apply a catalogue change by id (backup first, undoable)."""
    return _change_cmd(payload or {}, config, "apply_change")


def run_undo(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Undo a previously applied change by id (restores the backup byte-for-byte)."""
    return _change_cmd(payload or {}, config, "undo_change")


def run_schedule(payload: dict | None = None, *, config: Config | None = None) -> int:
    """`schedule [print|install]`: print the unit text (default) or install it. Install needs --yes."""
    payload = payload or {}
    config = config or load_config()
    from cc_retrospect import schedule
    sub = (payload.get("args") or ["print"])[0]
    if sub not in ("print", "install"):
        print("usage: dispatch.py schedule [print|install] [--yes]", file=sys.stderr)
        return 1
    res = schedule.install(config, dry_run=not (sub == "install" and payload.get("yes")), activate=bool(payload.get("yes")))
    print(res["text"], end="")
    if sub == "install" and res["dry_run"]:
        print("(dry run: pass --yes to write)", file=sys.stderr)
    return 0 if res["ok"] else 1


def run_parity(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Preview CLAUDE.md -> AGENTS.md as a unified diff; `--write` applies it via backup + undo."""
    payload = payload or {}
    config = config or load_config()
    from pathlib import Path as _P
    from cc_retrospect import parity
    src, dst = parity.default_paths(config)
    src = _P(payload["source"]) if payload.get("source") else src
    dst = _P(payload["target"]) if payload.get("target") else dst
    if not src.is_file():
        print(f"source not found: {src}", file=sys.stderr)
        return 1
    d = parity.diff(src, dst)
    print(d or "in sync", end="" if d else "\n")
    if payload.get("write") and d:
        res = parity.write(src, dst, config=config)
        _out(payload, res)
        return 0 if res["ok"] else 1
    return 0


def run_guard(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Hook entry (stdin JSON): PreToolUse guard rules. Silent unless guard.enabled."""
    config = config or load_config()
    from cc_retrospect import guard
    out = guard.check(payload or {}, config)
    if out:
        print(json.dumps({"hookSpecificOutput": out}))
    return 0


def run_warehouse(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Build or refresh <data_dir>/warehouse.sqlite from Claude and Codex transcripts (hashed, no raw text)."""
    from cc_retrospect import warehouse
    res = warehouse.build(config or load_config())
    print(f"warehouse: {res['parsed']}/{res['files']} files parsed, {res['sessions']} sessions, {res['calls']} calls -> {res['path']}")
    return 0


def run_findings(payload: dict | None = None, *, config: Config | None = None) -> int:
    """Run data/findings/*.sql against the warehouse and print rates with bootstrap CIs."""
    from cc_retrospect import findings
    try:
        result = findings.run(config or load_config())
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    print(result.render_json() if (payload or {}).get("json") else result.render_markdown())
    return 0
