"""The season seen by the partner: what they received, sold, have to pay and to collect, the customs and the movements."""
from __future__ import annotations

from functools import partial
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QMessageBox

from app.logger import log_exception
from app.partner_view import COMPANY, CUSTOMS, RECEIPT, REFUND, STATEMENTS, WINDOWS, Season, partner_movements, partner_season, write_partner_statement

from ..compat import open_local_path, show_error, show_info, show_warning, wait_cursor
from ..dialogs.partner_operation_dialog import PartnerOperationDialog
from ..dialogs.payment_form_dialog import PaymentFormDialog
from ..i18n import tr
from ..services.repositories import _is_all_token, money, money_totals, today_ymd
from .base_page import BasePage
from .data_page import DataPage
from .partners_page import _TabbedPage


def _price(value: Any) -> str:
    return f'{value:.3f}' if value else ''


def _money(key: str, title: str, title_key: str, width: int = 130) -> dict:
    return {'key': key, 'title': title, 'title_key': title_key, 'align': 'right', 'format': money, 'width': width}


COLUMNS = {
    'company': {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 210},
    'client': {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'width': 230},
    'partner': {'key': 'partner', 'title': 'Partenaire', 'title_key': 'lbl_partner', 'width': 200},
    'currency': {'key': 'currency', 'title': 'Devise', 'title_key': 'lbl_currency', 'width': 80},
    'date': {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 110},
    'trailer_no': {'key': 'trailer_no', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 130},
    'export_no': {'key': 'export_no', 'title': 'Expédition', 'title_key': 'col_export_no', 'width': 130},
    'invoice_no': {'key': 'invoice_no', 'title': 'Facture', 'title_key': 'col_invoice', 'width': 170},
    'statut': {'key': 'statut', 'title': 'Statut', 'title_key': 'col_status', 'width': 150},
    'bank_ref': {'key': 'bank_ref', 'title': 'Réf. bancaire', 'title_key': 'lbl_bank_ref', 'width': 170},
    'notes': {'key': 'notes', 'title': 'Notes', 'title_key': 'col_notes', 'width': 200},
    'trailers': {'key': 'trailers', 'title': 'Remorques', 'title_key': 'pv_trailers', 'align': 'right', 'width': 100},
    'to_liquidate': {'key': 'to_liquidate', 'title': 'À liquider', 'title_key': 'pv_to_liquidate', 'align': 'right', 'width': 100},
    'days': {'key': 'days', 'title': 'Jours', 'title_key': 'pv_days', 'align': 'right', 'width': 80},
    'avg_price': {'key': 'avg_price', 'title': 'Prix moyen / kg', 'title_key': 'pv_avg_price', 'align': 'right', 'format': _price, 'width': 120},
    'net_weight': _money('net_weight', 'Poids net', 'col_net_weight', 120),
    'gross_sales': _money('gross_sales', 'Ventes', 'pv_sales'),
    'commission_amount': _money('commission_amount', 'Commission', 'col_commission', 110),
    'customs_amount': _money('customs_amount', 'Douane', 'col_customs_short', 110),
    'deductions': _money('deductions', 'Autres frais', 'pv_deductions', 110),
    'net_amount': _money('net_amount', 'Net pour la société', 'pv_net', 140),
    'paid': _money('paid', 'Payé', 'col_paid'),
    'due': _money('due', 'Reste', 'col_remaining'),
    'client_paid': _money('client_paid', 'Encaissé', 'pv_client_paid'),
    'client_due': _money('client_due', 'Reste à encaisser', 'pv_client_due'),
    'advance_left': _money('advance_left', 'Reçu non affecté', 'pv_advance_left', 150),
    'balance': _money('balance', 'Solde', 'pv_balance', 140),
    'client_back': _money('client_back', 'À rendre', 'pv_client_back'),
    'gap': _money('gap', 'Écart', 'pv_gap', 100),
    'customs_client': _money('customs_client', 'Douane payée par le client', 'pv_customs_client', 170),
    'customs_partner': _money('customs_partner', 'Douane payée par le partenaire', 'pv_customs_partner', 170),
    'money_in': _money('money_in', 'Reçu', 'pv_money_in'),
    'money_out': _money('money_out', 'Versé', 'pv_money_out'),
    'client_status': {'key': 'client_status', 'title': 'Encaissement', 'title_key': 'pv_client_status', 'width': 150},
    'movement': {'key': 'movement', 'title': 'Opération', 'title_key': 'pv_operation', 'width': 220},
}
# window -> (columns of the totals, columns of the trailers, figures above the table)
LAYOUT = {
    'received': (('company', 'trailers', 'to_liquidate', 'net_weight', 'gross_sales', 'net_amount', 'currency', 'partner'),
                 ('date', 'company', 'trailer_no', 'export_no', 'client', 'net_weight', 'gross_sales', 'net_amount', 'currency', 'statut', 'partner'), ('gross_sales', 'net_amount')),
    'sold': (('client', 'trailers', 'net_weight', 'avg_price', 'gross_sales', 'commission_amount', 'customs_amount', 'deductions', 'net_amount', 'currency', 'partner'),
             ('date', 'client', 'trailer_no', 'company', 'net_weight', 'gross_sales', 'commission_amount', 'customs_amount', 'deductions', 'net_amount', 'currency', 'client_status', 'partner'),
             ('gross_sales', 'commission_amount', 'net_amount')),
    'to_pay': (('company', 'trailers', 'net_amount', 'paid', 'due', 'advance_left', 'balance', 'days', 'currency', 'partner'),
               ('date', 'company', 'trailer_no', 'invoice_no', 'net_amount', 'paid', 'due', 'days', 'currency', 'statut', 'partner'), ('net_amount', 'paid', 'due')),
    'to_collect': (('client', 'trailers', 'gross_sales', 'client_paid', 'customs_client', 'client_due', 'client_back', 'advance_left', 'balance', 'days', 'currency', 'partner'),
                   ('date', 'client', 'trailer_no', 'company', 'gross_sales', 'client_paid', 'customs_client', 'client_due', 'client_back', 'days', 'currency', 'client_status', 'partner'),
                   ('client_paid', 'client_due', 'client_back')),
    'customs': (('client', 'trailers', 'customs_amount', 'customs_partner', 'customs_client', 'client_back', 'currency', 'partner'),
                ('date', 'client', 'trailer_no', 'company', 'customs_amount', 'customs_partner', 'customs_client', 'client_back', 'currency', 'client_status', 'partner'),
                ('customs_amount', 'customs_partner', 'customs_client')),
}


