"""Main desktop window for Prompt Enhancer 3.0."""

from __future__ import annotations

import copy
import sys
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
from .i18n import tr
from .icons import create_app_icon
from .pipeline import PipelineResult, run_pipeline
from .pricing import estimate_request_cost, estimate_tokens, format_cost_estimate
from .profile_editor import ProfileEditorDialog
from .profiles import ProfileStore
from .providers import PROVIDER_META
from .secret_dialog import SecretWarningDialog
from .security import redact_secrets, scan_secrets, should_skip_secret_guard
from .settings_dialog import REPLY_LANGUAGES, SettingsDialog
from .styles import get_stylesheet
from .usage_store import UsageStore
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
    """Background worker executing the Fast or Deep prompt engineering pipeline."""

    status_changed = Signal(int, str)
    finished_result = Signal(int, object, str, str)

    def __init__(
        self,
        rid: int,
        cfg: dict[str, Any],
        source: str,
        reply_language: str,
        profile_id: str,
        pipeline_mode: str,
        cancel_token: CancellationToken,
    ):
        super().__init__()
        self.rid = rid
        self.cfg = copy.deepcopy(cfg)
        self.source = source
        self.reply_language = reply_language
        self.profile_id = profile_id
        self.pipeline_mode = pipeline_mode
        self.cancel_token = cancel_token

    def run(self) -> None:
        try:
            result = run_pipeline(
                self.cfg,
                self.source,
                self.reply_language,
                profile_id=self.profile_id,
                pipeline_mode=self.pipeline_mode,
                on_status=lambda msg: self.status_changed.emit(self.rid, msg),
                cancel_token=self.cancel_token,
            )
            err = ""
        except RequestCancelledError:
            result, err = None, "__CANCELLED__"
        except Exception as e:  # noqa: BLE001
            result, err = None, redact_secrets(str(e), level="balanced")
        self.finished_result.emit(self.rid, result, err, self.source)


