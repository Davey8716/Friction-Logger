"""A small desktop notebook for PC annoyances."""

import argparse
import sys
from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QDate, QPointF, QRectF, Qt, QStandardPaths, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCalendarWidget, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
    QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from storage import EntryStore


class EntryCalendar(QCalendarWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        # Qt has no public setters for the controls in its navigation bar.
        year_button = self.findChild(QToolButton, "qt_calendar_yearbutton")
        self.navigation_bar = year_button.parentWidget()
        self.navigation_layout = self.navigation_bar.layout()
        self.navigation_bar.setStyleSheet(
            "QWidget#qt_calendar_navigationbar { background-color: palette(base); } "
            "QToolButton { background-color: palette(base); color: palette(text); border: none; } "
            "QToolButton:hover { background-color: palette(button); } "
            "QComboBox { background-color: palette(button); color: palette(text); }"
        )
        month_button = self.findChild(QToolButton, "qt_calendar_monthbutton")
        self.month_dropdown = QComboBox(self.navigation_bar)
        self.month_dropdown.setAccessibleName("Choose calendar month")
        self.month_dropdown.setToolTip("Choose a month")
        self.month_dropdown.setMaxVisibleItems(12)
        for month in range(1, 13):
            self.month_dropdown.addItem(self.locale().standaloneMonthName(month), month)
        self.navigation_layout.replaceWidget(month_button, self.month_dropdown)
        month_button.hide()
        self.month_dropdown.activated.connect(self.choose_month)
        self.year_dropdown = QComboBox(self.navigation_bar)
        self.year_dropdown.setAccessibleName("Choose calendar year")
        self.year_dropdown.setToolTip("Choose a year")
        self.year_dropdown.setMaxVisibleItems(12)
        year = QDate.currentDate().year()
        for value in range(year - 100, year + 101):
            self.year_dropdown.addItem(str(value), value)
        self.navigation_layout.replaceWidget(year_button, self.year_dropdown)
        year_button.hide()
        self.year_dropdown.activated.connect(self.choose_year)
        self.currentPageChanged.connect(self.sync_navigation)
        self.sync_navigation(self.yearShown(), self.monthShown())

    def choose_month(self, index):
        self.setCurrentPage(self.yearShown(), self.month_dropdown.itemData(index))

    def choose_year(self, index):
        self.setCurrentPage(self.year_dropdown.itemData(index), self.monthShown())

    def sync_navigation(self, year, month):
        self.month_dropdown.setCurrentIndex(self.month_dropdown.findData(month))
        index = self.year_dropdown.findData(year)
        if index == -1:
            self.year_dropdown.addItem(str(year), year)
            index = self.year_dropdown.count() - 1
        self.year_dropdown.setCurrentIndex(index)
        today = QDate.currentDate()
        current_style = (
            "QComboBox { color: #4caf50; } "
            "QComboBox QAbstractItemView { color: palette(text); }"
        )
        self.month_dropdown.setStyleSheet(current_style if month == today.month() else "")
        self.year_dropdown.setStyleSheet(current_style if year == today.year() else "")

    def paintCell(self, painter, rect, day):
        if day != QDate.currentDate():
            super().paintCell(painter, rect, day)
            if day == self.selectedDate():
                painter.save()
                painter.setPen(QColor("white"))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                side = min(rect.width(), rect.height()) - 4
                square = QRectF(0, 0, side, side)
                square.moveCenter(QRectF(rect).center())
                painter.drawRect(square)
                painter.restore()
            return
        # Keep today's number green even when Qt applies selection colours.
        painter.save()
        background = (self.palette().highlight() if day == self.selectedDate()
                      else self.palette().base())
        painter.fillRect(rect, background)
        painter.setPen(QColor("#4caf50"))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setFont(self.font())
        day_text = self.locale().toString(day.day())
        text_bounds = QFontMetricsF(painter.font()).tightBoundingRect(day_text)
        centre = QRectF(rect).center()
        diameter = min(20, rect.width() - 6, rect.height() - 6)
        circle = QRectF(0, 0, diameter, diameter)
        circle.moveCenter(centre)
        circle.translate(-1, 0)
        painter.drawEllipse(circle)
        # Centre the visible digits rather than the font's line-height box.
        baseline = QPointF(centre.x() - text_bounds.center().x(),
                           centre.y() - text_bounds.center().y())
        painter.drawText(baseline, day_text)
        painter.restore()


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


class MainWindow(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.selected_day = datetime.now().astimezone().date()
        self.setWindowTitle("PC Friction Logger")
        self.resize(825, 720)
        self.setMinimumHeight(560)
        self.setFixedWidth(825)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(6)

        title = QLabel("PC Friction Logger")
        font = title.font()
        font.setPointSize(20)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        layout.addWidget(QLabel("Get PC annoyances out of your head and into one place."))
        results_row = QHBoxLayout()
        results_row.setSpacing(12)
        entry_layout = QVBoxLayout()
        entry_layout.setSpacing(6)
        results_row.addLayout(entry_layout, 1)
        self.search = QLineEdit()
        self.search.setFixedWidth(500)
        self.search.setPlaceholderText("Search by wording…")
        self.search.setAccessibleName("Search entries by wording")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda: self.refresh())
        entry_layout.addWidget(self.search)

        entry_label = QLabel("&What's annoying you?")
        entry_layout.addWidget(entry_label)
        self.editor = EntryEditor()
        self.editor.setFixedWidth(500)
        self.editor.save_requested.connect(self.add_entry)
        self.editor.setMaximumHeight(130)
        entry_label.setBuddy(self.editor)
        entry_layout.addWidget(self.editor)
        add_controls = QWidget()
        add_controls.setFixedWidth(500)
        add_row = QHBoxLayout(add_controls)
        add_row.setContentsMargins(0, 0, 0, 0)
        add_row.addWidget(QLabel("Enter to save · Shift+Enter for a new line"))
        add_row.addStretch()
        self.add_button = QPushButton("&Add entry")
        self.add_button.setEnabled(False)
        self.add_button.clicked.connect(self.add_entry)
        self.editor.textChanged.connect(
            lambda: self.add_button.setEnabled(bool(self.editor.toPlainText().strip()))
        )
        add_row.addWidget(self.add_button)
        entry_layout.addWidget(add_controls)

        self.count_label = QLabel()
        entry_layout.addWidget(self.count_label)
        log_layout = QVBoxLayout()
        log_layout.setSpacing(6)
        self.entries = QListWidget()
        self.entries.setFixedWidth(500)
        self.entries.setAccessibleName("Saved annoyances")
        self.entries.setWordWrap(True)
        self.entries.setSpacing(6)
        self.entries.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.entries.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.entries.itemSelectionChanged.connect(self.update_actions)
        self.entries.itemDoubleClicked.connect(lambda _: self.edit_entry())
        log_layout.addWidget(self.entries, 1)
        self.empty_label = QLabel()
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        log_layout.addWidget(self.empty_label, 1)
        entry_controls = QWidget()
        entry_controls.setFixedWidth(500)
        actions = QHBoxLayout(entry_controls)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch()
        self.edit_button = QPushButton("&Edit")
        self.delete_button = QPushButton("&Delete")
        self.delete_all_button = QPushButton("Delete all")
        self.edit_button.clicked.connect(self.edit_entry)
        self.delete_button.clicked.connect(self.delete_entry)
        self.delete_all_button.clicked.connect(self.delete_all_entries)
        actions.addWidget(self.edit_button)
        actions.addWidget(self.delete_button)
        actions.addWidget(self.delete_all_button)
        log_layout.addWidget(entry_controls)
        entry_layout.addLayout(log_layout, 1)

        calendar_sidebar = QWidget()
        calendar_layout = QVBoxLayout(calendar_sidebar)
        calendar_layout.setContentsMargins(0, 0, 0, 0)
        calendar_layout.setSpacing(6)
        self.calendar = EntryCalendar()
        self.calendar.setAccessibleName("Filter entries by date")
        self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.calendar.setSelectedDate(QDate(self.selected_day.year, self.selected_day.month, self.selected_day.day))
        self.calendar.selectionChanged.connect(self.select_calendar_day)
        # Clicking the highlighted day also reapplies it after choosing All dates.
        self.calendar.clicked.connect(lambda _: self.select_calendar_day())
        self.calendar_frame = QFrame()
        self.calendar_frame.setObjectName("calendarFrame")
        self.calendar_frame.setStyleSheet(
            "QFrame#calendarFrame { border: 1px solid palette(mid); border-radius: 3px; }"
        )
        frame_layout = QVBoxLayout(self.calendar_frame)
        frame_layout.setContentsMargins(3, 3, 3, 3)
        frame_layout.setSpacing(0)
        frame_layout.addWidget(self.calendar)
        sidebar_width = max(280, self.calendar_frame.sizeHint().width())
        calendar_sidebar.setFixedWidth(sidebar_width)
        side_margin = max(0, min(20, (825 - 500 - 12 - sidebar_width) // 2))
        layout.setContentsMargins(side_margin, 20, side_margin, 20)
        calendar_layout.addWidget(self.calendar_frame)
        self.all_dates_button = QPushButton("Show all dates")
        self.all_dates_button.setFixedWidth(150)
        self.all_dates_button.setToolTip("Show entries from every date, keeping any search text active.")
        self.all_dates_button.setCheckable(True)
        self.all_dates_button.clicked.connect(self.show_all_dates)
        calendar_layout.addWidget(self.all_dates_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.today_button = QPushButton("Go to today")
        self.today_button.setFixedWidth(150)
        self.today_button.setCheckable(True)
        self.today_button.setToolTip("Return to the current month and day and show today's entries.")
        self.today_button.clicked.connect(self.show_today)
        calendar_layout.addWidget(self.today_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.calendar_summary = QLabel()
        self.calendar_summary.setTextFormat(Qt.TextFormat.RichText)
        self.calendar_summary.setWordWrap(True)
        self.calendar_summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        self.calendar_summary.setOpenExternalLinks(False)
        self.calendar_summary.linkActivated.connect(self.navigate_to_month)
        calendar_layout.addWidget(self.calendar_summary)
        self.calendar.currentPageChanged.connect(lambda _year, _month: self.refresh())
        calendar_layout.addStretch()
        calendar_column = QHBoxLayout()
        calendar_column.setContentsMargins(0, 0, 0, 0)
        calendar_column.addWidget(calendar_sidebar)
        calendar_column.addStretch()
        results_row.addLayout(calendar_column)
        layout.addLayout(results_row, 1)

        QShortcut(QKeySequence.StandardKey.Find, self, activated=self.focus_search)
        self.refresh()
        self.editor.setFocus()

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def select_calendar_day(self):
        day = self.calendar.selectedDate()
        self.selected_day = day.toPython()
        self.refresh()

    def show_all_dates(self):
        self.selected_day = None
        self.refresh()

    def show_today(self):
        today = QDate.currentDate()
        self.selected_day = today.toPython()
        self.calendar.setSelectedDate(today)
        self.calendar.showSelectedDate()
        self.refresh()

    def selected_entry(self):
        item = self.entries.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def navigate_to_month(self, link):
        year, month = map(int, link.split(":"))
        self.calendar.setCurrentPage(year, month)

    def update_actions(self):
        selected = self.selected_entry() is not None
        self.edit_button.setEnabled(selected)
        self.delete_button.setEnabled(selected)
        self.delete_all_button.setEnabled(bool(self.store.list_entries()))

    def update_calendar_summary(self):
        year, month = self.calendar.yearShown(), self.calendar.monthShown()
        today = QDate.currentDate()
        self.today_button.setChecked(
            self.selected_day == today.toPython()
            and year == today.year() and month == today.month()
        )
        dates = [datetime.fromisoformat(entry.created_at).astimezone().date()
                 for entry in self.store.list_entries()]
        month_counts = [0] * 12
        for day in dates:
            if day.year == year:
                month_counts[day.month - 1] += 1
        year_count = sum(month_counts)
        def count_line(label, count):
            text = escape(f"{label}: {count} {'entry' if count == 1 else 'entries'}")
            return f'<span style="color: #808080;">{text}</span>' if count == 0 else text

        lines = [count_line(f"{year} total", year_count), ""]
        link_colour = self.calendar_summary.palette().color(self.calendar_summary.foregroundRole()).name()
        for month_number, count in enumerate(month_counts, start=1):
            month_name = self.calendar.locale().standaloneMonthName(month_number)
            line = count_line(month_name, count)
            if count:
                line = (f'<a href="{year}:{month_number}" '
                        f'style="color: {link_colour}; text-decoration: underline;">{line}</a>')
            lines.append(line)
        self.calendar_summary.setText("<br>\n".join(lines))

    def refresh(self, select_id=None):
        selected = self.selected_entry()
        select_id = select_id or (selected.id if selected else None)
        matches = self.store.list_entries(self.search.text())
        needs_day = self.selected_day is not None and (
            self.selected_day.year != self.calendar.yearShown()
            or self.selected_day.month != self.calendar.monthShown()
        )
        if self.selected_day is not None:
            matches = [entry for entry in matches
                       if datetime.fromisoformat(entry.created_at).astimezone().date() == self.selected_day]
        if needs_day:
            matches = []
        total = len(self.store.list_entries())
        self.entries.clear()
        for entry in matches:
            stamp = datetime.fromisoformat(entry.created_at).astimezone().strftime("%d %b %Y, %H:%M")
            item = QListWidgetItem(f"{stamp}\n\n{entry.text}")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.entries.addItem(item)
            if entry.id == select_id:
                self.entries.setCurrentItem(item)
        date_label = self.selected_day.strftime("%d %b %Y") if self.selected_day else "All dates"
        if needs_day:
            date_label = "Select a day"
        self.count_label.setText(f"{date_label} · {len(matches)} of {total} entries")
        if needs_day:
            empty_message = "Select a day in this month to view its entries."
        elif not total:
            empty_message = "No entries yet. Log your first annoyance above."
        elif self.search.text():
            empty_message = "No matching entries. Try another search or choose Show all dates."
        elif self.selected_day is not None:
            empty_message = "No entries for this day. Choose another day or Show all dates."
        else:
            empty_message = "No entries yet."
        self.empty_label.setText(empty_message)
        self.all_dates_button.setChecked(self.selected_day is None)
        self.empty_label.setVisible(not matches)
        self.entries.setVisible(bool(matches))
        self.update_calendar_summary()
        self.update_actions()

    def save_error(self, error):
        QMessageBox.critical(self, "Couldn't save entries", f"Your change was not saved.\n\n{error}")

    def add_entry(self):
        if not self.editor.toPlainText().strip():
            return
        try:
            entry = self.store.add(self.editor.toPlainText())
        except (OSError, ValueError) as error:
            self.save_error(error)
            return
        self.editor.clear()
        self.selected_day = datetime.now().astimezone().date()
        self.calendar.setSelectedDate(QDate(self.selected_day.year, self.selected_day.month, self.selected_day.day))
        self.calendar.showSelectedDate()
        self.search.clear()
        self.refresh(entry.id)
        self.editor.setFocus()

    def edit_entry(self):
        entry = self.selected_entry()
        if entry is None:
            return
        dialog = EditDialog(entry.text, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.store.update(entry.id, dialog.editor.toPlainText())
        except (OSError, ValueError) as error:
            self.save_error(error)
            return
        self.refresh(entry.id)

    def delete_all_entries(self):
        total = len(self.store.list_entries())
        if not total:
            return
        answer = QMessageBox.question(
            self, "Delete all entries?",
            f"Permanently delete all {total} saved entries, including those hidden by date or search?\n\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.delete_all()
        except OSError as error:
            self.save_error(error)
            return
        self.search.clear()
        self.refresh()

    def delete_entry(self):
        entry = self.selected_entry()
        if entry is None:
            return
        answer = QMessageBox.question(
            self, "Delete entry?", "Permanently delete this annoyance?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.delete(entry.id)
        except OSError as error:
            self.save_error(error)
            return
        self.refresh()


def main():
    parser = argparse.ArgumentParser(description="Log and search PC annoyances.")
    parser.add_argument("--data-file", type=Path, help="Use a specific JSON file instead of your normal entries.")
    args = parser.parse_args()
    app = QApplication(sys.argv)
    app_font = app.font()
    app_font.setBold(True)
    app.setFont(app_font)
    app.setApplicationName("PC Friction Logger")
    data_path = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    try:
        store = EntryStore(args.data_file if args.data_file is not None else data_path / "entries.json")
    except (OSError, ValueError) as error:
        QMessageBox.critical(None, "Couldn't open entries", f"{error}\n\nYour existing file has not been changed.")
        return 1
    window = MainWindow(store)
    if args.data_file is not None:
        window.setWindowTitle(f"PC Friction Logger — {args.data_file.name}")
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
