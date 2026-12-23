"""Tests for configuration loading, migration, clamping, recovery, and atomic writes."""

import json
from pathlib import Path

from prompt_enhancer import config


def test_default_config_is_deep_copy():
    c1 = config.default_config()
    c2 = config.default_config()
    c1["providers"]["gemini"]["fallback_models"].append("extra-model")
    assert "extra-model" not in c2["providers"]["gemini"]["fallback_models"]


def test_load_config_creates_defaults_when_missing(tmp_path: Path):
    target = tmp_path / "config.json"
    cfg = config.load_config(target)
    assert target.exists()
    assert cfg["version"] == 2
    assert cfg["active_provider"] == "gemini"


def test_migrate_v1_to_v2(tmp_path: Path):
    target = tmp_path / "config.json"
    v1 = {
        "api_key": "test-v1-key",
        "model": "gemini-flash-lite-latest",
        "fallback_models": ["gemini-3.5-flash-lite"],
        "retries_per_model": 3,
        "hotkey": "ctrl+shift+e",
        "reply_language": "Ukrainian",
        "temperature": 0.2,
        "timeout_sec": 15,
    }
    target.write_text(json.dumps(v1), encoding="utf-8")

    cfg = config.load_config(target)
    assert cfg["version"] == 2
    assert cfg["providers"]["gemini"]["api_key"] == "test-v1-key"
    assert cfg["providers"]["gemini"]["fallback_models"] == ["gemini-3.5-flash-lite"]
    assert cfg["hotkey"] == "ctrl+shift+e"
    assert cfg["reply_language"] == "Ukrainian"
    assert cfg["retries_per_model"] == 3

    on_disk = json.loads(target.read_text(encoding="utf-8"))
    assert "providers" in on_disk
    assert on_disk["version"] == 2


def test_merge_v2_normalizes_comma_fallbacks_and_unknown_provider(tmp_path: Path):
    target = tmp_path / "config.json"
    raw = {
        "active_provider": "nonexistent",
        "theme": "purple",
        "providers": {
            "openai": {
                "api_key": "sk-test",
                "fallback_models": "gpt-4o-mini, gpt-4.1-mini, ",
            }
        },
    }
    target.write_text(json.dumps(raw), encoding="utf-8")

    cfg = config.load_config(target)
    assert cfg["active_provider"] == "gemini"
    assert cfg["theme"] == "dark"
    assert cfg["providers"]["openai"]["fallback_models"] == ["gpt-4o-mini", "gpt-4.1-mini"]


def test_corrupt_json_backs_up_and_resets(tmp_path: Path):
    target = tmp_path / "config.json"
    target.write_text("{not valid json", encoding="utf-8")

    cfg = config.load_config(target)
    backup = tmp_path / "config.json.bak"
    assert backup.exists()
    assert backup.read_text(encoding="utf-8") == "{not valid json"
    assert cfg["version"] == 2
    assert json.loads(target.read_text(encoding="utf-8"))["version"] == 2


def test_clamps_out_of_range_values(tmp_path: Path):
    target = tmp_path / "config.json"
    cfg = config.default_config()
    cfg["temperature"] = 99.0
    cfg["timeout_sec"] = -5
    cfg["retries_per_model"] = 999
    config.save_config(cfg, target)

    loaded = config.load_config(target)
    assert loaded["temperature"] == 2.0
    assert loaded["timeout_sec"] == 1
    assert loaded["retries_per_model"] == 10


def test_save_config_leaves_no_temp_files(tmp_path: Path):
    target = tmp_path / "config.json"
    config.save_config(config.default_config(), target)
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]


def test_effective_api_key_prefers_config_then_env(monkeypatch):
    cfg = config.default_config()
    monkeypatch.setenv("OPENAI_API_KEY", "env-key")
    assert config.effective_api_key(cfg, "openai") == "env-key"

    cfg["providers"]["openai"]["api_key"] = "cfg-key"
    assert config.effective_api_key(cfg, "openai") == "cfg-key"


def test_config_example_matches_schema_and_has_no_secrets():
    example_path = Path(__file__).resolve().parent.parent / "config.example.json"
    example = json.loads(example_path.read_text(encoding="utf-8"))
    defaults = config.default_config()

    assert set(example.keys()) == set(defaults.keys())
    assert example["prompt_mode"] == "auto"
    assert example["preserve_clipboard"] is True
    assert example["secret_guard"] is True
    assert example["allow_insecure_http"] is False
    assert example["trust_localhost"] is True
    assert set(example["providers"].keys()) == set(defaults["providers"].keys())
    for provider_id, provider_cfg in example["providers"].items():
        assert set(provider_cfg.keys()) == set(defaults["providers"][provider_id].keys())
        assert provider_cfg["api_key"] == ""
