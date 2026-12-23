"""Offscreen PySide6 GUI smoke tests for Prompt Enhancer 3.0."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from prompt_enhancer import credentials
from prompt_enhancer.config import default_config
from prompt_enhancer.icons import create_app_icon
from prompt_enhancer.main_window import MainWindow
from prompt_enhancer.profile_editor import ProfileEditorDialog
from prompt_enhancer.profiles import ProfileStore
from prompt_enhancer.secret_dialog import SecretWarningDialog
from prompt_enhancer.security import scan_secrets
from prompt_enhancer.settings_dialog import SettingsDialog
from prompt_enhancer.styles import get_stylesheet
from prompt_enhancer.usage_store import UsageStore
from prompt_enhancer.win32_hotkey import GlobalHotkeyFilter


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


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


def test_icon_and_themes(qapp):
    assert not create_app_icon().isNull()
    assert len(get_stylesheet("dark")) > 200
    assert len(get_stylesheet("light")) > 200


def test_hotkey_filter_ignores_unrelated_events(qapp):
    filt = GlobalHotkeyFilter(0, lambda: None)
    assert filt.nativeEventFilter(b"unrelated", 0) == (False, 0)


def test_main_window_profiles_pipeline_cancel_and_history(qapp, tmp_path: Path):
    cfg = default_config()
    pstore = ProfileStore(user_dir=tmp_path / "profiles")
    ustore = UsageStore(path=tmp_path / "usage.json")
    win = MainWindow(cfg, profile_store=pstore, usage_store=ustore)

    assert win.provider_pill.text().startswith("Gemini")
    assert win.profile_combo.count() == 10

    win.out_edit.setPlainText("Hello world test")
    assert "3 words" in win.out_stats.text()
    win.copy_only()
    assert qapp.clipboard().text() == "Hello world test"

    win._enhancing = True
    prev_id = win._request_id
    win.cancel_enhance()
    assert not win._enhancing
    assert win._request_id == prev_id + 1

    # History sanitizes detected secrets
    sample_google = "AIza" + "0123456789abcdefGHIJKLMNO"
    win._record_history("coding_agent", "gemini-flash-lite-latest", f"Key {sample_google}", "Out")
    assert sample_google not in win._history[0]["source"]
    assert win.history_btn.isEnabled()


def test_settings_dialog_and_auxiliary_dialogs(qapp, tmp_path: Path, _memory_vault):
    cfg = default_config()
    pstore = ProfileStore(user_dir=tmp_path / "profiles")
    ustore = UsageStore(path=tmp_path / "usage.json")
    win = MainWindow(cfg, profile_store=pstore, usage_store=ustore)

    dlg = SettingsDialog(cfg, win, usage_store=ustore)
    dlg.provider_combo.setCurrentIndex(1)  # OpenAI
    dlg.api_key_edit.setText("sk-test-vault")
    dlg._save_key_to_vault()
    assert _memory_vault["openai"] == "sk-test-vault"

    dlg.lang_combo.setCurrentIndex(dlg.lang_combo.findData("uk"))
    dlg.secret_level_combo.setCurrentIndex(dlg.secret_level_combo.findData("strict"))
    dlg._on_accept()
    saved = dlg.result_config()
    assert saved["language"] == "uk"
    assert saved["secret_guard_level"] == "strict"  # noqa: S105

    # SecretWarningDialog & ProfileEditorDialog instantiate cleanly
    findings = scan_secrets("AIza" + "0123456789abcdefGHIJKLMNO")
    sdlg = SecretWarningDialog(findings, "Gemini", win)
    assert sdlg.findings_list.count() == 1

    pdlg = ProfileEditorDialog(pstore, win)
    assert pdlg.list_widget.count() == 10
