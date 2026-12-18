"""Codex .jsonl.zst rollouts: discovery, dedupe, stdlib and CLI decoders, skip-and-count."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from cc_retrospect import parsers
from cc_retrospect.config import default_config
from cc_retrospect.parsers import analyze_codex_session, iter_codex_sessions

PLAIN = next((Path(__file__).parent / "fixtures" / "codex").rglob("rollout-*.jsonl"))

try:
    import compression.zstd as _zstd
except ImportError:
    _zstd = None
HAS_CLI = shutil.which("zstd") is not None


def _compress(dst: Path) -> Path:
    if _zstd is not None:
        dst.write_bytes(_zstd.compress(PLAIN.read_bytes()))
    else:
        subprocess.run(["zstd", "-q", "-f", "-o", str(dst), str(PLAIN)], check=True)
    return dst


def _calls(path: Path):
    s = analyze_codex_session(path, default_config())
    assert s is not None
    return [(t.name, t.input_summary, t.is_error) for t in s.tool_calls], s.tool_counts


def _no_stdlib(monkeypatch):
    monkeypatch.setitem(sys.modules, "compression.zstd", None)


@pytest.mark.skipif(_zstd is None and not HAS_CLI, reason="no zstd decoder available")
def test_zst_matches_plain(tmp_path):
    z = _compress(tmp_path / (PLAIN.name + ".zst"))
    assert _calls(z) == _calls(PLAIN)
    assert _calls(z)[0]


@pytest.mark.skipif(not HAS_CLI, reason="zstd binary not installed")
def test_zst_cli_fallback(tmp_path, monkeypatch):
    z = tmp_path / (PLAIN.name + ".zst")
    subprocess.run(["zstd", "-q", "-o", str(z), str(PLAIN)], check=True)
    _no_stdlib(monkeypatch)
    assert parsers.zstd_backend() == "cli"
    assert _calls(z) == _calls(PLAIN)


def test_discovery_dedupes_prefers_plain(tmp_path):
    (tmp_path / "a").mkdir()
    both, only_zst = tmp_path / "a" / "rollout-1.jsonl", tmp_path / "a" / "rollout-2.jsonl.zst"
    both.write_text("{}\n")
    (tmp_path / "a" / "rollout-1.jsonl.zst").write_bytes(b"x")
    only_zst.write_bytes(b"x")
    found = [p.name for p in iter_codex_sessions(tmp_path)]
    assert found == ["rollout-1.jsonl", "rollout-2.jsonl.zst"]


def test_no_decoder_skips_and_counts(tmp_path, monkeypatch, caplog):
    (tmp_path / "rollout-1.jsonl").write_text("{}\n")
    (tmp_path / "rollout-2.jsonl.zst").write_bytes(b"x")
    (tmp_path / "rollout-3.jsonl.zst").write_bytes(b"x")
    _no_stdlib(monkeypatch)
    monkeypatch.setattr(parsers.shutil, "which", lambda _: None)
    with caplog.at_level("WARNING", logger="cc_retrospect"):
        found = [p.name for p in iter_codex_sessions(tmp_path)]
    assert found == ["rollout-1.jsonl"]
    assert parsers.codex_skipped_zst == 2
    assert sum("Skipped 2 compressed" in r.message for r in caplog.records) == 1
