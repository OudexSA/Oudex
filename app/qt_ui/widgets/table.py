from __future__ import annotations

import re
from datetime import date

from PySide6.QtCore import QEvent, QItemSelectionModel, QSize, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor, QPainter, QTextOption
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QStyleOptionHeader, QTableView, QToolTip

from ..i18n import mixed_text, tr_text
from ..palettes import current


def _natural_sort_key(value) -> tuple:
    text = str(value or '').strip().casefold()
    parts = re.split(r'(\d+)', text)
    out: list[tuple[int, object]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            out.append((0, int(part)))
        else:
            out.append((1, part))
    return tuple(out)


def _date_value(value) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for candidate in (text[:10], text):
        try:
            return date.fromisoformat(candidate)
        except Exception:
            continue
    return None


def _record_date(record: dict | None) -> date | None:
    if not isinstance(record, dict):
        return None
    for key in ('date', 'doc_date', 'shipment_date', 'invoice_date', 'pay_date', 'created_at'):
        value = _date_value(record.get(key))
        if value is not None:
            return value
    return None


def _record_label(record: dict | None) -> str:
    if not isinstance(record, dict):
        return ''
    for key in (
        'export_no',
        'invoice_no',
        'partner_ref',
        'reference',
        'trailer_no',
        'remorque',
        'truck_no',
        'client',
        'client_name',
        'partner',
        'partner_name',
        'supplier',
        'driver_name',
        'company',
        'company_name',
    ):
        value = str(record.get(key) or '').strip()
        if value:
            return value
    return str(record.get('id') or '').strip()


class MixedTextDelegate(QStyledItemDelegate):
    """Draws Latin references and names in their own order inside the Arabic window."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.text = mixed_text(option.text)


class StatusTextDelegate(QStyledItemDelegate):
    """Draws the translation of the statuses, which are stored in French."""

    def initStyleOption(self, option, index) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        option.text = mixed_text(tr_text(option.text))


class DataTable(QTableView):
    # Width of a digit in the font the column widths were chosen for (Latin text, 10pt).
    DIGIT_WIDTH = 7

    def __init__(self, parent=None):
        super().__init__(parent)
        self._columns: list[dict] = []
        self._measured_font = None
        self._given: dict[int, int] = {}   # column -> the width it received, to notice those changed by the user
        self._least: dict[int, int] = {}   # stretched column -> its least width
        self._statuses: set[int] = set()   # those of them that show a status
        self.setItemDelegate(MixedTextDelegate(self))
        self.setAlternatingRowColors(True)
        self.setSortingEnabled(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.verticalHeader().setVisible(False)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setCornerButtonEnabled(False)
        self.setHorizontalHeader(WrappedHeaderView(Qt.Horizontal, self))
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setStretchLastSection(False)
        header.setDefaultSectionSize(140)
        header.setMinimumSectionSize(80)
        header.setDefaultAlignment(Qt.AlignCenter)
        header.setTextElideMode(Qt.ElideNone)
        header.setMinimumHeight(44)
        header.setFixedHeight(46)
        header.sectionResized.connect(self._section_resized)
        self.verticalHeader().setDefaultSectionSize(34)

    def apply_columns(self, columns: list[dict]) -> None:
        """Give the columns their widths. Pages call this after every refresh: widths changed by the user are kept."""
        header = self.horizontalHeader()
        self._measured_font = self.font()
        if columns != self._columns:
            self._columns, self._given = list(columns), {}
            for i, col in enumerate(columns):
                header.setSectionResizeMode(i, QHeaderView.Fixed if col.get('stretch') else QHeaderView.Interactive)
            # Only fall back to stretching the last column when the page did not
            # explicitly choose one or more stretch columns. This prevents narrow
            # right-side columns from being pushed awkwardly to the edge.
            header.setStretchLastSection(not any(col.get('stretch') for col in columns))
        stretched = {i: col for i, col in enumerate(columns) if col.get('stretch')}
        self._statuses = {i for i, col in stretched.items() if col.get('key') == 'status'}
        self._least = {
            i: max(self.sizeHintForColumn(i), header.sectionSizeHint(i)) if i in self._statuses
            else int(col.get('least') or header.minimumSectionSize())
            for i, col in stretched.items()
        }
        self._fit_columns()

    def _fit_columns(self) -> None:
        """A larger font (Arabic) gets larger columns, as long as they do not push the last one out of the window."""
        header = self.horizontalHeader()
        widths = {
            i: int(col.get('width') or header.defaultSectionSize())
            for i, col in enumerate(self._columns) if i not in self._least
        }
        scale = max(1.0, self.fontMetrics().horizontalAdvance('0') / self.DIGIT_WIDTH)
        total = sum(width for i, width in widths.items() if not header.isSectionHidden(i))
        room = self.viewport().width() - sum(self._least.values())
        if self._least and total <= room < total * scale:
            scale = room / total
        for i, width in widths.items():
            size = header.sectionSize(i)
            if header.isSectionHidden(i) or size == self._given.get(i, size):   # not changed by the user
                self._given[i] = int(width * scale)
                header.resizeSection(i, self._given[i])
        self._share_free_width()

    def _share_free_width(self) -> None:
        """The stretched columns fill the window. A status is never cut, and beside another one takes only what it needs.

        QHeaderView.Stretch would give them equal parts, however narrow.
        """
        header = self.horizontalHeader()
        widths = dict(self._least)
        fixed = sum(header.sectionSize(i) for i in range(header.count()) if i not in widths)
        free = max(0, self.viewport().width() - fixed - sum(widths.values()))
        growing = [i for i in widths if i not in self._statuses] or list(widths)
        for left, i in zip(range(len(growing), 0, -1), growing):
            widths[i] += free // left
            free -= free // left
        for i, width in widths.items():
            header.resizeSection(i, width)

    def _section_resized(self, column: int, _old: int, _new: int) -> None:
        if column not in self._least:
            self._share_free_width()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_columns()

    def selectRow(self, row: int) -> None:  # noqa: N802
        # Qt's own version selects nothing in a table shown from right to left.
        self.selectionModel().setCurrentIndex(
            self.model().index(row, 0), QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        # A new style sheet sends many of these events, nearly all of them for the same font.
        if event.type() == QEvent.FontChange and self._columns and self.font() != self._measured_font:
            self.apply_columns(self._columns)

    def viewportEvent(self, event) -> bool:  # noqa: N802
        if event.type() == QEvent.ToolTip:
            index = self.indexAt(event.pos())
            cut = index.isValid() and self.sizeHintForIndex(index).width() > self.visualRect(index).width()
            QToolTip.showText(event.globalPos(), mixed_text(str(index.data() or '')) if cut else '', self.viewport())
            return True
        return super().viewportEvent(event)


class WrappedHeaderView(QHeaderView):
    """Paint table headers with wrapped text instead of clipping long titles.

    Column widths stay unchanged; only the header height is slightly taller.
    This is important for compact accounting columns such as "Net à facturer"
    and "Reste à encaisser".
    """

    def __init__(self, orientation: Qt.Orientation, parent=None):
        super().__init__(orientation, parent)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        if self.orientation() == Qt.Horizontal:
            hint.setHeight(max(hint.height(), 46))
        return hint

    def paintSection(self, painter: QPainter, rect, logicalIndex: int) -> None:  # noqa: N802
        if not rect.isValid():
            return

        option = QStyleOptionHeader()
        self.initStyleOption(option)
        option.rect = rect
        option.section = logicalIndex
        original_text = str(
            self.model().headerData(logicalIndex, self.orientation(), Qt.DisplayRole)
            if self.model() is not None
            else ''
        )
        option.text = ''

        painter.save()
        try:
            self.style().drawControl(QStyle.CE_Header, option, painter, self)

            text_rect = rect.adjusted(6, 2, -6, -2)
            if self.isSortIndicatorShown() and logicalIndex == self.sortIndicatorSection():
                right_to_left = option.direction == Qt.RightToLeft
                text_rect.adjust(16 if right_to_left else 0, 0, 0 if right_to_left else -16, 0)

            text_option = QTextOption()
            text_option.setAlignment(Qt.AlignCenter)
            text_option.setWrapMode(QTextOption.WordWrap)

            painter.setPen(QColor(current().highlight))
            painter.setFont(self.font())
            painter.drawText(text_rect, original_text, text_option)
        finally:
            painter.restore()


class ContainsFilterProxyModel(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.search_text = ''

    def set_search_text(self, text: str) -> None:
        self.search_text = (text or '').strip().casefold()
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent) -> bool:
        if not self.search_text:
            return True
        model = self.sourceModel()
        if model is None:
            return True
        for col in range(model.columnCount()):
            idx = model.index(source_row, col, source_parent)
            data = str(model.data(idx, Qt.DisplayRole) or '').casefold()
            if self.search_text in data:
                return True
        row_index = model.index(source_row, 0, source_parent)
        record = model.data(row_index, Qt.UserRole)
        if isinstance(record, dict):
            extra_search_text = str(record.get('__search_text') or '').casefold()
            if self.search_text in extra_search_text:
                return True
        return False

    def lessThan(self, left, right) -> bool:
        model = self.sourceModel()
        if model is None:
            return super().lessThan(left, right)

        left_record = model.data(left, Qt.UserRole)
        right_record = model.data(right, Qt.UserRole)

        columns = getattr(model, 'columns', []) or []
        column_key = ''
        if 0 <= left.column() < len(columns):
            column_key = str(columns[left.column()].get('key') or '').strip()

        left_raw = left_record.get(column_key) if isinstance(left_record, dict) and column_key else model.data(left, Qt.DisplayRole)
        right_raw = right_record.get(column_key) if isinstance(right_record, dict) and column_key else model.data(right, Qt.DisplayRole)

        left_date = _date_value(left_raw)
        right_date = _date_value(right_raw)
        if left_date is not None or right_date is not None:
            left_key = (left_date is None, left_date or date.min)
            right_key = (right_date is None, right_date or date.min)
        elif isinstance(left_raw, (int, float)) and isinstance(right_raw, (int, float)):
            left_key, right_key = left_raw, right_raw
        else:
            left_key = _natural_sort_key(left_raw)
            right_key = _natural_sort_key(right_raw)

        if left_key != right_key:
            return left_key < right_key

        left_record_date = _record_date(left_record)
        right_record_date = _record_date(right_record)
        if left_record_date != right_record_date:
            return (left_record_date is None, left_record_date or date.min) < (right_record_date is None, right_record_date or date.min)

        left_label = _natural_sort_key(_record_label(left_record))
        right_label = _natural_sort_key(_record_label(right_record))
        if left_label != right_label:
            return left_label < right_label

        try:
            left_id = int((left_record or {}).get('id') or 0)
        except Exception:
            left_id = 0
        try:
            right_id = int((right_record or {}).get('id') or 0)
        except Exception:
            right_id = 0
        return left_id < right_id
