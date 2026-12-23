from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressDialog,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.attachment_bundle_export import (
    BundleResult,
    combined_mixed_bundle_filename,
    export_mixed_bundle_combined_pdf,
    export_mixed_bundle_folder,
)

from ..compat import (
    SearchLineEdit,
    last_attachment_export_dir,
    remember_attachment_export_path,
    show_error,
    show_result,
    show_warning,
    wait_cursor,
)
from ..i18n import tr
from ..services.repositories import _natural_sort_key
from ..widgets.table import MixedTextDelegate
from .base_page import BasePage

# Group of documents, its label, and whether it is included at first.
GROUPS = (
    ('invoice', 'att_merge_include_invoice_pdf', True),
    ('liquidation', 'att_merge_include_liquidation_pdf', True),
    ('payments', 'att_merge_include_payments', True),
    ('customs', 'att_merge_include_customs', True),
    ('shipments', 'att_merge_include_shipments', False),
)
# Shipment papers, in the order they are added to the PDF.
SHIPMENT_DOC_TYPES = (
    ('CMR', 'att_merge_ship_cmr'), ('FACTURE', 'att_merge_ship_invoice'), ('PHYTO', 'att_merge_ship_phyto'),
    ('PACKING_LIST', 'att_merge_ship_packing'), ('TRANSPORTER', 'att_transporter'), ('DRIVER', 'att_driver'),
    ('AUTRE', 'att_weight_sheet'), ('CMR_DECHARGE', 'att_cmr_discharge'),
)
COLUMNS = (
    'col_select', 'col_trailer', 'col_company', 'col_client', 'col_invoice', 'lbl_liquidation',
    'col_customs_short', 'att_merge_col_payments', 'att_merge_col_shipments',
)
STRETCHED = ('col_client', 'col_invoice')   # these share the width that the others leave


