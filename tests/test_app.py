import json
import os
import tempfile
import unittest
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDate, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from main_window import MainWindow
from main import open_default_store
from storage import EntryStore


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "data" / "entries.json"
        self.store = EntryStore(self.path)

    def test_default_filename_and_legacy_migration(self):
        folder = self.path.parent
        store = open_default_store(folder)
        self.assertEqual(store.path.name, "friction entries.json")
        entry = self.store.add("Keep this entry")
        original = self.path.read_bytes()
        migrated = open_default_store(folder)
        self.assertEqual(migrated.list_entries(), [entry])
        self.assertEqual(migrated.path.read_bytes(), original)
        self.assertFalse(self.path.exists())
        migrated.update(entry.id, "Still saves")
        self.assertEqual(EntryStore(migrated.path).list_entries()[0].text, "Still saves")

    def test_default_store_preserves_both_files_when_new_file_exists(self):
        self.store.add("Legacy entry")
        new_path = self.path.parent / "friction entries.json"
        entry = EntryStore(new_path).add("Current entry")
        legacy_bytes = self.path.read_bytes()
        self.assertEqual(open_default_store(self.path.parent).list_entries(), [entry])
        self.assertEqual(self.path.read_bytes(), legacy_bytes)

    def test_invalid_legacy_file_is_left_untouched(self):
        self.path.parent.mkdir()
        self.path.write_text("broken json", encoding="utf-8")
        with self.assertRaises(ValueError):
            open_default_store(self.path.parent)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "broken json")
        self.assertFalse((self.path.parent / "friction entries.json").exists())

    def test_save_reload_edit_delete(self):
        first = self.store.add("Audio switches outputs\nAfter reconnecting monitor")
        second = self.store.add("Window position resets")
        self.assertEqual([e.id for e in self.store.list_entries()], [second.id, first.id])
        updated = self.store.update(first.id, "Audio switches — café")
        self.assertEqual(updated.created_at, first.created_at)
        reloaded = EntryStore(self.path)
        self.assertIn(updated, reloaded.list_entries())
        reloaded.delete(second.id)
        self.assertEqual(EntryStore(self.path).list_entries(), [updated])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))[0]["text"], updated.text)

    def test_blank_validation(self):
        entry = self.store.add("100% of [windows] use_under_scores")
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

    def test_open_data_folder_before_first_save(self):
        self.window.store = EntryStore(Path(self.folder.name) / "custom" / "entries.json")
        with patch("main_window.QDesktopServices.openUrl", return_value=True) as open_url:
            self.window.data_folder_button.click()
        folder = self.window.store.path.parent
        self.assertTrue(folder.is_dir())
        self.assertFalse(self.window.store.path.exists())
        self.assertEqual(Path(open_url.call_args.args[0].toLocalFile()), folder.resolve())

    def test_open_data_folder_reports_failures(self):
        with patch("main_window.QDesktopServices.openUrl", return_value=False):
            with patch("main_window.QMessageBox.warning") as warning:
                self.window.data_folder_button.click()
                warning.assert_called_once()
                self.assertIn(str(self.store.path.parent.resolve()), warning.call_args.args[2])
        with patch("main_window.QDesktopServices.openUrl") as open_url:
            with patch.object(Path, "mkdir", side_effect=OSError("Access denied")):
                with patch("main_window.QMessageBox.warning") as warning:
                    self.window.data_folder_button.click()
                    warning.assert_called_once()
            open_url.assert_not_called()

    def test_add_and_delete_confirmation(self):
        self.assertFalse(self.window.add_button.isEnabled())
        self.window.editor.setPlainText("Audio resets\nEvery restart")
        self.window.add_button.click()
        self.assertEqual(self.window.entries.count(), 1)
        self.assertEqual(self.window.editor.toPlainText(), "")
        self.assertTrue(self.window.edit_button.isEnabled())
        self.window.entries.setCurrentRow(0)
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            self.window.delete_entry()
        self.assertEqual(len(self.store.list_entries()), 1)
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.delete_entry()
        self.assertEqual(EntryStore(self.store.path).list_entries(), [])

    def test_edit_preserves_timestamp_and_failed_save_keeps_draft(self):
        entry = self.store.add("Original")
        self.window.refresh(entry.id)
        with patch("main_window.EditDialog") as dialog_class:
            dialog = dialog_class.return_value
            dialog.exec.return_value = QDialog.DialogCode.Accepted
            dialog.editor.toPlainText.return_value = "Updated"
            self.window.edit_entry()
        updated = self.window.entries.item(0).data(Qt.ItemDataRole.UserRole)
        self.assertEqual(updated.text, "Updated")
        self.assertEqual(updated.created_at, entry.created_at)
        self.window.editor.setPlainText("Unsaved draft")
        with patch.object(self.store, "add", side_effect=OSError("Disk full")):
            with patch("main_window.QMessageBox.critical") as message:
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

    def test_delete_all_confirmation_and_save_failure(self):
        self.assertFalse(self.window.delete_all_button.isEnabled())
        self.store.add("Audio")
        self.store.add("Monitor")
        self.window.refresh()
        self.assertEqual(self.window.entries.count(), 2)
        self.assertTrue(self.window.delete_all_button.isEnabled())
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            self.window.delete_all_button.click()
        self.assertEqual(len(self.store.list_entries()), 2)
        before = self.store.path.read_bytes()
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            with patch("storage.os.replace", side_effect=OSError("Disk unavailable")):
                with patch("main_window.QMessageBox.critical") as message:
                    self.window.delete_all_button.click()
                    message.assert_called_once()
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(len(self.store.list_entries()), 2)
        self.assertEqual(self.window.entries.count(), 2)
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.delete_all_button.click()
        self.assertEqual(EntryStore(self.store.path).list_entries(), [])
        self.assertEqual(self.window.entries.count(), 0)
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

    def load_dated_entries(self, rows):
        self.store.path.write_text(json.dumps([
            {"id": str(index), "text": text, "created_at": timestamp.isoformat()}
            for index, (text, timestamp) in enumerate(rows)
        ]), encoding="utf-8")
        self.store = EntryStore(self.store.path)
        self.window.store = self.store
        self.window.refresh()

    def test_calendar_today_other_days_and_all_dates(self):
        now = datetime.now().astimezone()
        yesterday = now - timedelta(days=1)
        self.load_dated_entries([
            ("Audio today", now), ("Audio yesterday", yesterday),
            ("Monitor yesterday", yesterday - timedelta(minutes=1)),
        ])
        self.assertEqual(self.window.selected_day, now.date())
        self.assertEqual(self.window.entries.count(), 1)
        self.window.calendar.setSelectedDate(QDate(yesterday.year, yesterday.month, yesterday.day))
        self.assertEqual(self.window.entries.count(), 2)
        self.window.all_dates_button.click()
        self.assertIsNone(self.window.selected_day)
        self.assertEqual(self.window.entries.count(), 3)
        # A click on the already highlighted day must restore its date filter.
        self.window.calendar.clicked.emit(self.window.calendar.selectedDate())
        self.assertEqual(self.window.selected_day, yesterday.date())
        self.assertEqual(self.window.entries.count(), 2)
        self.window.calendar.setSelectedDate(QDate.currentDate().addDays(-10))
        self.assertEqual(self.window.entries.count(), 0)
        self.assertIn("No entries for this day", self.window.empty_label.text())
        self.assertFalse(self.window.edit_button.isEnabled())
        self.window.all_dates_button.click()
        self.assertEqual(self.window.entries.count(), 3)

    def test_calendar_entry_dots_follow_saved_dates_and_deletions(self):
        now = datetime.now().astimezone()
        earlier = now - timedelta(days=40)
        today = QDate.currentDate()
        earlier_day = QDate(earlier.year, earlier.month, earlier.day)
        self.load_dated_entries([
            ("First today", now), ("Second today", now), ("Earlier", earlier),
        ])
        self.assertEqual(self.window.calendar.entry_dates, {today, earlier_day})
        self.window.all_dates_button.click()
        self.window.calendar.setCurrentPage(earlier.year, earlier.month)
        self.assertEqual(self.window.calendar.entry_dates, {today, earlier_day})
        self.window.today_button.click()
        self.window.entries.setCurrentRow(0)
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.delete_entry()
            self.assertIn(today, self.window.calendar.entry_dates)
            self.window.entries.setCurrentRow(0)
            self.window.delete_entry()
            self.assertEqual(self.window.calendar.entry_dates, {earlier_day})
            self.window.delete_all_entries()
        self.assertEqual(self.window.calendar.entry_dates, set())
        self.window.editor.setPlainText("New entry")
        self.window.add_entry()
        self.assertEqual(self.window.calendar.entry_dates, {today})

    def test_calendar_paints_entry_dot_beside_normal_selected_and_today_numbers(self):
        calendar = self.window.calendar
        today = QDate.currentDate()
        other_day = today.addDays(1)
        for day, selected in ((other_day, today), (other_day, other_day), (today, today)):
            with self.subTest(day=day, selected=selected):
                calendar.setSelectedDate(selected)
                for has_entry in (False, True):
                    calendar.set_entry_dates({day} if has_entry else set())
                    image = QImage(40, 30, QImage.Format.Format_ARGB32)
                    image.fill(QColor("magenta"))
                    painter = QPainter(image)
                    try:
                        calendar.paintCell(painter, QRect(0, 0, 40, 30), day)
                    finally:
                        painter.end()
                    self.assertEqual(image.pixelColor(35, 15) == QColor("#4caf50"), has_entry)

    def test_calendar_summary_tracks_visible_month_and_year(self):
        self.load_dated_entries([
            ("Audio", datetime(2026, 12, 14, 12).astimezone()),
            ("Monitor", datetime(2026, 12, 15, 12).astimezone()),
            ("Keyboard", datetime(2026, 11, 1, 12).astimezone()),
            ("Mouse", datetime(2027, 1, 1, 12).astimezone()),
        ])
        self.window.calendar.setCurrentPage(2026, 12)
        self.window.refresh()
        summary = self.window.calendar_summary.text()
        self.assertIn("2026 total: 3 entries", summary)
        self.assertIn("December: 2 entries", summary)
        self.assertIn("November: 1 entry", summary)
        self.assertIn("January: 0 entries", summary)
        self.assertEqual(len(summary.splitlines()), 14)
        self.window.all_dates_button.click()
        self.assertEqual(self.window.calendar_summary.text(), summary)
        self.window.calendar.setCurrentPage(2026, 11)
        self.assertEqual(self.window.calendar_summary.text(), summary)
        self.window.calendar.setCurrentPage(2027, 2)
        self.assertIn("2027 total: 1 entry", self.window.calendar_summary.text())
        self.assertIn("January: 1 entry", self.window.calendar_summary.text())
        self.assertIn("February: 0 entries", self.window.calendar_summary.text())
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.delete_all_entries()
        self.assertIn("2027 total: 0 entries", self.window.calendar_summary.text())
        self.assertEqual(self.window.calendar_summary.text().count(": 0 entries"), 13)

    def test_month_summary_links_navigate_within_year_and_preserve_filters(self):
        self.load_dated_entries([
            ("Audio November", datetime(2026, 11, 14, 12).astimezone()),
            ("Audio December", datetime(2026, 12, 14, 12).astimezone()),
            ("Audio January", datetime(2027, 1, 1, 12).astimezone()),
        ])
        self.window.calendar.setSelectedDate(QDate(2026, 12, 14))
        summary = self.window.calendar_summary.text()
        self.assertIn('href="2026:11"', summary)
        self.assertIn('href="2026:12"', summary)
        self.assertNotIn('href="2026:1"', summary)
        selected = self.window.selected_day
        self.window.calendar_summary.linkActivated.emit("2026:11")
        self.assertEqual(self.window.calendar.yearShown(), 2026)
        self.assertEqual(self.window.calendar.monthShown(), 11)
        self.assertEqual(self.window.selected_day, selected)
        self.assertEqual(self.window.entries.count(), 0)
        self.window.all_dates_button.click()
        self.window.calendar_summary.linkActivated.emit("2026:12")
        self.assertEqual(self.window.entries.count(), 3)
        self.assertTrue(self.window.all_dates_button.isChecked())
        self.window.calendar.setCurrentPage(2027, 2)
        self.assertIn('href="2027:1"', self.window.calendar_summary.text())
        self.window.calendar_summary.linkActivated.emit("2027:1")
        self.assertEqual(self.window.calendar.yearShown(), 2027)
        self.assertEqual(self.window.calendar.monthShown(), 1)

    def test_browsing_month_clears_entries_unless_all_dates_is_active(self):
        today = QDate.currentDate()
        earlier = today.addMonths(-1)
        self.load_dated_entries([
            ("Today's entry", datetime.now().astimezone()),
            ("Earlier entry", datetime(earlier.year(), earlier.month(), earlier.day(), 12).astimezone()),
        ])
        self.assertEqual(self.window.entries.count(), 1)
        self.assertTrue(self.window.today_button.isChecked())
        self.window.calendar.showPreviousMonth()
        self.assertEqual(self.window.entries.count(), 0)
        self.assertFalse(self.window.today_button.isChecked())
        self.assertFalse(self.window.edit_button.isEnabled())
        self.assertIn("Select a day", self.window.empty_label.text())
        self.window.calendar.setSelectedDate(earlier)
        self.assertEqual(self.window.entries.count(), 1)
        self.assertIn("Earlier entry", self.window.entries.item(0).text())
        self.window.all_dates_button.click()
        self.window.calendar.showNextMonth()
        self.assertEqual(self.window.entries.count(), 2)
        self.assertTrue(self.window.all_dates_button.isChecked())
        self.window.today_button.click()
        self.assertEqual(self.window.entries.count(), 1)
        self.assertTrue(self.window.today_button.isChecked())
        self.assertFalse(self.window.all_dates_button.isChecked())

    def test_local_midnight_date_filter(self):
        today = datetime.now().astimezone().date()
        midnight = datetime.combine(today, time.min).astimezone()
        self.load_dated_entries([
            ("Before midnight", (midnight - timedelta(seconds=1)).astimezone(timezone.utc)),
            ("After midnight", (midnight + timedelta(seconds=1)).astimezone(timezone(timedelta(hours=-8)))),
        ])
        self.assertEqual(self.window.entries.count(), 1)
        self.assertIn("After midnight", self.window.entries.item(0).text())
        yesterday = today - timedelta(days=1)
        self.window.calendar.setSelectedDate(QDate(yesterday.year, yesterday.month, yesterday.day))
        self.assertEqual(self.window.entries.count(), 1)
        self.assertIn("Before midnight", self.window.entries.item(0).text())

    def test_today_button_restores_day_and_visible_month(self):
        now = datetime.now().astimezone()
        self.load_dated_entries([
            ("Audio today", now), ("Monitor today", now),
            ("Audio earlier", now - timedelta(days=40)),
        ])
        today = QDate.currentDate()
        self.window.calendar.setSelectedDate(today.addMonths(-2))
        self.window.all_dates_button.click()
        self.window.today_button.click()
        self.assertEqual(self.window.selected_day, today.toPython())
        self.assertEqual(self.window.calendar.selectedDate(), today)
        self.assertEqual(self.window.calendar.monthShown(), today.month())
        self.assertEqual(self.window.calendar.yearShown(), today.year())
        self.assertFalse(self.window.all_dates_button.isChecked())
        self.assertEqual(self.window.entries.count(), 2)
        # Month navigation can leave today's selection unchanged.
        self.window.calendar.setCurrentPage(today.year() - 1, today.month())
        self.window.today_button.click()
        self.assertEqual(self.window.calendar.yearShown(), today.year())
        self.assertEqual(self.window.calendar.monthShown(), today.month())

    def test_year_dropdown_and_navigation_stay_in_sync(self):
        calendar = self.window.calendar
        selected = self.window.selected_day
        month = calendar.monthShown()
        year = calendar.yearShown() - 5
        index = calendar.year_dropdown.findData(year)
        calendar.year_dropdown.setCurrentIndex(index)
        calendar.year_dropdown.activated.emit(index)
        self.assertEqual(calendar.yearShown(), year)
        self.assertEqual(calendar.monthShown(), month)
        self.assertEqual(self.window.selected_day, selected)
        calendar.setCurrentPage(year + 1, 1)
        self.assertEqual(calendar.year_dropdown.currentData(), year + 1)
        self.window.today_button.click()
        self.assertEqual(calendar.year_dropdown.currentData(), QDate.currentDate().year())

    def test_month_dropdown_and_navigation_stay_in_sync(self):
        calendar = self.window.calendar
        selected = self.window.selected_day
        calendar.setCurrentPage(2026, 12)
        index = calendar.month_dropdown.findData(3)
        calendar.month_dropdown.setCurrentIndex(index)
        calendar.month_dropdown.activated.emit(index)
        self.assertEqual(calendar.monthShown(), 3)
        self.assertEqual(calendar.yearShown(), 2026)
        self.assertEqual(self.window.selected_day, selected)
        calendar.setCurrentPage(2026, 12)
        calendar.showNextMonth()
        self.assertEqual(calendar.month_dropdown.currentData(), 1)
        self.assertEqual(calendar.year_dropdown.currentData(), 2027)
        self.window.today_button.click()
        self.assertEqual(calendar.month_dropdown.currentData(), QDate.currentDate().month())

    def test_add_from_past_day_returns_to_today_and_delete_refreshes(self):
        self.window.calendar.setSelectedDate(QDate.currentDate().addDays(-5))
        self.window.editor.setPlainText("New entry")
        self.window.add_button.click()
        self.assertEqual(self.window.selected_day, datetime.now().astimezone().date())
        self.assertEqual(self.window.calendar.selectedDate(), QDate.currentDate())
        self.assertEqual(self.window.entries.count(), 1)
        with patch("main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            self.window.delete_entry()
        self.assertEqual(self.window.entries.count(), 0)
        self.assertFalse(self.window.delete_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
