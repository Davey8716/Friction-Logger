"""Entry input widget with Enter-to-save keyboard handling."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QPlainTextEdit


class EntryEditor(QPlainTextEdit):
    save_requested = Signal()

    def keyPressEvent(self, event):
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not event.modifiers() & (
                    Qt.KeyboardModifier.ShiftModifier
                    | Qt.KeyboardModifier.ControlModifier
                    | Qt.KeyboardModifier.AltModifier
                    | Qt.KeyboardModifier.MetaModifier
                )):
            self.save_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

