"""Dialogs for editing saved friction entries."""

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPlainTextEdit, QVBoxLayout


class EditDialog(QDialog):
    def __init__(self, text, parent):
        super().__init__(parent)
        self.setWindowTitle("Edit entry")
        self.resize(520, 320)
        layout = QVBoxLayout(self)
        self.editor = QPlainTextEdit(text)
        self.editor.setAccessibleName("Entry text")
        layout.addWidget(self.editor)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.editor.textChanged.connect(self._validate)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._validate()

    def _validate(self):
        self.save_button.setEnabled(bool(self.editor.toPlainText().strip()))

