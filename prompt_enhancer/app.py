"""Application bootstrap: single-instance IPC, system tray, and global hotkey."""

import contextlib
import ctypes
import sys

from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .config import APP_NAME, load_config
from .icons import create_app_icon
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
    """Launch Prompt Enhancer, enforcing a single instance via QLocalServer IPC."""
    if sys.platform == "win32":
        with contextlib.suppress(AttributeError, OSError):
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Local.PromptEnhancer.v2")

    args = set(sys.argv[1:])
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    if "--quit" in args:
        _send_ipc_command("QUIT")
        return 0

    if _send_ipc_command("SHOW"):
        return 0

    # Become the single instance
    QLocalServer.removeServer(IPC_NAME)
    server = QLocalServer()
    if not server.listen(IPC_NAME):
        QMessageBox.critical(None, APP_NAME, f"Could not start IPC server:\n{server.errorString()}")
        return 1

    cfg = load_config()
    app.setStyleSheet(get_stylesheet(cfg.get("theme", "dark")))
    app_icon = create_app_icon()
    app.setWindowIcon(app_icon)

    tray_ref: list[QSystemTrayIcon] = []

    def update_tray_tooltip(hotkey_spec: str) -> None:
        if tray_ref:
            tray_ref[0].setToolTip(f"{APP_NAME} ({hotkey_spec})")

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
    )

    # Ensure native HWND exists before RegisterHotKey
    hwnd = int(window.winId())
    hotkey_filter = GlobalHotkeyFilter(hwnd, window.on_hotkey_triggered)
    hotkey_holder.append(hotkey_filter)
    app.installNativeEventFilter(hotkey_filter)

    ok, err = hotkey_filter.register(cfg.get("hotkey", "ctrl+alt+e"))
    if not ok:
        window.show_warning(
            f"{err} Close any previous Prompt Enhancer instance or change the hotkey in Settings."
        )

    # System tray icon
    tray = QSystemTrayIcon(app_icon, app)
    tray_ref.append(tray)
    tray.setToolTip(f"{APP_NAME} ({cfg.get('hotkey', 'ctrl+alt+e')})")

    menu = QMenu()
    open_action = menu.addAction("Open")
    open_action.triggered.connect(lambda: window.show_and_focus())
    settings_action = menu.addAction("Settings...")
    settings_action.triggered.connect(lambda: (window.show_and_focus(), window.open_settings()))
    menu.addSeparator()

    def quit_app() -> None:
        hotkey_filter.unregister()
        window.mark_quitting()
        tray.hide()
        server.close()
        app.quit()

    quit_action = menu.addAction("Quit")
    quit_action.triggered.connect(quit_app)
    tray.setContextMenu(menu)

    def on_tray_activated(reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            window.show_and_focus()

    tray.activated.connect(on_tray_activated)
    tray.show()

    # Handle commands from secondary launches
    def on_new_connection() -> None:
        conn = server.nextPendingConnection()
        if conn is None:
            return

        def on_ready_read() -> None:
            cmd = bytes(conn.readAll()).decode("utf-8", "replace").strip().upper()
            conn.disconnectFromServer()
            if cmd == "SHOW":
                window.show_and_focus()
            elif cmd == "QUIT":
                quit_app()

        conn.readyRead.connect(on_ready_read)
        conn.disconnected.connect(conn.deleteLater)

    server.newConnection.connect(on_new_connection)

    if "--minimized" not in args or not ok:
        window.show_and_focus()

    app.aboutToQuit.connect(hotkey_filter.unregister)
    return app.exec()
