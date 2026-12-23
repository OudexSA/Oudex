from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import Qt, QDate, QEvent, QLocale
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import (
    QApplication,
    QAbstractSpinBox,
    QAbstractSlider,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QFormLayout,
    QHeaderView,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.numbers import parse_number

from ..i18n import is_rtl, manager, mixed_text, set_widget_direction, text_side, tr, tr_text
from ..widgets.table import MixedTextDelegate, StatusTextDelegate


class NoWheelComboBox(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        # Without this the longest entry sets the width of the whole window.
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)
        if is_rtl():
            self.setItemDelegate(MixedTextDelegate(self))

    def initStyleOption(self, option) -> None:  # noqa: N802
        super().initStyleOption(option)
        option.currentText = mixed_text(option.currentText)

    def showPopup(self) -> None:  # noqa: N802
        widest = self.view().sizeHintForColumn(0) + 40
        self.view().setMinimumWidth(min(widest, self.screen().availableGeometry().width() - 40))
        super().showPopup()

    def wheelEvent(self, event):
        try:
            if not self.view().isVisible():
                event.ignore()
                return
        except Exception:
            event.ignore()
            return
        super().wheelEvent(event)


class StatusComboBox(NoWheelComboBox):
    """List of statuses: `currentText()` keeps the French value to store, only what is drawn is translated."""

    def __init__(self, statuses: list[str]):
        super().__init__()
        self.setItemDelegate(StatusTextDelegate(self))
        self.addItems(statuses)

    def initStyleOption(self, option) -> None:  # noqa: N802
        super().initStyleOption(option)
        option.currentText = mixed_text(tr_text(self.currentText()))


class SmartDoubleSpinBox(QDoubleSpinBox):
    """Number field that reads 1,234.50 as well as 1 234,50."""

    def __init__(self, blank_when_zero: bool = False):
        super().__init__()
        self._blank_when_zero = blank_when_zero
        self.setKeyboardTracking(False)
        self.setStepType(QAbstractSpinBox.DefaultStepType)
        self.setGroupSeparatorShown(True)
        self.setAlignment(text_side())

    def _blank_value(self) -> float:
        """Value of an empty field: zero, or the allowed value closest to it."""
        return min(max(0.0, float(self.minimum())), float(self.maximum()))

    def textFromValue(self, value):
        if self._blank_when_zero and abs(float(value) - self._blank_value()) < 1e-12:
            return ''
        return super().textFromValue(value)

    def valueFromText(self, text):
        try:
            value = parse_number(text, self.decimals())
        except ValueError:
            return self.value()
        return self._blank_value() if value is None else value

    def validate(self, text, pos):
        try:
            complete = parse_number(text, self.decimals()) is not None or self._blank_when_zero
        except ValueError:
            if re.search(r'[^\d\s.,+\-\u066b\u066c]', text):
                return (QValidator.Invalid, text, pos)
            complete = False
        return (QValidator.Acceptable if complete else QValidator.Intermediate, text, pos)

    # While a value is being typed the thousands separators are hidden, so that
    # deleting a digit of "22,000" cannot leave "22,00", which reads as 22.
    def focusInEvent(self, event):
        super().focusInEvent(event)
        selected = self.lineEdit().hasSelectedText()
        self.setGroupSeparatorShown(False)
        if selected:
            self.selectAll()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.setGroupSeparatorShown(True)


class SmartMoneyEdit(SmartDoubleSpinBox):
    def __init__(self, decimals: int = 2, value: float = 0.0, minimum: float = 0.0, maximum: float = 10**12, blank_when_zero: bool = False):
        super().__init__(blank_when_zero=blank_when_zero)
        self.setDecimals(int(decimals))
        self.setMinimum(float(minimum))
        self.setMaximum(float(maximum))
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.setAlignment(Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter)
        self.setKeyboardTracking(False)
        self.setAccelerated(False)
        self.setValue(float(value))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if not self.isReadOnly():
            try:
                self.lineEdit().selectAll()
            except Exception:
                pass


class IsoDateEdit(QDateEdit):
    """Date field written as in the lists (2026-08-04). In a right-to-left field Qt would show 04-08-2026."""

    def __init__(self):
        super().__init__()
        self.setLayoutDirection(Qt.LeftToRight)
        self.setAlignment(text_side())
        self.setCalendarPopup(True)
        self.setDisplayFormat('yyyy-MM-dd')
        self.setLocale(QLocale(QLocale.English, QLocale.UnitedStates))


class OptionalDateEdit(IsoDateEdit):
    """Date field that can stay empty. The earliest date stands for "no date"."""

    def __init__(self, value: str = ''):
        super().__init__()
        self.setMinimumDate(QDate(1900, 1, 1))
        self.setSpecialValueText(' ')
        stored = QDate.fromString(str(value or '').strip()[:10], 'yyyy-MM-dd')
        self.setDate(stored if stored.isValid() else self.minimumDate())

    def is_empty(self) -> bool:
        return self.date() == self.minimumDate()

    # Any entry in an empty field starts from today, not from 1900.
    def keyPressEvent(self, event):
        if self.is_empty() and event.text().isdigit():
            self.setDate(QDate.currentDate())
            self.setCurrentSection(QDateEdit.YearSection)
            self.setSelectedSection(QDateEdit.YearSection)
        super().keyPressEvent(event)

    def stepBy(self, steps):
        if self.is_empty():
            self.setDate(QDate.currentDate())
        else:
            super().stepBy(steps)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if self.is_empty():
            today = QDate.currentDate()
            self.calendarWidget().setCurrentPage(today.year(), today.month())


class FormDialog(QDialog):
    def __init__(self, title: str, parent=None, size: tuple[int, int] = (760, 680), title_key: str | None = None):
        super().__init__(parent)
        self._i18n = manager()
        self._title_key = title_key
        self._title_fallback = title
        # ── Apply stylesheet directly so qfluentwidgets cannot override ──
        try:
            from ..theme import build_stylesheet
            self.setStyleSheet(build_stylesheet())
        except Exception:
            pass
        self.setWindowTitle(tr(title_key, title) if title_key else title)
        screen = None
        try:
            screen = self.screen() or QApplication.primaryScreen()
        except Exception:
            screen = None
        available_width = 1600
        available_height = 1000
        if screen is not None:
            try:
                geometry = screen.availableGeometry()
                available_width = max(int(geometry.width()), 800)
                available_height = max(int(geometry.height()), 600)
            except Exception:
                pass
        min_width = max(720, min(max(520, size[0] - 220), available_width - 60))
        min_height = max(520, min(max(420, size[1] - 240), available_height - 60))
        target_width = min(size[0], max(min_width, available_width - 20))
        target_height = min(size[1], max(min_height, available_height - 20))
        self.resize(target_width, target_height)
        self.setMinimumSize(min_width, min_height)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        outer_root = QVBoxLayout(self)
        outer_root.setContentsMargins(18, 16, 18, 16)
        outer_root.setSpacing(12)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setObjectName('DialogScrollArea')
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_widget = QWidget()
        self.scroll_area.setWidget(self.scroll_widget)
        outer_root.addWidget(self.scroll_area, 1)
        self.root = QVBoxLayout(self.scroll_widget)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(12)
        self.form = QFormLayout()
        self._apply_form_direction()
        self.form.setHorizontalSpacing(18)
        self.form.setVerticalSpacing(10)
        self.root.addLayout(self.form, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Save).setText(tr('btn_save'))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        outer_root.addWidget(self.buttons)
        set_widget_direction(self)
        self._i18n.langChanged.connect(self._on_lang_changed)


    def _apply_form_direction(self) -> None:
        self.form.setLabelAlignment(Qt.AlignRight if is_rtl() else Qt.AlignLeft)
        self.form.setFormAlignment(Qt.AlignRight if is_rtl() else Qt.AlignLeft)

    def _on_lang_changed(self, _code: str) -> None:
        set_widget_direction(self)
        self._apply_form_direction()
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        if self._title_key:
            self.setWindowTitle(tr(self._title_key, self._title_fallback))
        self.buttons.button(QDialogButtonBox.Save).setText(tr('btn_save'))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))

    def set_form_label(self, widget, text_key: str, default: str | None = None) -> None:
        try:
            lbl = self.form.labelForField(widget)
            if lbl is not None:
                lbl.setText(tr(text_key, default or text_key))
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        self._install_combo_guards()
        for table in self.findChildren(QTableWidget):
            prepare_table(table)

    def _install_combo_guards(self):
        for cb in self.findChildren(QComboBox):
            try:
                cb.installEventFilter(self)
            except Exception:
                pass
        for spin in self.findChildren(QAbstractSpinBox):
            try:
                spin.installEventFilter(self)
            except Exception:
                pass

    def _forward_wheel_to_scroll(self, event) -> bool:
        try:
            scroll_area = getattr(self, 'scroll_area', None)
            if scroll_area is None:
                return False
            bar = scroll_area.verticalScrollBar()
            if not isinstance(bar, QAbstractSlider):
                return False
            delta = 0
            try:
                delta = int(event.angleDelta().y())
            except Exception:
                delta = 0
            if delta == 0:
                try:
                    delta = int(event.pixelDelta().y())
                except Exception:
                    delta = 0
            if delta == 0:
                return False
            step = max(int(bar.singleStep() or 0), 24)
            offset = int(round((delta / 120.0) * step * 3))
            if offset == 0:
                offset = step if delta > 0 else -step
            bar.setValue(bar.value() - offset)
            event.accept()
            return True
        except Exception:
            return False

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            if isinstance(obj, QComboBox):
                try:
                    if obj.view().isVisible():
                        return super().eventFilter(obj, event)
                except Exception:
                    pass
                if self._forward_wheel_to_scroll(event):
                    return True
            if isinstance(obj, QAbstractSpinBox):
                if self._forward_wheel_to_scroll(event):
                    return True
        return super().eventFilter(obj, event)


