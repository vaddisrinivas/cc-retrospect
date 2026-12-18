"""Fail if personal identifiers, home paths or private hosts enter the repo."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".venv", ".git", "graphify-out", ".serena"}
# Patterns are built from fragments so this file does not match itself.
PATTERNS = [
    re.compile(p, re.I)
    for p in (
        "sri" + "nivas",
        "vad" + "di",
        "over" + "9000",
        "/Us" + "ers/",
        "home_" + "vaddi",
        "@out" + "look.com",
        "toolsmith_" + "watermark",
        r"ts\.n" + "et",
        r"/ho" + r"me/[\w.-]+/",
    )
]
EMAIL = re.compile(r"[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
FILE_EXT_TLDS = {"md", "py", "json", "js", "txt", "html", "css", "yml", "yaml", "toml", "sh"}  # `a@b.md` in fixtures is not an email
ALLOWED_EMAIL_DOMAINS = {"example.com", "example.org", "users.noreply.github.com", "anthropic.com"}
# SVG path data and polygon points hold decimals that look like IPv4 (e.g. 1.23.82.72).
SVG_NUMERIC_ATTR = re.compile(r"""\b(?:d|points|viewBox|transform)\s*=\s*(?:"[^"]*"|'[^']*')""")
IPV4 = re.compile(r"(?<![\d.])(\d{1,3})(?:\.\d{1,3}){3}(?![\d.])")
ALLOWED_IPS = {"127.0.0.1", "0.0.0.0"}
# Explicit exemptions: (substring on the line, reason).
LINE_EXEMPT = [
    ("github.com/" + "vaddi" + "srinivas/cc-retrospect", "public repo URL in metadata and install docs"),
    ("vaddi" + "srinivas/cc-retrospect", "marketplace install slug"),
    ("vaddi" + "srinivas.github.io/cc-retrospect", "public GitHub Pages site URL"),
    ("/Us" + "ers/test/", "synthetic fixture path, not a real home"),
    ("/Us" + "ers/dev/", "synthetic fixture path, not a real home"),
    ("/Us" + "ers/x/", "synthetic test path, not a real home"),
]
# Files not scanned: (path, reason).
FILE_EXEMPT = [
    ("uv.lock", "generated lockfile; hashes and registry URLs only"),
    ("tests/test_no_private.py", "defines the patterns and exemptions"),
    ("LICENSE", "MIT copyright holder line is legally required"),
]


def _files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    exempt = {p for p, _ in FILE_EXEMPT}
    return [
        ROOT / f for f in out
        if f not in exempt and not (set(Path(f).parts) & SKIP_DIRS) and (ROOT / f).is_file()
    ]


def _scan_line(line: str) -> list[str]:
    """Return the kinds of private data found on one line (empty list = clean)."""
    if any(x in line for x, _ in LINE_EXEMPT):
        line = re.sub(r"\S*(" + "|".join(re.escape(x) for x, _ in LINE_EXEMPT) + r")\S*", "", line)
    found = [pat.pattern for pat in PATTERNS if pat.search(line)]
    for m in EMAIL.finditer(line):
        domain = m.group(0).rsplit("@", 1)[1].lower()
        if domain not in ALLOWED_EMAIL_DOMAINS and domain.rsplit(".", 1)[1] not in FILE_EXT_TLDS:
            found.append(f"email {m.group(0)}")
    numeric = SVG_NUMERIC_ATTR.sub("", line)
    for m in IPV4.finditer(numeric):
        octets = [int(o) for o in m.group(0).split(".")]
        if m.group(0) not in ALLOWED_IPS and all(o <= 255 for o in octets) and not line.lstrip().startswith(("version", "#")):
            found.append(f"ipv4 {m.group(0)}")
    return found


def _hits() -> list[str]:
    hits: list[str] = []
    for path in _files():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # binary file (png, gif): nothing to scan as text
        rel = path.relative_to(ROOT)
        for n, line in enumerate(text.splitlines(), 1):
            hits.extend(f"{rel}:{n}: {kind}" for kind in _scan_line(line))
    return hits


def test_no_private_data() -> None:
    assert _files(), "no files scanned"
    hits = _hits()
    assert not hits, "private data found:\n" + "\n".join(hits[:50])


def test_scan_covers_site_and_demo_assets() -> None:
    """Public site files and demo-assets text files are scanned when they exist."""
    scanned = {p.relative_to(ROOT).as_posix() for p in _files()}
    for top in ("site", "demo-assets"):
        files = [f for f in (ROOT / top).rglob("*") if f.is_file()] if (ROOT / top).is_dir() else []
        text_files = [f for f in files if f.suffix in {".html", ".xml", ".txt", ".css", ".js", ".md", ".json", ".svg"}]
        missing = [f.relative_to(ROOT).as_posix() for f in text_files if f.relative_to(ROOT).as_posix() not in scanned]
        assert not missing, f"not scanned (gitignored?): {missing[:5]}"


def test_detector_flags_private_data() -> None:
    assert _scan_line("see " + "/Us" + "ers/alice/x for details")
    assert _scan_line("cd /ho" + "me/bob/project")
    assert _scan_line("mail alice" + "@corp.test now")
    assert _scan_line("host 10.0.0.5 is up")


def test_detector_ignores_svg_path_numbers_and_allowed_values() -> None:
    assert not _scan_line('<path d="M1.23.82.72 4.5.6.7 1.2l3 4z"/>')
    assert not _scan_line('<polygon points="1.2.3.4 5.6.7.8"/>')
    assert not _scan_line("bind 127.0.0.1 or 0.0.0.0")
    assert not _scan_line("write to dev" + "@example.com")
    assert not _scan_line("version 1.2.3.4")
