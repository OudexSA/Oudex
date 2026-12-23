"""Entry windows: what they show, what they save, and what they must leave alone."""
from __future__ import annotations

import unittest
from collections import Counter
from unittest import mock

from support import DatabaseTestCase, qt_app

from PySide6.QtCore import QDate, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from app.numbers import parse_number
from app.qt_ui import i18n
from app.qt_ui.dialogs.common import OptionalDateEdit, date_value, money_spin, select_text
from app.qt_ui.dialogs.invoice_form_dialog import InvoiceFormDialog, InvoiceLineDialog
from app.qt_ui.dialogs.liquidation_form_dialog import LiquidationFormDialog, LiquidationSaleLineDialog
from app.qt_ui.dialogs.ops_dialogs import CarrierDebtFormDialog, CustomsFormDialog, ExpenseFormDialog
from app.qt_ui.dialogs.payment_form_dialog import PaymentFormDialog
from app.qt_ui.dialogs.shipment_form_dialog import ShipmentFormDialog


class DialogTestCase(DatabaseTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = qt_app()

    def setUp(self) -> None:
        super().setUp()
        self.messages: list[str] = []
        for level in ('critical', 'warning', 'information'):
            patcher = mock.patch.object(QMessageBox, level, lambda _parent, _title, text, *_: self.messages.append(str(text)))
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(i18n.set_lang, 'fr')

    def save(self, dialog) -> int | None:
        """Press « Enregistrer » and fail with the message shown to the user."""
        self.messages.clear()
        (dialog.save if isinstance(dialog, ShipmentFormDialog) else dialog.accept)()
        self.assertEqual([], self.messages)
        return getattr(dialog, 'saved_id', None)

    def refused(self, dialog) -> str:
        self.messages.clear()
        dialog.accept()
        self.assertEqual(1, len(self.messages), 'the window should have refused to save')
        return self.messages[0]

    @staticmethod
    def tick(table, row: int, checked: bool = True) -> None:
        table.item(row, 0).setCheckState(Qt.Checked if checked else Qt.Unchecked)

    @staticmethod
    def row_of(table, record_id: int) -> int:
        return next((row for row in range(table.rowCount()) if table.item(row, 0).data(Qt.UserRole) == record_id), -1)


class UnchangedSaveTests(DialogTestCase):
    """Opening a record and saving it again must not change anything in the database."""

    IGNORED = {'id', 'created_at', 'updated_at'}

    def snapshot(self) -> dict[str, Counter]:
        result = {}
        for table in self.db.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            rows = [dict(row) for row in self.db.q(f'SELECT * FROM "{table["name"]}"')]
            result[table['name']] = Counter(
                tuple((name, None if value == '' else value) for name, value in row.items() if name not in self.IGNORED)
                for row in rows if row.get('active', 1) != 0
            )
        return result

    def check(self, dialog_class, record_id: int) -> None:
        before = self.snapshot()
        self.save(dialog_class(self.repo, record_id))
        after = self.snapshot()
        for table, rows in before.items():
            self.assertEqual(rows - after[table], after[table] - rows, f'{dialog_class.__name__} changed {table}')

    def setUp(self) -> None:
        super().setUp()
        self.db.exec("INSERT INTO companies(name,active) VALUES('AAA première de la liste',1)")
        self.db.exec("INSERT INTO suppliers(name,active) VALUES('AAA fournisseur',1)")
        self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES('AAA client',1,0,'client')")

    def archive_references(self) -> None:
        for table in ('companies', 'suppliers', 'clients', 'payment_methods'):
            self.db.exec(f"UPDATE {table} SET active=0")
        self.db.exec("UPDATE companies SET active=1 WHERE name LIKE 'AAA%'")

    def test_direct_sale_with_archived_references(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload(
            destination_text='Ville retirée', commodity='Nature retirée', package_type='Colis retiré', unit_price=1.25, box_count=20,
        ))
        customs_id = self.repo.save_customs(self.customs_payload(tva_auto_amount=0))
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(
            shipment_id, commercial_discount_rate=0, commission_rate=3, manual_fees=12.5, tva_amount=40, other_manual_fees=-7.25,
        ))
        invoice_line = self.repo.liquidation_invoice_line(self.repo.liquidation_invoice_payload(liquidation_id))
        invoice_id = self.repo.save_invoice(self.invoice_payload(shipment_id, liquidation_id, linked_from_shipment=True, items=[invoice_line]))
        method = self.repo.payment_method_labels()[0]
        payment_id = self.repo.save_payment(self.payment_payload(100, invoice_id, method_label=method, transfer_fee=5, received_bank=90, bank_ref='VIR-1'))
        expense_id = self.repo.save_expense({
            'company_name': 'Atlas Export', 'category_label': self.repo.expense_category_labels()[0],
            'supplier_name': 'Transit Demo', 'amount': 10, 'currency_code': 'EUR',
        })
        self.archive_references()
        for dialog_class, record_id in (
            (ShipmentFormDialog, shipment_id), (CustomsFormDialog, customs_id), (LiquidationFormDialog, liquidation_id),
            (InvoiceFormDialog, invoice_id), (PaymentFormDialog, payment_id), (ExpenseFormDialog, expense_id),
        ):
            with self.subTest(dialog_class.__name__):
                self.check(dialog_class, record_id)

    def test_consignment_with_deduction_and_fee_lines(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload(sale_mode='Consignation', dest_kind='PARTNER', dest_name='Partenaire Sud'))
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(
            shipment_id, sale_mode='Consignation', partner_name='Partenaire Sud', commercial_discount_rate=10, commission_rate=3,
            sale_lines=[
                {'description': 'Vente', 'net_weight': 1000, 'gross_weight': 1050, 'boxes': 4, 'unit_price': 1, 'amount': 1000},
                {'line_type': 'DEDUCTION', 'description': 'Avarie', 'amount': -1500},
            ],
            fee_lines=[{'description': 'Manutention', 'amount': 27}],
        ))
        self.assertLess(self.db.val("SELECT net_amount FROM partner_liquidations WHERE id=?", (liquidation_id,)), 0)
        self.check(LiquidationFormDialog, liquidation_id)
        self.assertEqual(27, self.db.val("SELECT SUM(amount) FROM partner_liquidation_fee_lines WHERE liquidation_id=? AND active=1", (liquidation_id,)))

    def test_invoice_lines_and_recipient(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload(sale_mode='Consignation', dest_kind='PARTNER', dest_name='Partenaire Sud'))
        currency = next(code for code in self.repo.currency_codes() if code != 'EUR')
        invoice_id = self.repo.save_invoice(self.invoice_payload(shipment_id, client_name='AAA client', invoice_recipient_mode='partner', currency_code=currency, linked_from_shipment=True, items=[
            {'description': 'Vente', 'qty': 22000, 'unit_price': 0.851556, 'total': 18734.23, 'shipment_id': shipment_id, 'objet': 'Pastèque', 'variety': 'Noire'},
            {'description': 'Déduction avance', 'qty': 1, 'unit_price': -15000, 'total': -15000},
        ]))
        self.check(InvoiceFormDialog, invoice_id)

    def test_partner_of_an_invoice_is_not_replaced_by_its_client(self) -> None:
        # A shipment to a direct client repeats this client as its partner.
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        self.db.exec("UPDATE shipments SET partner_id=client_id WHERE id=?", (shipment_id,))
        invoice_id = self.repo.save_invoice(self.invoice_payload(shipment_id, linked_from_shipment=True))
        self.db.exec("UPDATE invoices SET invoice_recipient_mode='partner', invoice_recipient_id=? WHERE id=?", (self.partner_id, invoice_id))
        self.check(InvoiceFormDialog, invoice_id)

    def test_advance_keeps_the_invoice_it_settles(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        invoice_id = self.repo.save_invoice(self.invoice_payload(None, invoice_no='AV-1', advance_invoice=True, items=[
            {'description': '', 'qty': 1, 'qty_display': 'ff', 'unit_price': 1, 'total': 300},
        ]))
        payment_id = self.repo.save_payment(self.payment_payload(300, payment_kind='ADVANCE', shipment_allocations=[{'shipment_id': shipment_id, 'amount': 300}]))
        self.db.exec("UPDATE payments SET invoice_id=? WHERE id=?", (invoice_id, payment_id))
        self.db.exec("UPDATE invoices SET status_id=(SELECT id FROM invoice_statuses WHERE label='Payée') WHERE id=?", (invoice_id,))
        self.check(PaymentFormDialog, payment_id)
        self.check(InvoiceFormDialog, invoice_id)
        self.assertEqual('Payée', self.invoice_row(invoice_id)['status'])

    def test_carrier_debt(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        self.repo.save_carrier_debt(shipment_id, {
            'transport_cost': 4000, 'currency_code': 'MAD', 'transfer_fee': 11,
            'advance_amount': 1000, 'advance_fee1': 288.75, 'advance_date1': '2026-02-10', 'advance_note1': 'Virement 1',
            'advance_amount2': 500, 'advance_fee2': 17.6, 'advance_note2': 'Sans date', 'closed_flag': True,
            'extra_payments': [{'amount': '250,5', 'transfer_fee': 3, 'pay_date': '2026-03-01', 'note': 'Solde partiel'}],
        })
        self.check(CarrierDebtFormDialog, shipment_id)

    def test_second_trip_of_the_same_trailer(self) -> None:
        for number in ('001/2026', '002/2026'):
            shipment_id = self.repo.save_shipment(self.shipment_payload(export_no=number))
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(shipment_id))
        self.check(LiquidationFormDialog, liquidation_id)
        self.check(InvoiceFormDialog, self.repo.save_invoice(self.invoice_payload(shipment_id, liquidation_id, linked_from_shipment=True)))

    def test_shipment_without_trailer(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload(trailer_no=''))
        self.check(LiquidationFormDialog, self.repo.save_liquidation(self.liquidation_payload(shipment_id)))


class NumberFieldTests(DialogTestCase):
    def test_both_notations_are_read(self) -> None:
        for text, decimals, expected in (
            ('1250', 0, 1250), ('1,250', 0, 1250), ('12,345', 0, 12345), ('22 000', 2, 22000), ('22\u202f000,5', 2, 22000.5),
            ('1,234', 2, 1234), ('1234,5', 2, 1234.5), ('1,234.50', 2, 1234.5), ('1.234,50', 2, 1234.5), ('1,234,567', 2, 1234567),
            ('0,725', 4, 0.725), ('1,234', 4, 1.234), ('-12,5', 2, -12.5), ('.5', 2, 0.5), ('\u0661', 2, 1),
        ):
            with self.subTest(text, decimals=decimals):
                self.assertEqual(expected, parse_number(text, decimals))

    def test_blank_and_invalid_texts_are_told_apart(self) -> None:
        for text in ('', '   ', None):
            self.assertIsNone(parse_number(text))
        for text in ('abc', '12a', '1.2.3', '--5', '1,2,3', '.', 'ff'):
            with self.subTest(text), self.assertRaises(ValueError):
                parse_number(text)
        with self.assertRaises(ValueError):
            parse_number('12,5', 0)

    def test_a_displayed_value_reads_back_unchanged(self) -> None:
        for decimals in (0, 2, 4):
            field = money_spin(decimals, 0, -10**9)
            for value in (0, 1, 999, 1000, 22000, 1234567, -15000):
                field.setValue(value)
                self.assertEqual(value, field.valueFromText(field.text()), (decimals, field.text()))

    def test_emptying_a_field_gives_zero(self) -> None:
        dialog = LiquidationSaleLineDialog(self.repo, {'amount': 500})
        dialog.amount.lineEdit().setText('')
        dialog.amount.interpretText()
        self.assertEqual(0, dialog.payload()['amount'])

    def test_typing_over_a_grouped_value(self) -> None:
        field = money_spin(2, 22000, 0)
        field.show()
        field.setFocus()
        self.app.processEvents()
        QTest.keyClick(field, Qt.Key_End)
        for _ in range(4):
            QTest.keyClick(field, Qt.Key_Backspace)
        field.interpretText()
        self.assertEqual(2200, field.value())
        field.close()


class OptionalDateTests(DialogTestCase):
    def test_absent_date_stays_absent(self) -> None:
        for value in ('', None, 'invalide'):
            self.assertEqual('', date_value(OptionalDateEdit(value)))
        self.assertEqual('2026-02-10', date_value(OptionalDateEdit('2026-02-10')))

    def test_entry_starts_from_today(self) -> None:
        field = OptionalDateEdit()
        field.stepBy(1)
        self.assertEqual(QDate.currentDate(), field.date())

    def test_archived_value_is_selected(self) -> None:
        dialog = ExpenseFormDialog(self.repo)
        select_text(dialog.supplier, 'Fournisseur supprimé')
        self.assertEqual('Fournisseur supprimé', dialog.supplier.currentText())
        select_text(dialog.supplier, '')
        self.assertEqual('', dialog.supplier.currentText())


class CarrierWindowTests(DialogTestCase):
    def test_new_advance_is_dated_today_and_an_older_one_is_not(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        self.repo.save_carrier_debt(shipment_id, {'transport_cost': 4000, 'currency_code': 'EUR', 'advance_amount': 100})
        dialog = CarrierDebtFormDialog(self.repo, shipment_id)
        dialog.advance2.setValue(50)
        self.save(dialog)
        row = self.db.one("SELECT IFNULL(advance_date1,'') AS first, advance_date2 AS second FROM carrier_debts WHERE shipment_id=?", (shipment_id,))
        self.assertEqual(('', QDate.currentDate().toString('yyyy-MM-dd')), (row['first'], row['second']))

    def test_several_payments_can_be_added_and_removed(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        dialog = CarrierDebtFormDialog(self.repo, shipment_id)
        dialog.transport_cost.setValue(1000)
        dialog.btn_add_payment.click()
        dialog.btn_add_payment.click()
        for row, amount in enumerate(('100', '1 250,50', '30')):
            dialog.extra.item(row, 0).setText(amount)
        dialog.extra.setCurrentCell(2, 0)
        dialog.btn_delete_payment.click()
        self.save(dialog)
        amounts = [row['amount'] for row in self.db.q("SELECT amount FROM carrier_payments WHERE shipment_id=? AND IFNULL(active,1)=1 ORDER BY id", (shipment_id,))]
        self.assertEqual([100, 1250.5], amounts)

    def test_unreadable_amount_is_refused(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        dialog = CarrierDebtFormDialog(self.repo, shipment_id)
        dialog.extra.item(0, 0).setText('cent')
        self.assertIn('cent', self.refused(dialog))


class InvoiceWindowTests(DialogTestCase):
    def test_opening_a_line_keeps_its_total(self) -> None:
        stored = {'description': 'Vente', 'qty': 22000, 'unit_price': 0.8515, 'total': 18734.23}
        self.assertEqual(18734.23, InvoiceLineDialog([], stored).payload()['total'])

    def test_total_follows_quantity_and_price(self) -> None:
        dialog = InvoiceLineDialog([], {'description': 'Vente'})
        dialog.qty.setText('22 000')
        dialog.pu.setValue(0.85)
        self.assertEqual(18700, dialog.payload()['total'])

    def test_line_without_quantity_is_refused(self) -> None:
        dialog = InvoiceLineDialog([], {'description': 'Vente'})
        dialog.qty.setText('beaucoup')
        dialog.accept()
        self.assertEqual([i18n.tr('msg_invalid_qty')], self.messages)

    def test_new_invoice_from_a_shipment(self) -> None:
        self.repo.save_shipment(self.shipment_payload(export_no='000/2026', sale_mode='Consignation'))
        shipment_id = self.repo.save_shipment(self.shipment_payload(sale_mode='Consignation', dest_kind='PARTNER', dest_name='Partenaire Sud'))
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(shipment_id, sale_mode='Consignation', partner_name='Partenaire Sud'))
        dialog = InvoiceFormDialog(self.repo)
        dialog.invoice_no.setText('F-100')
        dialog.recipient_mode.setCurrentIndex(1)
        dialog.shipment.setCurrentIndex(dialog.shipment.findData(shipment_id))
        self.assertEqual(liquidation_id, dialog.liquidation.currentData())
        self.assertEqual(1, dialog.table.rowCount())
        invoice = self.repo.invoice_record_by_id(self.save(dialog))
        self.assertEqual((1000, 'Client Nord', 'Partenaire Sud'), (invoice['total_ttc'], invoice['client_name'], invoice['recipient_name']))
        self.assertEqual(invoice['id'], self.db.val("SELECT invoice_id FROM partner_liquidations WHERE id=?", (liquidation_id,)))

    def test_recalculation_keeps_the_other_lines(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()
        dialog = InvoiceFormDialog(self.repo, invoice_id)
        dialog.table.insertRow(1)
        dialog._set_row(1, {'description': 'Déduction avance', 'qty': 1, 'unit_price': -200, 'total': -200})
        self.save(dialog)
        dialog = InvoiceFormDialog(self.repo, invoice_id)
        dialog.refresh_from_liquidation()
        self.save(dialog)
        self.assertEqual(800, self.invoice_row(invoice_id)['total_ttc'])

    def test_direct_client_cannot_be_invoiced_as_a_partner(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload(sale_mode=''))
        self.db.exec("UPDATE shipments SET partner_id=client_id WHERE id=?", (shipment_id,))
        with self.assertRaisesRegex(ValueError, 'Aucun partenaire'):
            self.repo.save_invoice(self.invoice_payload(shipment_id, invoice_recipient_mode='partner'))


class LiquidationWindowTests(DialogTestCase):
    def new_dialog(self, shipment_id: int) -> LiquidationFormDialog:
        dialog = LiquidationFormDialog(self.repo)
        dialog.sale_mode.setCurrentText('Directe')
        dialog.trailer.setCurrentIndex(dialog.trailer.findData(shipment_id))
        dialog.discount_rate.setValue(0)
        dialog.commission_rate.setValue(0)
        dialog.sales_table.insertRow(0)
        dialog._set_sale_row(0, {'line_type': 'SALE', 'description': 'Vente', 'net_weight': 1000, 'unit_price': 1, 'amount': 1000})
        dialog.recompute_totals_from_lines()
        return dialog

    def test_entry_from_a_trailer(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        self.repo.save_customs(self.customs_payload(amount=100))
        dialog = self.new_dialog(shipment_id)
        self.assertEqual(('Client Nord', 100, 900), (dialog.client.currentText(), dialog.customs_amount.value(), dialog.net_amount.value()))
        record = self.repo.liquidation_record_by_id(self.save(dialog))
        self.assertEqual((shipment_id, 900), (record['shipment_id'], record['net_amount']))

    def test_edited_net_becomes_the_rapprochement(self) -> None:
        dialog = self.new_dialog(self.repo.save_shipment(self.shipment_payload()))
        dialog.net_amount.setValue(985.5)
        record = self.repo.liquidation_record_by_id(self.save(dialog))
        self.assertEqual((985.5, -14.5), (record['net_amount'], record['other_manual_fees']))

    def test_deduction_is_always_negative(self) -> None:
        dialog = LiquidationSaleLineDialog(self.repo)
        dialog.amount.setValue(120)
        dialog.line_type.setCurrentIndex(1)
        self.assertEqual(('DEDUCTION', -120), (dialog.payload()['line_type'], dialog.payload()['amount']))

    def test_entry_without_sale_line_is_refused(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        dialog = self.new_dialog(shipment_id)
        dialog.sales_table.setRowCount(0)
        self.assertIn('Vente', self.refused(dialog))


class PaymentWindowTests(DialogTestCase):
    def make_invoices(self, second_client: str = 'Client Est') -> tuple[int, int]:
        self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES('Client Est',1,0,'client')")
        lines = [{'description': 'Vente', 'qty': 1, 'unit_price': 1000, 'total': 1000}]
        first = self.repo.save_invoice(self.invoice_payload(None, invoice_no='F-1', items=lines))
        second = self.repo.save_invoice(self.invoice_payload(None, invoice_no='F-2', client_name=second_client, items=lines))
        return first, second

    def test_choosing_an_invoice_fills_the_form(self) -> None:
        invoice_id = self.make_invoiced_shipment()[2]
        dialog = PaymentFormDialog(self.repo)
        dialog.invoice.setCurrentIndex(dialog.invoice.findData(invoice_id))
        self.assertEqual(('Client Nord', 'Atlas Export', 1000), (dialog.client.currentText(), dialog.company.currentText(), dialog.amount.value()))
        self.save(dialog)
        self.assertEqual('Payée', self.invoice_row(invoice_id)['status'])

    def test_ticked_rows_survive_a_change_of_filter(self) -> None:
        first, second = self.make_invoices()
        dialog = PaymentFormDialog(self.repo)
        dialog.kind.setCurrentIndex(1)
        for invoice_id in (first, second):
            self.tick(dialog.invoice_allocs, self.row_of(dialog.invoice_allocs, invoice_id))
        self.assertEqual(2000, dialog.amount.value())
        dialog.invoice_allocs.item(self.row_of(dialog.invoice_allocs, first), 3).setText('250,50')
        self.assertEqual(1250.5, dialog.amount.value())
        dialog.company.setCurrentText('Atlas Export')
        dialog._on_party_filter_changed()
        amounts = {item['invoice_id']: item['amount'] for item in dialog.payload()['invoice_allocations']}
        self.assertEqual({first: 250.5, second: 1000}, amounts)

    def test_lowered_amount_is_shared_in_proportion(self) -> None:
        first, second = self.make_invoices('Client Nord')
        dialog = PaymentFormDialog(self.repo)
        dialog.kind.setCurrentIndex(1)
        dialog.client.setCurrentText('Client Nord')
        for invoice_id in (first, second):
            self.tick(dialog.invoice_allocs, self.row_of(dialog.invoice_allocs, invoice_id))
        dialog.amount.setValue(500)
        self.save(dialog)
        self.assertEqual({750}, {self.db.get_invoice_due(first), self.db.get_invoice_due(second)})

    def test_unreadable_allocation_is_refused(self) -> None:
        first, _second = self.make_invoices()
        dialog = PaymentFormDialog(self.repo)
        dialog.kind.setCurrentIndex(1)
        row = self.row_of(dialog.invoice_allocs, first)
        self.tick(dialog.invoice_allocs, row)
        dialog.invoice_allocs.item(row, 3).setText('12O')
        self.assertIn('12O', self.refused(dialog))

    def test_transfer_before_any_debt_exists(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        dialog = PaymentFormDialog(self.repo)
        dialog.kind.setCurrentIndex(1)
        dialog.client.setCurrentText('Client Nord')
        dialog.amount.setValue(700)
        self.tick(dialog.shipment_allocs, self.row_of(dialog.shipment_allocs, shipment_id))
        self.assertEqual(700, dialog.amount.value())
        payment = self.repo.payment_record_by_id(self.save(dialog))
        self.assertEqual([(shipment_id, 700)], [(item['shipment_id'], item['amount']) for item in payment['allocations']])

    def test_bank_amount_follows_until_it_is_typed(self) -> None:
        dialog = PaymentFormDialog(self.repo)
        dialog.amount.setValue(1000)
        dialog.transfer_fee.setValue(20)
        self.assertEqual(980, dialog.received_bank_input.value())
        dialog.received_bank_input.setValue(975)
        dialog.amount.setValue(1100)
        self.assertEqual(975, dialog.received_bank_input.value())

    def test_liquidation_chosen_for_a_split_trailer_is_kept(self) -> None:
        self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES('Client Est',1,0,'client')")
        shipment_id = self.repo.save_shipment(self.shipment_payload(
            sale_mode='Consignation', dest_kind='PARTNER', dest_name='Partenaire Sud',
            box_count=20, multi_final_clients_enabled=True, final_client_names=['Client Nord', 'Client Est'],
        ))
        liquidations = [
            self.repo.save_liquidation(self.liquidation_payload(shipment_id, sale_mode='Consignation', partner_name='Partenaire Sud', client_name=client, sale_lines=[
                {'description': 'Vente', 'boxes': 10, 'net_weight': 500, 'gross_weight': 500, 'unit_price': 1, 'amount': 500, 'final_client_name': client},
            ]))
            for client in ('Client Nord', 'Client Est')
        ]
        payment_id = self.repo.save_payment(self.payment_payload(100, payment_kind='ADVANCE', shipment_allocations=[{'shipment_id': shipment_id, 'amount': 100}]))
        self.db.exec("UPDATE client_payment_allocations SET liquidation_id=? WHERE payment_id=?", (liquidations[1], payment_id))
        self.save(PaymentFormDialog(self.repo, payment_id))
        self.assertEqual(liquidations[1], self.db.val("SELECT liquidation_id FROM client_payment_allocations WHERE payment_id=? AND active=1", (payment_id,)))


class LanguageTests(DialogTestCase):
    """The language of the interface must never change what is stored."""

    def test_partner_destination(self) -> None:
        for number, lang in enumerate(('fr', 'en', 'es', 'ar')):
            with self.subTest(lang):
                i18n.set_lang(lang)
                dialog = ShipmentFormDialog(self.repo)
                dialog.export_no.setText(f'10{number}/2026')
                dialog.trailer_no.setText(f'T-{number}')
                dialog.dest_kind.setCurrentIndex(1)
                dialog.dest_name.setCurrentText('Partenaire Sud')
                row = self.db.one("SELECT client_id, partner_id FROM shipments WHERE id=?", (self.save(dialog),))
                self.assertEqual((None, self.partner_id), (row['client_id'], row['partner_id']))

    def test_partner_payment_and_line_type(self) -> None:
        for lang in ('fr', 'en', 'es', 'ar'):
            with self.subTest(lang):
                i18n.set_lang(lang)
                dialog = PaymentFormDialog(self.repo)
                dialog.kind.setCurrentIndex(2)
                dialog.payer_type.setCurrentIndex(1)
                dialog.client.setCurrentText('Partenaire Sud')
                dialog.amount.setValue(50)
                self.assertEqual(self.partner_id, self.db.val("SELECT client_id FROM payments WHERE id=?", (self.save(dialog),)))
                self.assertEqual('DEDUCTION', LiquidationSaleLineDialog(self.repo, {'line_type': 'DEDUCTION', 'amount': -5}).payload()['line_type'])


if __name__ == '__main__':
    unittest.main()
