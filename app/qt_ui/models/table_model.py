from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from ..i18n import tr, tr_text


# Columns whose French values are translated for display.
TRANSLATED_COLUMNS = {'status', 'status_label', 'invoice_status', 'payment_status', 'statut', 'payment_kind', 'type'}


class RecordTableModel(QAbstractTableModel):
    def __init__(self, columns: list[dict[str, Any]], records: list[dict[str, Any]] | None = None, parent=None):
        super().__init__(parent)
        self.columns = columns
        self.records = records or []

    def set_records(self, records: list[dict[str, Any]]) -> None:
        self.beginResetModel()
        self.records = records
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self.records)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        if parent.isValid():
            return 0
        return len(self.columns)

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        record = self.records[index.row()]
        column = self.columns[index.column()]
        key = column['key']
        value = record.get(key, '')

        if role in (Qt.DisplayRole, Qt.EditRole):
            if value is None:
                return ''
            fmt = column.get('format')
            if callable(fmt):
                return fmt(value)
            if isinstance(value, str) and key in TRANSLATED_COLUMNS:
                return tr_text(value)
            return str(value)

        if role == Qt.TextAlignmentRole:
            align = column.get('align')
            if align == 'right':
                return int(Qt.AlignRight | Qt.AlignVCenter)
            if align == 'center':
                return int(Qt.AlignCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        if role == Qt.UserRole:
            return record

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and 0 <= section < len(self.columns):
            col = self.columns[section]
            if role == Qt.DisplayRole:
                label = tr(col.get('title_key', ''), col.get('title', col['key'])) if col.get('title_key') else col.get('title', col['key'])
                return label
            if role == Qt.ToolTipRole:
                return tr(col.get('title_key', ''), col.get('title', col['key'])) if col.get('title_key') else col.get('title', col['key'])
            if role == Qt.TextAlignmentRole:
                align = col.get('align')
                if align == 'right':
                    return int(Qt.AlignRight | Qt.AlignVCenter)
                if align == 'center':
                    return int(Qt.AlignCenter)
                return int(Qt.AlignLeft | Qt.AlignVCenter)
        if orientation == Qt.Vertical and role == Qt.DisplayRole:
            return section + 1
        return None

    def sort(self, column: int, order: Qt.SortOrder = Qt.AscendingOrder) -> None:
        if not (0 <= column < len(self.columns)):
            return
        key = self.columns[column]['key']
        self.layoutAboutToBeChanged.emit()
        self.records.sort(key=lambda r: (r.get(key) is None, r.get(key, '')))
        if order == Qt.DescendingOrder:
            self.records.reverse()
        self.layoutChanged.emit()

    def record_at(self, row: int) -> dict[str, Any] | None:
        if 0 <= row < len(self.records):
            return self.records[row]
        return None
