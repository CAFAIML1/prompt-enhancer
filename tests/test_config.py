"""Tests for v3 configuration loading, migration, clamping, recovery, and atomic writes."""

import json
from pathlib import Path

import pytest

from prompt_enhancer import config, credentials


@pytest.fixture(autouse=True)
def _memory_vault():
    store: dict[str, str] = {}
    credentials.set_backend_for_testing(
        get_fn=lambda pid: store.get(pid, ""),
        set_fn=lambda pid, val: store.__setitem__(pid, val),
        delete_fn=lambda pid: store.pop(pid, None) is not None,
        available=True,
    )
    try:
        yield store
    finally:
        credentials.set_backend_for_testing()


def test_default_config_is_deep_copy():
    c1 = config.default_config()
    c2 = config.default_config()
    c1["providers"]["gemini"]["fallback_models"].append("extra-model")
    assert "extra-model" not in c2["providers"]["gemini"]["fallback_models"]


def test_load_config_creates_v3_defaults_when_missing(tmp_path: Path):
    target = tmp_path / "config.json"
    cfg = config.load_config(target)
    assert target.exists()
    assert cfg["version"] == 3
    assert cfg["active_provider"] == "gemini"
    assert cfg["profile_id"] == "general"
    assert cfg["pipeline_mode"] == "fast"


def test_migrate_v1_to_v3(tmp_path: Path, _memory_vault):
    target = tmp_path / "config.json"
    v1 = {
        "api_key": "test-v1-val",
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
    assert cfg["version"] == 3
    assert _memory_vault["gemini"] == "test-v1-val"
    assert cfg["providers"]["gemini"]["fallback_models"] == ["gemini-3.5-flash-lite"]
    assert cfg["hotkey"] == "ctrl+shift+e"
    assert cfg["reply_language"] == "Ukrainian"
    assert cfg["retries_per_model"] == 3

    on_disk = json.loads(target.read_text(encoding="utf-8"))
    assert on_disk["version"] == 3
    assert "api_key" not in on_disk["providers"]["gemini"]


def test_merge_v2_normalizes_comma_fallbacks_and_unknown_provider(tmp_path: Path, _memory_vault):
    target = tmp_path / "config.json"
    raw = {
        "active_provider": "nonexistent",
        "prompt_mode": "coding",
        "theme": "purple",
        "language": "fr",
        "secret_guard_level": "extreme",
        "providers": {
            "openai": {
                "api_key": "sk-test-val",
                "fallback_models": "gpt-4o-mini, gpt-4.1-mini, ",
            }
        },
    }
    target.write_text(json.dumps(raw), encoding="utf-8")

    cfg = config.load_config(target)
    assert cfg["active_provider"] == "gemini"
    assert cfg["profile_id"] == "coding_agent"
    assert cfg["theme"] == "dark"
    assert cfg["language"] == "en"
    assert cfg["secret_guard_level"] == "balanced"  # noqa: S105
    assert _memory_vault["openai"] == "sk-test-val"
    assert cfg["providers"]["openai"]["fallback_models"] == ["gpt-4o-mini", "gpt-4.1-mini"]


def test_corrupt_json_backs_up_and_resets(tmp_path: Path):
    target = tmp_path / "config.json"
    target.write_text("{not valid json", encoding="utf-8")

    cfg = config.load_config(target)
    backup = tmp_path / "config.json.bak"
    assert backup.exists()
    assert backup.read_text(encoding="utf-8") == "{not valid json"
    assert cfg["version"] == 3
    assert json.loads(target.read_text(encoding="utf-8"))["version"] == 3


def test_clamps_out_of_range_values(tmp_path: Path):
    target = tmp_path / "config.json"
    cfg = config.default_config()
    cfg["temperature"] = 99.0
    cfg["max_output_tokens"] = 50
    cfg["timeout_sec"] = -5
    cfg["retries_per_model"] = 999
    config.save_config(cfg, target)

    loaded = config.load_config(target)
    assert loaded["temperature"] == 2.0
    assert loaded["max_output_tokens"] == 128
    assert loaded["timeout_sec"] == 1
    assert loaded["retries_per_model"] == 10


def test_save_config_leaves_no_temp_files(tmp_path: Path):
    target = tmp_path / "config.json"
    config.save_config(config.default_config(), target)
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]


def test_effective_api_key_precedence(monkeypatch, _memory_vault):
    cfg = config.default_config()
    monkeypatch.setenv("OPENAI_API_KEY", "env-val")
    assert config.effective_api_key(cfg, "openai") == "env-val"

    _memory_vault["openai"] = "vault-val"
    assert config.effective_api_key(cfg, "openai") == "vault-val"


def test_config_example_matches_v3_schema_and_has_no_secrets():
    example_path = Path(__file__).resolve().parent.parent / "config.example.json"
    example = json.loads(example_path.read_text(encoding="utf-8"))
    defaults = config.default_config()

    assert example["version"] == 3
    assert set(example.keys()) == set(defaults.keys())
    assert set(example["providers"].keys()) == set(defaults["providers"].keys())
    for provider_id, provider_cfg in example["providers"].items():
        assert set(provider_cfg.keys()) == set(defaults["providers"][provider_id].keys())
        assert "api_key" not in provider_cfg
