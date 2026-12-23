"""Main desktop window for Prompt Enhancer."""

import copy
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .config import APP_NAME, effective_api_key, save_config, set_autostart
from .icons import create_app_icon
from .providers import PROVIDER_META, enhance_prompt
from .settings_dialog import REPLY_LANGUAGES, SettingsDialog
from .styles import get_stylesheet
from .win32_hotkey import (
    CONSOLE_CLASSES,
    bring_to_foreground,
    force_activate_window,
    get_foreground_window,
    grab_selection_text,
    window_class,
)


class EnhanceWorker(QThread):
    status_changed = Signal(int, str)
    finished_result = Signal(int, str, str, str, float)

    def __init__(self, rid: int, cfg: dict[str, Any], source: str, reply_language: str):
        super().__init__()
        self.rid = rid
        self.cfg = copy.deepcopy(cfg)
        self.source = source
        self.reply_language = reply_language

    def run(self) -> None:
        started = time.monotonic()
        try:
            text, model_used = enhance_prompt(
                self.cfg,
                self.source,
                self.reply_language,
                on_status=lambda msg: self.status_changed.emit(self.rid, msg),
            )
            err = ""
        except Exception as e:  # noqa: BLE001
            text, model_used, err = "", "", str(e)
        elapsed = time.monotonic() - started
        self.finished_result.emit(self.rid, text, err, model_used, elapsed)


