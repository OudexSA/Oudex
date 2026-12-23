from __future__ import annotations

import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QLineEdit,
)

from app.output_files import free_path

from ..compat import (
    last_attachment_export_dir, open_attachment, remember_attachment_export_path, show_error, show_info, show_result, show_warning,
)
from ..dialogs.common import date_edit
from ..i18n import manager, set_widget_direction, tr
from .table import MixedTextDelegate


def _sanitize_attachment_export_part(value: str, fallback: str = '') -> str:
    text = ' '.join(str(value or fallback or '').replace('\r', ' ').replace('\n', ' ').split())
    if not text:
        return ''
    sanitized = ''.join('_' if ch in '<>:"/\\|?*' else ch for ch in text).strip()
    return sanitized.rstrip(' .') or fallback


def build_attachment_export_filename(entity_type: str, doc_type: str, subject: str, source_name: str) -> str:
    src = Path(str(source_name or ''))
    doc_label = _sanitize_attachment_export_part(
        attachment_doc_label(entity_type, str(doc_type or 'AUTRE')),
        fallback=tr('att_file'),
    )
    subject_label = _sanitize_attachment_export_part(subject)
    stem = f"{doc_label} - {subject_label}" if subject_label else doc_label
    if not stem:
        stem = _sanitize_attachment_export_part(src.stem, fallback=tr('att_file'))
    return f"{stem}{src.suffix}"


def _attachment_doc_types_map() -> dict[str, list[tuple[str, str]]]:
    return {
        'shipment': [
            ('TOUS', tr('att_all')),
            ('CMR', 'CMR'),
            ('PACKING_LIST', tr('att_packing_list')),
            ('PHYTO', tr('att_phyto')),
            ('TRANSPORTER', tr('att_transporter')),
            ('FACTURE', tr('att_invoice')),
            ('DRIVER', tr('att_driver')),
            ('AUTRE', tr('att_weight_sheet')),
            ('CMR_DECHARGE', tr('att_cmr_discharge')),
        ],
        'invoice': [
            ('TOUS', tr('att_all')),
            ('FACTURE_PDF', tr('att_invoice_pdf')),
            ('AUTRE', tr('att_other')),
        ],
        'payment': [
            ('TOUS', tr('att_all')),
            ('RECU_VIREMENT', tr('att_transfer_receipt')),
            ('AUTRE', tr('att_other')),
        ],
        'partner_liquidation': [
            ('TOUS', tr('att_all')),
            ('PDF_PARTENAIRE', tr('att_liquidation')),
            ('AUTRE', tr('att_other')),
        ],
        'customs_clearance': [
            ('TOUS', tr('att_all')),
            ('FACTURE_DOUANE', tr('att_customs_invoice')),
            ('AUTRE', tr('att_other')),
        ],
    }


def attachment_doc_types(entity_type: str, include_all: bool = True) -> list[tuple[str, str]]:
    rows = _attachment_doc_types_map().get(entity_type, [('TOUS', tr('att_all')), ('AUTRE', tr('att_other'))])
    return rows if include_all else [x for x in rows if x[0] != 'TOUS']


def attachment_doc_code(entity_type: str, label_or_code: str) -> str:
    value = (label_or_code or '').strip()
    if not value:
        return 'AUTRE'
    for code, label in attachment_doc_types(entity_type, include_all=True):
        if value.upper() == code or value.lower() == label.lower():
            return code
    return value.upper().replace(' ', '_')


def attachment_doc_label(entity_type: str, code: str) -> str:
    code_u = (code or '').strip().upper()
    if entity_type == 'shipment' and code_u in {'GENERIC', 'AUTRE'}:
        return tr('att_weight_sheet')
    if entity_type == 'customs_clearance' and code_u == 'GENERIC':
        return tr('att_customs_invoice')
    if entity_type == 'partner_liquidation' and code_u == 'GENERIC':
        return tr('att_liquidation')
    if code_u == 'GENERIC':
        return tr('att_other')
    for item_code, label in attachment_doc_types(entity_type, include_all=True):
        if item_code == code_u:
            return label
    return code_u or tr('att_other')


def copy_attachments(entity_type: str, files: Iterable[tuple[str, dict[str, Any]]], folder: str) -> tuple[int, list[str]]:
    """Copy (subject, attachment) pairs into a folder. Return the number of copies and what could not be copied."""
    copied, failed = 0, []
    for subject, attachment in files:
        source = Path(str(attachment.get('path') or ''))
        name = build_attachment_export_filename(entity_type, str(attachment.get('doc_type') or 'AUTRE'), subject, source.name)
        try:
            shutil.copy2(source, free_path(Path(folder) / name))
            copied += 1
        except OSError as exc:
            failed.append(f"{subject} : {attachment.get('filename') or source.name} : {exc.strerror or exc}")
    return copied, failed


