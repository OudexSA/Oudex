from __future__ import annotations

from collections import Counter
from functools import partial

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..compat import show_info, show_warning
from ..dialogs.shipment_form_dialog import ReceiveShipmentDialog, ShipmentFormDialog
from ..i18n import tr
from ..widgets.attachments import attachment_doc_types
from .data_page import DataPage


class MultiCheckFilterButton(QPushButton):
    selectionChanged = Signal()

    def __init__(self, label: str, items: list[tuple[str, str]], parent=None):
        super().__init__(label, parent)
        self._base_label = label
        self._label = label
        self._menu = QMenu(self)
        self._menu.setObjectName('FilterMenu')
        self._actions: dict[str, QAction] = {}
        self.setObjectName('FilterButton')
        self.clicked.connect(self._open_menu)
        self.set_items(items)
        self._refresh_text()

    def set_items(self, items: list[tuple[str, str]]) -> None:
        selected = set(self.selected_keys())
        self._menu.clear()
        self._actions.clear()
        for key, label in items:
            action = QAction(label, self._menu)
            action.setCheckable(True)
            action.setData(key)
            action.setChecked(key in selected)
            action.toggled.connect(self._emit_change)
            self._menu.addAction(action)
            self._actions[key] = action
        self._refresh_text()

    def set_label(self, label: str) -> None:
        self._label = label
        self._refresh_text()

    def selected_keys(self) -> list[str]:
        return [key for key, action in self._actions.items() if action.isChecked()]

    def clearSelection(self) -> None:
        for action in self._actions.values():
            action.blockSignals(True)
            action.setChecked(False)
            action.blockSignals(False)
        self._refresh_text()
        self.selectionChanged.emit()

    def _emit_change(self, _checked: bool) -> None:
        self._refresh_text()
        self.selectionChanged.emit()

    def _open_menu(self) -> None:
        try:
            self._menu.exec(self.mapToGlobal(QPoint(0, self.height())))
        except Exception:
            pass

    def _refresh_text(self) -> None:
        count = len(self.selected_keys())
        if count <= 0:
            self.setText(f'{self._label} ▾')
        else:
            self.setText(f'{self._label} ({count}) ▾')


class ShipmentExcelExportDialog(QDialog):
    def __init__(self, repository, *, current_company: str = '', current_client: str = '', current_status: str = '', parent=None):
        super().__init__(parent)
        self.repository = repository
        self.setWindowTitle(tr('ship_export_filter_dialog_title', "Filtrer l'export Excel"))
        self.resize(440, 0)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        layout.addLayout(form)

        self.company_combo = QComboBox()
        self.company_combo.addItems(self.repository.company_options())
        self.company_combo.setCurrentText(current_company or tr('all_feminine'))
        form.addRow(tr('filter_company', 'Société'), self.company_combo)

        self.client_combo = QComboBox()
        self.client_combo.addItems(self.repository.client_options())
        self.client_combo.setCurrentText(current_client or tr('all_plural'))
        form.addRow(tr('filter_client', 'Client'), self.client_combo)

        self.status_combo = QComboBox()
        self.status_combo.addItems(self.repository.shipment_status_options())
        self.status_combo.setCurrentText(current_status or tr('all_plural'))
        form.addRow(tr('filter_status', 'Statut'), self.status_combo)

        self.liquidation_combo = QComboBox()
        self.liquidation_combo.addItems([
            tr('all_feminine'),
            tr('ship_export_without_liq', 'Sans liquidation'),
            tr('ship_export_with_liq', 'Avec liquidation'),
        ])
        form.addRow(tr('ship_export_liquidation_state', 'Liquidation'), self.liquidation_combo)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr('btn_export', 'Exporter'))
        buttons.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_filters(self) -> dict[str, str]:
        return {
            'company': self.company_combo.currentText().strip(),
            'client': self.client_combo.currentText().strip(),
            'status': self.status_combo.currentText().strip(),
            'liquidation': self.liquidation_combo.currentText().strip(),
        }