class MainWindow(QMainWindow):
    def __init__(
        self,
        cfg: dict[str, Any],
        on_hotkey_change: Callable[[str], tuple[bool, str]] | None = None,
        get_hotkey_vk: Callable[[], int | None] | None = None,
        on_hotkey_updated: Callable[[str], None] | None = None,
    ):
        super().__init__()
        self.cfg = cfg
        self._on_hotkey_change = on_hotkey_change
        self._get_hotkey_vk = get_hotkey_vk
        self._on_hotkey_updated = on_hotkey_updated
        self._request_id = 0
        self._prev_hwnd = 0
        self._quitting = False
        self._threads: set[QThread] = set()

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(create_app_icon())
        self.resize(860, 660)
        self.setMinimumSize(600, 480)

        self._build_ui()
        self._update_provider_pill()
        self._update_out_stats()

        QShortcut(QKeySequence("Escape"), self, activated=self.hide_to_tray)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        # Header bar
        header = QHBoxLayout()
        header.setSpacing(10)

        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        header.addWidget(title)

        self.provider_pill = QPushButton()
        self.provider_pill.setObjectName("pillButton")
        self.provider_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.provider_pill.setToolTip("Click to change provider or model")
        self.provider_pill.clicked.connect(self.open_settings)
        header.addWidget(self.provider_pill)

        header.addStretch(1)

        reply_label = QLabel("Reply:")
        reply_label.setObjectName("mutedLabel")
        header.addWidget(reply_label)

        self.reply_combo = QComboBox()
        self.reply_combo.addItems(REPLY_LANGUAGES)
        cur_reply = self.cfg.get("reply_language", "auto") or "none"
        idx = self.reply_combo.findText(cur_reply)
        if idx >= 0:
            self.reply_combo.setCurrentIndex(idx)
        header.addWidget(self.reply_combo)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setToolTip("Settings (Ctrl+,)")
        self.settings_btn.clicked.connect(self.open_settings)
        header.addWidget(self.settings_btn)

        root.addLayout(header)

        # Non-fatal warning banner (e.g. hotkey conflict or missing key)
        self.warning_banner = QFrame()
        self.warning_banner.setObjectName("warningBanner")
        warn_layout = QHBoxLayout(self.warning_banner)
        warn_layout.setContentsMargins(12, 8, 12, 8)
        self.warning_label = QLabel("")
        self.warning_label.setObjectName("warningText")
        self.warning_label.setWordWrap(True)
        warn_layout.addWidget(self.warning_label, 1)
        warn_close = QPushButton("Dismiss")
        warn_close.setObjectName("ghostButton")
        warn_close.clicked.connect(self.warning_banner.hide)
        warn_layout.addWidget(warn_close)
        self.warning_banner.hide()
        root.addWidget(self.warning_banner)

        # Splitter between Source and Output
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        # Top pane: Source
        src_box = QWidget()
        src_layout = QVBoxLayout(src_box)
        src_layout.setContentsMargins(0, 0, 0, 0)
        src_layout.setSpacing(6)

        src_header = QHBoxLayout()
        src_lbl = QLabel("Source (UA / RU)")
        src_lbl.setObjectName("sectionLabel")
        src_header.addWidget(src_lbl)
        src_header.addStretch(1)
        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("ghostButton")
        clear_btn.clicked.connect(self._clear_source)
        src_header.addWidget(clear_btn)
        src_layout.addLayout(src_header)

        self.src_edit = QPlainTextEdit()
        self.src_edit.setPlaceholderText(
            "Write or paste your rough task description in Ukrainian or Russian..."
        )
        src_layout.addWidget(self.src_edit, 1)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 4, 0, 0)
        action_row.setSpacing(10)
        self.enhance_btn = QPushButton("Enhance  (Ctrl+Enter)")
        self.enhance_btn.setObjectName("primaryButton")
        self.enhance_btn.clicked.connect(self.start_enhance)
        action_row.addWidget(self.enhance_btn)

        self.status_label = QLabel("Ready. Press Ctrl+Enter to enhance.")
        self.status_label.setObjectName("statusLabel")
        action_row.addWidget(self.status_label, 1)
        src_layout.addLayout(action_row)

        splitter.addWidget(src_box)

        # Bottom pane: Result
        out_box = QWidget()
        out_layout = QVBoxLayout(out_box)
        out_layout.setContentsMargins(0, 2, 0, 0)
        out_layout.setSpacing(6)

        out_header = QHBoxLayout()
        out_lbl = QLabel("English prompt (editable)")
        out_lbl.setObjectName("sectionLabel")
        out_header.addWidget(out_lbl)
        out_header.addStretch(1)
        self.out_stats = QLabel("")
        self.out_stats.setObjectName("mutedLabel")
        out_header.addWidget(self.out_stats)
        out_layout.addLayout(out_header)

        self.out_edit = QPlainTextEdit()
        self.out_edit.setPlaceholderText("Enhanced English prompt will appear here...")
        self.out_edit.textChanged.connect(self._update_out_stats)
        out_layout.addWidget(self.out_edit, 1)

        self.src_edit.installEventFilter(self)
        self.out_edit.installEventFilter(self)

        splitter.addWidget(out_box)
        splitter.setSizes([240, 340])

        root.addWidget(splitter, 1)

        # Bottom action bar
        bottom = QHBoxLayout()
        bottom.setSpacing(8)

        self.copy_close_btn = QPushButton("Copy && Close  (Ctrl+Shift+Enter)")
        self.copy_close_btn.setObjectName("primaryButton")
        self.copy_close_btn.clicked.connect(self.copy_and_close)
        bottom.addWidget(self.copy_close_btn)

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self.copy_only)
        bottom.addWidget(self.copy_btn)

        self.hide_btn = QPushButton("Hide  (Esc)")
        self.hide_btn.clicked.connect(self.hide_to_tray)
        bottom.addWidget(self.hide_btn)

        bottom.addStretch(1)

        self.hotkey_label = QLabel(f"Hotkey: {self.cfg.get('hotkey', 'ctrl+alt+e')}")
        self.hotkey_label.setObjectName("mutedLabel")
        bottom.addWidget(self.hotkey_label)

        root.addLayout(bottom)

    # ----- event handling -----
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and obj in (self.src_edit, self.out_edit):
            mods = event.modifiers()
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                mods & Qt.KeyboardModifier.ControlModifier
            ):
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    self.copy_and_close()
                else:
                    self.start_enhance()
                return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event) -> None:
        if self._quitting:
            self._wait_threads()
            event.accept()
            return
        event.ignore()
        self.hide()

    def _wait_threads(self) -> None:
        for thread in list(self._threads):
            if thread.isRunning():
                thread.quit()
                thread.wait(500)

    # ----- public actions -----
    def show_warning(self, message: str) -> None:
        self.warning_label.setText(message)
        self.warning_banner.show()

    def show_and_focus(self, focus_output: bool = False) -> None:
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        force_activate_window(int(self.winId()))
        if focus_output:
            self.out_edit.setFocus()
        else:
            self.src_edit.setFocus()

    def hide_to_tray(self) -> None:
        self.hide()

    def mark_quitting(self) -> None:
        self._quitting = True

    def on_hotkey_triggered(self) -> None:
        prev = get_foreground_window()
        own_hwnd = int(self.winId())
        selected = ""

        if prev and prev != own_hwnd:
            self._prev_hwnd = prev
            if window_class(prev) not in CONSOLE_CLASSES:
                vk = self._get_hotkey_vk() if self._get_hotkey_vk else None
                selected = grab_selection_text(QApplication.clipboard(), vk)

        self.show_and_focus(focus_output=False)
        if selected.strip():
            self.src_edit.setPlainText(selected.strip())
            self.out_edit.clear()
            self.start_enhance()
        else:
            self.set_status("Type or paste your task, then press Ctrl+Enter.", "")

    def start_enhance(self) -> None:
        source = self.src_edit.toPlainText().strip()
        if not source:
            self.set_status("Source text is empty.", "error")
            self.src_edit.setFocus()
            return

        pid = self.cfg.get("active_provider", "gemini")
        meta = PROVIDER_META.get(pid, {"name": pid, "key_required": True})
        if meta["key_required"] and not effective_api_key(self.cfg, pid):
            self.set_status(f"Add your {meta['name']} API key in Settings.", "error")
            self.open_settings()
            return

        self._request_id += 1
        rid = self._request_id
        reply_val = self.reply_combo.currentText()
        reply_lang = "" if reply_val == "none" else reply_val

        self.out_edit.clear()
        self.enhance_btn.setEnabled(False)
        self.set_status(f"Enhancing via {meta['name']}...", "busy")

        worker = EnhanceWorker(rid, self.cfg, source, reply_lang)
        self._threads.add(worker)
        worker.status_changed.connect(self._on_worker_status)
        worker.finished_result.connect(self._on_worker_finished)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def _cleanup_worker(self, worker: QThread) -> None:
        self._threads.discard(worker)
        worker.deleteLater()

    def _on_worker_status(self, rid: int, message: str) -> None:
        if rid == self._request_id:
            self.set_status(message, "busy")

    def _on_worker_finished(
        self, rid: int, text: str, err: str, model_used: str, elapsed: float
    ) -> None:
        if rid != self._request_id:
            return
        self.enhance_btn.setEnabled(True)
        if err:
            self.set_status("Error — see output area.", "error")
            self.out_edit.setPlainText(err)
            return

        self.out_edit.setPlainText(text)
        self.out_edit.setFocus()
        self.set_status(
            f"Done in {elapsed:.1f}s ({model_used}). Edit if needed, then Ctrl+Shift+Enter.",
            "success",
        )

    def copy_only(self) -> None:
        text = self.out_edit.toPlainText().strip()
        if not text:
            self.set_status("Nothing to copy.", "error")
            return
        QApplication.clipboard().setText(text)
        self.copy_btn.setText("Copied")
        self.set_status("Copied to clipboard.", "success")
        QTimer.singleShot(1400, lambda: self.copy_btn.setText("Copy"))

    def copy_and_close(self) -> None:
        text = self.out_edit.toPlainText().strip()
        if not text:
            self.set_status("Nothing to copy.", "error")
            return
        QApplication.clipboard().setText(text)
        self.hide()
        if self._prev_hwnd and self._prev_hwnd != int(self.winId()):
            bring_to_foreground(self._prev_hwnd)

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.cfg, self)
        if dlg.exec() != SettingsDialog.DialogCode.Accepted:
            return

        old_hotkey = self.cfg.get("hotkey", "ctrl+alt+e")
        new_cfg = dlg.result_config()
        new_hotkey = new_cfg.get("hotkey", old_hotkey)

        if self._on_hotkey_change and new_hotkey != old_hotkey:
            ok, err = self._on_hotkey_change(new_hotkey)
            if not ok:
                QMessageBox.warning(
                    self, "Hotkey Error", f"{err}\nKeeping previous hotkey: {old_hotkey}"
                )
                new_cfg["hotkey"] = old_hotkey

        self.cfg = new_cfg
        save_config(self.cfg)

        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(get_stylesheet(self.cfg.get("theme", "dark")))

        cur_reply = self.cfg.get("reply_language", "auto") or "none"
        idx = self.reply_combo.findText(cur_reply)
        if idx >= 0:
            self.reply_combo.setCurrentIndex(idx)

        self._update_provider_pill()
        self.hotkey_label.setText(f"Hotkey: {self.cfg.get('hotkey', 'ctrl+alt+e')}")
        if self._on_hotkey_updated:
            self._on_hotkey_updated(self.cfg.get("hotkey", "ctrl+alt+e"))

        try:
            set_autostart(dlg.autostart_enabled())
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Autostart Error", f"Could not update startup shortcut:\n{e}")

        self.set_status("Settings saved.", "success")

    # ----- helpers -----
    def _clear_source(self) -> None:
        self.src_edit.clear()
        self.src_edit.setFocus()

    def _update_provider_pill(self) -> None:
        pid = self.cfg.get("active_provider", "gemini")
        meta = PROVIDER_META.get(pid, {"name": pid})
        model = self.cfg.get("providers", {}).get(pid, {}).get("model", "")
        self.provider_pill.setText(f"{meta['name']}  ·  {model}")

    def _update_out_stats(self) -> None:
        text = self.out_edit.toPlainText().strip()
        if not text:
            self.out_stats.setText("")
            return
        words = len(text.split())
        self.out_stats.setText(f"{words} words · {len(text)} chars")

    def set_status(self, text: str, state: str = "") -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("state", state)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
