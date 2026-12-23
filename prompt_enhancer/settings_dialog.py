"""Four-tab Settings dialog (Provider & Keys, Security, Cost & Budgets, General)."""

from __future__ import annotations

import copy
import sys
from typing import Any

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .cancellation import CancellationToken, RequestCancelledError
from .config import is_autostart_enabled
from .credentials import (
    CredentialStoreError,
    credential_store_name,
    delete_credential,
    get_credential,
    is_credential_store_available,
    set_credential,
)
from .providers import PROVIDER_META, test_connection
from .security import SECRET_GUARD_LEVELS
from .usage_store import UsageStore
from .win32_hotkey import parse_hotkey

REPLY_LANGUAGES = ["auto", "Ukrainian", "Russian", "English", "none"]


def _wrap_scroll(widget: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setWidget(widget)
    return scroll


class ConnectionTestWorker(QThread):
    """Background worker testing provider connectivity."""

    completed = Signal(bool, str)

    def __init__(
        self,
        provider_id: str,
        provider_cfg: dict[str, Any],
        timeout_sec: float,
        *,
        allow_insecure_http: bool = False,
        trust_localhost: bool = True,
    ):
        super().__init__()
        self.provider_id = provider_id
        self.provider_cfg = copy.deepcopy(provider_cfg)
        self.timeout_sec = timeout_sec
        self.allow_insecure_http = allow_insecure_http
        self.trust_localhost = trust_localhost
        self.cancel_token = CancellationToken()

    def run(self) -> None:
        try:
            model_used, elapsed = test_connection(
                self.provider_id,
                self.provider_cfg,
                self.timeout_sec,
                cancel_token=self.cancel_token,
                allow_insecure_http=self.allow_insecure_http,
                trust_localhost=self.trust_localhost,
            )
            self.completed.emit(True, f"OK ({model_used}, {elapsed:.2f}s)")
        except RequestCancelledError:
            self.completed.emit(False, "Cancelled.")
        except Exception as e:  # noqa: BLE001
            self.completed.emit(False, str(e))


class SettingsDialog(QDialog):
    """Modal dialog editing non-sensitive config and OS Credential Manager keys."""

    def __init__(
        self,
        cfg: dict[str, Any],
        parent: QWidget | None = None,
        usage_store: UsageStore | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Settings — Prompt Enhancer")
        self.resize(600, 500)
        self.setMinimumSize(520, 420)

        self._cfg = copy.deepcopy(cfg)
        self._current_provider = self._cfg.get("active_provider", "gemini")
        self._test_thread: ConnectionTestWorker | None = None
        self._usage_store = usage_store or UsageStore()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        tabs = QTabWidget()
        tabs.addTab(_wrap_scroll(self._build_provider_tab()), "Provider & Keys")
        tabs.addTab(_wrap_scroll(self._build_security_tab()), "Security")
        tabs.addTab(_wrap_scroll(self._build_cost_tab()), "Cost & Budgets")
        tabs.addTab(_wrap_scroll(self._build_general_tab()), "General")
        root.addWidget(tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        if save_btn:
            save_btn.setObjectName("primaryButton")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._load_provider_fields(self._current_provider)

    # ----- tabs -----
    def _build_provider_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)

        self.provider_combo = QComboBox()
        for pid, meta in PROVIDER_META.items():
            self.provider_combo.addItem(meta["name"], pid)
        idx = self.provider_combo.findData(self._current_provider)
        if idx >= 0:
            self.provider_combo.setCurrentIndex(idx)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        form.addRow("Active provider:", self.provider_combo)

        self.base_url_label = QLabel("Base URL:")
        self.base_url_edit = QLineEdit()
        self.base_url_edit.setPlaceholderText("http://localhost:11434/v1")
        form.addRow(self.base_url_label, self.base_url_edit)

        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("Leave empty to keep stored key / env var")
        self.toggle_key_btn = QPushButton("Show")
        self.toggle_key_btn.setCheckable(True)
        self.toggle_key_btn.setFixedWidth(64)
        self.toggle_key_btn.toggled.connect(self._toggle_api_key_visibility)
        self.save_key_btn = QPushButton("Save key")
        self.save_key_btn.clicked.connect(self._save_key_to_vault)
        self.delete_key_btn = QPushButton("Delete")
        self.delete_key_btn.clicked.connect(self._delete_key_from_vault)
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(self.toggle_key_btn)
        key_row.addWidget(self.save_key_btn)
        key_row.addWidget(self.delete_key_btn)
        form.addRow("API key:", key_row)

        self.vault_status_label = QLabel("")
        self.vault_status_label.setObjectName("mutedLabel")
        form.addRow("", self.vault_status_label)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        form.addRow("Model:", self.model_combo)

        self.fallback_edit = QLineEdit()
        self.fallback_edit.setPlaceholderText("Comma-separated fallback models (optional)")
        form.addRow("Fallback models:", self.fallback_edit)

        layout.addLayout(form)

        self.key_hint_label = QLabel("")
        self.key_hint_label.setObjectName("mutedLabel")
        self.key_hint_label.setOpenExternalLinks(True)
        self.key_hint_label.setWordWrap(True)
        layout.addWidget(self.key_hint_label)

        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.test_btn = QPushButton("Test connection")
        self.test_btn.clicked.connect(self._run_connection_test)
        self.test_status = QLabel("")
        self.test_status.setObjectName("statusLabel")
        self.test_status.setWordWrap(True)
        test_row.addWidget(self.test_btn)
        test_row.addWidget(self.test_status, 1)
        layout.addLayout(test_row)

        layout.addStretch(1)
        return tab

    def _build_security_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)

        self.secret_level_combo = QComboBox()
        for level in SECRET_GUARD_LEVELS:
            self.secret_level_combo.addItem(level.capitalize(), level)
        cur_level = str(self._cfg.get("secret_guard_level", "balanced") or "balanced")
        lidx = self.secret_level_combo.findData(cur_level)
        if lidx >= 0:
            self.secret_level_combo.setCurrentIndex(lidx)
        form.addRow("Secret Guard level:", self.secret_level_combo)
        layout.addLayout(form)

        self.secret_guard_check = QCheckBox(
            "Warn before sending detected secrets to cloud providers"
        )
        self.secret_guard_check.setChecked(bool(self._cfg.get("secret_guard", True)))
        layout.addWidget(self.secret_guard_check)

        self.trust_localhost_secrets_check = QCheckBox(
            "Bypass Secret Guard for localhost / 127.0.0.1 endpoints (explicit opt-in)"
        )
        self.trust_localhost_secrets_check.setChecked(
            bool(self._cfg.get("trust_localhost_for_secrets", False))
        )
        layout.addWidget(self.trust_localhost_secrets_check)

        self.trust_localhost_check = QCheckBox(
            "Allow plain HTTP for localhost / 127.0.0.1 endpoints (e.g. Ollama)"
        )
        self.trust_localhost_check.setChecked(bool(self._cfg.get("trust_localhost", True)))
        layout.addWidget(self.trust_localhost_check)

        self.allow_insecure_http_check = QCheckBox(
            "Allow plain HTTP for remote OpenAI-compatible endpoints (NOT recommended)"
        )
        self.allow_insecure_http_check.setChecked(bool(self._cfg.get("allow_insecure_http", False)))
        layout.addWidget(self.allow_insecure_http_check)

        note = QLabel(
            "API keys are stored in Windows Credential Manager (never plaintext config.json). "
            "Secret Guard reduces accidental leaks but cannot detect every secret format."
        )
        note.setObjectName("mutedLabel")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return tab

    def _build_cost_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)

        self.max_tokens_spin = QSpinBox()
        self.max_tokens_spin.setRange(128, 16384)
        self.max_tokens_spin.setSingleStep(128)
        self.max_tokens_spin.setValue(int(self._cfg.get("max_output_tokens", 2048)))
        form.addRow("Max output tokens:", self.max_tokens_spin)

        self.per_req_spin = QDoubleSpinBox()
        self.per_req_spin.setRange(0.0, 100.0)
        self.per_req_spin.setDecimals(3)
        self.per_req_spin.setSingleStep(0.01)
        self.per_req_spin.setPrefix("$ ")
        self.per_req_spin.setValue(float(self._cfg.get("max_cost_per_request_usd", 0.05)))
        form.addRow("Max cost / request (0 = off):", self.per_req_spin)

        self.daily_budget_spin = QDoubleSpinBox()
        self.daily_budget_spin.setRange(0.0, 10000.0)
        self.daily_budget_spin.setDecimals(2)
        self.daily_budget_spin.setPrefix("$ ")
        self.daily_budget_spin.setValue(float(self._cfg.get("daily_budget_usd", 0.0)))
        form.addRow("Daily budget (0 = unlimited):", self.daily_budget_spin)

        self.monthly_budget_spin = QDoubleSpinBox()
        self.monthly_budget_spin.setRange(0.0, 100000.0)
        self.monthly_budget_spin.setDecimals(2)
        self.monthly_budget_spin.setPrefix("$ ")
        self.monthly_budget_spin.setValue(float(self._cfg.get("monthly_budget_usd", 0.0)))
        form.addRow("Monthly budget (0 = unlimited):", self.monthly_budget_spin)

        layout.addLayout(form)

        self.enable_fallback_check = QCheckBox("Enable automatic model fallback on errors")
        self.enable_fallback_check.setChecked(bool(self._cfg.get("enable_fallback", True)))
        layout.addWidget(self.enable_fallback_check)

        self.block_expensive_fallback_check = QCheckBox(
            "Block fallback to models more expensive than primary"
        )
        self.block_expensive_fallback_check.setChecked(
            bool(self._cfg.get("block_expensive_fallback", True))
        )
        layout.addWidget(self.block_expensive_fallback_check)

        day_usd, month_usd = self._usage_store.get_totals()
        usage_lbl = QLabel(
            f"Estimated usage so far: today ~${day_usd:.4f} · this month ~${month_usd:.4f} "
            "(estimates only, not exact billing)."
        )
        usage_lbl.setObjectName("mutedLabel")
        usage_lbl.setWordWrap(True)
        layout.addWidget(usage_lbl)

        layout.addStretch(1)
        return tab

    def _build_general_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem("English", "en")
        self.lang_combo.addItem("Українська", "uk")
        lidx = self.lang_combo.findData(self._cfg.get("language", "en"))
        if lidx >= 0:
            self.lang_combo.setCurrentIndex(lidx)
        form.addRow("Interface language:", self.lang_combo)

        self.hotkey_edit = QLineEdit(str(self._cfg.get("hotkey", "ctrl+alt+e")))
        self.hotkey_edit.setPlaceholderText("ctrl+alt+e")
        form.addRow("Global hotkey:", self.hotkey_edit)

        hotkey_hint = QLabel(
            "On Linux (X11/Wayland), bind a desktop shortcut (e.g. Ctrl+Alt+E) to: "
            "prompt-enhancer --grab"
            if sys.platform.startswith("linux")
            else "Modifiers: ctrl, alt, shift, win + letter, digit, f1–f24, or space."
        )
        hotkey_hint.setObjectName("mutedLabel")
        hotkey_hint.setWordWrap(True)
        form.addRow("", hotkey_hint)

        self.reply_combo = QComboBox()
        self.reply_combo.addItems(REPLY_LANGUAGES)
        cur_reply = self._cfg.get("reply_language", "auto") or "none"
        ridx = self.reply_combo.findText(cur_reply)
        if ridx >= 0:
            self.reply_combo.setCurrentIndex(ridx)
        form.addRow("Default reply language:", self.reply_combo)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.addItem("Light", "light")
        tidx = self.theme_combo.findData(self._cfg.get("theme", "dark"))
        if tidx >= 0:
            self.theme_combo.setCurrentIndex(tidx)
        form.addRow("Theme:", self.theme_combo)

        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setDecimals(1)
        self.temp_spin.setValue(float(self._cfg.get("temperature", 0.3)))
        form.addRow("Temperature:", self.temp_spin)

        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(5, 120)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setValue(int(self._cfg.get("timeout_sec", 20)))
        form.addRow("Timeout per attempt:", self.timeout_spin)

        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(1, 5)
        self.retries_spin.setValue(int(self._cfg.get("retries_per_model", 2)))
        form.addRow("Retries per model:", self.retries_spin)

        layout.addLayout(form)

        self.preserve_clipboard_check = QCheckBox(
            "Preserve original clipboard when grabbing selected text"
        )
        self.preserve_clipboard_check.setChecked(bool(self._cfg.get("preserve_clipboard", True)))
        layout.addWidget(self.preserve_clipboard_check)

        autostart_label = (
            "Start automatically on login (~/.config/autostart)"
            if sys.platform.startswith("linux")
            else "Start automatically with Windows (in system tray)"
        )
        self.autostart_check = QCheckBox(autostart_label)
        self.autostart_check.setChecked(is_autostart_enabled())
        layout.addWidget(self.autostart_check)

        layout.addStretch(1)
        return tab

    # ----- provider switching & vault -----
    def _update_vault_status(self, provider_id: str) -> None:
        store_name = credential_store_name()
        if not is_credential_store_available():
            if sys.platform.startswith("linux"):
                self.vault_status_label.setText(
                    "Linux Secret Service unavailable — install 'libsecret-tools' or use env vars."
                )
            else:
                self.vault_status_label.setText(
                    "OS credential store unavailable — use environment variables."
                )
            return
        try:
            stored = bool(get_credential(provider_id))
        except CredentialStoreError as exc:
            self.vault_status_label.setText(str(exc))
            return
        self.vault_status_label.setText(
            f"Key stored securely in {store_name}." if stored else f"No key stored in {store_name}."
        )

    def _save_key_to_vault(self) -> None:
        key = self.api_key_edit.text().strip()
        if not key:
            return
        try:
            set_credential(self._current_provider, key)
        except CredentialStoreError as exc:
            QMessageBox.warning(self, "Credential Store Error", str(exc))
            return
        self.api_key_edit.clear()
        self._update_vault_status(self._current_provider)

    def _delete_key_from_vault(self) -> None:
        try:
            delete_credential(self._current_provider)
        except CredentialStoreError as exc:
            QMessageBox.warning(self, "Credential Store Error", str(exc))
            return
        self.api_key_edit.clear()
        self._update_vault_status(self._current_provider)

    def _save_current_provider_fields(self) -> None:
        pcfg = self._cfg["providers"].setdefault(self._current_provider, {})
        pcfg["model"] = self.model_combo.currentText().strip()
        fb_raw = self.fallback_edit.text()
        pcfg["fallback_models"] = [m.strip() for m in fb_raw.split(",") if m.strip()]
        if PROVIDER_META[self._current_provider]["base_url_supported"]:
            pcfg["base_url"] = self.base_url_edit.text().strip()

    def _load_provider_fields(self, provider_id: str) -> None:
        meta = PROVIDER_META[provider_id]
        pcfg = self._cfg["providers"].setdefault(provider_id, {})

        show_url = meta["base_url_supported"]
        self.base_url_label.setVisible(show_url)
        self.base_url_edit.setVisible(show_url)
        self.base_url_edit.setText(str(pcfg.get("base_url", meta["default_base_url"])))

        self.api_key_edit.clear()
        self.api_key_edit.setPlaceholderText(
            "Optional for local servers (e.g. Ollama)"
            if not meta["key_required"]
            else f"Enter new {meta['name']} API key & click Save key"
        )
        self._update_vault_status(provider_id)

        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for suggestion in meta["suggestions"]:
            self.model_combo.addItem(suggestion)
        self.model_combo.setCurrentText(str(pcfg.get("model", meta["suggestions"][0])))
        self.model_combo.blockSignals(False)

        fallbacks = pcfg.get("fallback_models", [])
        self.fallback_edit.setText(
            ", ".join(fallbacks) if isinstance(fallbacks, list) else str(fallbacks)
        )

        key_url = meta["key_url"]
        if key_url:
            self.key_hint_label.setText(
                f'Get API key: <a style="color:#6d96ff;" href="{key_url}">{key_url}</a>'
            )
        else:
            self.key_hint_label.setText("")

        self._set_test_status("", "")

    def _on_provider_changed(self) -> None:
        self._save_current_provider_fields()
        self._current_provider = self.provider_combo.currentData()
        self._load_provider_fields(self._current_provider)

    def _toggle_api_key_visibility(self, visible: bool) -> None:
        self.api_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        )
        self.toggle_key_btn.setText("Hide" if visible else "Show")

    # ----- connection test -----
    def _set_test_status(self, text: str, state: str) -> None:
        self.test_status.setText(text)
        self.test_status.setProperty("state", state)
        self.test_status.style().unpolish(self.test_status)
        self.test_status.style().polish(self.test_status)

    def _run_connection_test(self) -> None:
        if self._test_thread and self._test_thread.isRunning():
            return
        self._save_current_provider_fields()
        pid = self._current_provider
        pcfg = copy.deepcopy(self._cfg["providers"][pid])
        typed_key = self.api_key_edit.text().strip()
        if typed_key:
            pcfg["api_key"] = typed_key
        timeout_sec = min(float(self.timeout_spin.value()), 25.0)

        self.test_btn.setEnabled(False)
        self._set_test_status("Testing...", "busy")

        worker = ConnectionTestWorker(
            pid,
            pcfg,
            timeout_sec,
            allow_insecure_http=self.allow_insecure_http_check.isChecked(),
            trust_localhost=self.trust_localhost_check.isChecked(),
        )
        self._test_thread = worker
        worker.completed.connect(self._on_test_completed)
        worker.finished.connect(self._on_test_thread_finished)
        worker.start()

    def _on_test_completed(self, ok: bool, message: str) -> None:
        self.test_btn.setEnabled(True)
        self._set_test_status(message, "success" if ok else "error")

    def _on_test_thread_finished(self) -> None:
        if self._test_thread is not None:
            self._test_thread.deleteLater()
            self._test_thread = None

    # ----- accept / cleanup -----
    def _on_accept(self) -> None:
        hotkey = self.hotkey_edit.text().strip()
        try:
            parse_hotkey(hotkey)
        except ValueError as e:
            QMessageBox.warning(self, "Invalid Hotkey", str(e))
            return

        # Save any typed API key straight into the OS credential store (fail-closed)
        typed_key = self.api_key_edit.text().strip()
        if typed_key:
            try:
                set_credential(self._current_provider, typed_key)
            except CredentialStoreError as exc:
                QMessageBox.warning(self, "Credential Store Error", str(exc))
                return
            self.api_key_edit.clear()

        self._save_current_provider_fields()
        self._cfg["active_provider"] = self._current_provider
        self._cfg["language"] = self.lang_combo.currentData()
        self._cfg["hotkey"] = hotkey
        reply_val = self.reply_combo.currentText()
        self._cfg["reply_language"] = "" if reply_val == "none" else reply_val
        self._cfg["theme"] = self.theme_combo.currentData()
        self._cfg["temperature"] = float(self.temp_spin.value())
        self._cfg["max_output_tokens"] = int(self.max_tokens_spin.value())
        self._cfg["timeout_sec"] = int(self.timeout_spin.value())
        self._cfg["retries_per_model"] = int(self.retries_spin.value())
        self._cfg["preserve_clipboard"] = self.preserve_clipboard_check.isChecked()
        self._cfg["secret_guard"] = self.secret_guard_check.isChecked()
        self._cfg["secret_guard_level"] = self.secret_level_combo.currentData()
        self._cfg["trust_localhost_for_secrets"] = self.trust_localhost_secrets_check.isChecked()
        self._cfg["trust_localhost"] = self.trust_localhost_check.isChecked()
        self._cfg["allow_insecure_http"] = self.allow_insecure_http_check.isChecked()
        self._cfg["enable_fallback"] = self.enable_fallback_check.isChecked()
        self._cfg["block_expensive_fallback"] = self.block_expensive_fallback_check.isChecked()
        self._cfg["max_cost_per_request_usd"] = float(self.per_req_spin.value())
        self._cfg["daily_budget_usd"] = float(self.daily_budget_spin.value())
        self._cfg["monthly_budget_usd"] = float(self.monthly_budget_spin.value())
        self.accept()

    def done(self, result: int) -> None:
        if self._test_thread and self._test_thread.isRunning():
            self._test_thread.cancel_token.cancel()
            self._test_thread.wait(1500)
        super().done(result)

    def result_config(self) -> dict[str, Any]:
        return copy.deepcopy(self._cfg)

    def autostart_enabled(self) -> bool:
        return self.autostart_check.isChecked()
