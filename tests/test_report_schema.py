"""Schema v1: stdlib validator accepts a valid report and rejects broken ones."""
from __future__ import annotations

import copy
import json

import pytest

from cc_retrospect import schema_v1


def _ok() -> dict:
    return {
        "version": "1.0.0", "generated_at": "2026-01-12T10:00:00+00:00", "window": {"from": "2026-01-10", "to": "2026-01-11"},
        "harnesses": [{"id": "claude", "calls": 1, "sessions": 1, "est_hours": 0.1, "est_tokens": 10, "est_usd": 0.0}],
        "metrics": {k: {"before": 1, "after": 0.5, "unit": "u"} for k in ("hours", "tokens", "usd", "actions")},
        "findings": [{"id": "poll-sleep", "label": "Sleep", "category": "polling", "harness": "claude", "calls": 1, "est_hours": 0.1, "est_tokens": 10, "est_usd": 0.0}],
        "changes": [{"id": "g", "label": "Guard", "mechanism": "hook", "harness": ["claude"], "finding_ids": ["poll-sleep"], "targets": ["~/x"],
                     "saving": {"hours": 0, "tokens": 0, "usd": 0, "actions": 0}, "status": "proposed"}],
        "method": {"time": "t", "tokens": "k", "usd": "u"},
    }


def test_valid_report_passes():
    assert schema_v1.validate(_ok()) == []


def test_agrees_with_jsonschema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(schema_v1.SCHEMA_PATH.read_text())
    jsonschema.Draft202012Validator(schema).validate(_ok())


def _mut(fn):
    r = copy.deepcopy(_ok())
    fn(r)
    return r


BAD = {
    "missing field": lambda r: r.pop("method"),
    "bad enum": lambda r: r["findings"][0].update(category="nope"),
    "extra top key": lambda r: r.update(extra=1),
    "bad version": lambda r: r.update(version="2.0.0"),
    "null number": lambda r: r["harnesses"][0].update(est_usd=None),
    "bool as int": lambda r: r["harnesses"][0].update(calls=True),
    "label too long": lambda r: r["changes"][0].update(label="x" * 25),
    "bad id pattern": lambda r: r["findings"][0].update(id="Bad Id"),
    "bad date": lambda r: r["window"].update({"from": "10/01/2026"}),
    "bad $ref target": lambda r: r["metrics"]["hours"].update(before="1"),
    "bad status": lambda r: r["changes"][0].update(status="done"),
}


@pytest.mark.parametrize("name", sorted(BAD))
def test_invalid_rejected(name):
    errs = schema_v1.validate(_mut(BAD[name]))
    assert errs, name


@pytest.mark.parametrize("name", sorted(BAD))
def test_jsonschema_also_rejects(name):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(schema_v1.SCHEMA_PATH.read_text())
    v = jsonschema.Draft202012Validator(schema)
    if name in ("bad date",):  # format keywords are not asserted by default in jsonschema
        pytest.skip("format not asserted by default")
    assert list(v.iter_errors(_mut(BAD[name]))), name


def test_extras_accepted_and_loose():
    r = _ok()
    r["extras"] = {"diary": {"days": {"2026-01-10": {"cost": None, "session_count": 1, "top_projects": [["a", 1.0]]}},
                             "weeks": {"2026-W02": {"headline": "h", "notes": []}}, "months": {"2026-01": {"headline": "h"}}}}
    assert schema_v1.validate(r) == []
    js = pytest.importorskip("jsonschema")
    js.Draft202012Validator(json.loads(schema_v1.SCHEMA_PATH.read_text())).validate(r)


@pytest.mark.parametrize("extras", [[], {"diary": []}, {"diary": {"days": {"2026-01-10": 5}}}, {"diary": {"days": []}}])
def test_extras_bad_shapes_rejected(extras):
    r = _ok()
    r["extras"] = extras
    assert schema_v1.validate(r)
