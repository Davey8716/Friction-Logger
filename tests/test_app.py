import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from main import MainWindow
from storage import EntryStore


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "data" / "entries.json"
        self.store = EntryStore(self.path)

    def test_save_reload_edit_delete(self):
        first = self.store.add("Audio switches outputs\nAfter reconnecting monitor")
        second = self.store.add("Window position resets")
        self.assertEqual([e.id for e in self.store.list_entries()], [second.id, first.id])
        updated = self.store.update(first.id, "Audio switches — café")
        self.assertEqual(updated.created_at, first.created_at)
        reloaded = EntryStore(self.path)
        self.assertEqual(reloaded.list_entries("CAFÉ"), [updated])
        reloaded.delete(second.id)
        self.assertEqual(EntryStore(self.path).list_entries(), [updated])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))[0]["text"], updated.text)

    def test_literal_search_and_blank_validation(self):
        entry = self.store.add("100% of [windows] use_under_scores")
        for query in ("100%", "[windows]", "use_under", "WINDOWS"):
            self.assertEqual(self.store.list_entries(query), [entry])
        self.assertEqual(self.store.list_entries("missing"), [])
        with self.assertRaises(ValueError):
            self.store.add(" \n ")
        with self.assertRaises(ValueError):
            self.store.update(entry.id, " ")
        self.assertEqual(self.store.list_entries(), [entry])

    def test_failed_write_preserves_memory_and_file(self):
        entry = self.store.add("Keep me")
        before = self.path.read_bytes()
        with patch("storage.os.replace", side_effect=OSError("Disk unavailable")):
            with self.assertRaises(OSError):
                self.store.update(entry.id, "Changed")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.store.list_entries(), [entry])
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])

    def test_malformed_file_is_not_overwritten(self):
        self.path.parent.mkdir()
        for content in ("broken json", '{}', '[{"text":"missing fields"}]'):
            self.path.write_text(content, encoding="utf-8")
            with self.assertRaises(ValueError):
                EntryStore(self.path)
            self.assertEqual(self.path.read_text(encoding="utf-8"), content)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = EntryStore(Path(self.folder.name) / "entries.json")
        self.window = MainWindow(self.store)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def test_add_search_and_delete_confirmation(self):
        self.assertFalse(self.window.add_button.isEnabled())
        self.window.editor.setPlainText("Audio resets\nEvery restart")
        self.window.add_button.click()
        self.assertEqual(self.window.entries.count(), 1)
        self.assertEqual(self.window.editor.toPlainText(), "")
        self.assertTrue(self.window.edit_button.isEnabled())
        self.window.search.setText("MISSING")
        self.assertEqual(self.window.entries.count(), 0)
        self.assertFalse(self.window.delete_button.isEnabled())
        self.window.search.setText("AUDIO")
        self.assertEqual(self.window.entries.count(), 1)
        self.window.entries.setCurrentRow(0)
        with patch("main.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            self.window.delete_entry()
        self.assertEqual(len(self.store.list_entries()), 1)
        with patch("main.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.delete_entry()
        self.assertEqual(EntryStore(self.store.path).list_entries(), [])

    def test_edit_preserves_timestamp_and_failed_save_keeps_draft(self):
        entry = self.store.add("Original")
        self.window.refresh(entry.id)
        with patch("main.EditDialog") as dialog_class:
            dialog = dialog_class.return_value
            dialog.exec.return_value = QDialog.DialogCode.Accepted
            dialog.editor.toPlainText.return_value = "Updated"
            self.window.edit_entry()
        updated = self.window.entries.item(0).data(Qt.ItemDataRole.UserRole)
        self.assertEqual(updated.text, "Updated")
        self.assertEqual(updated.created_at, entry.created_at)
        self.window.editor.setPlainText("Unsaved draft")
        with patch.object(self.store, "add", side_effect=OSError("Disk full")):
            with patch("main.QMessageBox.critical") as message:
                self.window.add_entry()
                message.assert_called_once()
        self.assertEqual(self.window.editor.toPlainText(), "Unsaved draft")

    def test_keyboard_shortcuts(self):
        self.window.activateWindow()
        self.window.editor.setFocus()
        self.app.processEvents()
        self.window.editor.setPlainText("Keyboard entry")
        QTest.keyClick(self.window.editor, Qt.Key.Key_Return)
        self.assertEqual(len(self.store.list_entries()), 1)
        QTest.keyClick(self.window.editor, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(self.window.search.hasFocus())

    def test_delete_all_confirmation_and_save_failure(self):
        self.assertFalse(self.window.delete_all_button.isEnabled())
        self.store.add("Audio")
        self.store.add("Monitor")
        self.window.search.setText("Audio")
        self.assertEqual(self.window.entries.count(), 1)
        self.assertTrue(self.window.delete_all_button.isEnabled())
        with patch("main.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            self.window.delete_all_button.click()
        self.assertEqual(len(self.store.list_entries()), 2)
        before = self.store.path.read_bytes()
        with patch("main.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            with patch("storage.os.replace", side_effect=OSError("Disk unavailable")):
                with patch("main.QMessageBox.critical") as message:
                    self.window.delete_all_button.click()
                    message.assert_called_once()
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(len(self.store.list_entries()), 2)
        self.assertEqual(self.window.entries.count(), 1)
        with patch("main.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.delete_all_button.click()
        self.assertEqual(EntryStore(self.store.path).list_entries(), [])
        self.assertEqual(self.window.entries.count(), 0)
        self.assertEqual(self.window.search.text(), "")
        self.assertFalse(self.window.delete_all_button.isEnabled())

    def test_enter_save_and_shift_enter_newline(self):
        self.window.editor.setPlainText("First line")
        self.window.editor.moveCursor(self.window.editor.textCursor().MoveOperation.End)
        QTest.keyClick(self.window.editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClicks(self.window.editor, "Second line")
        self.assertEqual(self.window.editor.toPlainText(), "First line\nSecond line")
        self.assertEqual(self.store.list_entries(), [])
        QTest.keyClick(self.window.editor, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
        self.assertEqual(self.store.list_entries()[0].text, "First line\nSecond line")
        self.assertEqual(self.window.editor.toPlainText(), "")
        QTest.keyClick(self.window.editor, Qt.Key.Key_Return)
        self.assertEqual(len(self.store.list_entries()), 1)


if __name__ == "__main__":
    unittest.main()
