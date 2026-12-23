"""Tests for English / Ukrainian UI translation parity."""

from prompt_enhancer.i18n import TRANSLATIONS, tr


def test_ukrainian_has_all_english_keys():
    en_keys = set(TRANSLATIONS["en"].keys())
    uk_keys = set(TRANSLATIONS["uk"].keys())
    assert en_keys == uk_keys


def test_tr_formats_placeholders_and_falls_back():
    assert "Ctrl+Alt+E" in tr("hotkey_label", "uk", hotkey="Ctrl+Alt+E")
    assert tr("missing_key", "uk") == "missing_key"