class _PartnerList(DataPage):
    def __init__(self, repository, title_key: str, parent=None):
        self.page_title_key = title_key
        super().__init__(repository, parent)
        self.add_combo_filter('Partenaire', 'partner', self._partners, label_key='filter_partner')
        self.add_combo_filter('Société', 'company', repository.company_options(), label_key='filter_company')
        self.add_combo_filter('Client', 'client', self._clients, label_key='filter_client')

    def _partners(self) -> list[str]:
        return [tr('all_plural'), *self.repository.partner_names()]

    def _clients(self) -> list[str]:
        return [tr('all_plural'), *self.repository.client_names()]

    def _choice(self, key: str) -> str:
        value = self.current_filter_value(key, '')
        return '' if _is_all_token(value) else value

    def _refresh_window(self) -> None:
        """The other tabs show the same money."""
        page = self.parent()
        while page is not None and not isinstance(page, PartnerViewPage):
            page = page.parent()
        (page or self).refresh()

    def record_operation(self, kind: str) -> None:
        record = self.selected_record() or {}
        dialog = PartnerOperationDialog(self.repository, kind, sale=record if 'client_due' in record else None, parent=self)
        if self._exec_form_dialog(dialog):
            self._refresh_window()
            show_info(self, tr('pv_operation'), tr('msg_record_added'))

    def _add_operation(self, kind: str, primary: bool = False) -> None:
        self.add_action_button(kind, partial(self.record_operation, kind), primary=primary, text_key=f'pv_kind_{kind.lower()}')