def stretch_column(table: QTableWidget, stretched: int, widths: dict[int, int] | None = None) -> None:
    """Give the free width of a table to the column with the longest texts."""
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(stretched, QHeaderView.Stretch)
    for column, width in (widths or {}).items():
        table.setColumnWidth(column, width)


def prepare_table(table: QTableWidget) -> None:
    """Amounts and references in their own order in Arabic, and columns at least as wide as their titles."""
    if not isinstance(table.itemDelegate(), MixedTextDelegate):
        table.setItemDelegate(MixedTextDelegate(table))
    header = table.horizontalHeader()
    for column in range(table.columnCount()):
        if header.sectionResizeMode(column) in (QHeaderView.Interactive, QHeaderView.Fixed):
            table.setColumnWidth(column, max(table.columnWidth(column), header.sectionSizeHint(column)))


def combo(items: list[str], editable: bool = False) -> QComboBox:
    w = NoWheelComboBox()
    w.setEditable(editable)
    w.addItems(items)
    if editable:
        w.setInsertPolicy(QComboBox.NoInsert)
    return w


def select_text(widget: QComboBox, value: Any) -> None:
    """Show the stored value of a record, even if the list no longer offers it.

    setCurrentText() ignores a text missing from the list (archived company,
    deleted supplier...) and leaves the first entry selected, which would then
    be saved in place of the stored one.
    """
    text = str(value or '').strip()
    index = widget.findText(text)
    if index < 0:
        index = widget.count() if text else 0
        widget.insertItem(index, text)
    widget.setCurrentIndex(index)