class MainWindow(QMainWindow):
    """Primary desktop window with profiles, Fast/Deep pipeline, cost estimate, and i18n."""

    def __init__(
        self,
        cfg: dict[str, Any],
        on_hotkey_change: Callable[[str], tuple[bool, str]] | None = None,
        get_hotkey_vk: Callable[[], int | None] | None = None,
        on_hotkey_updated: Callable[[str], None] | None = None,
        on_language_updated: Callable[[str], None] | None = None,
        profile_store: ProfileStore | None = None,
        usage_store: UsageStore | None = None,
        tray_available: bool = True,
    ):
        super().__init__()
        self.cfg = cfg
        self._on_hotkey_change = on_hotkey_change
        self._get_hotkey_vk = get_hotkey_vk
        self._on_hotkey_updated = on_hotkey_updated
        self._on_language_updated = on_language_updated
        self.profile_store = profile_store or ProfileStore()
        self.usage_store = usage_store or UsageStore()
        self._tray_available = tray_available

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
        geom = self.cfg.get("window_geometry", {})
        self.resize(int(geom.get("width", 980)), int(geom.get("height", 700)))
        self.setMinimumSize(780, 500)

        self._build_ui()
        self._restore_splitter(geom.get("splitter_sizes"))
        self._reload_profiles()
        self._apply_translations()
        self._update_provider_pill()
        self._update_out_stats()
        self._update_preflight_estimate()

        QShortcut(QKeySequence("Escape"), self, activated=self.hide_to_tray)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)

    def _lang(self) -> str:
        return str(self.cfg.get("language", "en") or "en")

    def _t(self, key: str, **fmt: Any) -> str:
        return tr(key, self._lang(), **fmt)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(9)

        # Header row 1: App identity, provider pill, and secondary window actions
        header = QHBoxLayout()
        header.setSpacing(8)

        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("appTitle")
        header.addWidget(self.title_label)

        self.provider_pill = QPushButton()
        self.provider_pill.setObjectName("pillButton")
        self.provider_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.provider_pill.clicked.connect(self.open_settings)
        header.addWidget(self.provider_pill)

        header.addStretch(1)

        self.history_btn = QPushButton()
        self.history_btn.setEnabled(False)
        self.history_btn.clicked.connect(self._show_history_menu)
        header.addWidget(self.history_btn)

        self.profiles_btn = QPushButton()
        self.profiles_btn.clicked.connect(self.open_profiles)
        header.addWidget(self.profiles_btn)

        self.settings_btn = QPushButton()
        self.settings_btn.clicked.connect(self.open_settings)
        header.addWidget(self.settings_btn)

        root.addLayout(header)

        # Header row 2: Prompt profile, pipeline mode, and reply language controls
        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)

        self.profile_label = QLabel()
        self.profile_label.setObjectName("mutedLabel")
        controls_row.addWidget(self.profile_label)

        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(185)
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        controls_row.addWidget(self.profile_combo)

        self.pipeline_label = QLabel()
        self.pipeline_label.setObjectName("mutedLabel")
        controls_row.addWidget(self.pipeline_label)

        self.pipeline_combo = QComboBox()
        self.pipeline_combo.addItem("", "fast")
        self.pipeline_combo.addItem("", "deep")
        pidx = self.pipeline_combo.findData(self.cfg.get("pipeline_mode", "fast"))
        if pidx >= 0:
            self.pipeline_combo.setCurrentIndex(pidx)
        self.pipeline_combo.currentIndexChanged.connect(self._on_pipeline_changed)
        controls_row.addWidget(self.pipeline_combo)

        self.reply_label = QLabel()
        self.reply_label.setObjectName("mutedLabel")
        controls_row.addWidget(self.reply_label)

        self.reply_combo = QComboBox()
        self.reply_combo.addItems(REPLY_LANGUAGES)
        cur_reply = self.cfg.get("reply_language", "auto") or "none"
        ridx = self.reply_combo.findText(cur_reply)
        if ridx >= 0:
            self.reply_combo.setCurrentIndex(ridx)
        self.reply_combo.currentTextChanged.connect(self._on_reply_changed)
        controls_row.addWidget(self.reply_combo)

        controls_row.addStretch(1)
        root.addLayout(controls_row)

        # Warning banner
        self.warning_banner = QFrame()
        self.warning_banner.setObjectName("warningBanner")
        warn_layout = QHBoxLayout(self.warning_banner)
        warn_layout.setContentsMargins(12, 8, 12, 8)
        self.warning_label = QLabel("")
        self.warning_label.setObjectName("warningText")
        self.warning_label.setWordWrap(True)
        warn_layout.addWidget(self.warning_label, 1)
        self.warn_close_btn = QPushButton()
        self.warn_close_btn.setObjectName("ghostButton")
        self.warn_close_btn.clicked.connect(self.warning_banner.hide)
        warn_layout.addWidget(self.warn_close_btn)
        self.warning_banner.hide()
        root.addWidget(self.warning_banner)

        # Splitter
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)

        # Top pane: Source
        src_box = QWidget()
        src_layout = QVBoxLayout(src_box)
        src_layout.setContentsMargins(0, 0, 0, 0)
        src_layout.setSpacing(6)

        src_header = QHBoxLayout()
        self.src_lbl = QLabel()
        self.src_lbl.setObjectName("sectionLabel")
        src_header.addWidget(self.src_lbl)
        src_header.addStretch(1)
        self.estimate_label = QLabel("")
        self.estimate_label.setObjectName("mutedLabel")
        src_header.addWidget(self.estimate_label)
        self.clear_btn = QPushButton()
        self.clear_btn.setObjectName("ghostButton")
        self.clear_btn.clicked.connect(self._clear_source)
        src_header.addWidget(self.clear_btn)
        src_layout.addLayout(src_header)

        self.src_edit = QPlainTextEdit()
        self.src_edit.textChanged.connect(self._update_preflight_estimate)
        src_layout.addWidget(self.src_edit, 1)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 4, 0, 0)
        action_row.setSpacing(8)
        self.enhance_btn = QPushButton()
        self.enhance_btn.setObjectName("primaryButton")
        self.enhance_btn.clicked.connect(self._on_enhance_clicked)
        action_row.addWidget(self.enhance_btn)

        self.retry_btn = QPushButton()
        self.retry_btn.setEnabled(False)
        self.retry_btn.clicked.connect(self.start_enhance)
        action_row.addWidget(self.retry_btn)

        self.status_label = QLabel()
        self.status_label.setObjectName("statusLabel")
        action_row.addWidget(self.status_label, 1)
        src_layout.addLayout(action_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("progressBar")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        src_layout.addWidget(self.progress_bar)

        self.splitter.addWidget(src_box)

        # Bottom pane: Result + optional Notes
        out_box = QWidget()
        out_layout = QVBoxLayout(out_box)
        out_layout.setContentsMargins(0, 2, 0, 0)
        out_layout.setSpacing(6)

        out_header = QHBoxLayout()
        self.out_lbl = QLabel()
        self.out_lbl.setObjectName("sectionLabel")
        out_header.addWidget(self.out_lbl)
        out_header.addStretch(1)
        self.out_stats = QLabel("")
        self.out_stats.setObjectName("mutedLabel")
        out_header.addWidget(self.out_stats)
        out_layout.addLayout(out_header)

        self.out_edit = QPlainTextEdit()
        self.out_edit.textChanged.connect(self._update_out_stats)
        out_layout.addWidget(self.out_edit, 1)

        self.notes_lbl = QLabel()
        self.notes_lbl.setObjectName("sectionLabel")
        self.notes_lbl.hide()
        out_layout.addWidget(self.notes_lbl)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setReadOnly(True)
        self.notes_edit.setMaximumHeight(96)
        self.notes_edit.hide()
        out_layout.addWidget(self.notes_edit)

        self.src_edit.installEventFilter(self)
        self.out_edit.installEventFilter(self)

        self.splitter.addWidget(out_box)
        self.splitter.setSizes([240, 360])

        root.addWidget(self.splitter, 1)

        # Bottom bar
        bottom = QHBoxLayout()
        bottom.setSpacing(8)

        self.copy_close_btn = QPushButton()
        self.copy_close_btn.setObjectName("primaryButton")
        self.copy_close_btn.clicked.connect(self.copy_and_close)
        bottom.addWidget(self.copy_close_btn)

        self.copy_btn = QPushButton()
        self.copy_btn.clicked.connect(self.copy_only)
        bottom.addWidget(self.copy_btn)

        self.hide_btn = QPushButton()
        self.hide_btn.clicked.connect(self.hide_to_tray)
        bottom.addWidget(self.hide_btn)

        bottom.addStretch(1)

        self.hotkey_label = QLabel()
        self.hotkey_label.setObjectName("mutedLabel")
        bottom.addWidget(self.hotkey_label)

        root.addLayout(bottom)

    def _apply_translations(self) -> None:
        self.profile_label.setText(self._t("label_profile"))
        self.pipeline_label.setText(self._t("label_pipeline"))
        self.reply_label.setText(self._t("label_reply"))
        self.pipeline_combo.setItemText(0, self._t("pipeline_fast"))
        self.pipeline_combo.setItemText(1, self._t("pipeline_deep"))
        self.history_btn.setText(self._t("btn_history"))
        self.profiles_btn.setText(self._t("btn_profiles"))
        self.settings_btn.setText(self._t("btn_settings"))
        self.clear_btn.setText(self._t("btn_clear"))
        self.enhance_btn.setText(
            self._t("btn_cancel") if self._enhancing else self._t("btn_enhance")
        )
        self.retry_btn.setText(self._t("btn_retry"))
        self.copy_close_btn.setText(self._t("btn_copy_close"))
        self.copy_btn.setText(self._t("btn_copy"))
        self.hide_btn.setText(self._t("btn_hide"))
        self.warn_close_btn.setText(self._t("btn_dismiss"))
        self.src_lbl.setText(self._t("section_source"))
        self.out_lbl.setText(self._t("section_output"))
        self.notes_lbl.setText(self._t("section_notes"))
        self.src_edit.setPlaceholderText(self._t("ph_source"))
        self.out_edit.setPlaceholderText(self._t("ph_output"))
        self.hotkey_label.setText(
            self._t("hotkey_label", hotkey=self.cfg.get("hotkey", "ctrl+alt+e"))
        )
        if not self._enhancing and not self.status_label.text():
            self.set_status(self._t("status_ready"), "")

    def _reload_profiles(self) -> None:
        current = str(self.cfg.get("profile_id", "general"))
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for profile in self.profile_store.list_profiles():
            self.profile_combo.addItem(profile.name, profile.id)
        idx = self.profile_combo.findData(current)
        if idx < 0:
            idx = self.profile_combo.findData("general")
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)
        self.profile_combo.blockSignals(False)

    def _restore_splitter(self, sizes: Any) -> None:
        if isinstance(sizes, list) and len(sizes) == 2:
            with_ints = [max(100, int(s)) for s in sizes]
            self.splitter.setSizes(with_ints)

    def _persist_ui_state(self) -> None:
        self.cfg["window_geometry"] = {
            "width": self.width(),
            "height": self.height(),
            "splitter_sizes": self.splitter.sizes(),
        }
        save_config(self.cfg)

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
        if self._quitting or not self._tray_available:
            self._persist_ui_state()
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
        """Grab selected text (non-terminals on Windows, primary selection on Linux)."""
        selected = ""
        if sys.platform == "win32":
            prev = get_foreground_window()
            own_hwnd = int(self.winId())
            if prev and prev != own_hwnd:
                self._prev_hwnd = prev
                if window_class(prev) not in CONSOLE_CLASSES:
                    vk = self._get_hotkey_vk() if self._get_hotkey_vk else None
                    preserve = bool(self.cfg.get("preserve_clipboard", True))
                    selected = grab_selection_text(
                        QApplication.clipboard(),
                        vk,
                        preserve_clipboard=preserve,
                        process_events=QApplication.processEvents,
                    )
        elif sys.platform.startswith("linux"):
            selected = grab_selection_text(
                QApplication.clipboard(),
                None,
                preserve_clipboard=False,
                process_events=QApplication.processEvents,
            )

        self.show_and_focus(focus_output=False)
        if selected.strip():
            self.src_edit.setPlainText(selected.strip())
            self.out_edit.clear()
            self.start_enhance()
        else:
            self.set_status(self._t("status_type_or_paste"), "")

    def _on_enhance_clicked(self) -> None:
        if self._enhancing:
            self.cancel_enhance()
        else:
            self.start_enhance()

    def _on_profile_changed(self) -> None:
        pid = self.profile_combo.currentData()
        if pid:
            self.cfg["profile_id"] = pid
            save_config(self.cfg)
            self._update_preflight_estimate()

    def _on_pipeline_changed(self) -> None:
        mode = self.pipeline_combo.currentData()
        if mode in ("fast", "deep"):
            self.cfg["pipeline_mode"] = mode
            save_config(self.cfg)
            self._update_preflight_estimate()

    def _on_reply_changed(self, value: str) -> None:
        self.cfg["reply_language"] = "" if value == "none" else value
        save_config(self.cfg)

    def _projected_cost(self, source: str) -> tuple[int, float | None]:
        pipeline_mode = self.pipeline_combo.currentData() or "fast"
        calls = 2 if pipeline_mode == "deep" else 1
        in_tok = (estimate_tokens(source) + 180) * calls
        out_tok = min(int(self.cfg.get("max_output_tokens", 2048)), max(120, in_tok)) * calls
        pid = self.cfg.get("active_provider", "gemini")
        model = str(self.cfg.get("providers", {}).get(pid, {}).get("model", ""))
        cost = estimate_request_cost(
            model, in_tok, out_tok, custom_pricing=self.cfg.get("custom_pricing")
        )
        return in_tok, cost

    def _update_preflight_estimate(self) -> None:
        text = self.src_edit.toPlainText().strip()
        if not text:
            self.estimate_label.setText("")
            return
        in_tok, cost = self._projected_cost(text)
        mode_tag = "2 calls" if (self.pipeline_combo.currentData() == "deep") else "1 call"
        self.estimate_label.setText(f"~{in_tok} in tok · {format_cost_estimate(cost)} ({mode_tag})")

    def _check_secret_guard(self, source: str) -> tuple[str | None, bool]:
        """Return ``(source_to_send_or_None, had_unredacted_secrets)``."""
        if should_skip_secret_guard(self.cfg):
            return source, False
        level = str(self.cfg.get("secret_guard_level", "balanced") or "balanced")
        findings = scan_secrets(source, level=level)
        if not findings:
            return source, False

        pid = self.cfg.get("active_provider", "gemini")
        provider_name = PROVIDER_META.get(pid, {}).get("name", pid)
        dlg = SecretWarningDialog(findings, provider_name, self)
        dlg.exec()
        if dlg.action == SecretWarningDialog.ACTION_REDACT:
            cleaned = redact_secrets(source, level=level)
            self.src_edit.setPlainText(cleaned)
            return cleaned, False
        if dlg.action == SecretWarningDialog.ACTION_SEND_ANYWAY:
            return source, True
        self.set_status(self._t("status_cancelled_secret"), "")
        return None, False

    def start_enhance(self) -> None:
        """Validate input, run Secret Guard & budget checks, and start pipeline worker."""
        source = self.src_edit.toPlainText().strip()
        if not source:
            self.set_status(self._t("status_empty_source"), "error")
            self.src_edit.setFocus()
            return

        pid = self.cfg.get("active_provider", "gemini")
        meta = PROVIDER_META.get(pid, {"name": pid, "key_required": True})
        if meta["key_required"] and not effective_api_key(self.cfg, pid):
            self.set_status(self._t("status_missing_key", provider=meta["name"]), "error")
            self.open_settings()
            return

        checked_source, _had_secrets = self._check_secret_guard(source)
        if checked_source is None:
            return
        source = checked_source

        # Budget guard (estimate-based)
        _in_tok, projected_cost = self._projected_cost(source)
        allowed, budget_msg = self.usage_store.check_budget(self.cfg, projected_cost)
        if not allowed:
            QMessageBox.warning(self, "Budget Limit", budget_msg)
            self.set_status(budget_msg, "error")
            return

        self._request_id += 1
        rid = self._request_id
        reply_val = self.reply_combo.currentText()
        reply_lang = "" if reply_val == "none" else reply_val
        profile_id = self.profile_combo.currentData() or "general"
        pipeline_mode = self.pipeline_combo.currentData() or "fast"

        if self._active_token is not None:
            self._active_token.cancel()
        token = CancellationToken()
        self._active_token = token

        self.out_edit.clear()
        self.notes_edit.hide()
        self.notes_lbl.hide()
        self._enhancing = True
        self.retry_btn.setEnabled(False)
        self._request_started = time.monotonic()
        self._base_status = f"Enhancing via {meta['name']}..."
        self.enhance_btn.setText(self._t("btn_cancel"))
        self.progress_bar.show()
        self.set_status(self._base_status, "busy")
        self._elapsed_timer.start()

        worker = EnhanceWorker(rid, self.cfg, source, reply_lang, profile_id, pipeline_mode, token)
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
        self.set_status(self._t("status_cancelled"), "")

    def _set_idle_ui(self) -> None:
        self._enhancing = False
        self._elapsed_timer.stop()
        self.progress_bar.hide()
        self.enhance_btn.setText(self._t("btn_enhance"))
        self.enhance_btn.setEnabled(True)
        self.retry_btn.setEnabled(bool(self.src_edit.toPlainText().strip()))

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
        result: PipelineResult | None,
        err: str,
        source: str,
    ) -> None:
        if rid != self._request_id:
            return
        self._active_token = None
        self._set_idle_ui()
        if err == "__CANCELLED__":
            self.set_status(self._t("status_cancelled"), "")
            return
        if err or result is None:
            self.set_status(self._t("status_error"), "error")
            self.out_edit.setPlainText(err or "Unknown error.")
            return

        self.out_edit.setPlainText(result.text)
        self.out_edit.setFocus()
        self._render_notes(result)
        self._record_history(result.profile_id, result.model, source, result.text)

        self.usage_store.record(
            result.input_tokens,
            result.output_tokens,
            result.estimated_cost_usd,
        )

        details = [result.model]
        if result.input_tokens is not None and result.output_tokens is not None:
            details.append(f"{result.input_tokens}→{result.output_tokens} tok")
        if result.estimated_cost_usd is not None:
            details.append(format_cost_estimate(result.estimated_cost_usd))
        if result.fallback_reason:
            details.append(f"fallback: {result.fallback_reason}")

        self.set_status(
            f"Done in {result.elapsed_sec:.1f}s ({' · '.join(details)}).",
            "success",
        )

    def _render_notes(self, result: PipelineResult) -> None:
        lines: list[str] = []
        if result.ambiguities:
            lines.append(self._t("notes_ambiguities"))
            lines.extend(f"  • {item}" for item in result.ambiguities)
        if result.assumptions:
            lines.append(self._t("notes_assumptions"))
            lines.extend(f"  • {item}" for item in result.assumptions)
        if result.fidelity_warnings:
            lines.append(self._t("notes_fidelity"))
            lines.extend(f"  • {item}" for item in result.fidelity_warnings)
        if lines:
            self.notes_edit.setPlainText("\n".join(lines))
            self.notes_lbl.show()
            self.notes_edit.show()
        else:
            self.notes_lbl.hide()
            self.notes_edit.hide()

    # ----- in-memory session history (always secret-sanitized) -----
    def _record_history(self, profile_id: str, model: str, source: str, output: str) -> None:
        profile_name = self.profile_store.get_profile(profile_id).name
        entry = {
            "time": datetime.now().strftime("%H:%M"),
            "mode": profile_name,
            "model": model,
            "source": redact_secrets(source, level="balanced"),
            "output": redact_secrets(output, level="balanced"),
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
        clear_action = menu.addAction(self._t("menu_clear_history"))
        clear_action.triggered.connect(self._clear_history)
        menu.exec(self.history_btn.mapToGlobal(self.history_btn.rect().bottomLeft()))

    def _clear_history(self) -> None:
        self._history.clear()
        self.history_btn.setEnabled(False)
        self.set_status(self._t("status_history_cleared"), "")

    def copy_only(self) -> None:
        """Copy the enhanced prompt to clipboard without closing."""
        text = self.out_edit.toPlainText().strip()
        if not text:
            self.set_status(self._t("status_nothing_to_copy"), "error")
            return
        QApplication.clipboard().setText(text)
        self.copy_btn.setText(self._t("btn_copied"))
        self.set_status(self._t("status_copied"), "success")
        QTimer.singleShot(1400, lambda: self.copy_btn.setText(self._t("btn_copy")))

    def copy_and_close(self) -> None:
        """Copy the enhanced prompt, hide the window, and restore previous focus."""
        text = self.out_edit.toPlainText().strip()
        if not text:
            self.set_status(self._t("status_nothing_to_copy"), "error")
            return
        QApplication.clipboard().setText(text)
        self.hide()
        if self._prev_hwnd and self._prev_hwnd != int(self.winId()):
            bring_to_foreground(self._prev_hwnd)

    def open_profiles(self) -> None:
        """Open the modular Profile Editor dialog."""
        dlg = ProfileEditorDialog(self.profile_store, self)
        dlg.exec()
        self._reload_profiles()

    def open_settings(self) -> None:
        """Open the Settings dialog and apply any saved changes."""
        dlg = SettingsDialog(self.cfg, self, usage_store=self.usage_store)
        if dlg.exec() != SettingsDialog.DialogCode.Accepted:
            return

        old_hotkey = self.cfg.get("hotkey", "ctrl+alt+e")
        new_cfg = dlg.result_config()
        new_hotkey = new_cfg.get("hotkey", old_hotkey)

        if sys.platform == "win32" and self._on_hotkey_change and new_hotkey != old_hotkey:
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

        self._apply_translations()
        self._update_provider_pill()
        self._update_preflight_estimate()
        if self._on_hotkey_updated:
            self._on_hotkey_updated(self.cfg.get("hotkey", "ctrl+alt+e"))
        if self._on_language_updated:
            self._on_language_updated(self._lang())

        try:
            set_autostart(dlg.autostart_enabled())
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Autostart Error", f"Could not update startup shortcut:\n{e}")

        self.set_status(self._t("status_settings_saved"), "success")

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
