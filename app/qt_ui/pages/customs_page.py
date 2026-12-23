from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ..compat import show_info, show_warning
from ..dialogs.ops_dialogs import CustomsFormDialog
from ..services.repositories import money, money_totals
from ..i18n import tr
from .data_page import DataPage


class TransitPage(DataPage):
    page_title = 'Dédouanement'
    page_title_key = 'page_customs_title'
    page_description = 'Dossiers de dédouanement et pièces jointes.'
    page_description_key = 'page_customs_desc'
    repository_search = True
    attachment_entity_type = 'customs_clearance'
    search_placeholder = 'Rechercher par facture, client, fournisseur ou remorque...'
    search_placeholder_key = 'page_customs_search'
    columns = [
        {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 104},
        {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 165},
        {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'width': 180},
        {'key': 'trailer_no', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 112},
        {'key': 'supplier', 'title': 'Fournisseur', 'title_key': 'col_supplier', 'width': 130},
        {'key': 'invoice_no', 'title': 'Facture', 'title_key': 'col_invoice', 'width': 150},
        {'key': 'invoice_date', 'title': 'Date facture', 'title_key': 'col_invoice_date', 'width': 110},
        {'key': 'amount', 'title': 'Montant', 'title_key': 'col_amount', 'align': 'right', 'format': money, 'width': 105},
        {'key': 'notes', 'title': 'Notes', 'title_key': 'lbl_notes', 'least': 140, 'stretch': True},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.company_combo = self.add_combo_filter('Société', 'company', repository.company_options(), label_key='filter_company')
        self.client_combo = self.add_combo_filter('Client', 'client', self.repository.client_options, label_key='filter_client')
        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        self.finalize_action_bar()
        self.refresh()

    def summary_metrics(self, records):
        return [(tr('metric_total_amount'), money_totals(records, 'amount'))]

    def reload_records(self):
        self.apply_records(self.repository.customs_records(
            self.search_edit.text() if hasattr(self.search_edit,'text') else '',
            self.current_filter_value('company', tr('all_feminine')),
            self.current_filter_value('client', tr('all_plural')),
        ))

    def _selected_id(self):
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def create_record(self):
        dlg = CustomsFormDialog(self.repository, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            show_info(self, tr('nav_customs'), tr('msg_customs_saved'))

    def edit_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_row'))
            return
        dlg = CustomsFormDialog(self.repository, rid, self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            show_info(self, tr('nav_customs'), tr('msg_customs_updated'))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_row'))
            return
        if QMessageBox.question(self,tr('msg_confirmation'),tr('msg_confirm_delete_customs')) != QMessageBox.Yes:
            return
        if not self._try_delete(self.repository.deactivate_customs, rid):
            return
        self.refresh()
        show_info(self, tr('nav_customs'), tr('msg_customs_deleted'))