def line(text: str = '') -> QLineEdit:
    w = QLineEdit(text)
    w.setAlignment(text_side())
    return w


def date_edit(value: str = '') -> QDateEdit:
    w = IsoDateEdit()
    dt = QDate.fromString((value or '').strip()[:10], 'yyyy-MM-dd')
    w.setDate(dt if dt.isValid() else QDate.currentDate())
    return w


def date_value(widget: QDateEdit | Any) -> str:
    if isinstance(widget, OptionalDateEdit) and widget.is_empty():
        return ''
    if isinstance(widget, QDateEdit):
        return widget.date().toString('yyyy-MM-dd')
    return ''


def plain(text: str = '') -> QPlainTextEdit:
    w = QPlainTextEdit()
    w.setPlainText(text)
    w.setMinimumHeight(96)
    return w


def check(text: str, checked: bool = False) -> QCheckBox:
    w = QCheckBox(text)
    w.setChecked(checked)
    return w


def money_edit(decimals: int = 2, value: float = 0.0, minimum: float = 0.0, maximum: float = 10**12, blank_when_zero: bool = False) -> QDoubleSpinBox:
    return SmartMoneyEdit(decimals=decimals, value=value, minimum=minimum, maximum=maximum, blank_when_zero=blank_when_zero)


def money_spin(decimals: int = 2, value: float = 0.0, minimum: float = 0.0, maximum: float = 10**12, blank_when_zero: bool = False) -> QDoubleSpinBox:
    w = SmartDoubleSpinBox(blank_when_zero=blank_when_zero)
    w.setDecimals(decimals)
    w.setMinimum(minimum)
    w.setMaximum(maximum)
    w.setValue(value)
    return w
