"""Stdlib-only validator for report schema v1 (subset of JSON Schema 2020-12).

Supports what data/report.v1.schema.json uses: type, enum, const, required, properties,
items, additionalProperties(false or schema), pattern, maxLength, local $ref into #/$defs, and
light date / date-time format checks. validate() returns error strings (empty = valid).
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

SCHEMA_PATH = Path(__file__).parent / "data" / "report.v1.schema.json"


@lru_cache(maxsize=1)
def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _is_type(v, t: str) -> bool:
    if t == "object":
        return isinstance(v, dict)
    if t == "array":
        return isinstance(v, list)
    if t == "string":
        return isinstance(v, str)
    if t == "boolean":
        return isinstance(v, bool)
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "null":
        return v is None
    return True


def _format_ok(v: str, fmt: str) -> bool:
    try:
        if fmt == "date":
            datetime.strptime(v, "%Y-%m-%d")
        elif fmt == "date-time":
            datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _resolve(ref: str, root: dict) -> dict:
    node = root
    for part in ref.lstrip("#/").split("/"):
        node = node[part]
    return node


def _check(v, schema: dict, root: dict, path: str, errs: list[str]) -> None:
    if "$ref" in schema:
        _check(v, _resolve(schema["$ref"], root), root, path, errs)
    if "const" in schema and v != schema["const"]:
        errs.append(f"{path}: must equal {schema['const']!r}")
    if "enum" in schema and v not in schema["enum"]:
        errs.append(f"{path}: {v!r} not in {schema['enum']}")
    t = schema.get("type")
    if t and not _is_type(v, t):
        errs.append(f"{path}: expected {t}, got {type(v).__name__}")
        return
    if isinstance(v, str):
        if "maxLength" in schema and len(v) > schema["maxLength"]:
            errs.append(f"{path}: longer than {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], v):
            errs.append(f"{path}: {v!r} does not match {schema['pattern']}")
        if "format" in schema and not _format_ok(v, schema["format"]):
            errs.append(f"{path}: {v!r} is not a valid {schema['format']}")
    if isinstance(v, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in v:
                errs.append(f"{path}: missing required '{k}'")
        ap = schema.get("additionalProperties")
        for k in v:
            if k in props:
                continue
            if ap is False:
                errs.append(f"{path}: unexpected key '{k}'")
            elif isinstance(ap, dict):
                _check(v[k], ap, root, f"{path}.{k}", errs)
        for k, sub in props.items():
            if k in v:
                _check(v[k], sub, root, f"{path}.{k}", errs)
    if isinstance(v, list) and "items" in schema:
        for i, item in enumerate(v):
            _check(item, schema["items"], root, f"{path}[{i}]", errs)


def validate(report: dict) -> list[str]:
    errs: list[str] = []
    schema = load_schema()
    _check(report, schema, schema, "$", errs)
    return errs
