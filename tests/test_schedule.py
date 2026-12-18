"""schedule: render launchd/systemd/cron; dry-run default writes nothing; install is undoable."""
from __future__ import annotations

import plistlib
from types import SimpleNamespace

import pytest

from cc_retrospect import apply as ap
from cc_retrospect import schedule as sc


@pytest.fixture
def env(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    return h, SimpleNamespace(data_dir=tmp_path / "data")


def test_job_is_report_all_notify():
    a = sc.job_args()
    assert a[-4:] == ["report", "--harness", "all", "--notify"] and a[1].endswith("dispatch.py")


def test_plist_valid(env):
    d = plistlib.loads(sc.plist(env[1]).encode())
    assert d["Label"] == sc.LABEL and d["ProgramArguments"][-1] == "--notify"
    assert "StartCalendarInterval" in d


def test_systemd_has_timer_and_service(env):
    u = sc.systemd(env[1])
    assert "OnCalendar" in u["cc-retrospect.timer"] and "ExecStart" in u["cc-retrospect.service"]


def test_cron_line(env):
    line = sc.cron(env[1]).strip().splitlines()[-1]
    assert line.split()[:5] == ["0", "9", "*", "*", "1"] and "--notify" in line


def test_dry_run_default_writes_nothing(env):
    h, cfg = env
    r = sc.install(cfg, platform="launchd", home=h)
    assert r["dry_run"] and sc.LABEL in r["text"]
    assert not list(h.rglob("*.plist")) and not cfg.data_dir.exists()


def test_cron_never_writes(env):
    h, cfg = env
    r = sc.install(cfg, platform="cron", dry_run=False, home=h)
    assert r["dry_run"] and not any(h.iterdir())


def test_install_and_undo(env):
    h, cfg = env
    calls = []
    r = sc.install(cfg, platform="launchd", dry_run=False, activate=True, home=h,
                   runner=lambda *a, **k: calls.append(a[0]))
    f = h / "Library" / "LaunchAgents" / f"{sc.LABEL}.plist"
    assert r["ok"] and f.is_file() and calls and calls[-1][0] == "launchctl"
    ap.undo_change(sc.CHANGE_ID, config=cfg, changes=[])
    assert not f.exists()


def test_systemd_install_writes_both_units(env):
    h, cfg = env
    sc.install(cfg, platform="systemd", dry_run=False, home=h, runner=lambda *a, **k: None)
    base = h / ".config" / "systemd" / "user"
    assert (base / "cc-retrospect.timer").is_file() and (base / "cc-retrospect.service").is_file()
