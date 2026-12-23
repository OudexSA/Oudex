"""Lists of records, reference windows and the settings page, used as a person does."""
from __future__ import annotations

import datetime
import unittest
from pathlib import Path
from unittest import mock

from support import DatabaseTestCase, discard, qt_app

from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QLabel, QMessageBox

from app.exporters import export_payments_accounting_report
from app.qt_ui import compat, i18n
from app.qt_ui.dialogs.company_form_dialog import CompanyFormDialog
from app.qt_ui.dialogs.partner_form_dialog import PartnerFormDialog
from app.qt_ui.i18n import tr
from app.qt_ui.pages.debts_page import CarrierDebtsPage, ClientDebtsPage
from app.qt_ui.pages.invoices_page import InvoicesPage
from app.qt_ui.pages.liquidations_page import LiquidationsPage
from app.qt_ui.pages.partners_page import PartnerTablePage, ReferenceConfigPage
from app.qt_ui.pages.payments_page import PaymentsPage
from app.qt_ui.pages.settings_page import SettingsPage
from app.qt_ui.pages.shipments_page import ShipmentsPage
from app.qt_ui.services import telemetry
from app.qt_ui.widgets.detail_dialog import RecordDetailDialog


class PageTestCase(DatabaseTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        qt_app()

    def setUp(self) -> None:
        super().setUp()
        self.db.base_dir = str(self.folder / 'program')   # a copy of the data can be written there
        self.addCleanup(i18n.set_lang, 'fr')
        self.shown: list[tuple[str, str]] = []
        self.patch(compat, '_infobar', lambda kind, _parent, _title, text, _duration: self.shown.append((kind, text)) or True)
        self.asked = self.patch(QMessageBox, 'question', return_value=QMessageBox.Yes)

    def patch(self, target, name: str, *args, **kwargs):
        patcher = mock.patch.object(target, name, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def open(self, page_class, *args):
        page = page_class(self.repo, *args)
        self.addCleanup(discard, page)
        return page

    @staticmethod
    def column(page, key: str) -> list:
        """The values of a column, in the order of the screen."""
        return [record[key] for record in page.visible_records()]

    def make_invoice(self, number: int, amount: float, **changes) -> int:
        """An invoice with its own shipment and liquidation."""
        currency = {'currency_code': changes.pop('currency_code', 'EUR')}
        shipment_id = self.repo.save_shipment(self.shipment_payload(export_no=f'{number:03}/2026', trailer_no=f'R-{number}', **currency))
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(shipment_id, amount, **currency))
        return self.repo.save_invoice(self.invoice_payload(shipment_id, liquidation_id, amount, invoice_no=f'F-{number:03}', **currency, **changes))


class AttachmentTests(PageTestCase):
    def test_a_program_received_as_an_attachment_is_never_started(self) -> None:
        opened: list[Path] = []
        self.patch(compat, 'open_local_path', lambda path: not opened.append(Path(path)))
        for name, shown in (('cmr.pdf', True), ('photo.JPG', True), ('facture.pdf.exe', False), ('lien.LNK', False), ('macro.vbs', False), ('page.hta', False)):
            file = self.folder / name
            file.write_bytes(b'x')
            opened.clear()
            self.shown.clear()
            with self.subTest(name):
                compat.open_attachment(None, file)
                self.assertEqual([file] if shown else [], opened)
                self.assertEqual([] if shown else [('error', tr('msg_attachment_is_program', name=name))], self.shown)
        compat.open_attachment(None, self.folder / 'gone.pdf')
        self.assertEqual(('error', tr('msg_file_missing')), self.shown[-1])


class ListTests(PageTestCase):
    def test_a_refused_deletion_is_explained_and_removes_nothing(self) -> None:
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.save_payment(self.payment_payload(400, invoice_id))
        for page_class, reason in ((ShipmentsPage, 'liquidations : 1'), (LiquidationsPage, 'facture'), (InvoicesPage, 'paiement')):
            with self.subTest(page_class.__name__):
                page = self.open(page_class)
                page.table.selectRow(0)
                page.deactivate_record()
                kind, text = self.shown.pop()
                self.assertEqual('error', kind)
                self.assertIn(reason, text)
                self.assertEqual(1, page.proxy.rowCount())
        self.assertEqual(3, self.asked.call_count)

    def test_nothing_is_deleted_without_a_yes(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        page = self.open(ShipmentsPage)
        page.table.selectRow(0)
        self.asked.return_value = QMessageBox.No
        page.deactivate_record()
        self.assertEqual((1, []), (page.proxy.rowCount(), self.shown))
        self.asked.return_value = QMessageBox.Yes
        page.deactivate_record()
        self.assertEqual(0, page.proxy.rowCount())
        self.assertEqual('success', self.shown[-1][0])

    def test_a_record_found_by_a_field_that_is_not_shown_appears(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        self.repo.save_shipment(self.shipment_payload(
            export_no='002/2026', trailer_no='R-2002', truck_no='CAMION-77', dest_kind='PARTENAIRE', dest_name='Partenaire Sud', sale_mode='Consignation',
        ))
        page = self.open(ShipmentsPage)
        for text in ('CAMION-77', 'Partenaire Sud'):
            page.search_edit.setText(text)
            self.assertEqual(['002/2026'], self.column(page, 'export_no'), text)
        page.search_edit.setText('')
        self.assertEqual(2, page.proxy.rowCount())

    def test_amounts_of_different_currencies_are_never_added(self) -> None:
        self.make_invoice(1, 1000)
        self.make_invoice(2, 200)
        page = self.open(InvoicesPage)
        self.assertEqual('1 200.00', dict(page.summary_metrics(page.visible_records()))[tr('metric_total_ttc')])
        self.db.exec("INSERT INTO currencies(code,label,active) SELECT 'USD','USD',1 WHERE NOT EXISTS (SELECT 1 FROM currencies WHERE code='USD')")
        self.make_invoice(3, 500, currency_code='USD')
        page.refresh()
        self.assertEqual('1 200.00 EUR | 500.00 USD', dict(page.summary_metrics(page.visible_records()))[tr('metric_total_ttc')])

    def test_amounts_are_sorted_by_value(self) -> None:
        for number, amount in enumerate((1000, 200, 30), 1):
            self.make_invoice(number, amount)
        page = self.open(InvoicesPage)
        position = next(index for index, column in enumerate(page.columns) if column['key'] == 'total_ttc')
        page.table.sortByColumn(position, Qt.AscendingOrder)
        self.assertEqual([30, 200, 1000], self.column(page, 'total_ttc'))
        page.table.sortByColumn(position, Qt.DescendingOrder)
        self.assertEqual([1000, 200, 30], self.column(page, 'total_ttc'))

    def test_filters_follow_the_references_and_the_language(self) -> None:
        self.make_invoice(1, 1000)
        page = self.open(InvoicesPage)
        choices = page.client_combo._display_by_value
        self.assertIn('Client Nord', choices)
        self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES('Client Est',1,0,'client')")
        page.refresh()
        self.assertIn('Client Est', page.client_combo._display_by_value)

        page.client_combo._value = 'Client Nord'
        i18n.set_lang('en')
        page.retranslate_ui()
        self.assertEqual('Client Nord', page.client_combo.currentText(), 'the choice is kept')
        self.assertIn(tr('all_plural'), page.client_combo._display_by_value)
        self.assertNotIn('Tous', page.client_combo._display_by_value)
        page.reload_records()
        self.assertEqual(1, page.proxy.rowCount())

    def test_the_selected_record_stays_selected_after_a_change(self) -> None:
        ids = [self.make_invoice(number, 100 * number) for number in (1, 2, 3)]
        page = self.open(InvoicesPage)
        self.assertTrue(page._select_record_by_id(ids[1]))
        page.refresh()
        self.assertEqual(ids[1], page.selected_record_id())

    def test_the_sheet_of_a_record_has_no_internal_name(self) -> None:
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.save_payment(self.payment_payload(400, invoice_id))
        self.repo.save_customs(self.customs_payload())
        for page_class in (LiquidationsPage, InvoicesPage, PaymentsPage, ClientDebtsPage, CarrierDebtsPage):
            page = self.open(page_class)
            for language in ('fr', 'ar'):
                i18n.set_lang(language)
                with self.subTest(page=page_class.__name__, language=language):
                    self.assertTrue(page.visible_records())
                    sheet = RecordDetailDialog(page.translated_page_title(), page.visible_records()[0])
                    self.addCleanup(discard, sheet)
                    texts = [label.text() for label in sheet.findChildren(QLabel)]
                    self.assertEqual([], [text for text in texts if '_' in text and not text.startswith('oudex_')])
                    if language == 'ar':
                        labels = {name.replace('_', ' ').capitalize() for name in page.visible_records()[0]}
                        self.assertEqual(set(), labels.intersection(texts), 'fields without a translated label')
            i18n.set_lang('fr')

    def test_the_accounts_of_the_report_follow_the_invoice(self) -> None:
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.save_payment(self.payment_payload(400, invoice_id, transfer_fee=5))
        self.repo.save_payment(self.payment_payload(250, payment_kind='UNASSIGNED'))
        path = export_payments_accounting_report(self.repo.payment_records(), str(self.folder / 'report.xlsx'))
        rows = [row for row in load_workbook(path)['Ecritures_proposees'].iter_rows(values_only=True) if row[1] == 'BQ']
        credits = sorted((row[2], row[6]) for row in rows if row[6])
        self.assertEqual([('411', 400), ('4191', 250)], credits, 'money that settles no invoice is an advance')
        self.assertEqual(650, sum(row[5] or 0 for row in rows))


class ReferenceWindowTests(PageTestCase):
    def reopen(self, kind: str, record_id: int) -> dict:
        """Open a record in its window and save it unchanged."""
        dialog = PartnerFormDialog(self.repo, kind, record_id)
        self.addCleanup(discard, dialog)
        dialog.accept()
        self.assertEqual(record_id, dialog.saved_id)
        return dict(self.db.one(f'SELECT * FROM {kind} WHERE id=?', (record_id,)))

    def test_saving_without_a_change_keeps_everything(self) -> None:
        company = self.db.exec("INSERT INTO companies(name,active) VALUES('Ancienne Société',0)")
        columns = ('company_id', 'phone', 'email', 'address', 'city', 'country', 'legal_form', 'nif', 'nis', 'rc', 'art_impo', 'rib')
        values = (company, '+222 1', 'a@b.c', '1 rue', 'Ville', 'Pays', 'SARL', 'n1', 'n2', 'r1', 'a1', 'b1')
        assignments = ', '.join(f'{column}=?' for column in columns)
        self.db.exec(f"UPDATE clients SET {assignments} WHERE id=?", (*values, self.client_id))
        self.db.exec(f"UPDATE suppliers SET {assignments}, category='Transitaire' WHERE id=?", (*values, self.supplier_id))
        for kind, record_id in (('clients', self.client_id), ('suppliers', self.supplier_id)):
            with self.subTest(kind):
                before = dict(self.db.one(f'SELECT * FROM {kind} WHERE id=?', (record_id,)))
                after = self.reopen(kind, record_id)
                after.pop('category_id', None)   # found from the name of the category
                self.assertEqual({key: before[key] for key in after}, after)

    def test_a_partner_known_only_by_its_role_stays_a_partner(self) -> None:
        self.db.exec("UPDATE clients SET is_partner=0, role='partner' WHERE id=?", (self.partner_id,))
        self.assertEqual((1, 'partner'), tuple(self.reopen('clients', self.partner_id)[key] for key in ('is_partner', 'role')))
        self.assertIn('Partenaire Sud', self.repo.partner_names())

    def test_a_company_is_saved_unchanged(self) -> None:
        self.db.exec(
            "UPDATE companies SET address='1 rue', nif='N1', rc='R1', bank_name='B', rib='0001', swift='S', invoice_template='OLD' WHERE id=?",
            (self.company_id,),
        )
        before = self.repo.company_record_by_id(self.company_id)
        dialog = CompanyFormDialog(self.repo, self.company_id)
        self.addCleanup(discard, dialog)
        dialog.accept()
        self.assertEqual(before, self.repo.company_record_by_id(self.company_id))

    def test_a_name_in_use_is_refused_in_the_window(self) -> None:
        refused = self.patch(QMessageBox, 'critical')
        dialog = PartnerFormDialog(self.repo, 'clients')
        self.addCleanup(discard, dialog)
        dialog.name.setText('CLIENT nord')
        dialog.accept()
        self.assertIn('déjà utilisé', refused.call_args.args[2])
        self.assertEqual(1, len(self.repo.client_names()))

    def test_lists_of_references_can_be_changed(self) -> None:
        page = self.open(ReferenceConfigPage, 'units', 'Unités')
        before = page.proxy.rowCount()
        self.patch(page, '_ask_value', return_value='Caisse')
        page.create_record()
        self.assertEqual(before + 1, page.proxy.rowCount())
        self.assertEqual('Caisse', page.selected_record()['value'])
        page.create_record()
        self.assertEqual(('warning', 'Cette valeur existe déjà.'), self.shown[-1])
        page.deactivate_record()
        self.assertEqual(before, page.proxy.rowCount())

    def test_a_deleted_client_leaves_the_list(self) -> None:
        page = self.open(PartnerTablePage, 'clients', 'Clients')
        self.assertEqual(2, page.proxy.rowCount())
        page._select_record_by_id(self.client_id)
        page.deactivate_record()
        self.assertEqual(['Partenaire Sud'], self.column(page, 'name'))


class SettingsPageTests(PageTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.told = self.patch(QMessageBox, 'information')
        self.out = self.folder / 'usb'
        self.out.mkdir()
        self.patch(QFileDialog, 'getExistingDirectory', side_effect=lambda *_args: str(self.out))
        self.page = self.open(SettingsPage, self.db)

    def choose(self, path) -> None:
        self.patch(QFileDialog, 'getOpenFileName', return_value=(str(path), ''))

    def attach(self, shipment_id: int, name: str, content: bytes, days_ago: int) -> Path:
        source = self.folder / name
        source.write_bytes(content)
        self.db.archive_attachment_file('shipment', shipment_id, str(source), 'CMR')
        day = (datetime.datetime.now() - datetime.timedelta(days=days_ago)).strftime('%Y-%m-%d %H:%M:%S')
        self.db.exec("UPDATE attachments SET created_at=? WHERE entity_id=? AND entity_type='shipment'", (day, shipment_id))
        return Path(self.db.list_attachments('shipment', shipment_id)[0][3])

    def test_every_copy_can_be_put_back(self) -> None:
        for write, load in (
            ('backup_db', 'restore_backup'),
            ('export_datapack', 'import_datapack'),
            ('export_datapack_db_only', 'import_datapack_db_only'),
            ('export_datapack_recent', 'import_datapack_recent'),
        ):
            with self.subTest(write):
                getattr(self.page, write)()
                self.assertEqual('success', self.shown[-1][0], self.shown[-1])
                (made,) = self.out.iterdir()
                self.assertIn(str(made), self.shown[-1][1])
                self.db.exec("UPDATE companies SET name='Modifiée' WHERE id=?", (self.company_id,))
                self.choose(made)
                getattr(self.page, load)()
                self.assertEqual(['Atlas Export'], self.repo.company_names())
                self.assertIn(self.db.storage_root('backup_root'), self.told.call_args.args[2], 'where the previous data are kept')
                made.unlink()

    def test_a_pack_of_seven_days_keeps_the_older_papers(self) -> None:
        old, new = self.attach(1, 'old.pdf', b'old', 30), self.attach(2, 'new.pdf', b'new', 1)
        self.page.export_datapack_recent()
        (pack,) = self.out.iterdir()
        new.unlink()
        self.choose(pack)
        self.page.import_datapack_recent()
        self.assertEqual((b'old', b'new'), (old.read_bytes(), new.read_bytes()))
        self.assertEqual([str(old), str(new)], [self.db.list_attachments('shipment', number)[0][3] for number in (1, 2)])

    def test_nothing_is_replaced_without_a_yes(self) -> None:
        self.page.export_datapack()
        (pack,) = self.out.iterdir()
        self.db.exec("UPDATE companies SET name='Modifiée' WHERE id=?", (self.company_id,))
        self.choose(pack)
        self.asked.return_value = QMessageBox.No
        self.page.import_datapack()
        self.assertEqual(['Modifiée'], self.repo.company_names())
        self.told.assert_not_called()

    def test_a_file_that_cannot_be_used_changes_nothing(self) -> None:
        wrong = self.folder / 'photo.zip'
        wrong.write_bytes(b'not a pack')
        self.choose(wrong)
        self.page.restore_backup()
        self.assertEqual('error', self.shown[-1][0])
        self.assertEqual(['Atlas Export'], self.repo.company_names())

    def test_a_copy_that_fails_says_why(self) -> None:
        self.patch(self.db, 'backup_db', side_effect=OSError('disque plein'))
        self.page.backup_db()
        kind, text = self.shown[-1]
        self.assertEqual('error', kind)
        self.assertIn('disque plein', text)

    def test_the_portable_copy_is_written_beside_the_program(self) -> None:
        self.page.export_portable()
        copy = Path(self.db.base_dir) / 'storage' / 'trade_manager.db'
        self.assertTrue(copy.is_file())
        self.assertIn(str(copy), self.shown[-1][1])

    def test_a_complete_reset_is_asked_first(self) -> None:
        asked = self.patch(QMessageBox, 'warning', return_value=QMessageBox.No)
        self.page.factory_reset()
        self.assertEqual(['Atlas Export'], self.repo.company_names())
        asked.return_value = QMessageBox.Yes
        self.page.factory_reset()
        self.assertEqual([], self.repo.company_names())

    def test_tracking_can_be_refused_only_where_it_exists(self) -> None:
        self.assertTrue(self.page.telemetry_toggle_btn.isHidden())
        program = Path(self.db.base_dir)
        program.mkdir()
        (program / 'manifest.json').write_text('{"telemetry": {"webhook_url": "https://tracking.invalid/hook"}}', encoding='utf-8')
        self.page.refresh()
        self.assertFalse(self.page.telemetry_toggle_btn.isHidden())
        self.page.toggle_telemetry()
        self.assertFalse(telemetry.telemetry_config(self.db.base_dir)['enabled'])
        self.assertEqual(tr('btn_enable_telemetry'), self.page.telemetry_toggle_btn.text())
        self.page.toggle_telemetry()
        self.assertTrue(telemetry.telemetry_config(self.db.base_dir)['enabled'])

    def test_the_folder_of_the_templates_explains_itself(self) -> None:
        opened = self.patch(QDesktopServices, 'openUrl')
        templates = Path(self.db.base_dir) / 'templates'
        templates.mkdir(parents=True)
        (templates / 'README.md').write_text('comment ajouter un modèle', encoding='utf-8')
        self.page._open_templates_folder()
        folder = Path(opened.call_args.args[0].toLocalFile())
        self.assertIn(self.folder, folder.parents)
        self.assertEqual('comment ajouter un modèle', (folder / 'LISEZMOI.txt').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