class AttachmentMergePage(BasePage):
    page_title = 'Export dossier fusionné'
    page_title_key = 'page_attachment_merge_title'
    page_description_key = 'page_attachment_merge_desc'

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self._all_records: list[dict] = []
        self._records: list[dict] = []   # the rows of the table, after the search and the filters
        self._checked: set[tuple[str, int]] = set()
        self._group_order = [key for key, _label, included in GROUPS if included]

        card = QWidget()
        card.setObjectName('PanelCard')
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search_edit = SearchLineEdit()
        self.search_edit.setObjectName('InlineSearch')
        self.search_edit.textChanged.connect(self.reload_records)
        self.company_combo, self.client_combo = QComboBox(), QComboBox()
        self.company_combo.setMinimumWidth(170)
        self.client_combo.setMinimumWidth(220)
        filters.addWidget(self.search_edit, 1)
        for combo in (self.company_combo, self.client_combo):
            combo.currentIndexChanged.connect(self.reload_records)
            filters.addWidget(combo)
        layout.addLayout(filters)

        self.order_help = QLabel()
        self.order_help.setObjectName('OrderHelpLabel')
        self.order_help.setWordWrap(True)
        layout.addWidget(self.order_help)
        layout.addWidget(self._build_groups())
        layout.addWidget(self._build_doc_types())

        self.help_label = QLabel()
        self.help_label.setWordWrap(True)
        self.help_label.setObjectName('Muted')
        layout.addWidget(self.help_label)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self._buttons: list[tuple[QPushButton, str]] = []
        for text_key, action in (
            ('btn_refresh', self.refresh), ('att_merge_select_all', self.select_all_visible), ('att_merge_clear_all', self.clear_selection), (None, None),
            ('att_merge_export_single', self.export_combined_pdf), ('att_merge_export_folder_line', self.export_folder),
        ):
            if action is None:
                actions.addStretch(1)
                continue
            button = QPushButton()
            button.clicked.connect(partial(self._press, action))
            actions.addWidget(button)
            self._buttons.append((button, text_key))
        self._buttons[3][0].setObjectName('PrimaryAction')
        layout.addLayout(actions)
        self.root_layout.addWidget(card)

        table_card = QWidget()
        table_card.setObjectName('PanelCard')
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(12, 12, 12, 12)
        table_layout.setSpacing(8)
        head = QHBoxLayout()
        self.section_title, self.summary_label = QLabel(), QLabel()
        self.section_title.setObjectName('SectionTitle')
        self.summary_label.setObjectName('Muted')
        head.addWidget(self.section_title)
        head.addWidget(self.summary_label)
        head.addStretch(1)
        table_layout.addLayout(head)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setItemDelegate(MixedTextDelegate(self.table))
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        for column, key in enumerate(COLUMNS):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.Stretch if key in STRETCHED else QHeaderView.Interactive)
        self.table.itemChanged.connect(self._on_item_changed)
        table_layout.addWidget(self.table, 1)
        self.root_layout.addWidget(table_card, 1)

        self.retranslate_ui()

    @staticmethod
    def _press(action, _checked: bool = False) -> None:
        action()

    # ------------------------------------------------------------------
    # Which documents, and in which order
    # ------------------------------------------------------------------
    def _build_groups(self) -> QWidget:
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        self._groups: dict[str, tuple[QCheckBox, QSpinBox]] = {}
        for index, (key, _label, included) in enumerate(GROUPS):
            checkbox, position = QCheckBox(), QSpinBox()
            checkbox.setChecked(included)
            checkbox.toggled.connect(partial(self._include_group, key))
            position.setRange(1, len(GROUPS))
            position.setAlignment(Qt.AlignCenter)
            position.setObjectName('TinyOrderSpin')
            position.valueChanged.connect(partial(self._move_group, key))
            cell = QWidget()
            row = QHBoxLayout(cell)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            row.addWidget(checkbox, 1)
            row.addWidget(position, 0, Qt.AlignLeft)
            grid.addWidget(cell, *divmod(index, 3))
            self._groups[key] = checkbox, position
        self._show_group_order()
        return host

    def _build_doc_types(self) -> QWidget:
        self.doc_types_box = QWidget()
        grid = QGridLayout(self.doc_types_box)
        grid.setContentsMargins(18, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        self._doc_types: dict[str, QCheckBox] = {}
        for index, (doc_type, _label) in enumerate(SHIPMENT_DOC_TYPES):
            checkbox = QCheckBox()
            checkbox.setChecked(True)
            grid.addWidget(checkbox, *divmod(index, 4))
            self._doc_types[doc_type] = checkbox
        self.doc_types_box.setVisible('shipments' in self._group_order)
        return self.doc_types_box

    def _include_group(self, key: str, included: bool) -> None:
        self._group_order = [group for group in self._group_order if group != key] + ([key] if included else [])
        self._show_group_order()
        if key == 'shipments':
            self.doc_types_box.setVisible(included)

    def _move_group(self, key: str, position: int) -> None:
        self._group_order.remove(key)
        self._group_order.insert(position - 1, key)
        self._show_group_order()

    def _show_group_order(self) -> None:
        for key, (_checkbox, position) in self._groups.items():
            position.blockSignals(True)
            position.setVisible(key in self._group_order)
            if key in self._group_order:
                position.setMaximum(len(self._group_order))
                position.setValue(self._group_order.index(key) + 1)
            position.blockSignals(False)

    def _show_doc_types(self) -> None:
        """Offer the papers that the checked shipments have (all of them when nothing is checked)."""
        records = self.selected_records() or self._records
        available = {doc_type for record in records for doc_type in record['doc_types']}
        for doc_type, checkbox in self._doc_types.items():
            checkbox.setVisible(doc_type in available)

    # ------------------------------------------------------------------
    # Rows
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._all_records = self.repository.merge_candidates()
        self._fill_filter(self.company_combo, 'all_feminine', self.repository.company_names())
        self._fill_filter(self.client_combo, 'all_plural', self.repository.client_names() + self.repository.partner_names())
        self.reload_records()

    @staticmethod
    def _fill_filter(combo: QComboBox, all_key: str, names: list[str]) -> None:
        chosen = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(tr(all_key), '')
        for name in sorted(set(names), key=_natural_sort_key):
            combo.addItem(name, name)
        combo.setCurrentIndex(max(0, combo.findData(chosen)))
        combo.blockSignals(False)

    def reload_records(self) -> None:
        company, party = self.company_combo.currentData(), self.client_combo.currentData()
        search = self.search_edit.text().strip().casefold()
        self._records = [
            record for record in self._all_records
            if (not company or record['company'] == company)
            and (not party or record['party_name'] == party)
            and search in ' '.join((record['trailer_no'], record['company'], record['party_name'], record['invoice_no'])).casefold()
        ]
        self._show_records()

    def _show_records(self) -> None:
        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self._records))
        for row, record in enumerate(self._records):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            check.setCheckState(Qt.Checked if self._key(record) in self._checked else Qt.Unchecked)
            self.table.setItem(row, 0, check)
            if record['kind'] == 'invoice':
                liquidation = tr('att_merge_advance')
            else:
                liquidation = tr('value_yes') if record['liquidation_count'] else '—'
            values = (
                record['trailer_no'], record['company'], record['party_name'], record['invoice_no'] or '—', liquidation,
                record['customs_attachment_count'], record['payment_attachment_count'], record['shipment_attachment_count'],
            )
            for column, value in enumerate(values, start=1):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))
        for column, key in enumerate(COLUMNS):   # once: columns that follow their content are measured again for every cell
            if key not in STRETCHED:
                self.table.resizeColumnToContents(column)
        self.table.setUpdatesEnabled(True)
        self.table.blockSignals(False)
        self._selection_changed()

    @staticmethod
    def _key(record: dict) -> tuple[str, int]:
        return record['kind'], record['id']

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0:
            key = self._key(self._records[item.row()])
            (self._checked.add if item.checkState() == Qt.Checked else self._checked.discard)(key)
            self._selection_changed()

    def _selection_changed(self) -> None:
        self._show_doc_types()
        self.summary_label.setText(tr('att_merge_summary', checked=len(self.selected_records()), total=len(self._records)))

    def selected_records(self) -> list[dict]:
        """The checked rows that the search and the filters show."""
        return [record for record in self._records if self._key(record) in self._checked]

    def select_all_visible(self) -> None:
        self._check_visible(True)

    def clear_selection(self) -> None:
        self._check_visible(False)

    def _check_visible(self, checked: bool) -> None:
        keys = {self._key(record) for record in self._records}
        self._checked = self._checked | keys if checked else self._checked - keys
        self.table.blockSignals(True)
        for row in range(self.table.rowCount()):
            self.table.item(row, 0).setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.table.blockSignals(False)
        self._selection_changed()

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def _entries(self, title: str) -> list[dict]:
        entries = [{'kind': record['kind'], 'id': record['id']} for record in self.selected_records()]
        if not entries:
            show_warning(self, title, tr('att_merge_nothing_checked'))
        return entries

    def export_combined_pdf(self) -> None:
        title = tr('att_merge_export_single')
        entries = self._entries(title)
        if entries:
            suggested = Path(last_attachment_export_dir(self)) / combined_mixed_bundle_filename(self.repository, entries)
            path, _ = QFileDialog.getSaveFileName(self, title, str(suggested), 'PDF (*.pdf)')
            if path:
                self._export(title, 'att_merge_export_done', export_mixed_bundle_combined_pdf, entries, path)

    def export_folder(self) -> None:
        title = tr('att_merge_export_folder_line')
        entries = self._entries(title)
        if entries:
            folder = QFileDialog.getExistingDirectory(self, tr('msg_choose_destination_folder'), last_attachment_export_dir(self))
            if folder:
                self._export(title, 'att_merge_export_folder_done', export_mixed_bundle_folder, entries, folder)

    def _export(self, title: str, done_key: str, export, entries: list[dict], target: str) -> None:
        remember_attachment_export_path(self, target)
        doc_types = [doc_type for doc_type, checkbox in self._doc_types.items() if checkbox.isChecked()]
        waiting = QProgressDialog(tr('att_merge_running'), tr('btn_cancel'), 0, len(entries), self)
        waiting.setWindowTitle(title)
        waiting.setWindowModality(Qt.WindowModal)
        waiting.setMinimumDuration(400)

        def progress(finished: int) -> bool:
            waiting.setValue(finished)   # also lets the window redraw and see a click on « Annuler »
            return not waiting.wasCanceled()

        try:
            with wait_cursor():
                result = export(self.repository, entries, target, groups=self._group_order, shipment_doc_types=doc_types, progress=progress)
        except Exception as exc:
            show_error(self, title, tr('msg_export_failed', error=exc))
        else:
            self._report(title, done_key, result, len(entries))
        finally:
            waiting.close()
            waiting.deleteLater()

    def _report(self, title: str, done_key: str, result: BundleResult, rows: int) -> None:
        lines = []
        if result.cancelled:
            lines.append(tr('att_merge_cancelled'))
        if result.created:
            place = result.created[0] if done_key == 'att_merge_export_done' else Path(result.created[0]).parent
            lines.append(tr(done_key, bundles=rows, created=len(result.created), docs=result.documents, path=place))
        elif not result.cancelled:
            lines.append(tr('att_merge_nothing_found'))
        problems = [tr('msg_invoice_without_excel')] if result.without_excel else []
        show_result(self, title, '\n'.join(lines), problems + result.warnings)

    # ------------------------------------------------------------------
    def retranslate_ui(self) -> None:
        self.section_title.setText(self.translated_page_title())
        self.search_edit.setPlaceholderText(tr('page_attachment_merge_search'))
        self.order_help.setText(tr('att_merge_order_help'))
        self.help_label.setText(tr('att_merge_help'))
        for key, label, _included in GROUPS:
            self._groups[key][0].setText(tr(label))
        for doc_type, label in SHIPMENT_DOC_TYPES:
            self._doc_types[doc_type].setText(tr(label))
        for button, text_key in self._buttons:
            button.setText(tr(text_key))
        self.table.setHorizontalHeaderLabels([tr(key) for key in COLUMNS])
        self.refresh()
