"""Dialog showing masked previews of detected secrets before cloud submission."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .security import SecretFinding


class SecretWarningDialog(QDialog):
    """Presents masked secret findings with Redact & Send / Send anyway / Cancel actions."""

    ACTION_CANCEL = 0
    ACTION_REDACT = 1
    ACTION_SEND_ANYWAY = 2

    def __init__(
        self,
        findings: list[SecretFinding],
        provider_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Secret Guard — Sensitive Data Detected")
        self.resize(520, 340)
        self.action = self.ACTION_CANCEL

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(10)

        intro = QLabel(
            f"Secret Guard detected <b>{len(findings)}</b> potential sensitive fragment(s) "
            f"before sending to <b>{provider_name}</b>:"
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        self.findings_list = QListWidget()
        for finding in findings:
            self.findings_list.addItem(
                f"{finding.label}  —  {finding.masked_preview}  →  {finding.placeholder}"
            )
        root.addWidget(self.findings_list, 1)

        disclaimer = QLabel(
            "Note: automated detection reduces accidental leaks but cannot guarantee "
            "identification of every possible secret format."
        )
        disclaimer.setObjectName("mutedLabel")
        disclaimer.setWordWrap(True)
        root.addWidget(disclaimer)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.redact_btn = QPushButton("Redact && Send")
        self.redact_btn.setObjectName("primaryButton")
        self.redact_btn.clicked.connect(self._on_redact)
        buttons.addWidget(self.redact_btn)

        self.send_anyway_btn = QPushButton("Send anyway")
        self.send_anyway_btn.clicked.connect(self._on_send_anyway)
        buttons.addWidget(self.send_anyway_btn)

        buttons.addStretch(1)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_btn)
        root.addLayout(buttons)

        self.redact_btn.setDefault(True)

    def _on_redact(self) -> None:
        self.action = self.ACTION_REDACT
        self.accept()

    def _on_send_anyway(self) -> None:
        self.action = self.ACTION_SEND_ANYWAY
        self.accept()
