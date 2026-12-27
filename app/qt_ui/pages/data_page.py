from __future__ import annotations

from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal, QPoint
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.logger import log_exception

from .. import palettes
from ..compat import (
    export_start_path,
    last_attachment_export_dir,
    open_attachment,
    open_local_path,
    remember_attachment_export_path,
    remember_export_path,
    SearchLineEdit,
    show_error,
    show_info,
    show_result,
    show_warning,
    wait_cursor,
)
from ..i18n import TRANSLATIONS, get_lang, is_rtl, set_widget_direction, tr, tr_text
from ..models.table_model import RecordTableModel
from ..services.repositories import _natural_sort_key, money
from ..widgets.attachments import (
    AttachmentExportDialog,
    AttachmentManagerDialog,
    attachment_doc_code,
    attachment_doc_label,
    attachment_doc_types,
    copy_attachments,
)
from ..widgets.cards import SummaryChip
from ..widgets.detail_dialog import RecordDetailDialog
from ..widgets.table import ContainsFilterProxyModel, DataTable
from .base_page import BasePage

_EXCEL_KINDS = {
    'export_no': 'code', 'trailer_no': 'code', 'remorque': 'code', 'invoice_no': 'code', 'bank_ref': 'code',
    'currency': 'currency', 'id': 'id', 'due': 'due', 'transfer_due': 'due',
}


class FilterMenuButton(QPushButton):
    textChanged = Signal(str)

    def __init__(self, label: str, items: list[Any] | None = None, parent=None, label_key: str | None = None):
        super().__init__(label, parent)
        self._label_key = label_key
        self._base_label = label
        self.setObjectName('FilterButton')
        self._label = tr(label_key, label) if label_key else tr_text(label)
        self._all_value = ''
        self._value = ''
        self._raw_items: list[Any] = []
        self._display_by_value: dict[str, str] = {}
        self._menu = QMenu(self)
        self._menu.setObjectName('FilterMenu')
        self._menu.triggered.connect(self._action_triggered)
        self.clicked.connect(self._open_menu)
        self.set_items(items or [])
        self._refresh_text()

    def _item_value_label(self, item: Any) -> tuple[str, str]:
        if isinstance(item, (tuple, list)) and item:
            value = str(item[0] or '').strip()
            label = str(item[1] if len(item) > 1 else item[0] or '').strip()
            label_key = str(item[2] if len(item) > 2 else '' or '').strip()
            return value, tr(label_key, label or value) if label_key else tr_text(label or value)
        value = str(item or '').strip()
        return value, tr_text(value)

    def set_items(self, items: list[Any]) -> None:
        self._raw_items = list(items or [])
        self._rebuild_menu()

    def _rebuild_menu(self) -> None:
        self._menu.clear()
        self._display_by_value.clear()
        normalized: list[str] = []
        for item in self._raw_items:
            value, label = self._item_value_label(item)
            if not value:
                continue
            normalized.append(value)
            self._display_by_value[value] = label or value
            act = self._menu.addAction(label or value)
            act.setData(value)
        self._all_value = normalized[0] if normalized else ''
        if self._value and self._value not in normalized:
            self._value = ''
        self._refresh_text()

    def _action_triggered(self, action: QAction) -> None:
        value = str(action.data() or '').strip()
        if not value or value == self._all_value:
            self._value = ''
        else:
            self._value = value
        self._refresh_text()
        self.textChanged.emit(self.currentText())

    def currentText(self) -> str:
        return self._value

    def clearSelection(self) -> None:
        self._value = ''
        self._refresh_text()
        self.textChanged.emit('')

    def _open_menu(self) -> None:
        try:
            self._menu.exec(self.mapToGlobal(QPoint(0, self.height())))
        except Exception:
            pass

    def retranslate_ui(self) -> None:
        if self._label_key:
            self._label = tr(self._label_key, self._base_label)
        else:
            self._label = tr_text(self._base_label)
        self._rebuild_menu()
        self._refresh_text()

    def _refresh_text(self) -> None:
        label = self._display_by_value.get(self._value, self._value) if self._value else self._label
        self.setText(f'{label} ▾')


