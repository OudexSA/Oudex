from __future__ import annotations

from ..compat import show_info, show_warning
from ..dialogs.ops_dialogs import CarrierDebtFormDialog
from ..services.repositories import money, money_totals
from ..i18n import tr
from .data_page import DataPage


class ClientDebtsPage(DataPage):
    page_title = 'Dettes clients'
    page_title_key = 'page_client_debts_title'
    page_description = 'Suivi du net liquidation, de la facturation et des règlements ventilés par expédition.'
    search_placeholder = 'Rechercher par client, expédition, remorque ou facture...'
    search_placeholder_key = 'page_client_debts_search'
    repository_search = True
    columns = [
        {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 185},
        {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'width': 285},
        {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 110},
        {'key': 'export_no', 'title': 'Expédition', 'title_key': 'col_export_no', 'width': 130},
        {'key': 'remorque', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 130},
        {'key': 'currency', 'title': 'Devise', 'title_key': 'lbl_currency', 'width': 80},
        {'key': 'net_liquidation', 'title': 'Net à facturer', 'title_key': 'col_net_invoice', 'align': 'right', 'format': money, 'width': 130},
        {'key': 'invoice_no', 'title': 'Facture', 'title_key': 'col_invoice', 'width': 170},
        {'key': 'invoice_total', 'title': 'Facturé', 'title_key': 'col_invoice_total', 'align': 'right', 'format': money, 'width': 120},
        {'key': 'paid', 'title': 'Payé', 'title_key': 'col_paid', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'due', 'title': 'Reste', 'title_key': 'col_remaining', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'statut', 'title': 'Statut', 'title_key': 'col_status', 'width': 180},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.company_combo = self.add_combo_filter('Société', 'company', repository.company_options(), label_key='filter_company')
        self.client_combo = self.add_combo_filter('Client', 'client', self.party_items, label_key='filter_client')
        self.refresh()

    def summary_metrics(self, records):
        return [
            (tr('col_net_invoice'), money_totals(records, 'net_liquidation')),
            (tr('col_paid'), money_totals(records, 'paid')),
            (tr('col_remaining'), money_totals(records, 'due')),
        ]

    def reload_records(self):
        self.apply_records(self.repository.debt_records(
            self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
            self.current_filter_value('company', tr('all_feminine')),
            self.current_filter_value('client', tr('all_plural')),
            'all',
        ))


class CarrierDebtsPage(DataPage):
    page_title = 'Dettes transporteurs'
    page_title_key = 'page_carrier_debts_title'
    page_description = 'Avances, frais route, frais transfert et reste à payer par expédition.'
    search_placeholder = 'Rechercher par transporteur, chauffeur, remorque ou expédition...'
    search_placeholder_key = 'page_carrier_debts_search'
    repository_search = True
    columns = [
        {'key': 'shipment_date', 'title': 'Date', 'title_key': 'col_date', 'width': 110},
        {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 185},
        {'key': 'export_no', 'title': 'Expédition', 'title_key': 'col_export_no', 'width': 130},
        {'key': 'driver_name', 'title': 'Chauffeur', 'title_key': 'col_driver', 'width': 170},
        {'key': 'trailer_no', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 140},
        {'key': 'currency', 'title': 'Devise', 'title_key': 'lbl_currency', 'width': 80},
        {'key': 'transport_cost', 'title': 'Coût transport', 'title_key': 'col_transport_cost', 'align': 'right', 'format': money, 'width': 130},
        {'key': 'advances_total', 'title': 'Avances', 'title_key': 'col_advances', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'route_fee_total', 'title': 'Frais route', 'title_key': 'col_route_fees', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'transfer_fee_total', 'title': 'Frais transfert', 'title_key': 'col_transfer_fees', 'align': 'right', 'format': money, 'width': 130},
        {'key': 'reste', 'title': 'Reste', 'title_key': 'col_remaining', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'statut', 'title': 'Statut', 'title_key': 'col_status', 'width': 120},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.company_combo = self.add_combo_filter('Société', 'company', repository.company_options(), label_key='filter_company')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        self.finalize_action_bar()
        self.refresh()

    def summary_metrics(self, records):
        return [
            (tr('col_transport_cost'), money_totals(records, 'transport_cost')),
            (tr('col_advances'), money_totals(records, 'advances_total')),
            (tr('col_remaining'), money_totals(records, 'reste')),
        ]

    def reload_records(self):
        self.apply_records(self.repository.carrier_debt_records(
            self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
            self.current_filter_value('company', tr('all_feminine')),
        ))

    def edit_record(self):
        rec = self.selected_record()
        if not rec:
            show_warning(self, tr('msg_selection'), tr('msg_select_row'))
            return
        dlg = CarrierDebtFormDialog(self.repository, int(rec['shipment_id']), self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            show_info(self, tr('nav_carrier_debts'), tr('msg_saved'))
