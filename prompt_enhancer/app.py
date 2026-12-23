"""Application bootstrap: logging, single-instance IPC, system tray, and global hotkey."""

from __future__ import annotations

import contextlib
import ctypes
import sys

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import __version__
from .config import APP_NAME, load_config
from .i18n import tr
from .icons import create_app_icon
from .logging_setup import setup_logging
from .main_window import MainWindow
from .styles import get_stylesheet
from .win32_hotkey import GlobalHotkeyFilter

IPC_NAME = "PromptEnhancer_SingleInstance_v2"


def _send_ipc_command(command: str, timeout_ms: int = 500) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(IPC_NAME)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write(command.encode("utf-8"))
    socket.waitForBytesWritten(timeout_ms)
    socket.disconnectFromServer()
    return True


def main() -> int:
    """Launch Prompt Enhancer 3.0, enforcing a single instance via QLocalServer IPC."""
    logger = setup_logging()
    if sys.platform == "win32":
        with contextlib.suppress(AttributeError, OSError):
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Local.PromptEnhancer.v3")

    args = set(sys.argv[1:])
    if "--version" in args or "-V" in args:
        print(f"{APP_NAME} {__version__}")
        return 0
    if "--mcp" in args:
        from .mcp_server import main as mcp_main

        return mcp_main()

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    app.setQuitOnLastWindowClosed(not tray_available)

    if "--quit" in args:
        _send_ipc_command("QUIT")
        return 0

    if "--grab" in args:
        if _send_ipc_command("GRAB"):
            return 0
    elif _send_ipc_command("SHOW"):
        return 0

    # Become the single instance
    QLocalServer.removeServer(IPC_NAME)
    server = QLocalServer()
    if not server.listen(IPC_NAME):
        QMessageBox.critical(None, APP_NAME, f"Could not start IPC server:\n{server.errorString()}")
        return 1

    cfg = load_config()
    logger.info(
        "Starting %s (provider=%s, profile=%s)",
        APP_NAME,
        cfg.get("active_provider"),
        cfg.get("profile_id"),
    )
    app.setStyleSheet(get_stylesheet(cfg.get("theme", "dark")))
    app_icon = create_app_icon()
    app.setWindowIcon(app_icon)

    tray_ref: list[QSystemTrayIcon] = []
    menu_actions: dict[str, object] = {}

    def update_tray_tooltip(hotkey_spec: str) -> None:
        if tray_ref:
            tray_ref[0].setToolTip(f"{APP_NAME} ({hotkey_spec})")

    def update_tray_language(lang: str) -> None:
        if "open" in menu_actions:
            menu_actions["open"].setText(tr("tray_open", lang))  # type: ignore[attr-defined]
        if "grab" in menu_actions:
            menu_actions["grab"].setText(tr("tray_grab", lang))  # type: ignore[attr-defined]
        if "settings" in menu_actions:
            menu_actions["settings"].setText(tr("tray_settings", lang))  # type: ignore[attr-defined]
        if "quit" in menu_actions:
            menu_actions["quit"].setText(tr("tray_quit", lang))  # type: ignore[attr-defined]

    hotkey_holder: list[GlobalHotkeyFilter] = []

    def register_hotkey(spec: str) -> tuple[bool, str]:
        return hotkey_holder[0].register(spec)

    def current_vk() -> int | None:
        return hotkey_holder[0].vk

    window = MainWindow(
        cfg,
        on_hotkey_change=register_hotkey,
        get_hotkey_vk=current_vk,
        on_hotkey_updated=update_tray_tooltip,
        on_language_updated=update_tray_language,
        tray_available=tray_available,
    )

    # Surface any credential migration warnings clearly
    mig_warnings = cfg.pop("_migration_warnings", [])
    if mig_warnings:
        window.show_warning(" ".join(mig_warnings))

    hwnd = int(window.winId())
    hotkey_filter = GlobalHotkeyFilter(hwnd, window.on_hotkey_triggered)
    hotkey_holder.append(hotkey_filter)
    app.installNativeEventFilter(hotkey_filter)

    if sys.platform == "win32":
        ok, err = hotkey_filter.register(cfg.get("hotkey", "ctrl+alt+e"))
        if not ok:
            window.show_warning(
                f"{err} Close any previous Prompt Enhancer instance or change the hotkey "
                "in Settings."
            )
    else:
        ok = True

    # System tray icon
    tray = QSystemTrayIcon(app_icon, app)
    tray_ref.append(tray)
    if sys.platform == "win32":
        tray.setToolTip(f"{APP_NAME} ({cfg.get('hotkey', 'ctrl+alt+e')})")
    else:
        tray.setToolTip(APP_NAME)

    lang = str(cfg.get("language", "en"))
    menu = QMenu()
    open_action = menu.addAction(tr("tray_open", lang))
    open_action.triggered.connect(lambda: window.show_and_focus())
    if sys.platform.startswith("linux"):
        grab_action = menu.addAction(tr("tray_grab", lang))
        grab_action.triggered.connect(window.on_hotkey_triggered)
        menu_actions["grab"] = grab_action
    settings_action = menu.addAction(tr("tray_settings", lang))
    settings_action.triggered.connect(lambda: (window.show_and_focus(), window.open_settings()))
    menu.addSeparator()

    def quit_app() -> None:
        hotkey_filter.unregister()
        window.mark_quitting()
        tray.hide()
        server.close()
        app.quit()

    quit_action = menu.addAction(tr("tray_quit", lang))
    quit_action.triggered.connect(quit_app)
    menu_actions.update({"open": open_action, "settings": settings_action, "quit": quit_action})
    tray.setContextMenu(menu)

    def on_tray_activated(reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            window.show_and_focus()

    tray.activated.connect(on_tray_activated)
    if tray_available:
        tray.show()

    def on_new_connection() -> None:
        conn = server.nextPendingConnection()
        if conn is None:
            return

        def on_ready_read() -> None:
            cmd = bytes(conn.readAll()).decode("utf-8", "replace").strip().upper()
            conn.disconnectFromServer()
            if cmd == "SHOW":
                window.show_and_focus()
            elif cmd == "GRAB":
                window.on_hotkey_triggered()
            elif cmd == "QUIT":
                quit_app()

        conn.readyRead.connect(on_ready_read)
        conn.disconnected.connect(conn.deleteLater)

    server.newConnection.connect(on_new_connection)

    if "--grab" in args:
        window.on_hotkey_triggered()
    elif "--minimized" not in args or not ok or not tray_available:
        window.show_and_focus()

    app.aboutToQuit.connect(hotkey_filter.unregister)
    return app.exec()
