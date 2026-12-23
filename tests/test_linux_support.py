"""Offline unit tests for Linux runtime support, XDG paths, libsecret, and CLI flags."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QClipboard, QCloseEvent
from PySide6.QtWidgets import QApplication

from prompt_enhancer import (
    __version__,
    config,
    credentials,
    logging_setup,
    profiles,
    usage_store,
    win32_hotkey,
)
from prompt_enhancer import app as app_mod
from prompt_enhancer.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp():
    inst = QApplication.instance()
    if inst is None:
        inst = QApplication([])
    return inst


def test_linux_xdg_paths_when_frozen(monkeypatch, tmp_path: Path):
    fake_exe = tmp_path / "opt" / "prompt-enhancer"
    fake_exe.parent.mkdir(parents=True)
    fake_exe.write_text("", encoding="utf-8")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg_cfg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg_data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg_state"))

    assert config.resolve_app_dir() == tmp_path / "xdg_cfg" / "prompt-enhancer"
    assert config.resolve_config_path() == tmp_path / "xdg_cfg" / "prompt-enhancer" / "config.json"
    assert profiles.resolve_profiles_dir() == tmp_path / "xdg_cfg" / "prompt-enhancer" / "profiles"
    assert usage_store.resolve_usage_path() == (
        tmp_path / "xdg_data" / "prompt-enhancer" / "usage.json"
    )
    assert logging_setup.resolve_log_path() == (
        tmp_path / "xdg_state" / "prompt-enhancer" / "logs" / "prompt_enhancer.log"
    )

    # Portable config.json next to executable takes precedence on Linux too
    portable = fake_exe.parent / "config.json"
    portable.write_text("{}", encoding="utf-8")
    assert config.resolve_config_path() == portable


def test_linux_autostart_desktop_entry(monkeypatch, tmp_path: Path):
    fake_exe = tmp_path / "bin" / "prompt-enhancer"
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg_cfg"))

    assert config.is_autostart_enabled() is False
    config.set_autostart(True)
    desktop = config.linux_autostart_path()
    assert desktop.exists()
    assert config.is_autostart_enabled() is True

    text = desktop.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in text
    assert "--minimized" in text
    assert "Icon=prompt-enhancer" in text
    assert "\r" not in text

    config.set_autostart(False)
    assert not desktop.exists()
    assert config.is_autostart_enabled() is False


def test_linux_secret_tool_backend_uses_stdin_and_handles_crud(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
    monkeypatch.setattr(credentials.shutil, "which", lambda name: "/usr/bin/secret-tool")
    credentials.set_backend_for_testing()

    assert credentials.credential_store_name() == "Linux Secret Service (libsecret)"
    assert credentials.is_credential_store_available() is True

    calls: list[tuple[list[str], str | None]] = []
    store: dict[str, str] = {}

    def fake_run(cmd, *, input=None, capture_output=False, text=False, timeout=None, check=False):
        calls.append((list(cmd), input))
        action = cmd[1]
        pid = cmd[-1]
        if action == "store":
            assert input is not None
            store[pid] = input
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if action == "lookup":
            if pid in store:
                return SimpleNamespace(returncode=0, stdout=store[pid] + "\n", stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="")
        if action == "clear":
            store.pop(pid, None)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=2, stdout="", stderr="unexpected")

    monkeypatch.setattr(subprocess, "run", fake_run)

    # Set stores secret via stdin ONLY — never in argv
    dummy_val = "sample-linux-keyring-value"
    credentials.set_credential("gemini", dummy_val)
    store_cmd, store_stdin = calls[-1]
    assert dummy_val not in store_cmd
    assert store_stdin == dummy_val

    # Lookup found / missing
    assert credentials.get_credential("gemini") == dummy_val
    assert credentials.get_credential("openai") == ""

    # Delete existing / missing
    assert credentials.delete_credential("gemini") is True
    assert credentials.delete_credential("gemini") is False


def test_linux_secret_tool_lookup_error_raises(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
    monkeypatch.setattr(credentials.shutil, "which", lambda name: "/usr/bin/secret-tool")
    credentials.set_backend_for_testing()

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_kw: SimpleNamespace(returncode=2, stdout="", stderr="keyring locked"),
    )
    with pytest.raises(credentials.CredentialStoreError, match="keyring locked"):
        credentials.get_credential("gemini")


def test_linux_secret_tool_fails_closed_without_dbus(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setattr(credentials.shutil, "which", lambda name: "/usr/bin/secret-tool")
    credentials.set_backend_for_testing()

    assert credentials.is_credential_store_available() is False
    assert credentials.get_credential("gemini") == ""
    with pytest.raises(credentials.CredentialStoreError, match="libsecret-tools"):
        credentials.set_credential("gemini", "dummy-value")


def test_linux_primary_selection_grab(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(win32_hotkey, "user32", None)

    class FakeClipboard:
        def supportsSelection(self) -> bool:  # noqa: N802
            return True

        def text(self, mode) -> str:
            assert mode == QClipboard.Mode.Selection
            return "selected on linux"

    assert win32_hotkey.grab_selection_text(FakeClipboard(), None) == "selected on linux"


def test_cli_version_flag(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["prompt-enhancer", "--version"])
    code = app_mod.main()
    captured = capsys.readouterr()
    assert code == 0
    assert __version__ in captured.out


def test_main_window_closes_when_tray_unavailable(qapp):
    win = MainWindow(config.default_config(), tray_available=False)
    event = QCloseEvent()
    win.closeEvent(event)
    assert event.isAccepted() is True