class ShipmentsPage(DataPage):
    page_title = 'Expéditions'
    page_title_key = 'page_shipments_title'
    page_description = 'Saisie, suivi, réception partenaire et pièces jointes des expéditions.'
    page_description_key = 'page_shipments_desc'
    repository_search = True
    attachment_entity_type = 'shipment'
    search_placeholder = 'Rechercher par expédition, client ou remorque...'
    search_placeholder_key = 'page_shipments_search'
    columns = [
        {'key': 'export_no', 'title': 'Expédition', 'title_key': 'col_export_no', 'width': 130},
        {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 104},
        {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 160},
        {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'least': 180, 'stretch': True},
        {'key': 'trailer_no', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 112},
        {'key': 'brand_label', 'title': 'Marque', 'title_key': 'lbl_brand', 'width': 112},
        {'key': 'arrival_weight', 'title': 'Poids net', 'title_key': 'col_net_weight', 'align': 'right', 'width': 90},
        {'key': 'status', 'title': 'Statut', 'title_key': 'col_status', 'stretch': True},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        try:
            self.table.doubleClicked.disconnect(self.open_details)
        except Exception:
            pass
        if getattr(self, 'btn_details', None) is not None:
            self.action_layout.removeWidget(self.btn_details)
            self.btn_details.setParent(None)
            self.btn_details = None
        self.company_combo = self.add_combo_filter('Société', 'company', self.repository.company_options(), label_key='filter_company')
        self.client_combo = self.add_combo_filter('Client', 'client', self.repository.client_options, label_key='filter_client')
        self.status_combo = self.add_combo_filter('Statut', 'status', self.repository.shipment_status_options, label_key='filter_status')
        self.docs_mode_combo = self.add_combo_filter('Tous', 'docs_mode', [
            ('tous', 'Tous', 'all_plural'),
            ('avec', 'Avec', 'ship_docs_with'),
            ('sans', 'Sans', 'ship_docs_without'),
        ], label_key='all_plural')
        self.docs_filter = self._add_docs_filter()
        self._group_document_filters()

        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        self.add_action_button('Réception', self.receive_record, text_key='btn_reception')
        self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        self.add_action_button('Situation', self.export_situation_excel, text_key='btn_shipments_situation_export')
        self.add_action_button('État dossiers', self.export_dossier_status_excel, text_key='btn_shipments_status_export')
        self.finalize_action_bar()
        self.refresh()

    def _add_docs_filter(self) -> MultiCheckFilterButton:
        host = QWidget()
        host.setObjectName('InlineFilterHost')
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        button = MultiCheckFilterButton(
            tr('btn_pieces', 'Pièces'),
            self._document_filter_items(),
            host,
        )
        button.selectionChanged.connect(self.reload_records)
        button.setMinimumWidth(120)
        button.setFixedHeight(32)
        button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        row.addWidget(button, 0, Qt.AlignLeft)
        
        self._add_to_filter_row(host)
        return button

    def _document_filter_items(self) -> list[tuple[str, str]]:
        return [
            ('shipment', tr('ship_filter_shipment_docs', 'Pièces expédition')),
            ('customs', tr('ship_filter_customs_invoice', 'Facture douane')),
            ('liquidation', tr('lbl_liquidation', 'Liquidation')),
            ('invoice', tr('col_invoice', 'Facture')),
            ('payments', tr('ship_filter_payment', 'Paiement')),
        ]

    def _group_document_filters(self) -> None:
        docs_host = self.docs_filter.parentWidget()
        self.filter_row.removeWidget(self.docs_mode_combo)
        self.filter_row.removeWidget(docs_host)
        docs_host.setParent(None)

        group = QWidget()
        group.setObjectName('DocFilterGroup')
        row = QHBoxLayout(group)
        row.setContentsMargins(6, 2, 6, 2)
        row.setSpacing(8)

        self.docs_filter_title = QLabel(tr('ship_docs_filter_title', 'Filtre documents'))
        self.docs_filter_title.setObjectName('DocFilterTitle')
        row.addWidget(self.docs_filter_title, 0, Qt.AlignVCenter)

        self.docs_mode_combo.setParent(group)
        self.docs_mode_combo.setObjectName('DocFilterButton')
        self.docs_mode_combo.setMinimumWidth(80)
        self.docs_mode_combo.setFixedHeight(32)
        self.docs_mode_combo.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        row.addWidget(self.docs_mode_combo, 0, Qt.AlignVCenter)

        self.docs_filter.setParent(group)
        self.docs_filter.setObjectName('DocFilterButton')
        self.docs_filter.setMinimumWidth(130)
        self.docs_filter.setFixedHeight(32)
        self.docs_filter.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        row.addWidget(self.docs_filter, 0, Qt.AlignVCenter)

        self._add_to_filter_row(group)

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        if hasattr(self, 'docs_filter_title'):
            self.docs_filter_title.setText(tr('ship_docs_filter_title', 'Filtre documents'))
        if hasattr(self, 'docs_filter'):
            self.docs_filter.set_label(tr('btn_pieces', 'Pièces'))
            self.docs_filter.set_items(self._document_filter_items())

    def summary_metrics(self, records):
        counts = Counter((r.get('company') or tr('none_company')) for r in records)
        return [(name, str(count)) for name, count in sorted(counts.items())]

    def reload_records(self) -> None:
        records = self.repository.shipment_records(
            search=self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
            company=self.current_filter_value('company', tr('all_feminine')),
            client=self.current_filter_value('client', tr('all_plural')),
            status=self.current_filter_value('status', tr('all_plural')),
        )
        selected_docs = set(self.docs_filter.selected_keys()) if hasattr(self, 'docs_filter') and self.docs_filter else set()
        if selected_docs:
            docs_mode = self.current_filter_value('docs_mode', 'tous')
            if docs_mode in ('avec', 'sans'):
                filtered = []
                for row in records:
                    doc_state = {
                        'shipment': int(row.get('shipment_attachment_count') or 0) > 0,
                        'customs': int(row.get('customs_record_count') or 0) > 0,
                        'liquidation': int(row.get('liquidation_count') or 0) > 0,
                        'invoice': int(row.get('invoice_count') or 0) > 0,
                        'payments': int(row.get('payment_record_count') or 0) > 0,
                    }
                    if docs_mode == 'sans':
                        if any(doc_state.get(key, False) for key in selected_docs):
                            continue
                    else:
                        if not all(doc_state.get(key, False) for key in selected_docs):
                            continue
                    filtered.append(row)
                records = filtered
        self.apply_records(records)

    def export_situation_excel(self) -> None:
        from app.exporters import export_shipments_situation_report

        title = tr('btn_shipments_situation_export')
        report_rows = self.repository.shipment_situation_rows([int(record['id']) for record in self.visible_records()])
        if not report_rows:
            show_warning(self, title, tr('summary_rows', count=0))
            return

        selected_doc_keys = set(self.docs_filter.selected_keys()) if hasattr(self, 'docs_filter') and self.docs_filter else set()
        doc_labels = [label for key, label in self._document_filter_items() if key in selected_doc_keys]
        docs_mode = self.current_filter_label('docs_mode', tr('all_plural'))
        docs_label = docs_mode
        if doc_labels:
            docs_label = f"{docs_mode} - {', '.join(doc_labels)}"

        metadata = {
            'title': tr('ship_situation_title'),
            'subtitle': tr('ship_situation_subtitle'),
            'company': self.current_filter_value('company', tr('all_feminine')),
            'client': self.current_filter_value('client', tr('all_plural')),
            'status': self.current_filter_value('status', tr('all_plural')),
            'documents': docs_label,
        }

        write = partial(export_shipments_situation_report, report_rows, metadata=metadata)
        self._save_excel(title, self.suggest_export_filename('Situation expéditions'), write)

    def export_dossier_status_excel(self) -> None:
        from app.client_account import days_since
        from app.excel_report import Column
        from app.exporters import export_table_to_excel

        title, rows = tr('btn_shipments_status_export'), self.visible_records()
        if not rows:
            show_warning(self, title, tr('summary_rows', count=0))
            return

        yes_value = tr('value_yes', 'Oui')
        no_value = tr('value_no', 'Non')
        complete_value = tr('ship_status_complete', 'Complet')
        incomplete_value = tr('ship_status_incomplete', 'Incomplet')
        columns = [
            Column(tr('col_export_no', 'Expédition'), 'code'),
            Column(tr('col_date', 'Date'), 'date'),
            Column(tr('col_company', 'Société')),
            Column(tr('col_client', 'Client')),
            Column(tr('col_trailer', 'Remorque'), 'code'),
            Column(tr('col_status', 'Statut expédition'), 'status'),
            Column(tr('ship_status_file_state', 'État dossier'), 'status'),
            Column(tr('ship_status_liquidation', 'Liquidation'), 'status'),
            Column(tr('ship_status_customs_invoice', 'Facture douane'), 'status'),
            Column(tr('ship_status_invoice_client', 'Facture client'), 'status'),
            Column(tr('ship_status_payment', 'Ordre de virement'), 'status'),
            Column(tr('ship_status_days'), 'int', optional=True),
        ]

        data = []

        for record in rows:
            has_liquidation = int(record.get('liquidation_count') or 0) > 0
            has_customs = int(record.get('customs_record_count') or 0) > 0
            has_invoice = int(record.get('invoice_count') or 0) > 0
            has_payment = int(record.get('payment_record_count') or 0) > 0
            file_status = complete_value if all((has_liquidation, has_customs, has_invoice, has_payment)) else incomplete_value
            data.append([
                record.get('export_no', ''),
                record.get('date', ''),
                record.get('company', ''),
                record.get('client', ''),
                record.get('trailer_no', ''),
                record.get('status', ''),
                file_status,
                yes_value if has_liquidation else no_value,
                yes_value if has_customs else no_value,
                yes_value if has_invoice else no_value,
                yes_value if has_payment else no_value,
                None if file_status == complete_value else days_since(record.get('date')),
            ])

        complete = sum(line[6] == complete_value for line in data)
        self._save_excel(title, self.suggest_export_filename('État dossiers expéditions'), partial(
            export_table_to_excel, data, columns, **self.excel_presentation(title),
            figures=[(complete_value, str(complete)), (incomplete_value, str(len(data) - complete))],
        ))

    def _open_context_menu(self, pos) -> None:
        index = self.table.indexAt(pos)
        if index.isValid():
            self.table.selectRow(index.row())
        record = self.selected_record()
        menu = QMenu(self)

        if hasattr(self, 'edit_record'):
            edit_action = QAction(tr('btn_edit'), menu)
            edit_action.triggered.connect(lambda checked=False: self.edit_record())
            edit_action.setEnabled(bool(record))
            menu.addAction(edit_action)

        if hasattr(self, 'receive_record'):
            receive_action = QAction(tr('btn_reception'), menu)
            receive_action.triggered.connect(lambda checked=False: self.receive_record())
            receive_action.setEnabled(bool(record))
            menu.addAction(receive_action)

        if hasattr(self, 'deactivate_record'):
            delete_action = QAction(tr('btn_delete'), menu)
            delete_action.triggered.connect(lambda checked=False: self.deactivate_record())
            delete_action.setEnabled(bool(record))
            menu.addAction(delete_action)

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

    def _selected_id(self) -> int | None:
        record = self.selected_record()
        if not record:
            return None
        try:
            return int(record.get('id'))
        except Exception:
            return None

    def _refresh_dashboard(self) -> None:
        """Shipment writes affect dashboard counters, so refresh them immediately."""
        try:
            window = self.window()
            page_map = getattr(window, '_page_map', {}) or {}
            dashboard = page_map.get('dashboard')
            if dashboard is not None and hasattr(dashboard, 'refresh'):
                dashboard.refresh()
        except Exception:
            pass

    def create_record(self) -> None:
        dlg = ShipmentFormDialog(self.repository, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            self._refresh_dashboard()
            show_info(self, tr('nav_shipments'), tr('msg_new_shipment_saved'))

    def edit_record(self) -> None:
        sid = self._selected_id()
        if not sid:
            show_warning(self, tr('msg_selection'), tr('msg_select_shipment_edit'))
            return
        dlg = ShipmentFormDialog(self.repository, shipment_id=sid, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            self._refresh_dashboard()
            show_info(self, tr('nav_shipments'), tr('msg_shipment_updated'))

    def receive_record(self) -> None:
        sid = self._selected_id()
        if not sid:
            show_warning(self, tr('msg_selection'), tr('msg_select_shipment'))
            return
        dlg = ReceiveShipmentDialog(self.repository, sid, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            self._refresh_dashboard()
            show_info(self, tr('btn_reception'), tr('msg_receive_saved'))

    def deactivate_record(self) -> None:
        sid = self._selected_id()
        if not sid:
            show_warning(self, tr('msg_selection'), tr('msg_select_shipment'))
            return
        reply = QMessageBox.question(
            self,
            tr('msg_confirmation'),
            tr('msg_confirm_delete_shipment'),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        if not self._try_delete(self.repository.deactivate_shipment, sid):
            return
        self.refresh()
        self._refresh_dashboard()
        show_info(self, tr('nav_shipments'), tr('msg_shipment_deleted'))