class PartnerWindowPage(_PartnerList):
    """One window, as totals by company or client, or trailer by trailer."""

    def __init__(self, repository, window: str, detail: bool, parent=None):
        self.window_name, self.detail = window, detail
        totals, trailers, self.figures = LAYOUT[window]
        self.columns = [COLUMNS[key] for key in (trailers if detail else totals)]
        if not detail:
            self.default_sort_key, self.default_sort_order = {'to_pay': 'due', 'to_collect': 'client_due'}.get(window, 'gross_sales'), Qt.DescendingOrder
        super().__init__(repository, 'pv_detail' if detail else f'pv_by_{WINDOWS[window]}', parent)
        for position, kind in enumerate({'to_pay': (COMPANY,), 'to_collect': (RECEIPT, REFUND), 'customs': (CUSTOMS, REFUND)}.get(window, ())):
            self._add_operation(kind, primary=not position)
        if window == 'to_collect' and detail:
            self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
            self.add_action_button('Marquer encaissé', self.mark_received, text_key='btn_mark_received')
        self.add_action_button('État (PDF)', self.export_statement, text_key='btn_partner_statement')
        self.add_action_button('Rapport complet', self.export_report, text_key='btn_partner_report')
        self.finalize_action_bar()
        self.refresh()

    def _season(self) -> Season:
        return partner_season(self.repository).only(self._choice('partner'), self._choice('company'), self._choice('client'))

    def reload_records(self):
        season = self._season()
        self.apply_records(season.rows(self.window_name) if self.detail else season.groups(self.window_name))

    def summary_metrics(self, records):
        found = [(tr(COLUMNS[key]['title_key']), money_totals(records, key)) for key in self.figures]
        return [*found, (tr('pv_balance'), money_totals(records, 'balance'))] if self.window_name in ('to_pay', 'to_collect') and not self.detail else found

    def _filters(self) -> list[tuple[str, str]]:
        return [(label, value) for label, value in (('Société', self._choice('company')), ('Client', self._choice('client'))) if value]

    def mark_received(self) -> None:
        rows = [row for row in self.selected_records() if row['client_due'] > 0]
        title = tr('btn_mark_received')
        if not rows:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        question = tr('msg_mark_received', count=len(rows), amount=money_totals(rows, 'client_due'))
        if QMessageBox.question(self, title, question) != QMessageBox.Yes:
            return
        with self.repository.db.transaction():
            for row in rows:
                self.repository.save_partner_operation({
                    'kind': RECEIPT,
                    'partner_name': row['partner'], 'client_name': row['client'], 'liquidation_id': row['liquidation_id'], 'date': today_ymd(),
                    'amount': row['client_due'], 'currency_code': row['currency']})
        self._refresh_window()
        show_info(self, title, tr('msg_record_added'))

    def export_statement(self) -> None:
        season, title = self._season(), tr('btn_partner_statement')
        if not season.groups(self.window_name):
            show_warning(self, title, tr('summary_rows', count=0))
            return
        name = self._clean_export_filename_part(' '.join(('État', STATEMENTS[self.window_name][0], *(value for _label, value in self._filters()))))
        path = self._ask_export_file(title, f'{name}.pdf', 'PDF (*.pdf)')
        if not path:
            return
        try:
            with wait_cursor():
                path = write_partner_statement(self.repository, season, self.window_name, path, self._filters())
        except Exception as exc:
            log_exception('Partner statement failed', exc)
            show_error(self, title, tr('msg_export_failed', error=exc))
        else:
            open_local_path(path)
            show_info(self, title, tr('msg_file_created', path=path))

    def export_report(self) -> None:
        from app.exporters import export_partner_report

        season, title = self._season(), tr('btn_partner_report')
        if not season.trailers:
            show_warning(self, title, tr('summary_rows', count=0))
            return
        self._save_excel(title, self.suggest_export_filename('Rapport partenaire'), partial(
            export_partner_report, season, metadata={key: self._choice(key) for key in ('partner', 'company', 'client')}))


