"""Profile Manager dialog: view, duplicate, create, edit, delete, import, and export profiles."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .profiles import ProfileStore, PromptProfile


class ProfileEditorDialog(QDialog):
    """GUI dialog for managing built-in and custom user prompt profiles."""

    def __init__(self, store: ProfileStore | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store or ProfileStore()
        self.setWindowTitle("Prompt Profiles")
        self.resize(820, 540)
        self.setMinimumSize(680, 440)

        self._profiles: list[PromptProfile] = []
        self._build_ui()
        self._reload_list()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        # Left column: profile list + actions
        left = QVBoxLayout()
        left.setSpacing(8)
        self.list_widget = QListWidget()
        self.list_widget.currentRowChanged.connect(self._on_selected)
        left.addWidget(self.list_widget, 1)

        list_btns1 = QHBoxLayout()
        new_btn = QPushButton("New")
        new_btn.clicked.connect(self._new_profile)
        dup_btn = QPushButton("Duplicate")
        dup_btn.clicked.connect(self._duplicate_selected)
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(self._delete_selected)
        list_btns1.addWidget(new_btn)
        list_btns1.addWidget(dup_btn)
        list_btns1.addWidget(del_btn)
        left.addLayout(list_btns1)

        list_btns2 = QHBoxLayout()
        imp_btn = QPushButton("Import JSON")
        imp_btn.clicked.connect(self._import_json)
        exp_btn = QPushButton("Export JSON")
        exp_btn.clicked.connect(self._export_json)
        list_btns2.addWidget(imp_btn)
        list_btns2.addWidget(exp_btn)
        left.addLayout(list_btns2)

        root.addLayout(left, 1)

        # Right column: editor form
        right = QVBoxLayout()
        right.setSpacing(8)
        form = QFormLayout()
        form.setSpacing(8)

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("e.g. my_custom_profile")
        form.addRow("Profile ID:", self.id_edit)

        self.name_edit = QLineEdit()
        form.addRow("Name:", self.name_edit)

        self.desc_edit = QLineEdit()
        form.addRow("Description:", self.desc_edit)

        self.sections_edit = QLineEdit()
        self.sections_edit.setPlaceholderText("Comma-separated, e.g. Goal, Context, Constraints")
        form.addRow("Sections:", self.sections_edit)

        right.addLayout(form)

        sys_lbl = QLabel("System prompt:")
        sys_lbl.setObjectName("sectionLabel")
        right.addWidget(sys_lbl)

        self.prompt_edit = QPlainTextEdit()
        right.addWidget(self.prompt_edit, 1)

        bottom = QHBoxLayout()
        self.hint_label = QLabel("")
        self.hint_label.setObjectName("mutedLabel")
        bottom.addWidget(self.hint_label, 1)

        self.save_btn = QPushButton("Save profile")
        self.save_btn.setObjectName("primaryButton")
        self.save_btn.clicked.connect(self._save_current)
        bottom.addWidget(self.save_btn)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        right.addLayout(bottom)

        root.addLayout(right, 2)

    def _reload_list(self, select_id: str | None = None) -> None:
        self._profiles = self.store.list_profiles()
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        target_row = 0
        for idx, profile in enumerate(self._profiles):
            suffix = " (built-in)" if profile.builtin else " (custom)"
            item = QListWidgetItem(f"{profile.name}{suffix}")
            self.list_widget.addItem(item)
            if select_id and profile.id == select_id:
                target_row = idx
        self.list_widget.blockSignals(False)
        if self._profiles:
            self.list_widget.setCurrentRow(target_row)
            self._on_selected(target_row)

    def _selected_profile(self) -> PromptProfile | None:
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._profiles):
            return self._profiles[row]
        return None

    def _on_selected(self, row: int) -> None:
        if not (0 <= row < len(self._profiles)):
            return
        profile = self._profiles[row]
        self.id_edit.setText(profile.id)
        self.name_edit.setText(profile.name)
        self.desc_edit.setText(profile.description)
        self.sections_edit.setText(", ".join(profile.recommended_sections))
        self.prompt_edit.setPlainText(profile.system_prompt)

        readonly = profile.builtin
        for widget in (
            self.id_edit,
            self.name_edit,
            self.desc_edit,
            self.sections_edit,
            self.prompt_edit,
            self.save_btn,
        ):
            widget.setEnabled(not readonly)
        self.hint_label.setText(
            "Built-in profile (read-only). Click Duplicate to customize."
            if readonly
            else "Custom user profile (editable)."
        )

    def _new_profile(self) -> None:
        self.list_widget.clearSelection()
        self.id_edit.setText("custom_profile")
        self.name_edit.setText("My Custom Profile")
        self.desc_edit.setText("")
        self.sections_edit.setText("Goal, Context, Constraints, Expected output")
        self.prompt_edit.setPlainText(
            "Rewrite the user's request as a clear English prompt.\n"
            "- NEVER solve the task yourself.\n"
            "- Preserve code, paths, and constraints verbatim.\n"
            "- Output ONLY the final prompt."
        )
        for widget in (
            self.id_edit,
            self.name_edit,
            self.desc_edit,
            self.sections_edit,
            self.prompt_edit,
            self.save_btn,
        ):
            widget.setEnabled(True)
        self.hint_label.setText("Editing new custom profile. Click Save profile to persist.")

    def _duplicate_selected(self) -> None:
        src = self._selected_profile()
        if src is None:
            return
        new_id = f"custom_{src.id}"
        self.list_widget.clearSelection()
        self.id_edit.setText(new_id)
        self.name_edit.setText(f"{src.name} (Copy)")
        self.desc_edit.setText(src.description)
        self.sections_edit.setText(", ".join(src.recommended_sections))
        self.prompt_edit.setPlainText(src.system_prompt)
        for widget in (
            self.id_edit,
            self.name_edit,
            self.desc_edit,
            self.sections_edit,
            self.prompt_edit,
            self.save_btn,
        ):
            widget.setEnabled(True)
        self.hint_label.setText("Duplicated. Adjust ID/prompt and click Save profile.")

    def _save_current(self) -> None:
        profile = PromptProfile(
            id=self.id_edit.text().strip().lower(),
            name=self.name_edit.text().strip(),
            description=self.desc_edit.text().strip(),
            recommended_sections=[
                s.strip() for s in self.sections_edit.text().split(",") if s.strip()
            ],
            system_prompt=self.prompt_edit.toPlainText().strip(),
            builtin=False,
        )
        try:
            self.store.save_user_profile(profile)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Profile", str(exc))
            return
        self._reload_list(select_id=profile.id)

    def _delete_selected(self) -> None:
        profile = self._selected_profile()
        if profile is None or profile.builtin:
            QMessageBox.information(self, "Cannot Delete", "Built-in profiles cannot be deleted.")
            return
        self.store.delete_user_profile(profile.id)
        self._reload_list()

    def _import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Profile JSON", "", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            imported = self.store.import_profile(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import Failed", str(exc))
            return
        self._reload_list(select_id=imported.id)

    def _export_json(self) -> None:
        profile = self._selected_profile()
        if profile is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Profile JSON", f"{profile.id}.json", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            self.store.export_profile(profile.id, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export Failed", str(exc))
