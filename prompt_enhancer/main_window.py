"""Main desktop window for Prompt Enhancer."""

from __future__ import annotations

import copy
import time
from collections.abc import Callable
from datetime import datetime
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
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .cancellation import CancellationToken, RequestCancelledError
from .config import APP_NAME, effective_api_key, save_config, set_autostart
from .icons import create_app_icon
from .prompts import PROMPT_MODES
from .providers import PROVIDER_META, enhance_prompt_detailed
from .security import detect_secrets, is_local_provider, redact_secrets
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

MAX_HISTORY_ITEMS = 20


class EnhanceWorker(QThread):
    """Background worker calling the configured LLM provider."""

    status_changed = Signal(int, str)
    finished_result = Signal(int, str, str, str, float, str, str, object, object)

    def __init__(
        self,
        rid: int,
        cfg: dict[str, Any],
        source: str,
        reply_language: str,
        mode: str,
        cancel_token: CancellationToken,
    ):
        super().__init__()
        self.rid = rid
        self.cfg = copy.deepcopy(cfg)
        self.source = source
        self.reply_language = reply_language
        self.mode = mode
        self.cancel_token = cancel_token

    def run(self) -> None:
        started = time.monotonic()
        in_tok: int | None = None
        out_tok: int | None = None
        try:
            result = enhance_prompt_detailed(
                self.cfg,
                self.source,
                self.reply_language,
                on_status=lambda msg: self.status_changed.emit(self.rid, msg),
                mode=self.mode,
                cancel_token=self.cancel_token,
            )
            text, model_used, err = result.text, result.model, ""
            in_tok, out_tok = result.input_tokens, result.output_tokens
        except RequestCancelledError:
            text, model_used, err = "", "", "__CANCELLED__"
        except Exception as e:  # noqa: BLE001
            text, model_used, err = "", "", str(e)
        elapsed = time.monotonic() - started
        self.finished_result.emit(
            self.rid, text, err, model_used, elapsed, self.source, self.mode, in_tok, out_tok
        )