class PartnerMovementsPage(_PartnerList):
    """Every movement of money of the partner. The transfers to the companies are their payments."""
    columns = [COLUMNS[key] for key in ('date', 'movement', 'client', 'company', 'trailer_no', 'money_in', 'money_out', 'customs_client', 'currency', 'bank_ref', 'notes', 'partner')]

    def __init__(self, repository, parent=None):
        super().__init__(repository, 'pv_tab_movements', parent)
        for position, kind in enumerate((RECEIPT, COMPANY, REFUND, CUSTOMS)):
            self._add_operation(kind, primary=not position)
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        danger = self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        danger.setObjectName('DangerBtn')
        self.finalize_action_bar()
        self.refresh()

    def reload_records(self):
        chosen = {key: self._choice(key) for key in ('partner', 'company', 'client')}
        self.apply_records([{'movement': tr(f"pv_kind_{row['kind'].lower()}"), '_kind': row.pop('kind'), '_settled': row.pop('settled'), **row} for row in partner_movements(self.repository)
                            if all(value in ('', row[key]) for key, value in chosen.items())])

    def summary_metrics(self, records):
        return [(tr(COLUMNS[key]['title_key']), money_totals(records, key)) for key in ('money_in', 'money_out', 'customs_client')]

    def edit_record(self) -> None:
        record = self.selected_record()
        if not record:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        dialog = PaymentFormDialog(self.repository, record['payment_id'], self) if record['payment_id'] else PartnerOperationDialog(
            self.repository, record={**record, 'id': record['operation_id'], 'kind': record['_kind'], 'settled': record['_settled']}, parent=self)
        if self._exec_form_dialog(dialog):
            self._refresh_window()
            show_info(self, tr('pv_operation'), tr('msg_record_updated'))

    def deactivate_record(self) -> None:
        record = self.selected_record()
        if not record:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        payment = record['payment_id']
        question = tr('msg_confirm_delete_payment' if payment else 'msg_delete_record_confirm')
        if QMessageBox.question(self, tr('msg_confirmation'), question) == QMessageBox.Yes and self._try_delete(
                self.repository.deactivate_payment if payment else self.repository.deactivate_partner_operation, payment or record['operation_id']):
            self._refresh_window()
            show_info(self, tr('pv_operation'), tr('msg_record_disabled'))


class PartnerWindowTabs(_TabbedPage):
    """The totals and the trailers of one window. A double click on a total opens its trailers."""
    tabs_name = 'ReferenceInnerTabs'

    def __init__(self, repository, window: str, parent=None):
        self.window_name = window
        super().__init__(repository, parent)
        self.root_layout.setContentsMargins(0, 8, 0, 0)

    def _create_pages(self) -> list[BasePage]:
        self.totals, self.trailers = (PartnerWindowPage(self.repository, self.window_name, detail) for detail in (False, True))
        self.totals.table.doubleClicked.disconnect(self.totals.open_details)
        self.totals.table.doubleClicked.connect(self._open_trailers)
        return [self.totals, self.trailers]

    def _open_trailers(self) -> None:
        record, by = self.totals.selected_record(), WINDOWS[self.window_name]
        if not record or not record[by]:
            return
        for key in ('partner', 'company', 'client'):
            self.trailers.filter_widgets[key]._value = record[by] if key == by else self.totals._choice(key)
            self.trailers.filter_widgets[key]._refresh_text()
        self.trailers.reload_records()
        self.tabs.setCurrentWidget(self.trailers)

    def _tab_titles(self) -> list[str]:
        return [page.translated_page_title() for page in self.pages]


class PartnerViewPage(_TabbedPage):
    page_title = 'Vue partenaire'
    page_title_key = 'nav_partner_view'
    page_description = 'La saison vue par le partenaire : reçu, vendu, à payer aux sociétés et à encaisser des clients.'
    tabs_name = 'ReferenceOuterTabs'

    def _create_pages(self) -> list[BasePage]:
        self.windows = {window: PartnerWindowTabs(self.repository, window) for window in WINDOWS}
        self.movements = PartnerMovementsPage(self.repository)
        return [*self.windows.values(), self.movements]

    def _tab_titles(self) -> list[str]:
        return [*(tr(f'pv_tab_{window}') for window in WINDOWS), tr('pv_tab_movements')]
