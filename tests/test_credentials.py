"""Tests for OS credential store abstraction and v2->v3 migration."""

import json
from pathlib import Path

import pytest

from prompt_enhancer import config, credentials


@pytest.fixture
def memory_vault():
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


def test_credential_store_crud(memory_vault):
    assert credentials.is_credential_store_available()
    credentials.set_credential("gemini", "sample-value-abc")
    assert credentials.get_credential("gemini") == "sample-value-abc"
    assert credentials.delete_credential("gemini") is True
    assert credentials.get_credential("gemini") == ""
    assert credentials.delete_credential("gemini") is False


def test_credential_store_fails_closed_when_unavailable():
    credentials.set_backend_for_testing(
        get_fn=lambda _pid: "",
        set_fn=lambda _pid, _val: None,
        delete_fn=lambda _pid: False,
        available=False,
    )
    try:
        with pytest.raises(credentials.CredentialStoreError):
            credentials.set_credential("gemini", "sample-value")
    finally:
        credentials.set_backend_for_testing()


def test_v2_plaintext_key_migrates_into_vault_and_is_stripped(tmp_path: Path, memory_vault):
    target = tmp_path / "config.json"
    v2 = {
        "version": 2,
        "active_provider": "gemini",
        "prompt_mode": "coding",
        "providers": {
            "gemini": {
                "api_key": "migrated-key-value",
                "model": "gemini-flash-lite-latest",
                "fallback_models": [],
            }
        },
    }
    target.write_text(json.dumps(v2), encoding="utf-8")

    loaded = config.load_config(target)
    assert loaded["version"] == 3
    assert loaded["profile_id"] == "coding_agent"
    assert memory_vault["gemini"] == "migrated-key-value"

    persisted = json.loads(target.read_text(encoding="utf-8"))
    assert persisted["version"] == 3
    assert "api_key" not in persisted["providers"]["gemini"]


def test_save_config_always_strips_plaintext_keys(tmp_path: Path):
    target = tmp_path / "config.json"
    cfg = config.default_config()
    cfg["providers"]["openai"]["api_key"] = "should-not-hit-disk"
    cfg["_migration_warnings"] = ["internal"]
    config.save_config(cfg, target)

    disk_raw = target.read_text(encoding="utf-8")
    assert "should-not-hit-disk" not in disk_raw
    assert "_migration_warnings" not in disk_raw
