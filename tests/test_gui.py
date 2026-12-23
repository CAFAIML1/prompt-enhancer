"""Offscreen PySide6 GUI smoke tests."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from prompt_enhancer.config import default_config
from prompt_enhancer.icons import create_app_icon
from prompt_enhancer.main_window import MainWindow
from prompt_enhancer.settings_dialog import SettingsDialog
from prompt_enhancer.styles import get_stylesheet
from prompt_enhancer.win32_hotkey import GlobalHotkeyFilter


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_icon_and_themes(qapp):
    assert not create_app_icon().isNull()
    assert len(get_stylesheet("dark")) > 200
    assert len(get_stylesheet("light")) > 200


def test_hotkey_filter_ignores_unrelated_events(qapp):
    filt = GlobalHotkeyFilter(0, lambda: None)
    assert filt.nativeEventFilter(b"unrelated", 0) == (False, 0)


def test_main_window_init_stats_and_copy(qapp):
    cfg = default_config()
    win = MainWindow(cfg)
    assert win.provider_pill.text().startswith("Gemini")

    win.out_edit.setPlainText("Hello world test")
    assert "3 words" in win.out_stats.text()

    win.copy_only()
    assert qapp.clipboard().text() == "Hello world test"


def test_settings_dialog_switches_providers_without_losing_edits(qapp):
    cfg = default_config()
    win = MainWindow(cfg)
    dlg = SettingsDialog(cfg, win)

    dlg.provider_combo.setCurrentIndex(1)  # OpenAI
    dlg.api_key_edit.setText("sk-example")
    dlg.provider_combo.setCurrentIndex(3)  # OpenAI-compatible
    assert not dlg.base_url_edit.isHidden()

    dlg.provider_combo.setCurrentIndex(1)
    assert dlg.api_key_edit.text() == "sk-example"

    dlg._on_accept()
    saved = dlg.result_config()
    assert saved["active_provider"] == "openai"
    assert saved["providers"]["openai"]["api_key"] == "sk-example"
    assert saved["providers"]["gemini"]["model"] == "gemini-flash-lite-latest"
    assert saved["preserve_clipboard"] is True
    assert saved["secret_guard"] is True
    assert saved["trust_localhost"] is True
    assert saved["allow_insecure_http"] is False

    dlg2 = SettingsDialog(saved, win)
    dlg2.preserve_clipboard_check.setChecked(False)
    dlg2.secret_guard_check.setChecked(False)
    dlg2.trust_localhost_check.setChecked(False)
    dlg2.allow_insecure_http_check.setChecked(True)
    dlg2._on_accept()
    saved2 = dlg2.result_config()
    assert saved2["preserve_clipboard"] is False
    assert saved2["secret_guard"] is False
    assert saved2["trust_localhost"] is False
    assert saved2["allow_insecure_http"] is True


def test_main_window_mode_cancel_and_history(qapp):
    cfg = default_config()
    win = MainWindow(cfg)

    idx = win.mode_combo.findData("coding")
    assert idx >= 0
    win.mode_combo.setCurrentIndex(idx)
    assert win.cfg["prompt_mode"] == "coding"

    # Simulate active request and cancel
    win._enhancing = True
    win.enhance_btn.setText("Cancel")
    prev_id = win._request_id
    win.cancel_enhance()
    assert not win._enhancing
    assert win._request_id == prev_id + 1
    assert win.enhance_btn.text().startswith("Enhance")

    # History starts disabled and enables after recording
    assert not win.history_btn.isEnabled()
    win._record_history("coding", "gemini-flash-lite-latest", "Тестове джерело", "Test output")
    assert win.history_btn.isEnabled()
    win._restore_history_item(win._history[0])
    assert win.src_edit.toPlainText() == "Тестове джерело"
    assert win.out_edit.toPlainText() == "Test output"
    win._clear_history()
    assert not win.history_btn.isEnabled()
