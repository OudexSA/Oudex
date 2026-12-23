from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from app.invoice_template_export import export_invoice_excel, export_invoice_filename, export_invoice_pdf

from ..compat import show_error, show_info, show_warning, wait_cursor
from ..dialogs.invoice_form_dialog import InvoiceFormDialog
from ..services.repositories import money, money_totals
from ..i18n import tr
from .data_page import DataPage


class InvoicesPage(DataPage):
    page_title = 'Factures clients'
    page_title_key = 'page_invoices_title'
    page_description = 'Factures, lignes de vente et PDF de facture liés au cycle export.'
    page_description_key = 'page_invoices_desc'
    repository_search = True
    attachment_entity_type = 'invoice'
    default_sort_key = 'invoice_no'
    search_placeholder = 'Rechercher par numéro de facture, client ou société...'
    search_placeholder_key = 'page_invoices_search'
    columns = [
        {'key': 'invoice_no', 'title': 'Facture', 'title_key': 'col_invoice', 'width': 190},
        {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 104},
        {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 165},
        {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'width': 220},
        {'key': 'remorque', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 115},
        {'key': 'currency', 'title': 'Devise', 'title_key': 'lbl_currency', 'width': 75},
        {'key': 'total_ht', 'title': 'HT', 'title_key': 'col_total_ht', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'total_ttc', 'title': 'TTC', 'title_key': 'col_total_ttc', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'status', 'title': 'Statut', 'title_key': 'col_status', 'stretch': True},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.company_combo = self.add_combo_filter('Société', 'company', self.repository.company_options(), label_key='filter_company')
        self.client_combo = self.add_combo_filter('Client', 'client', self.party_items, label_key='filter_client')
        self.status_combo = self.add_combo_filter('Statut', 'status', self.repository.invoice_status_options, label_key='filter_status')
        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        self.add_action_button(tr('btn_invoice_excel'), self.export_excel, text_key='btn_invoice_excel')
        self.add_action_button(tr('btn_invoice_pdf'), self.export_pdf, text_key='btn_invoice_pdf')
        self.finalize_action_bar()
        self.refresh()

    def summary_metrics(self, records):
        return [
            (tr('metric_total_ht'), money_totals(records, 'total_ht')),
            (tr('metric_total_ttc'), money_totals(records, 'total_ttc')),
        ]

    def reload_records(self) -> None:
        self.apply_records(self.repository.invoice_records(
            search=self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
            company=self.current_filter_value('company', tr('all_feminine')),
            client=self.current_filter_value('client', tr('all_plural')),
            status=self.current_filter_value('status', tr('all_plural')),
        ))

    def _selected_id(self) -> int | None:
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def create_record(self):
        dlg = InvoiceFormDialog(self.repository, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, tr('nav_invoices'), tr('msg_saved'))

    def edit_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_invoice'))
            return
        dlg = InvoiceFormDialog(self.repository, rid, self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, tr('nav_invoices'), tr('msg_saved'))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_invoice'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_confirm_delete_invoice')) != QMessageBox.Yes:
            return
        if not self._try_delete(self.repository.deactivate_invoice, rid):
            return
        self.refresh(); show_info(self, tr('nav_invoices'), tr('msg_record_disabled'))

    def export_excel(self):
        self._export(export_invoice_excel, '.xlsx', 'Excel (*.xlsx)')

    def export_pdf(self):
        self._export(export_invoice_pdf, '.pdf', 'PDF (*.pdf)')

    def _export(self, export, extension: str, file_filter: str) -> None:
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_invoice'))
            return
        title = tr('msg_export_invoice')
        suggested = export_invoice_filename(self.selected_record().get('invoice_no'), extension)
        path = self._ask_export_file(title, suggested, file_filter)
        if not path:
            return
        try:
            with wait_cursor():
                result = export(self.repository.db, rid, path)
        except Exception as exc:
            show_error(self, title, tr('msg_export_failed', error=exc))
            return
        created = tr('msg_file_created', path=result.path)
        if result.without_excel:
            show_warning(self, title, f"{created}\n{tr('msg_invoice_without_excel')}")
        else:
            show_info(self, title, created)