class MainWindow(QMainWindow):
    """Primary desktop window with source/result editors, modes, history, and progress UI."""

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
        self._enhancing = False
        self._active_token: CancellationToken | None = None
        self._request_started = 0.0
        self._base_status = ""
        self._prev_hwnd = 0
        self._quitting = False
        self._threads: set[EnhanceWorker] = set()
        self._history: list[dict[str, str]] = []

        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(500)
        self._elapsed_timer.timeout.connect(self._update_elapsed_status)

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(create_app_icon())
        self.resize(940, 660)
        self.setMinimumSize(760, 480)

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
        header.setSpacing(8)

        title = QLabel(APP_NAME)
        title.setObjectName("appTitle")
        header.addWidget(title)

        self.provider_pill = QPushButton()
        self.provider_pill.setObjectName("pillButton")
        self.provider_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.provider_pill.setToolTip("Click to change provider or model")
        self.provider_pill.setMinimumWidth(240)
        self.provider_pill.clicked.connect(self.open_settings)
        header.addWidget(self.provider_pill)

        header.addStretch(1)

        mode_label = QLabel("Mode:")
        mode_label.setObjectName("mutedLabel")
        header.addWidget(mode_label)

        self.mode_combo = QComboBox()
        for mode_id, mode_name in PROMPT_MODES.items():
            self.mode_combo.addItem(mode_name, mode_id)
        midx = self.mode_combo.findData(self.cfg.get("prompt_mode", "auto"))
        if midx >= 0:
            self.mode_combo.setCurrentIndex(midx)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        header.addWidget(self.mode_combo)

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

        self.history_btn = QPushButton("History")
        self.history_btn.setEnabled(False)
        self.history_btn.setToolTip("Recent session rewrites (in-memory only)")
        self.history_btn.clicked.connect(self._show_history_menu)
        header.addWidget(self.history_btn)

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
        self.enhance_btn.clicked.connect(self._on_enhance_clicked)
        action_row.addWidget(self.enhance_btn)

        self.status_label = QLabel("Ready. Press Ctrl+Enter to enhance.")
        self.status_label.setObjectName("statusLabel")
        action_row.addWidget(self.status_label, 1)
        src_layout.addLayout(action_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("progressBar")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        src_layout.addWidget(self.progress_bar)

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
    def eventFilter(self, obj, event):  # noqa: N802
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

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._quitting:
            self._wait_threads()
            event.accept()
            return
        event.ignore()
        self.hide()

    def _wait_threads(self) -> None:
        self._elapsed_timer.stop()
        if self._active_token is not None:
            self._active_token.cancel()
        for thread in list(self._threads):
            thread.cancel_token.cancel()
            if thread.isRunning():
                thread.wait(1500)

    # ----- public actions -----
    def show_warning(self, message: str) -> None:
        """Display a dismissible warning banner at the top of the window."""
        self.warning_label.setText(message)
        self.warning_banner.show()

    def show_and_focus(self, focus_output: bool = False) -> None:
        """Show the window and bring it to the foreground."""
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
        """Hide the window while keeping the app running in the system tray."""
        self.hide()

    def mark_quitting(self) -> None:
        """Allow the window to close permanently instead of hiding to tray."""
        self._quitting = True

    def on_hotkey_triggered(self) -> None:
        """Grab selected text (non-terminals), preserve clipboard, and enhance."""
        prev = get_foreground_window()
        own_hwnd = int(self.winId())
        selected = ""

        if prev and prev != own_hwnd:
            self._prev_hwnd = prev
            if window_class(prev) not in CONSOLE_CLASSES:
                vk = self._get_hotkey_vk() if self._get_hotkey_vk else None
                preserve = bool(self.cfg.get("preserve_clipboard", True))
                selected = grab_selection_text(
                    QApplication.clipboard(), vk, preserve_clipboard=preserve
                )

        self.show_and_focus(focus_output=False)
        if selected.strip():
            self.src_edit.setPlainText(selected.strip())
            self.out_edit.clear()
            self.start_enhance()
        else:
            self.set_status("Type or paste your task, then press Ctrl+Enter.", "")

    def _on_enhance_clicked(self) -> None:
        if self._enhancing:
            self.cancel_enhance()
        else:
            self.start_enhance()

    def _on_mode_changed(self) -> None:
        mode = self.mode_combo.currentData()
        if mode in PROMPT_MODES:
            self.cfg["prompt_mode"] = mode

    def _check_secret_guard(self, source: str) -> str | None:
        """Warn if secrets are detected before sending to a cloud provider."""
        if not self.cfg.get("secret_guard", True) or is_local_provider(self.cfg):
            return source
        found = detect_secrets(source)
        if not found:
            return source

        labels = ", ".join(found)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Potential secret detected")
        box.setText(
            f"Detected possible sensitive data: <b>{labels}</b>.<br>"
            "Sending this to a cloud LLM provider could expose it."
        )
        redact_btn = box.addButton("Redact && Send", QMessageBox.ButtonRole.AcceptRole)
        send_btn = box.addButton("Send anyway", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(redact_btn)
        box.exec()

        clicked = box.clickedButton()
        if clicked == redact_btn:
            cleaned = redact_secrets(source)
            self.src_edit.setPlainText(cleaned)
            return cleaned
        if clicked == send_btn:
            return source
        self.set_status("Cancelled — secret not sent.", "")
        return None

    def start_enhance(self) -> None:
        """Validate input, run Secret Guard, and start an async enhance request."""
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

        checked_source = self._check_secret_guard(source)
        if checked_source is None:
            return
        source = checked_source

        self._request_id += 1
        rid = self._request_id
        reply_val = self.reply_combo.currentText()
        reply_lang = "" if reply_val == "none" else reply_val
        mode = self.mode_combo.currentData() or "auto"

        if self._active_token is not None:
            self._active_token.cancel()
        token = CancellationToken()
        self._active_token = token

        self.out_edit.clear()
        self._enhancing = True
        self._request_started = time.monotonic()
        self._base_status = f"Enhancing via {meta['name']}..."
        self.enhance_btn.setText("Cancel")
        self.progress_bar.show()
        self.set_status(self._base_status, "busy")
        self._elapsed_timer.start()

        worker = EnhanceWorker(rid, self.cfg, source, reply_lang, mode, token)
        self._threads.add(worker)
        worker.status_changed.connect(self._on_worker_status)
        worker.finished_result.connect(self._on_worker_finished)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def cancel_enhance(self) -> None:
        """Cancel the active HTTP request locally and reset UI state."""
        if not self._enhancing:
            return
        self._request_id += 1
        if self._active_token is not None:
            self._active_token.cancel()
            self._active_token = None
        self._set_idle_ui()
        self.set_status(
            "Cancelled locally (remote provider may still complete an accepted request).",
            "",
        )

    def _set_idle_ui(self) -> None:
        self._enhancing = False
        self._elapsed_timer.stop()
        self.progress_bar.hide()
        self.enhance_btn.setText("Enhance  (Ctrl+Enter)")
        self.enhance_btn.setEnabled(True)

    def _update_elapsed_status(self) -> None:
        if not self._enhancing:
            return
        elapsed = time.monotonic() - self._request_started
        self.set_status(f"{self._base_status} ({elapsed:.1f}s)", "busy")

    def _cleanup_worker(self, worker: QThread) -> None:
        self._threads.discard(worker)
        worker.deleteLater()

    def _on_worker_status(self, rid: int, message: str) -> None:
        if rid == self._request_id and self._enhancing:
            self._base_status = message
            self._update_elapsed_status()

    def _on_worker_finished(
        self,
        rid: int,
        text: str,
        err: str,
        model_used: str,
        elapsed: float,
        source: str,
        mode: str,
        in_tok: int | None = None,
        out_tok: int | None = None,
    ) -> None:
        if rid != self._request_id:
            return
        self._active_token = None
        self._set_idle_ui()
        if err == "__CANCELLED__":
            self.set_status(
                "Cancelled locally (remote provider may still complete an accepted request).",
                "",
            )
            return
        if err:
            self.set_status("Error — see output area.", "error")
            self.out_edit.setPlainText(err)
            return

        self.out_edit.setPlainText(text)
        self.out_edit.setFocus()
        self._record_history(mode, model_used, source, text)
        tok_suffix = (
            f" · {in_tok}→{out_tok} tok" if in_tok is not None and out_tok is not None else ""
        )
        self.set_status(
            f"Done in {elapsed:.1f}s ({model_used}{tok_suffix}). Edit, then Ctrl+Shift+Enter.",
            "success",
        )

    # ----- in-memory session history -----
    def _record_history(self, mode: str, model: str, source: str, output: str) -> None:
        entry = {
            "time": datetime.now().strftime("%H:%M"),
            "mode": PROMPT_MODES.get(mode, mode),
            "model": model,
            "source": source,
            "output": output,
        }
        self._history.insert(0, entry)
        del self._history[MAX_HISTORY_ITEMS:]
        self.history_btn.setEnabled(True)

    def _restore_history_item(self, entry: dict[str, str]) -> None:
        self.src_edit.setPlainText(entry["source"])
        self.out_edit.setPlainText(entry["output"])
        self.set_status(
            f"Restored from {entry['time']} ({entry['mode']} · {entry['model']}).",
            "",
        )

    def _show_history_menu(self) -> None:
        menu = QMenu(self)
        for entry in self._history:
            snippet = " ".join(entry["source"].split())
            if len(snippet) > 48:
                snippet = snippet[:45] + "..."
            label = f"{entry['time']}  ·  {entry['mode']}  ·  {snippet}"
            action = menu.addAction(label)
            action.triggered.connect(lambda _checked=False, e=entry: self._restore_history_item(e))
        menu.addSeparator()
        clear_action = menu.addAction("Clear session history")
        clear_action.triggered.connect(self._clear_history)
        menu.exec(self.history_btn.mapToGlobal(self.history_btn.rect().bottomLeft()))

    def _clear_history(self) -> None:
        self._history.clear()
        self.history_btn.setEnabled(False)
        self.set_status("Session history cleared.", "")

    def copy_only(self) -> None:
        """Copy the enhanced prompt to clipboard without closing."""
        text = self.out_edit.toPlainText().strip()
        if not text:
            self.set_status("Nothing to copy.", "error")
            return
        QApplication.clipboard().setText(text)
        self.copy_btn.setText("Copied")
        self.set_status("Copied to clipboard.", "success")
        QTimer.singleShot(1400, lambda: self.copy_btn.setText("Copy"))

    def copy_and_close(self) -> None:
        """Copy the enhanced prompt, hide the window, and restore previous focus."""
        text = self.out_edit.toPlainText().strip()
        if not text:
            self.set_status("Nothing to copy.", "error")
            return
        QApplication.clipboard().setText(text)
        self.hide()
        if self._prev_hwnd and self._prev_hwnd != int(self.winId()):
            bring_to_foreground(self._prev_hwnd)

    def open_settings(self) -> None:
        """Open the Settings dialog and apply any saved changes."""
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
        """Update the status bar text and semantic state color."""
        self.status_label.setText(text)
        self.status_label.setProperty("state", state)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
