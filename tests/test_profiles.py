"""Tests for modular versioned PromptProfile registry and JSON import/export."""

from pathlib import Path

import pytest

from prompt_enhancer.profiles import BUILTIN_PROFILES, ProfileStore, PromptProfile


def test_all_builtin_profiles_present():
    ids = {p.id for p in BUILTIN_PROFILES}
    expected = {
        "general",
        "software_engineering",
        "coding_agent",
        "unity_gamedev",
        "agent_orchestration",
        "research_analysis",
        "technical_docs",
        "creative_direction",
        "translate",
        "concise",
    }
    assert expected.issubset(ids)


def test_legacy_aliases_and_user_profile_crud(tmp_path: Path):
    store = ProfileStore(user_dir=tmp_path / "profiles")
    assert store.get_profile("auto").id == "general"
    assert store.get_profile("coding").id == "coding_agent"

    custom = PromptProfile(
        id="sql_helper",
        name="SQL Helper",
        description="Prompt profile for SQL optimization.",
        system_prompt="Rewrite as a precise SQL optimization prompt.",
        recommended_sections=["Goal", "Schema", "Constraints"],
    )
    store.save_user_profile(custom)
    assert store.get_profile("sql_helper").name == "SQL Helper"

    exported = tmp_path / "exported_sql.json"
    store.export_profile("sql_helper", exported)
    assert exported.exists()

    assert store.delete_user_profile("sql_helper") is True
    assert store.get_profile("sql_helper").id == "general"

    reimported = store.import_profile(exported)
    assert reimported.id == "sql_helper"

    with pytest.raises(ValueError, match="Built-in"):
        store.delete_user_profile("general")