class DataPage(BasePage):
    columns: list[dict[str, Any]] = []
    search_placeholder = 'Recherche rapide'
    search_placeholder_key = ''
    attachment_entity_type: str | None = None
    # The repository searches more fields than the table shows (partner, truck, reference...).
    # Pages without a repository search filter the rows of the table instead.
    repository_search = False
    default_sort_key = 'date'
    default_sort_order = Qt.AscendingOrder

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)

        filter_card = QWidget()
        filter_card.setObjectName('PanelCard')
        filter_layout = QVBoxLayout(filter_card)
        filter_layout.setContentsMargins(14, 10, 14, 10)
        filter_layout.setSpacing(6)

        self.top_row = QHBoxLayout()
        self.top_row.setSpacing(8)
        filter_layout.addLayout(self.top_row)

        self.action_host = QWidget()
        self.action_host.setObjectName('ActionHost')
        self.action_layout = QHBoxLayout(self.action_host)
        self.action_layout.setContentsMargins(0, 0, 0, 0)
        self.action_layout.setSpacing(8)
        self.top_row.addWidget(self.action_host, 0)

        self.btn_details = QPushButton(tr('btn_file'))
        self.btn_details.setProperty('tr_key', 'btn_file')
        self.btn_details.setFixedHeight(32)
        self.btn_details.setMinimumWidth(100)
        self.btn_details.clicked.connect(self.open_details)
        self.action_layout.addWidget(self.btn_details)

        self.btn_export_excel = QPushButton(tr('btn_excel'))
        self.btn_export_excel.setProperty('tr_key', 'btn_excel')
        self.btn_export_excel.setFixedHeight(32)
        self.btn_export_excel.setMinimumWidth(100)
        self.btn_export_excel.clicked.connect(self.export_list_excel)
        self.action_layout.addWidget(self.btn_export_excel)

        self.attach_button_host = None
        self.attach_count_label = None
        self.btn_attachment_menu = None
        self.btn_export_attachments = None

        self.top_row.addStretch(1)

        if self.attachment_entity_type:
            self.attach_button_host = QWidget()
            self.attach_button_host.setObjectName('AttachmentFilterHost')
            attach_btn_layout = QHBoxLayout(self.attach_button_host)
            attach_btn_layout.setContentsMargins(0, 0, 0, 0)
            attach_btn_layout.setSpacing(8)
            self.btn_attachment_menu = QPushButton(tr('btn_pieces'))
            self.btn_attachment_menu.setProperty('tr_key', 'btn_pieces')
            self.btn_attachment_menu.setFixedHeight(32)
            self.btn_attachment_menu.setMinimumWidth(100)
            self.btn_attachment_menu.clicked.connect(self.show_attachment_menu)
            self.btn_attachment_menu.setEnabled(False)
            attach_btn_layout.addWidget(self.btn_attachment_menu)
            self.btn_export_attachments = QPushButton(tr('btn_export_pj'))
            self.btn_export_attachments.setProperty('tr_key', 'btn_export_pj')
            self.btn_export_attachments.setFixedHeight(32)
            self.btn_export_attachments.setMinimumWidth(100)
            self.btn_export_attachments.clicked.connect(self.export_attachment_bundle)
            attach_btn_layout.addWidget(self.btn_export_attachments)
            self.top_row.addWidget(self.attach_button_host, 0, Qt.AlignRight)

        self.filter_host = QWidget()
        self.filter_host.setObjectName('ActionHost')
        self.filter_row = QHBoxLayout(self.filter_host)
        self.filter_row.setContentsMargins(0, 0, 0, 0)
        self.filter_row.setSpacing(8)
        filter_layout.addWidget(self.filter_host)
        self.root_layout.addWidget(filter_card)

        table_card = QWidget()
        table_card.setObjectName('PanelCard')
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(10, 10, 10, 10)
        table_layout.setSpacing(8)

        bar = QHBoxLayout()
        self.section_title = QLabel(self.translated_page_title())
        self.section_title.setObjectName('SectionTitle')
        bar.addWidget(self.section_title)
        self.summary_label = QLabel(tr('summary_rows', count=0))
        self.summary_label.setObjectName('Muted')
        bar.addWidget(self.summary_label)
        bar.addStretch(1)
        self.metrics_row = QHBoxLayout()
        self.metrics_row.setSpacing(8)
        bar.addLayout(self.metrics_row)
        table_layout.addLayout(bar)

        self.table = DataTable()
        if self.attachment_entity_type:
            self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.model = RecordTableModel(self.columns)
        self.proxy = ContainsFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortCaseSensitivity(Qt.CaseInsensitive)
        self.table.setModel(self.proxy)
        self.table.apply_columns(self.columns)
        self.table.doubleClicked.connect(self.open_details)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        palettes.manager().paletteChanged.connect(self._selection_changed)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._open_context_menu)
        table_layout.addWidget(self.table, 1)
        self.root_layout.addWidget(table_card, 1)

        self.filter_widgets: dict[str, FilterMenuButton] = {}
        self._filter_sources: dict[str, Callable[[], list[Any]]] = {}
        self.action_buttons: list[QPushButton] = []
        self._pending_selection_id: int | None = None

        # Search is driven by the sidebar global search. Keep a hidden field so the
        # existing page logic and the sidebar search continue to work without showing
        # an extra search bar inside every tab.
        self.search_edit = SearchLineEdit()
        if hasattr(self.search_edit, 'setPlaceholderText'):
            self.search_edit.setPlaceholderText(tr(self.search_placeholder_key, self.search_placeholder) if self.search_placeholder_key else self.search_placeholder)
        self.search_edit.textChanged.connect(self.reload_records)
        self.search_edit.setObjectName('InlineSearch')
        self.search_edit.hide()

        # The last item of the filter row takes the free width.
        if self.attachment_entity_type:
            self.attach_count_label = QLabel(tr('summary_no_attachment'))
            self.attach_count_label.setObjectName('Muted')
            self.attach_count_label.setTextFormat(Qt.RichText)
            self.attach_count_label.setWordWrap(True)   # on one line, a long list of papers squeezes the filters
            self.attach_count_label.setIndent(8)
            self.filter_row.addWidget(self.attach_count_label, 1)
        else:
            self.filter_row.addStretch(1)

    def _add_to_filter_row(self, widget: QWidget) -> None:
        self.filter_row.insertWidget(self.filter_row.count() - 1, widget)

    def _is_all_export_token(self, value: str) -> bool:
        text = str(value or '').strip().casefold()
        if not text:
            return True
        tokens = {
            str(tr('all_feminine') or '').strip().casefold(),
            str(tr('all_plural') or '').strip().casefold(),
            'tous',
            'toutes',
            'all',
            'todos',
            'todas',
            'الكل',
        }
        return text in {token for token in tokens if token}

    def _clean_export_filename_part(self, value: str) -> str:
        text = str(value or '').replace('_', ' ').replace('-', ' ').replace('\r', ' ').replace('\n', ' ').strip()
        invalid = '<>:"/\\|?*'
        text = ''.join(' ' if ch in invalid else ch for ch in text)
        text = ' '.join(text.split())
        if not text:
            return ''
        return text[:1].upper() + text[1:]

    def suggest_export_filename(self, base_title: str | None = None, extension: str = 'xlsx', extra_parts: list[str] | None = None) -> str:
        parts: list[str] = []
        title = self._clean_export_filename_part(base_title or self.translated_page_title() or 'Export')
        if title:
            parts.append(title)
        for key in ('company', 'client', 'partner', 'supplier', 'status'):
            value = self.current_filter_value(key, '')
            if self._is_all_export_token(value):
                continue
            cleaned = self._clean_export_filename_part(value)
            if cleaned:
                parts.append(cleaned)
        if hasattr(self.search_edit, 'text'):
            search_text = self._clean_export_filename_part(self.search_edit.text() or '')
            if search_text:
                parts.append(search_text)
        for part in extra_parts or []:
            cleaned = self._clean_export_filename_part(part)
            if cleaned:
                parts.append(cleaned)
        unique_parts: list[str] = []
        seen: set[str] = set()
        for part in parts:
            key = part.casefold()
            if key in seen:
                continue
            seen.add(key)
            unique_parts.append(part)
        stem = ' '.join(unique_parts[:5]).strip() or 'Export'
        ext = str(extension or 'xlsx').lstrip('.')
        return f'{stem}.{ext}'

    def party_items(self) -> list[str]:
        """Choices of a filter on clients and partners."""
        names = {*self.repository.client_names(), *self.repository.partner_names()}
        return [tr('all_plural'), *sorted(names, key=_natural_sort_key)]

    def add_combo_filter(self, label: str, key: str, items: list[Any] | Callable[[], list[Any]], label_key: str | None = None) -> FilterMenuButton:
        """Add a filter. Given a function, its choices follow the references and the language."""
        if callable(items):
            self._filter_sources[key] = items
            items = items()
        combo = FilterMenuButton(label, items, self.filter_host, label_key=label_key)
        combo.textChanged.connect(lambda _=None: self.reload_records())
        combo.setMinimumWidth(120)
        combo.setFixedHeight(32)
        combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        self._add_to_filter_row(combo)
        self.filter_widgets[key] = combo
        return combo

    def add_action_button(self, text: str, callback, primary: bool = False, text_key: str | None = None) -> QPushButton:
        btn = QPushButton(tr(text_key, text) if text_key else text)
        if text_key:
            btn.setProperty('tr_key', text_key)
        btn.setFixedHeight(32)
        btn.setMinimumWidth(100)
        base_text = text_key or text
        if base_text in ('btn_new', 'Nouveau'):
            btn.setObjectName('NewBtn')
        elif base_text in ('btn_delete', 'btn_disable', 'btn_archive', 'Supprimer', 'Désactiver', 'Archiver'):
            btn.setObjectName('DangerBtn')
        elif primary:
            btn.setObjectName('PrimaryAction')
        btn.clicked.connect(callback)
        self.action_buttons.append(btn)
        return btn

    def finalize_action_bar(self) -> None:
        """Collect all buttons (Fiche+Excel + action_buttons) and lay them out.
        ≤7 buttons → 1 row. >7 → 2 symmetric rows."""
        # Collect action buttons first, then utility buttons (Fiche/Excel/PJ)
        all_btns = list(self.action_buttons)
        for i in range(self.action_layout.count()):
            item = self.action_layout.itemAt(i)
            if item and item.widget():
                all_btns.append(item.widget())

        # Remove duplicates keeping order
        seen = set()
        unique = []
        for b in all_btns:
            if id(b) not in seen:
                seen.add(id(b))
                unique.append(b)
        all_btns = unique

        if not all_btns:
            return

        # Unparent all
        for btn in all_btns:
            btn.setParent(None)
        while self.action_layout.count():
            self.action_layout.takeAt(0)

        # Uniform size
        for btn in all_btns:
            btn.setFixedHeight(32)
            btn.setMinimumWidth(100)

        total = len(all_btns)
        if total <= 8:
            for btn in all_btns:
                self.action_layout.addWidget(btn)
        else:
            host = QWidget()
            vlay = QVBoxLayout(host)
            vlay.setContentsMargins(0, 0, 0, 0)
            vlay.setSpacing(4)
            half = (total + 1) // 2
            for row_btns in [all_btns[:half], all_btns[half:]]:
                rw = QWidget()
                rl = QHBoxLayout(rw)
                rl.setContentsMargins(0, 0, 0, 0)
                rl.setSpacing(6)
                for btn in row_btns:
                    rl.addWidget(btn)
                rl.addStretch(1)
                vlay.addWidget(rw)
            self.action_layout.addWidget(host)
        self.retranslate_ui()


    def current_filter_value(self, key: str, default: str) -> str:
        combo = self.filter_widgets.get(key)
        if combo is None:
            return default
        value = ''
        try:
            value = combo.currentText().strip()
        except Exception:
            value = ''
        return value or default

    def current_filter_label(self, key: str, default: str) -> str:
        """Chosen value of a filter as the user reads it."""
        value = self.current_filter_value(key, '')
        return self.filter_widgets[key]._display_by_value.get(value, value) if value else default

    def _normalize_record_id(self, value: Any) -> int | None:
        try:
            record_id = int(value or 0)
        except Exception:
            return None
        return record_id or None

    def selected_record_id(self) -> int | None:
        record = self.selected_record()
        if not record:
            return None
        return self._normalize_record_id(record.get('id'))

    def _select_record_by_id(self, record_id: int | None) -> bool:
        target_id = self._normalize_record_id(record_id)
        if target_id is None:
            return False
        for row in range(self.proxy.rowCount()):
            proxy_index = self.proxy.index(row, 0)
            if not proxy_index.isValid():
                continue
            source_index = self.proxy.mapToSource(proxy_index)
            if not source_index.isValid():
                continue
            record = self.model.record_at(source_index.row())
            if self._normalize_record_id((record or {}).get('id')) != target_id:
                continue
            self.table.selectRow(row)
            try:
                self.table.scrollTo(proxy_index)
            except Exception:
                pass
            return True
        return False

    def _exec_form_dialog(self, dlg) -> bool:
        previous_id = self.selected_record_id()
        try:
            dlg.showMaximized()
        except Exception:
            pass
        accepted = bool(dlg.exec())
        if accepted:
            target_id = self._normalize_record_id(getattr(dlg, 'saved_id', None))
            self._pending_selection_id = target_id if target_id is not None else previous_id
        dlg.deleteLater()
        return accepted

    def _try_delete(self, delete: Callable[[int], Any], record_id: int) -> bool:
        """Delete a record, or tell the user why it cannot be deleted."""
        try:
            delete(record_id)
        except ValueError as exc:
            show_error(self, tr('btn_delete'), str(exc))
            return False
        except Exception as exc:
            log_exception(f'{type(self).__name__}: delete {record_id}', exc)
            show_error(self, tr('btn_delete'), f"{tr('msg_failure')}\n{exc}")
            return False
        return True

    def selected_record(self) -> dict[str, Any] | None:
        records = self.selected_records()
        return records[0] if records else None

    def selected_records(self) -> list[dict[str, Any]]:
        selection_model = self.table.selectionModel()
        if selection_model is None:
            return []
        out: list[dict[str, Any]] = []
        seen: set[Any] = set()
        for proxy_index in selection_model.selectedRows():
            source_index = self.proxy.mapToSource(proxy_index)
            if not source_index.isValid():
                continue
            record = self.model.record_at(source_index.row())
            if not isinstance(record, dict):
                continue
            record_key: Any = self._normalize_record_id(record.get('id'))
            if record_key is None:
                record_key = id(record)
            if record_key in seen:
                continue
            seen.add(record_key)
            out.append(record)
        return out

    def visible_records(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in range(self.proxy.rowCount()):
            src = self.proxy.mapToSource(self.proxy.index(row, 0))
            if src.isValid():
                out.append(self.model.record_at(src.row()))
        return out

    def _selection_changed(self, *_args) -> None:
        record = self.selected_record()
        if not self.attachment_entity_type or self.attach_count_label is None or self.btn_attachment_menu is None:
            return
        # The menu also adds the first attachment, so it must open for a record that has none.
        self.btn_attachment_menu.setEnabled(bool(record))
        names = self._attachment_type_names(record) if record else []
        if not names:
            self.attach_count_label.setText(tr('summary_no_attachment'))
            self.attach_count_label.setToolTip('')
            return
        prefix, colours = tr('summary_attachments_prefix'), palettes.current()
        self.attach_count_label.setText(
            f'<span style="color:{colours.note};">{prefix}</span>'
            + f'<span style="color:{colours.text};">, </span>'.join(f'<span style="color:{colours.mark};">{name}</span>' for name in names)
        )
        self.attach_count_label.setToolTip(f"{prefix} {', '.join(names)}")

    def _attachment_type_names(self, record: dict[str, Any]) -> list[str]:
        """The kinds of documents that the record has, in the order of the attachment menu."""
        entity = self.attachment_entity_type or ''
        present = {attachment['doc_type'] for attachment in self.repository.attachment_records(entity, int(record['id']))}
        codes = [code for code, _label in attachment_doc_types(entity, include_all=False)]
        return [attachment_doc_label(entity, code) for code in (*codes, *sorted(present.difference(codes))) if code in present]

    def open_details(self) -> None:
        record = self.selected_record()
        if not record:
            show_warning(self, tr('msg_selection'), tr('msg_select_line_details'))
            return
        dlg = RecordDetailDialog(self.translated_page_title(), record, self)
        dlg.exec()
        dlg.deleteLater()

    def _record_label(self, record: dict[str, Any]) -> str:
        return str(
            record.get('invoice_no')
            or record.get('export_no')
            or record.get('reference')
            or record.get('trailer_no')
            or record.get('remorque')
            or record.get('supplier')
            or record.get('client')
            or record.get('id')
            or ''
        )

    def _record_date(self, record: dict[str, Any]) -> date | None:
        for key in ('date', 'doc_date', 'shipment_date', 'invoice_date', 'pay_date', 'created_at'):
            value = record.get(key)
            if not value:
                continue
            text = str(value).strip()[:10]
            try:
                return date.fromisoformat(text)
            except Exception:
                continue
        return None

    def _record_company(self, record: dict[str, Any]) -> str:
        return str(record.get('company') or record.get('company_name') or '').strip()

    def _record_client(self, record: dict[str, Any]) -> str:
        return str(record.get('client') or record.get('client_name') or record.get('partner') or record.get('partner_name') or '').strip()

    def _record_trailer(self, record: dict[str, Any]) -> str:
        return str(
            record.get('trailer_no')
            or record.get('remorque')
            or record.get('trailer')
            or ''
        ).strip()

    def _selected_attachment_records(self) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        if not self.attachment_entity_type:
            return None, []
        record = self.selected_record()
        if not record or not record.get('id'):
            return record, []
        try:
            attachments = self.repository.attachment_records(self.attachment_entity_type, int(record['id']))
        except Exception:
            attachments = []
        return record, attachments

    def manage_attachments(self) -> None:
        if not self.attachment_entity_type:
            return
        record = self.selected_record()
        if not record:
            show_warning(self, tr('msg_selection'), tr('msg_select_attachment_record'))
            return
        rid = record.get('id')
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_attachment_missing_id'))
            return
        label = self._record_label(record)
        export_subject = self._record_trailer(record) or label
        dlg = AttachmentManagerDialog(
            self.repository,
            self.attachment_entity_type,
            int(rid),
            str(label),
            export_subject=export_subject,
            parent=self,
        )
        dlg.exec()
        dlg.deleteLater()
        self._selection_changed()

    def add_attachment_of_type(self, doc_type: str) -> None:
        if not self.attachment_entity_type:
            return
        record = self.selected_record()
        if not record or not record.get('id'):
            show_warning(self, tr('msg_attachment_title'), tr('msg_select_row'))
            return
        fp, _ = QFileDialog.getOpenFileName(self, f"{tr('att_add_attachment')} - {attachment_doc_label(self.attachment_entity_type, doc_type)}")
        if not fp:
            return
        try:
            self.repository.add_attachment_file(self.attachment_entity_type, int(record['id']), fp, attachment_doc_code(self.attachment_entity_type, doc_type))
            self._selection_changed()
            show_info(self, tr('msg_attachment_single'), tr('msg_attachment_added'))
        except Exception as exc:
            show_error(self, tr('msg_attachment_single'), tr('msg_attachment_add_failed', error=exc))

    def _open_attachment_record(self, attachment: dict[str, Any]) -> None:
        open_attachment(self, attachment.get('path'))

    def _delete_attachment_record(self, attachment: dict[str, Any]) -> None:
        question = f"{tr('msg_confirm_delete')}\n{attachment.get('filename') or ''}"
        if QMessageBox.question(self, tr('msg_confirmation'), question) != QMessageBox.Yes:
            return
        try:
            self.repository.delete_attachment_record(int(attachment['id']))
            self._selection_changed()
            show_info(self, tr('msg_attachment_title'), tr('msg_attachment_deleted'))
        except Exception as exc:
            show_error(self, tr('msg_attachment_title'), tr('msg_attachment_delete_failed', error=exc))

    def _build_attachment_open_submenu(self, parent_menu: QMenu) -> QMenu:
        submenu = parent_menu.addMenu(tr('att_open_attachment'))
        record, attachments = self._selected_attachment_records()
        if not record or not attachments:
            submenu.setEnabled(False)
            return submenu
        for att in attachments:
            label = f"{attachment_doc_label(self.attachment_entity_type, str(att.get('doc_type') or 'AUTRE'))} — {att.get('filename') or tr('att_file')}"
            action = QAction(label, self)
            action.triggered.connect(lambda checked=False, a=att: self._open_attachment_record(a))
            submenu.addAction(action)
        return submenu

    def _build_attachment_delete_submenu(self, parent_menu: QMenu) -> QMenu:
        submenu = parent_menu.addMenu(tr('att_delete_attachment'))
        record, attachments = self._selected_attachment_records()
        if not record or not attachments:
            submenu.setEnabled(False)
            return submenu
        for att in attachments:
            label = f"{attachment_doc_label(self.attachment_entity_type, str(att.get('doc_type') or 'AUTRE'))} — {att.get('filename') or tr('att_file')}"
            action = QAction(label, self)
            action.triggered.connect(lambda checked=False, a=att: self._delete_attachment_record(a))
            submenu.addAction(action)
        return submenu

    def show_attachment_menu(self) -> None:
        if not self.attachment_entity_type:
            return
        menu = QMenu(self)
        add_menu = menu.addMenu(tr('att_add_attachment'))
        for code, label in attachment_doc_types(self.attachment_entity_type, include_all=False):
            action = QAction(label, self)
            action.triggered.connect(lambda checked=False, doc_type=code: self.add_attachment_of_type(doc_type))
            add_menu.addAction(action)
        self._build_attachment_open_submenu(menu)
        self._build_attachment_delete_submenu(menu)
        menu.addSeparator()
        export_att = QAction(tr('att_export_attachments'), self)
        export_att.triggered.connect(lambda checked=False: self.export_attachment_bundle())
        menu.addAction(export_att)
        anchor = self.btn_attachment_menu.mapToGlobal(self.btn_attachment_menu.rect().bottomLeft()) if self.btn_attachment_menu else self.mapToGlobal(self.rect().center())
        menu.exec(anchor)

    def export_attachment_bundle(self) -> None:
        entity = self.attachment_entity_type
        if not entity:
            return
        selected_rows, all_rows = self.selected_records(), list(self.model.records)
        dlg = AttachmentExportDialog(
            entity,
            len(selected_rows),
            len(all_rows),
            [tr('all_feminine'), *sorted({self._record_company(row) for row in all_rows} - {''})],
            [tr('all_plural'), *sorted({self._record_client(row) for row in all_rows} - {''})],
            self,
        )
        accepted, params = dlg.exec(), dlg.params()
        dlg.deleteLater()
        if not accepted:
            return
        rows = selected_rows if params['scope'] == 'selected' else all_rows
        if not rows:
            show_warning(self, tr('att_export_title'), tr('msg_select_row'))
            return
        folder = QFileDialog.getExistingDirectory(self, tr('msg_choose_destination_folder'), last_attachment_export_dir(self))
        if not folder:
            return
        remember_attachment_export_path(self, folder)

        files = []
        for record in rows:
            when = self._record_date(record)
            if (
                params['company'] not in (tr('all_feminine'), self._record_company(record))
                or params['client'] not in (tr('all_plural'), self._record_client(record))
                or (when and params['start'] and when < params['start'])
                or (when and params['end'] and when > params['end'])
            ):
                continue
            subject = self._record_trailer(record) or self._record_label(record)
            files += [
                (subject, attachment) for attachment in self.repository.attachment_records(entity, int(record['id']))
                if params['doc_type'] in ('TOUS', attachment['doc_type'])
            ]
        with wait_cursor():
            copied, failed = copy_attachments(entity, files, folder)
        show_result(self, tr('msg_attachment_title'), tr('msg_export_done', copied=copied, skipped=len(failed)), failed)

    def _open_context_menu(self, pos) -> None:
        index = self.table.indexAt(pos)
        if index.isValid():
            self.table.selectRow(index.row())
        record = self.selected_record()
        menu = QMenu(self)

        fiche_action = QAction(tr('btn_file'), menu)
        fiche_action.triggered.connect(lambda checked=False: self.open_details())
        menu.addAction(fiche_action)

        if hasattr(self, 'edit_record'):
            edit_action = QAction(tr('btn_edit'), menu)
            edit_action.triggered.connect(lambda checked=False: self.edit_record())
            edit_action.setEnabled(bool(record))
            menu.addAction(edit_action)

        if self.attachment_entity_type:
            menu.addSeparator()
            add_menu = menu.addMenu(tr('att_add_attachment'))
            for code, label in attachment_doc_types(self.attachment_entity_type, include_all=False):
                action = QAction(label, menu)
                action.triggered.connect(lambda checked=False, doc_type=code: self.add_attachment_of_type(doc_type))
                action.setEnabled(bool(record))
                add_menu.addAction(action)
            self._build_attachment_open_submenu(menu)
            self._build_attachment_delete_submenu(menu)
            export_att = QAction(tr('att_export_attachments'), menu)
            export_att.triggered.connect(lambda checked=False: self.export_attachment_bundle())
            menu.addAction(export_att)

        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _ask_export_file(self, title: str, suggested: str, file_filter: str) -> str:
        """Where to save an export. The dialog opens in the folder of the previous one."""
        path, _ = QFileDialog.getSaveFileName(self, title, export_start_path(self, suggested, str(Path.home())), file_filter)
        if path:
            remember_export_path(self, path)
        return path

    def _save_excel(self, title: str, suggested: str, write: Callable[[str], str]) -> None:
        """Ask for a file, let ``write`` create the report and open it."""
        path = self._ask_export_file(title, suggested, 'Excel (*.xlsx)')
        if not path:
            return
        try:
            with wait_cursor():
                path = write(path)
        except ModuleNotFoundError as exc:
            show_error(self, title, tr('msg_module_missing', error=exc))
        except Exception as exc:
            log_exception('Excel export failed', exc)
            show_error(self, title, tr('msg_export_failed', error=exc))
        else:
            open_local_path(path)
            show_info(self, title, f"{tr('msg_saved')} :\n{path}")

    def excel_records(self) -> list[dict[str, Any]]:
        """The rows of the list export, in their order."""
        return self.visible_records()

    def export_list_excel(self) -> None:
        from app.excel_report import currency_of
        from app.exporters import export_table_to_excel

        title, records = tr('btn_excel'), self.excel_records()
        if not records:
            show_warning(self, title, tr('summary_rows', count=0))
            return
        columns = [column for column in self.columns if column.get('key')]
        data = [[record.get(column['key'], '') for column in columns] for record in records]
        self._save_excel(title, self.suggest_export_filename(), partial(
            export_table_to_excel, data, [self._excel_column(column) for column in columns], figures=self.summary_metrics(records),
            currencies=[currency_of(record) for record in records] if 'currency' in records[0] else (),
            **self.excel_presentation(self.translated_page_title()),
        ))

    @staticmethod
    def _excel_column(column: dict[str, Any]):
        """The same column in a report. What it holds follows from its key and from how the list shows it."""
        from app.excel_report import Column

        key = column['key']
        kind = (
            _EXCEL_KINDS.get(key, 'money') if column.get('format') is money else 'weight' if column.get('align') == 'right' else 'date' if 'date' in key
            else 'status' if 'statu' in key else 'long' if key == 'notes' else _EXCEL_KINDS.get(key, 'text')
        )
        return Column(tr(column.get('title_key') or '', column.get('title', key)), kind, total=kind in ('money', 'due', 'weight'))

    def excel_presentation(self, title: str) -> dict[str, Any]:
        """Title, active filters, words and direction of a list export: all in the language of the interface."""
        from app.excel_report import Words

        details = [
            (combo._label.rstrip(' :'), self.current_filter_label(key, ''))
            for key, combo in self.filter_widgets.items() if not self._is_all_export_token(self.current_filter_value(key, ''))
        ]
        search = self.search_edit.text().strip() if hasattr(self.search_edit, 'text') else ''
        return {
            'title': title, 'details': [*details, *([(tr('report_search'), search)] if search else [])], 'rtl': is_rtl(),
            'words': Words(tr('report_total'), tr('report_exported'), TRANSLATIONS[get_lang()]['summary_rows'], tr('report_page'), tr('lbl_currency')),
        }

    def summary_metrics(self, records: list[dict[str, Any]]) -> list[tuple[str, str]]:
        return []

    def _render_summary_metrics(self, records: list[dict[str, Any]]) -> None:
        while self.metrics_row.count():
            item = self.metrics_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        for title, value in self.summary_metrics(records):
            self.metrics_row.addWidget(SummaryChip(title, value))

    def retranslate_ui(self) -> None:
        set_widget_direction(self)
        self.section_title.setText(self.translated_page_title())
        self.summary_label.setText(tr('summary_rows', count=self.proxy.rowCount() if hasattr(self, 'proxy') else 0))
        if hasattr(self.search_edit, 'setPlaceholderText'):
            self.search_edit.setPlaceholderText(tr(self.search_placeholder_key, self.search_placeholder) if self.search_placeholder_key else self.search_placeholder)
        self.refresh_filter_options()
        for combo in self.filter_widgets.values():
            if hasattr(combo, 'retranslate_ui'):
                combo.retranslate_ui()
        for btn in [self.btn_details, self.btn_export_excel, self.btn_attachment_menu, self.btn_export_attachments, *self.action_buttons]:
            if btn is None:
                continue
            key = btn.property('tr_key')
            if key:
                btn.setText(tr(str(key), btn.text()))
        if self.attach_count_label is not None and not self.selected_record():
            self.attach_count_label.setText(tr('summary_no_attachment'))
        self._render_summary_metrics(self.visible_records())
        try:
            self.model.headerDataChanged.emit(Qt.Horizontal, 0, max(0, len(self.columns) - 1))
        except Exception:
            pass

    def apply_records(self, records: list[dict[str, Any]]) -> None:
        target_id = self._pending_selection_id
        self.model.set_records(records)
        search = self.search_edit.text() if hasattr(self.search_edit, 'text') else ''
        self.proxy.set_search_text('' if self.repository_search else search)
        visible = self.visible_records()
        self.summary_label.setText(tr('summary_rows', count=len(visible)))
        self._render_summary_metrics(visible)
        self.table.apply_columns(self.columns)
        sort_column = next(
            (
                idx for idx, col in enumerate(self.columns)
                if str(col.get('key') or '').strip() == str(self.default_sort_key or '').strip()
            ),
            -1,
        )
        if sort_column < 0 and str(self.default_sort_key or '').strip() == 'date':
            sort_column = next(
                (
                    idx for idx, col in enumerate(self.columns)
                    if str(col.get('key') or '').strip() in {'date', 'doc_date', 'shipment_date', 'invoice_date', 'pay_date', 'created_at'}
                ),
                -1,
            )
        if sort_column >= 0:
            self.table.sortByColumn(sort_column, self.default_sort_order)
        restored = self._select_record_by_id(target_id)
        if records:
            if not restored:
                self.table.selectRow(0)
        else:
            self.table.clearSelection()
            self._selection_changed()
        self._pending_selection_id = None
        self._selection_changed()

    def reload_records(self) -> None:
        raise NotImplementedError

    def refresh_filter_options(self) -> None:
        """Reload the choices of the filters without losing a valid selection."""
        sources = {'company': getattr(self.repository, 'company_options', None), **getattr(self, '_filter_sources', {})}
        for key, source in sources.items():
            if key in self.filter_widgets and callable(source):
                self.filter_widgets[key].set_items(source())

    def refresh(self, select_id: int | None = None) -> None:
        target_id = self._normalize_record_id(select_id)
        if target_id is None:
            target_id = self._pending_selection_id
        if target_id is None:
            target_id = self.selected_record_id()
        self._pending_selection_id = target_id
        self.refresh_filter_options()
        self.reload_records()
