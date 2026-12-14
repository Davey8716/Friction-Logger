"""Calendar widget with navigation, today highlighting, and entry indicators."""

from PySide6.QtCore import QDate, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter
from PySide6.QtWidgets import QCalendarWidget, QComboBox, QToolButton


class EntryCalendar(QCalendarWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.entry_dates = set()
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

    def set_entry_dates(self, dates):
        dates = set(dates)
        if dates != self.entry_dates:
            self.entry_dates = dates
            self.updateCells()

    def paint_entry_dot(self, painter, rect, day):
        if day not in self.entry_dates:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#4caf50"))
        text_width = QFontMetricsF(self.font()).horizontalAdvance(
            self.locale().toString(day.day())
        )
        centre = QRectF(rect).center()
        x = min(rect.right() - 3, centre.x() + max(10, text_width / 2) + 5)
        painter.drawEllipse(QPointF(x, centre.y()), 2, 2)
        painter.restore()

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
            self.paint_entry_dot(painter, rect, day)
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
        self.paint_entry_dot(painter, rect, day)

