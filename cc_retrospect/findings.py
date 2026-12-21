"""Run data/findings/*.sql against the warehouse. A finding is a .sql file, not code.

Header comments: `-- title:`, `-- label: measured|estimate`, `-- min_n:`. Each query returns rows of
`label, k, n` (a rate; gets a bootstrap 95% CI) or `label, value, n` (a mean or share; point estimate only).
"""
from __future__ import annotations

import json
import math
import random
import re
import sqlite3
from pathlib import Path

from cc_retrospect.models import AnalysisResult, Section
from cc_retrospect.warehouse import hasher

SQL_DIR = Path(__file__).parent / "data" / "findings"
BOOT = 400
MAX_ROWS = 12


def load_findings(sql_dir: Path | None = None) -> list[dict]:
    out = []
    for p in sorted((sql_dir or SQL_DIR).glob("*.sql")):
        text = p.read_text()
        meta = dict(re.findall(r"^--\s*(title|label|min_n|max_rows):\s*(.+?)\s*$", text, re.M))
        out.append({"id": p.stem, "title": meta.get("title", p.stem), "label": meta.get("label", "measured"),
                    "min_n": int(meta.get("min_n", 30)),
                    "max_rows": int(meta.get("max_rows", MAX_ROWS)), "sql": text})
    return out


def bootstrap_ci(k: int, n: int, seed: int = 7) -> tuple[float, float]:
    """95% percentile bootstrap of a rate k/n (fixed seed). Normal approximation of the binomial draw
    on Python < 3.12, which lacks random.binomialvariate."""
    rnd, p = random.Random(seed), k / n
    if hasattr(rnd, "binomialvariate"):
        draws = sorted(rnd.binomialvariate(n, p) / n for _ in range(BOOT))
    else:
        sd = math.sqrt(p * (1 - p) / n)
        draws = sorted(min(1.0, max(0.0, rnd.gauss(p, sd))) for _ in range(BOOT))
    return draws[int(0.025 * BOOT)], draws[int(0.975 * BOOT) - 1]


def _load_experiments(con: sqlite3.Connection, data_dir: Path) -> int:
    """experiments.jsonl -> temp table exp(session_id_hash, arm); last line per session wins."""
    con.execute("CREATE TEMP TABLE exp(session_id_hash TEXT PRIMARY KEY, arm TEXT)")
    path = Path(data_dir) / "experiments.jsonl"
    if not path.is_file():
        return 0
    H, last = hasher(data_dir), {}
    for line in path.read_text().splitlines():
        try:
            d = json.loads(line)
            a = d["arm"]
            last[H("session", str(d["session_id"]))] = (
                f"reminders={int(bool(a.get('reminders')))} caveman={int(bool(a.get('caveman')))} rtk={int(bool(a.get('rtk')))}")
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    con.executemany("INSERT INTO exp VALUES(?,?)", last.items())
    return len(last)


def _fmt(is_rate: bool, row: tuple, min_n: int) -> tuple[str, str]:
    label, x, n = str(row[0]), row[1], row[2]
    if not n or n < min_n:
        return label, f"n too small (n={n or 0}, need {min_n})"
    if x is None:
        return label, f"no value (n={n})"
    if is_rate:
        lo, hi = bootstrap_ci(int(x), n)
        return label, f"{100 * x / n:.1f}% [{100 * lo:.1f}-{100 * hi:.1f}] n={n}"
    return label, f"{x:.4g} n={n}"


def run(config) -> AnalysisResult:
    db = Path(config.data_dir) / "warehouse.sqlite"
    if not db.is_file():
        raise FileNotFoundError(f"{db} missing: run `warehouse` first")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    n_exp = _load_experiments(con, Path(config.data_dir))
    sections = []
    for f in load_findings():
        if f["id"].startswith("experiment_") and not n_exp:
            continue
        cur = con.execute(f["sql"])
        rate, rows = cur.description[1][0] == "k", cur.fetchall()
        body = [_fmt(rate, r, f["min_n"]) for r in rows[:f["max_rows"]]] or [("", "no data")]
        sections.append(Section(header=f"{f['title']} ({f['label']})", rows=body))
    con.close()
    return AnalysisResult(title="Findings (local warehouse)", sections=sections)