class AttachmentExportDialog(QDialog):
    def __init__(
        self,
        entity_type: str,
        selected_count: int,
        all_count: int,
        company_options: list[str] | None = None,
        client_options: list[str] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._i18n = manager()
        self.entity_type = entity_type
        self._selected_count = max(0, int(selected_count or 0))
        self._all_count = max(0, int(all_count or 0))
        self._company_options = list(company_options or [tr('all_feminine')])
        self._client_options = list(client_options or [tr('all_plural')])
        self._selected_company = ''
        self._selected_client = ''

        self.setWindowTitle(tr('dlg_attachment_export'))
        self.resize(520, 340)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        self.title_lbl = QLabel()
        self.title_lbl.setObjectName('SectionTitle')
        root.addWidget(self.title_lbl)

        self.info_lbl = QLabel()
        self.info_lbl.setObjectName('Muted')
        root.addWidget(self.info_lbl)

        form = QFormLayout()
        form.setSpacing(10)
        root.addLayout(form)

        self.scope_combo = QComboBox()
        self.scope_combo.currentIndexChanged.connect(self._refresh_info_label)
        form.addRow(tr('att_scope'), self.scope_combo)

        self.doc_type_combo = QComboBox()
        form.addRow(tr('att_doc_type'), self.doc_type_combo)

        self.company_combo = QComboBox()
        form.addRow(tr('lbl_company'), self.company_combo)

        self.client_combo = QComboBox()
        form.addRow(tr('lbl_client'), self.client_combo)

        self.use_start = QCheckBox()
        self.start_date = date_edit()
        self.start_date.setDate(QDate.currentDate().addMonths(-1))
        row1 = QWidget()
        r1 = QHBoxLayout(row1)
        r1.setContentsMargins(0, 0, 0, 0)
        r1.addWidget(self.use_start)
        r1.addWidget(self.start_date)
        form.addRow(tr('att_start_date'), row1)

        self.use_end = QCheckBox()
        self.end_date = date_edit()
        row2 = QWidget()
        r2 = QHBoxLayout(row2)
        r2.setContentsMargins(0, 0, 0, 0)
        r2.addWidget(self.use_end)
        r2.addWidget(self.end_date)
        form.addRow(tr('att_end_date'), row2)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.cancel_btn = QPushButton()
        self.cancel_btn.clicked.connect(self.reject)
        actions.addWidget(self.cancel_btn)
        self.ok_btn = QPushButton()
        self.ok_btn.setObjectName('PrimaryAction')
        self.ok_btn.clicked.connect(self.accept)
        actions.addWidget(self.ok_btn)
        root.addLayout(actions)

        self.retranslate_ui()
        self._i18n.langChanged.connect(self._on_lang_changed)

    def _on_lang_changed(self, _code: str) -> None:
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        set_widget_direction(self)
        self.setWindowTitle(tr('dlg_attachment_export'))
        self.title_lbl.setText(tr('att_export_title'))
        self.use_start.setText(tr('att_from_date'))
        self.use_end.setText(tr('att_until_date'))
        self.cancel_btn.setText(tr('btn_cancel'))
        self.ok_btn.setText(tr('btn_export'))

        scope_index = self.scope_combo.currentIndex()
        self.scope_combo.blockSignals(True)
        self.scope_combo.clear()
        self.scope_combo.addItems([tr('att_scope_selected'), tr('att_scope_all')])
        self.scope_combo.setCurrentIndex(max(0, min(scope_index, self.scope_combo.count() - 1)))
        self.scope_combo.blockSignals(False)
        self._refresh_info_label()

        current_code = self.doc_type_combo.currentData()
        self.doc_type_combo.blockSignals(True)
        self.doc_type_combo.clear()
        for code, label in attachment_doc_types(self.entity_type, include_all=True):
            self.doc_type_combo.addItem(label, code)
        idx = self.doc_type_combo.findData(current_code)
        self.doc_type_combo.setCurrentIndex(max(0, idx))
        self.doc_type_combo.blockSignals(False)

        self._selected_company = self.company_combo.currentText() or self._selected_company
        self.company_combo.blockSignals(True)
        self.company_combo.clear()
        self.company_combo.addItems(self._company_options)
        idx = self.company_combo.findText(self._selected_company)
        self.company_combo.setCurrentIndex(max(0, idx))
        self.company_combo.blockSignals(False)

        self._selected_client = self.client_combo.currentText() or self._selected_client
        self.client_combo.blockSignals(True)
        self.client_combo.clear()
        self.client_combo.addItems(self._client_options)
        idx = self.client_combo.findText(self._selected_client)
        self.client_combo.setCurrentIndex(max(0, idx))
        self.client_combo.blockSignals(False)

    def params(self) -> dict:
        start = self.start_date.date().toPython() if self.use_start.isChecked() else None
        end = self.end_date.date().toPython() if self.use_end.isChecked() else None
        return {
            'scope': 'selected' if self.scope_combo.currentIndex() == 0 else 'all',
            'doc_type': self.doc_type_combo.currentData() or 'TOUS',
            'company': (self.company_combo.currentText() or tr('all_feminine')).strip(),
            'client': (self.client_combo.currentText() or tr('all_plural')).strip(),
            'start': start,
            'end': end,
        }

    def _refresh_info_label(self) -> None:
        count = self._selected_count if self.scope_combo.currentIndex() == 0 else self._all_count
        self.info_lbl.setText(tr('att_export_info', count=count))


class AttachmentManagerDialog(QDialog):
    def __init__(self, repository, entity_type: str, entity_id: int, entity_label: str, export_subject: str = '', parent=None):
        super().__init__(parent)
        self.repository = repository
        self.entity_type = entity_type
        self.entity_id = int(entity_id)
        self.entity_label = entity_label
        self.export_subject = str(export_subject or entity_label).strip()
        self._records = []
        self._i18n = manager()

        self.resize(860, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        self.head = QLabel()
        self.head.setObjectName('SectionTitle')
        root.addWidget(self.head)

        filter_bar = QWidget()
        fl = QHBoxLayout(filter_bar)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(10)
        self.search_edit = QLineEdit()
        self.search_edit.textChanged.connect(self.apply_filters)
        fl.addWidget(self.search_edit, 1)
        self.type_lbl = QLabel()
        self.type_lbl.setObjectName('FieldLabel')
        fl.addWidget(self.type_lbl)
        self.filter_type = QComboBox()
        self.filter_type.currentTextChanged.connect(self.apply_filters)
        fl.addWidget(self.filter_type)
        root.addWidget(filter_bar)

        toolbar = QWidget()
        tl = QHBoxLayout(toolbar)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(10)
        self.add_type_lbl = QLabel()
        self.add_type_lbl.setObjectName('FieldLabel')
        tl.addWidget(self.add_type_lbl)
        self.doc_type_combo = QComboBox()
        self.doc_type_combo.setEditable(False)
        tl.addWidget(self.doc_type_combo, 1)

        self.btn_add = QPushButton(); self.btn_add.setObjectName('PrimaryAction'); self.btn_add.clicked.connect(self.add_file); tl.addWidget(self.btn_add)
        root.addWidget(toolbar)

        # A second row: with the first one, the labels were cut in French and in Spanish.
        actions = QWidget()
        tl = QHBoxLayout(actions)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(10)
        self.btn_open = QPushButton(); self.btn_open.clicked.connect(self.open_selected); tl.addWidget(self.btn_open)
        self.btn_export = QPushButton(); self.btn_export.clicked.connect(self.export_selected); tl.addWidget(self.btn_export)
        self.btn_export_filtered = QPushButton(); self.btn_export_filtered.clicked.connect(self.export_filtered); tl.addWidget(self.btn_export_filtered)
        self.btn_export_all = QPushButton(); self.btn_export_all.clicked.connect(self.export_all); tl.addWidget(self.btn_export_all)
        tl.addStretch(1)
        self.btn_delete = QPushButton(); self.btn_delete.setObjectName('DangerBtn'); self.btn_delete.clicked.connect(self.delete_selected); tl.addWidget(self.btn_delete)
        self.btn_refresh = QPushButton(); self.btn_refresh.clicked.connect(self.refresh); tl.addWidget(self.btn_refresh)
        root.addWidget(actions)

        self.list_widget = QListWidget()
        self.list_widget.setItemDelegate(MixedTextDelegate(self.list_widget))
        self.list_widget.itemDoubleClicked.connect(lambda _item: self.open_selected())
        root.addWidget(self.list_widget, 1)

        self.status_label = QLabel('')
        self.status_label.setObjectName('Muted')
        root.addWidget(self.status_label)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.close_btn = QPushButton()
        self.close_btn.clicked.connect(self.accept)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

        self.retranslate_ui()
        self._i18n.langChanged.connect(self._on_lang_changed)
        self.refresh()

    def _on_lang_changed(self, _code: str) -> None:
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        set_widget_direction(self)
        self.setWindowTitle(tr('dlg_attachment_manager', entity=self.entity_label))
        self.head.setText(tr('dlg_attachment_manager_head', entity=self.entity_label))
        self.search_edit.setPlaceholderText(tr('att_filter_name'))
        self.type_lbl.setText(tr('lbl_kind'))
        self.add_type_lbl.setText(tr('att_doc_type'))
        self.btn_add.setText(tr('btn_add'))
        self.btn_open.setText(tr('btn_open'))
        self.btn_export.setText(tr('btn_export_selection'))
        self.btn_export_filtered.setText(tr('btn_export_filtered'))
        self.btn_export_all.setText(tr('btn_export_all'))
        self.btn_delete.setText(tr('btn_delete'))
        self.btn_refresh.setText(tr('btn_refresh'))
        self.close_btn.setText(tr('btn_close'))

        current_filter = self.filter_type.currentData()
        self.filter_type.blockSignals(True)
        self.filter_type.clear()
        for code, label in attachment_doc_types(self.entity_type, include_all=True):
            self.filter_type.addItem(label, code)
        idx = self.filter_type.findData(current_filter)
        self.filter_type.setCurrentIndex(max(0, idx))
        self.filter_type.blockSignals(False)

        current_doc = self.doc_type_combo.currentData()
        self.doc_type_combo.blockSignals(True)
        self.doc_type_combo.clear()
        for code, label in attachment_doc_types(self.entity_type, include_all=False):
            self.doc_type_combo.addItem(label, code)
        idx = self.doc_type_combo.findData(current_doc)
        self.doc_type_combo.setCurrentIndex(max(0, idx))
        self.doc_type_combo.blockSignals(False)
        self.apply_filters()

    def refresh(self) -> None:
        self._records = self.repository.attachment_records(self.entity_type, self.entity_id)
        self.apply_filters()

    def filtered_records(self):
        text = (self.search_edit.text() or '').strip().lower()
        doc_type = (self.filter_type.currentData() or 'TOUS').strip().upper()
        rows = []
        for row in self._records:
            filename = str(row.get('filename') or '').lower()
            rtype = str(row.get('doc_type') or '').upper()
            if text and text not in filename:
                continue
            if doc_type and doc_type != 'TOUS' and rtype != doc_type:
                continue
            rows.append(row)
        return rows

    def apply_filters(self) -> None:
        self.list_widget.clear()
        rows = self.filtered_records()
        for row in rows:
            label = f"[{attachment_doc_label(self.entity_type, row.get('doc_type') or '')}] {row['filename']}"
            if row.get('created_at'):
                label += f"  ·  {row['created_at']}"
            item = QListWidgetItem(label)
            item.setData(256, row)
            self.list_widget.addItem(item)
        self.status_label.setText(tr('att_status_count', visible=len(rows), total=len(self._records)))

    def selected_record(self) -> dict | None:
        item = self.list_widget.currentItem()
        if not item:
            return None
        return item.data(256)

    def add_file(self, forced_doc_type: str | None = None) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, tr('att_add_attachment'))
        if not fp:
            return
        doc_type = forced_doc_type or self.doc_type_combo.currentData() or 'AUTRE'
        try:
            self.repository.add_attachment_file(self.entity_type, self.entity_id, fp, attachment_doc_code(self.entity_type, str(doc_type)))
            self.refresh()
            show_info(self, tr('msg_attachment_single'), tr('msg_attachment_added'))
        except Exception as exc:
            show_error(self, tr('msg_attachment_single'), tr('msg_attachment_add_failed', error=exc))

    def open_selected(self) -> None:
        rec = self.selected_record()
        if not rec:
            show_warning(self, tr('msg_attachment_title'), tr('msg_select_file'))
            return
        open_attachment(self, rec.get('path'))

    def _export_rows(self, rows) -> None:
        dest_dir = QFileDialog.getExistingDirectory(self, tr('msg_choose_destination_folder'), last_attachment_export_dir(self))
        if not dest_dir:
            return
        remember_attachment_export_path(self, dest_dir)
        copied, failed = copy_attachments(self.entity_type, [(self.export_subject, row) for row in rows], dest_dir)
        show_result(self, tr('msg_attachment_title'), tr('msg_export_done', copied=copied, skipped=len(failed)), failed)

    def export_selected(self) -> None:
        rec = self.selected_record()
        if not rec:
            show_warning(self, tr('msg_attachment_title'), tr('msg_select_file'))
            return
        self._export_rows([rec])

    def export_filtered(self) -> None:
        rows = self.filtered_records()
        if not rows:
            show_warning(self, tr('msg_attachment_title'), tr('msg_attachment_filter_empty'))
            return
        self._export_rows(rows)

    def export_all(self) -> None:
        if not self._records:
            show_warning(self, tr('msg_attachment_title'), tr('msg_attachment_nothing_export'))
            return
        self._export_rows(self._records)

    def delete_selected(self) -> None:
        rec = self.selected_record()
        if not rec:
            show_warning(self, tr('msg_attachment_title'), tr('msg_select_file'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_confirm_delete')) != QMessageBox.Yes:
            return
        try:
            self.repository.delete_attachment_record(int(rec['id']))
            self.refresh()
        except Exception as exc:
            show_error(self, tr('msg_attachment_title'), tr('msg_attachment_delete_failed', error=exc))
