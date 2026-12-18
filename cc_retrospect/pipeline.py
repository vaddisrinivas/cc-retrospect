"""build_report / load_changes / write_report: sessions in, validated report.v1 out."""
from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

from cc_retrospect import schema_v1
from cc_retrospect.cache import _atomic_write_json, load_all_sessions
from cc_retrospect.config import Config
from cc_retrospect.report_builder import build_report_dict
from cc_retrospect.utils import _filter_sessions


def _catalogue() -> dict:
    return json.loads(resources.files("cc_retrospect.data").joinpath("changes.json").read_text(encoding="utf-8"))


def load_changes() -> list[dict]:
    return _catalogue()["changes"]


def load_finding_defs() -> list[dict]:
    return _catalogue()["findings"]


def build_report(config: Config, *, harness: str = "all", sessions: list | None = None, days: int | None = None) -> dict:
    """Build and validate a report. Raises ValueError listing schema errors if invalid."""
    if sessions is None:
        sessions = load_all_sessions(config) if harness == "all" else load_all_sessions(config, harness=harness)
    if harness != "all":
        sessions = [s for s in sessions if getattr(s, "harness", "claude") == harness]
    sessions = _filter_sessions(sessions, days=days, config=config)
    from cc_retrospect import apply as ap
    detect_fn, state_fn = ap.detect, (lambda cid: ap.info_of(config, cid))
    report = build_report_dict(sessions, config, load_changes(), load_finding_defs(), detect_fn=detect_fn, state_fn=state_fn)
    errs = schema_v1.validate(report)
    if errs:
        raise ValueError("invalid report: " + "; ".join(errs[:10]))
    return report


def write_report(report: dict, out_dir: Path) -> Path:
    path = Path(out_dir) / "report.json"
    _atomic_write_json(path, report)
    return path
