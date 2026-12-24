"""The season seen by a partner who sells for several companies."""
from __future__ import annotations

import unittest
from unittest import mock

from openpyxl import load_workbook
from PySide6.QtWidgets import QMessageBox
from test_pages import PageTestCase

from app.client_account import client_accounts
from app.exporters import export_partner_report
from app.partner_view import COMPANY, CUSTOMS, RECEIPT, REFUND, STATEMENTS, TO_LIQUIDATE, WINDOWS, partner_movements, partner_season, write_partner_statement
from app.qt_ui import i18n
from app.qt_ui.dialogs.partner_operation_dialog import PartnerOperationDialog
from app.qt_ui.pages.partner_view_page import PartnerViewPage


class PartnerViewTests(PageTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.db.exec("INSERT INTO companies(name,active) VALUES('Dune Export',1)")
        self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES('Client Est',1,0,'client')")

    def send(self, number: int, amount: float = 0, company: str = 'Atlas Export', client: str = 'Client Nord', **changes) -> int:
        """A trailer sent to the partner. With an amount, they have sold it."""
        shipment = self.repo.save_shipment(self.shipment_payload(**{
            'company_name': company, 'export_no': f'{number:03}/2026', 'trailer_no': f'R-{number}', 'dest_kind': 'PARTENAIRE', 'dest_name': 'Partenaire Sud',
            'sale_mode': 'Consignation', **changes}))
        return self.sell(shipment, amount, company, client) if amount else shipment

    def sell(self, shipment: int, amount: float, company: str = 'Atlas Export', client: str = 'Client Nord') -> int:
        return self.repo.save_liquidation(self.liquidation_payload(
            shipment, amount, company_name=company, client_name=client, partner_name='Partenaire Sud', sale_mode='Consignation', commission_rate=3))

    def record(self, amount: float, sale: int | None = None, kind: str = RECEIPT, client: str = 'Client Nord', **changes) -> int:
        return self.repo.save_partner_operation({
            'kind': kind, 'partner_name': 'Partenaire Sud', 'client_name': client, 'liquidation_id': sale, 'date': '2026-01-20', 'amount': amount, 'currency_code': 'EUR', **changes})

    def season(self):
        return partner_season(self.repo)

    def trailer(self, number: int) -> dict:
        return next(row for row in self.season().trailers if row['trailer_no'] == f'R-{number}')

    def client_side(self, number: int) -> tuple:
        row = self.trailer(number)
        return row['client_paid'], row['client_due'], row['client_back'], row['client_status']

    def group(self, window: str, name: str) -> dict:
        return next(group for group in self.season().groups(window) if group[WINDOWS[window]] == name)

    # ------------------------------------------------------------------ the windows
    def test_every_company_of_the_partner_is_added_up(self) -> None:
        self.send(1, 1000)
        self.send(2, 3000, company='Dune Export', client='Client Est')
        self.send(3, date='2026-02-05')
        direct = self.repo.save_shipment(self.shipment_payload(export_no='004/2026', trailer_no='R-4'))
        self.repo.save_liquidation(self.liquidation_payload(direct, 9000))

        season = self.season()
        self.assertEqual({'R-1', 'R-2', 'R-3'}, {row['trailer_no'] for row in season.trailers}, 'a direct sale is not for the partner')
        self.assertEqual(TO_LIQUIDATE, self.trailer(3)['statut'])
        atlas = self.group('received', 'Atlas Export')
        self.assertEqual((2, 1, 1000, 970), tuple(atlas[key] for key in ('trailers', 'to_liquidate', 'gross_sales', 'net_amount')))
        self.assertEqual(1.0, atlas['avg_price'], 'the trailer that is not sold yet has no price')
        self.assertEqual({'Client Nord', 'Client Est'}, {group['client'] for group in season.groups('sold')})
        self.assertEqual({'Atlas Export': 970, 'Dune Export': 2910}, {group['company']: group['balance'] for group in season.groups('to_pay')})
        self.assertEqual({'Client Nord': 1000, 'Client Est': 3000}, {group['client']: group['balance'] for group in season.groups('to_collect')})

    def test_a_filter_keeps_only_the_money_of_its_own_side(self) -> None:
        self.send(1, 1000)
        self.send(2, 3000, company='Dune Export')
        self.record(5000)
        self.assertEqual({('Partenaire Sud', 'Client Nord', 'EUR'): 1000}, self.season().credits)
        self.assertEqual({}, self.season().only(company='Atlas Export').credits, 'an advance of a client is not for one company')
        self.assertEqual(['R-2'], [row['trailer_no'] for row in self.season().only(company='Dune Export').rows('sold')])

    # ------------------------------------------------------------------ the clients
    def test_an_amount_that_is_not_the_right_one_stays_on_its_trailer(self) -> None:
        first, second = self.send(1, 1000), self.send(2, 3000)
        self.record(400, first)
        self.record(3200, second)
        self.assertEqual((400, 600, 0, 'Partiel'), self.client_side(1))
        self.assertEqual((3200, 0, 200, 'À rendre'), self.client_side(2), 'the mistake is not hidden on another trailer')
        self.assertEqual(400, self.group('to_collect', 'Client Nord')['balance'])
        self.record(200, second, REFUND)
        self.assertEqual((3000, 0, 0, 'Encaissé'), self.client_side(2))

    def test_a_trailer_can_be_closed_in_spite_of_the_difference(self) -> None:
        sale = self.send(1, 1000)
        self.record(990, sale, settled=True)
        self.assertEqual((990, 0, 0, 'Soldé avec écart'), self.client_side(1))
        self.assertEqual(-10, self.trailer(1)['gap'])
        self.assertEqual([], self.season().rows('to_collect'))

    def test_an_advance_pays_the_oldest_sales_and_the_rest_waits(self) -> None:
        self.send(2, 3000, date='2026-02-01')
        self.send(1, 1000, date='2026-01-01')
        self.record(1500)
        self.assertEqual([(1000, 0), (500, 2500)], [self.client_side(number)[:2] for number in (1, 2)])
        self.record(4000)
        season = self.season()
        self.assertEqual([], season.rows('to_collect'))
        self.assertEqual((1500, -1500), tuple(season.groups('to_collect')[0][key] for key in ('advance_left', 'balance')))
        self.record(1500, kind=REFUND)
        self.assertEqual([], self.season().groups('to_collect'))

    def test_the_customs_paid_by_the_client_have_to_be_given_back(self) -> None:
        sale = self.send(1, 1000)
        self.record(120, sale, CUSTOMS)
        self.assertEqual((0, 880, 0, 'Partiel'), self.client_side(1), 'the client may keep them from the price')
        self.record(1000, sale)
        self.assertEqual((1000, 0, 120, 'À rendre'), self.client_side(1), 'the whole price was paid: they have to be given back')
        customs = self.group('customs', 'Client Nord')
        self.assertEqual((120, 120), (customs['customs_client'], customs['client_back']))
        self.record(120, sale, REFUND)
        self.assertEqual((880, 0, 0, 'Encaissé'), self.client_side(1))

    def test_an_operation_that_makes_no_sense_is_refused(self) -> None:
        sale = self.send(1, 1000)
        for changes in ({'amount': 0}, {'client_name': ''}, {'kind': CUSTOMS, 'liquidation_id': None}, {'client_name': 'Client Est'}, {'kind': 'AUTRE'}):
            with self.assertRaises(ValueError, msg=changes):
                self.repo.save_partner_operation({
                    'kind': RECEIPT, 'partner_name': 'Partenaire Sud', 'client_name': 'Client Nord', 'liquidation_id': sale, 'amount': 10, 'currency_code': 'EUR', **changes})
        self.assertEqual([], partner_movements(self.repo))

    def test_the_money_of_a_deleted_sale_becomes_an_advance(self) -> None:
        sale = self.send(1, 1000)
        self.record(300, sale)
        self.db.exec('UPDATE partner_liquidations SET active=0 WHERE id=?', (sale,))
        self.assertEqual({('Partenaire Sud', 'Client Nord', 'EUR'): 300}, self.season().credits)

    # ------------------------------------------------------------------ the companies
    def pay(self, amount: float, number: int | None = None) -> int:
        return self.repo.pay_company_as_partner({
            'partner_name': 'Partenaire Sud', 'company_name': 'Atlas Export', 'date': '2026-01-25', 'amount': amount, 'currency_code': 'EUR'},
            self.trailer(number) if number else None)

    def test_a_transfer_to_a_company_is_a_payment_of_that_company(self) -> None:
        self.send(1, 1000)
        self.pay(500, 1)
        self.assertEqual((500, 470), (self.trailer(1)['paid'], self.trailer(1)['due']))
        self.assertEqual(470, client_accounts(self.repo)[0].balance, 'the company sees the same figure')
        self.pay(600, 1)
        self.assertEqual((970, 0), (self.trailer(1)['paid'], self.trailer(1)['due']))
        self.assertEqual({('Partenaire Sud', 'Atlas Export', 'EUR'): 130}, self.season().advances, 'what is too much is an advance')
        self.assertEqual(1100, sum(row['money_out'] for row in partner_movements(self.repo)))

    def test_an_advance_lowers_what_the_partner_has_to_pay(self) -> None:
        self.send(1, 1000)
        self.pay(400)
        company = self.group('to_pay', 'Atlas Export')
        self.assertEqual((970, 400, 570), (company['due'], company['advance_left'], company['balance']))

    # ------------------------------------------------------------------ the screens
    def test_the_page_follows_its_filters_and_the_language(self) -> None:
        self.send(1, 1000)
        self.send(2, 3000, company='Dune Export')
        page = self.open(PartnerViewPage)
        window = page.windows['to_pay']
        self.assertEqual({'Dune Export', 'Atlas Export'}, set(self.column(window.totals, 'company')))
        row = self.column(window.totals, 'company').index('Dune Export')
        window.totals.table.selectRow(row)
        window._open_trailers()
        self.assertIs(window.trailers, window.tabs.currentWidget())
        self.assertEqual(['R-2'], self.column(window.trailers, 'trailer_no'))
        for language in ('en', 'es', 'ar'):
            i18n.set_lang(language)
            for tabs in (page.tabs, window.tabs):
                self.assertEqual([], [title for title in map(tabs.tabText, range(tabs.count())) if title.startswith('pv_')], language)
            self.assertEqual(1, window.trailers.proxy.rowCount(), 'the choice is kept')

    def test_a_receipt_is_seen_in_every_window(self) -> None:
        self.send(1, 1000)
        self.send(2, 3000)
        page = self.open(PartnerViewPage)
        window = page.windows['to_collect'].trailers
        window.table.selectAll()
        with mock.patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
            window.mark_received()
        self.assertEqual([0, 2, 2], [len(self.column(page_, 'client')) for page_ in (window, page.windows['sold'].trailers, page.movements)])
        self.assertEqual({'Encaissé'}, {row['client_status'] for row in self.season().trailers})

    def test_the_form_starts_from_what_is_left(self) -> None:
        self.send(1, 1000)
        for kind, amount in ((RECEIPT, 1000), (COMPANY, 970), (REFUND, 0)):
            form = PartnerOperationDialog(self.repo, kind, sale=self.trailer(1))
            self.addCleanup(form.deleteLater)
            self.assertEqual(amount, form.amount.value(), kind)
        form = PartnerOperationDialog(self.repo, COMPANY, sale=self.trailer(1))
        self.addCleanup(form.deleteLater)
        form.amount.setValue(1000)
        self.assertIn('30', form.gap.text())
        form.accept()
        self.assertEqual((0, 30), (self.trailer(1)['due'], sum(self.season().advances.values())))

        operation = self.record(400, self.trailer(1)['liquidation_id'], bank_ref='VIR 7')
        row = next(row for row in partner_movements(self.repo) if row['operation_id'] == operation)
        form = PartnerOperationDialog(self.repo, record={**row, 'id': operation})
        self.addCleanup(form.deleteLater)
        self.assertEqual((400, 'VIR 7', '2026-01-20'), (form.amount.value(), form.bank_ref.text(), form.date.date().toString('yyyy-MM-dd')))
        form.amount.setValue(450)
        form.accept()
        self.assertEqual((450, 550), self.client_side(1)[:2], 'the operation is changed, not added')

    # ------------------------------------------------------------------ the files
    def test_the_files_have_the_figures_of_the_page(self) -> None:
        sale = self.send(1, 1000)
        self.send(2, 3000, company='Dune Export')
        self.record(120, sale, CUSTOMS)
        season = self.season()
        book = load_workbook(export_partner_report(season, str(self.folder / 'partner.xlsx')), data_only=True)
        for name in ('Reçues', 'Vendues', 'À payer', 'À encaisser', 'Douane'):
            self.assertIn(name, book.sheetnames)
        self.assertIn(2910, [value for row in book['À payer'].iter_rows(values_only=True) if 'Dune Export' in row for value in row])
        self.assertIn(3880, [value for row in book['À encaisser'].iter_rows(values_only=True) if 'Client Nord' in row for value in row])
        for window in STATEMENTS:
            path = write_partner_statement(self.repo, season, window, str(self.folder / f'{window}.pdf'))
            with open(path, 'rb') as file:
                self.assertEqual(b'%PDF', file.read(4), window)


if __name__ == '__main__':
    unittest.main()
