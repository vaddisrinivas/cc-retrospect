"""Config audit: every key is documented, loads from env and config.env, and (except listed ones) is read by code."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gen_config_docs as gen  # noqa: E402

from cc_retrospect.config import Config, default_config  # noqa: E402

LEAVES = [(p, d) for p, d in gen.fields()]
IDS = [".".join(p) for p, _ in LEAVES]

# Keys that load but have no reader in cc_retrospect/ (checked 2026-12; also listed in docs/configuration.md).
KNOWN_UNUSED = {"thresholds.max_claudemd_bytes", "schedule.cadence", "project_overrides",
                "magic_create.save_dir", "magic_create.model", "magic_create.timeout_seconds", "magic_create.max_calls"}
# These names are also used by other sections, so a name search cannot prove they are unused.
AMBIGUOUS = {"magic_create.model", "magic_create.timeout_seconds"}


def _source_without_config() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "cc_retrospect").rglob("*.py") if p.name != "config.py")


def test_generated_docs_are_current():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "gen_config_docs.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + "\nrun: python3 scripts/gen_config_docs.py"


@pytest.mark.parametrize("path,default", LEAVES, ids=IDS)
def test_key_documented_with_default(path, default):
    doc = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    ref = (ROOT / "scripts" / "default_config.env").read_text(encoding="utf-8")
    key = gen.env(path)
    assert f"| `{key}` |" in doc
    assert f"# {key}={gen.fmt(path, default)}" in ref


@pytest.mark.parametrize("path,default", LEAVES, ids=IDS)
def test_key_has_a_reader_or_is_listed_unused(path, default):
    name, dotted = path[-1], ".".join(path)
    src = _source_without_config()
    used = re.search(rf"\.{name}\b|[\"']{name}[\"']", src) is not None
    if dotted == "harness.codex_home":
        used = "codex_sessions_dir" in src  # read by Config.codex_sessions_dir, used by cache.py
    if path[0] == "messages" and name.startswith("budget_"):
        used = used or 'config.messages, f"budget_{' in src  # looked up by tier name
    if dotted in KNOWN_UNUSED:
        assert dotted in AMBIGUOUS or not used, f"{dotted} now has a reader: drop it from KNOWN_UNUSED and the docs table"
    else:
        assert used, f"{dotted} is not read anywhere: add a reader or list it as unused (docs/configuration.md)"


def _alt(default):
    if isinstance(default, bool):
        return not default, str(not default).lower()
    if isinstance(default, int):
        return default + 7, str(default + 7)
    if isinstance(default, float):
        return default + 1.5, str(default + 1.5)
    if isinstance(default, list):
        return ["alt-x"], json.dumps(["alt-x"])
    if isinstance(default, dict):
        return None, None
    if isinstance(default, Path) or default is None:
        return Path("/alt/dir"), "/alt/dir"
    return "alt-value", "alt-value"


def _same(got, want) -> bool:
    return str(got) == str(want) if isinstance(want, Path) else got == want


def _get(cfg, path):
    for p in path:
        cfg = getattr(cfg, p)
    return cfg


@pytest.mark.parametrize("path,default", LEAVES, ids=IDS)
def test_key_loads_from_prefixed_env_and_config_env(path, default, tmp_path, monkeypatch):
    want, raw = _alt(default)
    if raw is None:
        pytest.skip("dict-valued: covered by test_dict_keys_load_json")
    key = gen.env(path)
    monkeypatch.setitem(Config.model_config, "env_file", None)
    monkeypatch.setenv("CC_RETROSPECT_" + key, raw)
    assert _same(_get(Config(), path), want)
    monkeypatch.delenv("CC_RETROSPECT_" + key)
    f = tmp_path / "config.env"
    f.write_text(f"{key}={raw}\n", encoding="utf-8")
    assert _same(_get(Config(_env_file=str(f)), path), want)


def test_dict_keys_load_json(monkeypatch):
    monkeypatch.setitem(Config.model_config, "env_file", None)
    monkeypatch.setenv("CC_RETROSPECT_PROJECT_OVERRIDES", '{"app":{"daily_cost_warning":12}}')
    monkeypatch.setenv("CC_RETROSPECT_PRICING__MODELS", '{"claude-x":{"input_per_mtok":1.0,"output_per_mtok":2.0,"cache_create_per_mtok":0,"cache_read_per_mtok":0}}')
    c = Config()
    assert c.project_overrides["app"].daily_cost_warning == 12
    assert c.pricing.models["claude-x"].output_per_mtok == 2.0


def test_unprefixed_process_env_is_ignored(monkeypatch):
    monkeypatch.setitem(Config.model_config, "env_file", None)
    monkeypatch.setenv("PRICING__OPUS__INPUT_PER_MTOK", "999")
    monkeypatch.setenv("HINTS__SESSION_START", "false")
    c = Config()
    assert c.pricing.opus.input_per_mtok == 5.0 and c.hints.session_start is True


def test_prefixed_env_beats_config_env(tmp_path, monkeypatch):
    f = tmp_path / "config.env"
    f.write_text("THRESHOLDS__LONG_SESSION_MINUTES=111\n", encoding="utf-8")
    assert Config(_env_file=str(f)).thresholds.long_session_minutes == 111
    monkeypatch.setenv("CC_RETROSPECT_THRESHOLDS__LONG_SESSION_MINUTES", "222")
    assert Config(_env_file=str(f)).thresholds.long_session_minutes == 222


def test_auto_low_risk_defaults_off_and_is_documented():
    assert default_config().apply.auto_low_risk is False
    doc = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    assert "never changes any file outside ~/.cc-retrospect unless this is true" in doc
    assert "| `APPLY__AUTO_LOW_RISK` | `false` |" in doc
    assert "never changes your config files unless `APPLY__AUTO_LOW_RISK=true`" in (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")


# --- behaviour: the value changes what the code does ---------------------------------------------

@pytest.fixture
def prompt_cfg(tmp_path):
    from cc_retrospect.core import _init_live_state
    c = Config(data_dir=tmp_path / "d", claude_dir=tmp_path / "c", _env_file=None)
    _init_live_state(c)
    return c


def _prompt(cfg, text, capsys):
    from cc_retrospect.core import run_user_prompt
    run_user_prompt({"prompt": text}, config=cfg)
    out = capsys.readouterr().out
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out.strip() else ""


def test_mega_prompt_chars_threshold_takes_effect(prompt_cfg, capsys):
    text = "x" * 1500
    assert _prompt(prompt_cfg, text, capsys) == ""  # default very_long is 3000
    prompt_cfg.thresholds.mega_prompt_very_long_chars = 1200
    assert "1500 chars" in _prompt(prompt_cfg, text, capsys)


def test_mega_prompt_chars_and_newline_density_take_effect(prompt_cfg, capsys):
    text = "ab\n" * 100  # 300 chars, density 0.33
    assert _prompt(prompt_cfg, text, capsys) == ""
    prompt_cfg.thresholds.mega_prompt_chars = 200
    assert "Large paste" in _prompt(prompt_cfg, text, capsys)
    prompt_cfg.thresholds.mega_prompt_newline_density = 0.9
    prompt_cfg.thresholds.mega_prompt_very_long_chars = 250
    assert "Very long prompt" in _prompt(prompt_cfg, text, capsys)


def test_message_override_and_prefix_take_effect(prompt_cfg, capsys):
    prompt_cfg.messages.hint_mega_paste = "PASTE {chars}"
    prompt_cfg.messages.prefix = "[x]"
    prompt_cfg.thresholds.mega_prompt_chars = 10
    assert _prompt(prompt_cfg, "a\n" * 20, capsys) == "[x] PASTE 40"


def test_hints_user_prompt_switch_silences_output(prompt_cfg, capsys):
    prompt_cfg.thresholds.mega_prompt_chars = 10
    prompt_cfg.hints.user_prompt = False
    assert _prompt(prompt_cfg, "a\n" * 20, capsys) == ""


def test_compact_nudge_thresholds_take_effect(prompt_cfg, capsys):
    prompt_cfg.thresholds.compact_nudge_first = 2
    prompt_cfg.thresholds.compact_nudge_second = 3
    seen = [_prompt(prompt_cfg, "hi", capsys) for _ in range(3)]
    assert seen[0] == "" and "2+ tool calls" in seen[1] and "3+ tool calls" in seen[2]
