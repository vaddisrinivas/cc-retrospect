"""Scheduled hands-free report: launchd plist (macOS), systemd user timer+service, cron line (fallback).

`render()` only returns text. `install()` writes only with dry_run=False, through apply.write_files
(verified backup, `apply.undo_change('schedule')` restores). Cron is print-only; the crontab is never edited.
Job: `dispatch.py report --harness all --notify`. Defaults from config.schedule (weekly, Monday 09:00).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from cc_retrospect import apply as _apply

LABEL = "com.cc-retrospect.report"
CHANGE_ID = "schedule"
DISPATCH = Path(__file__).resolve().parent.parent / "scripts" / "dispatch.py"
DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def settings(config) -> dict:
    s = getattr(config, "schedule", None)
    if s is not None and hasattr(s, "model_dump"):
        s = s.model_dump()
    d = {"weekday": 1, "hour": 9, "minute": 0, "daily": False}
    d.update(s if isinstance(s, dict) else {})
    return d


def job_args() -> list[str]:
    return [sys.executable, str(DISPATCH), "report", "--harness", "all", "--notify"]


def plist(config) -> str:
    s = settings(config)
    cal = f"<key>Hour</key><integer>{s['hour']}</integer><key>Minute</key><integer>{s['minute']}</integer>"
    if not s["daily"]:
        cal = f"<key>Weekday</key><integer>{s['weekday']}</integer>" + cal
    args = "".join(f"<string>{escape(a)}</string>" for a in job_args())
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        f'<plist version="1.0"><dict><key>Label</key><string>{LABEL}</string>'
        f"<key>ProgramArguments</key><array>{args}</array>"
        f"<key>StartCalendarInterval</key><dict>{cal}</dict>"
        "<key>RunAtLoad</key><false/></dict></plist>\n"
    )


def systemd(config) -> dict[str, str]:
    s = settings(config)
    when = f"*-*-* {s['hour']:02d}:{s['minute']:02d}:00" if s["daily"] else f"{DAYS[s['weekday'] % 7]} *-*-* {s['hour']:02d}:{s['minute']:02d}:00"
    svc = "[Unit]\nDescription=cc-retrospect report\n\n[Service]\nType=oneshot\nExecStart=" + " ".join(job_args()) + "\n"
    tmr = f"[Unit]\nDescription=cc-retrospect report schedule\n\n[Timer]\nOnCalendar={when}\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n"
    return {"cc-retrospect.service": svc, "cc-retrospect.timer": tmr}


def cron(config) -> str:
    s = settings(config)
    dow = "*" if s["daily"] else str(s["weekday"])
    return f"{s['minute']} {s['hour']} * * {dow} " + " ".join(job_args()) + "\n"


def target_platform() -> str:
    return "launchd" if sys.platform == "darwin" else "systemd"


def render(config, platform: str | None = None) -> str:
    """Text of everything install() would write, for dry-run display."""
    p = platform or target_platform()
    if p == "launchd":
        return f"# ~/Library/LaunchAgents/{LABEL}.plist\n{plist(config)}"
    if p == "cron":
        return "# crontab line (add with `crontab -e`)\n" + cron(config)
    return "".join(f"# ~/.config/systemd/user/{n}\n{t}\n" for n, t in systemd(config).items())


def files_for(config, platform: str, home: Path) -> dict[Path, str]:
    if platform == "launchd":
        return {home / "Library" / "LaunchAgents" / f"{LABEL}.plist": plist(config)}
    if platform == "systemd":
        return {home / ".config" / "systemd" / "user" / n: t for n, t in systemd(config).items()}
    return {}


def install(config, *, platform: str | None = None, dry_run: bool = True, activate: bool = False,
            home: Path | None = None, runner=subprocess.run) -> dict:
    """Dry-run by default: returns {dry_run, text}. Real install writes unit files via apply (backup+undo).

    activate=True also loads the unit (launchctl / systemctl --user); `runner` is injectable for tests.
    Cron is print-only.
    """
    p = platform or target_platform()
    if dry_run or p == "cron":
        return {"dry_run": True, "ok": True, "text": render(config, p)}
    home = Path(home) if home else _apply.home()
    res = _apply.write_files(CHANGE_ID, files_for(config, p, home), config=config)
    if res["ok"] and activate:
        if p == "launchd":
            f = next(iter(files_for(config, p, home)))
            runner(["launchctl", "unload", str(f)], capture_output=True)
            runner(["launchctl", "load", str(f)], capture_output=True)
        else:
            runner(["systemctl", "--user", "daemon-reload"], capture_output=True)
            runner(["systemctl", "--user", "enable", "--now", "cc-retrospect.timer"], capture_output=True)
    return {**res, "dry_run": False, "text": render(config, p)}
