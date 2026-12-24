"""Files made from several records: merged PDF, liquidation PDF, copies of attachments, Excel reports."""
from __future__ import annotations

from datetime import date, datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import DatabaseTestCase, qt_app

from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader, PdfWriter
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.attachment_bundle_export import (
    BundleResult,
    combined_mixed_bundle_filename,
    export_mixed_bundle_combined_pdf,
    export_mixed_bundle_folder,
)
from app.excel_report import Column
from app.client_account import client_accounts, write_client_statement
from app.exporters import export_client_balances_report, export_liquidation_detail_report, export_liquidations_situation_report, export_table_to_excel
from app.liquidation_pdf import generate_liquidation_pdf
from app.qt_ui import compat
from app.qt_ui.i18n import manager
from app.qt_ui.pages import attachment_merge_page, data_page
from app.qt_ui.pages.attachment_merge_page import AttachmentMergePage
from app.qt_ui.pages.payments_page import PaymentsPage
from app.qt_ui.pages.shipments_page import ShipmentsPage
from app.qt_ui.widgets.attachments import copy_attachments


class DocumentTestCase(DatabaseTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = qt_app()

    def setUp(self) -> None:
        super().setUp()
        self.without_excel()
        self.target = self.folder / 'exports'
        self.target.mkdir()

    def pdf(self, width: int, name: str = '', password: str = '') -> str:
        """A one-page file. Its page width tells it apart from the others after merging."""
        path = self.folder / (name or f'{width}.pdf')
        writer = PdfWriter()
        writer.add_blank_page(width, 800)
        if password:
            writer.encrypt(password)
        writer.write(path)
        return str(path)

    def attach(self, entity: str, record_id: int, doc_type: str, file: int | str | Path) -> None:
        self.repo.add_attachment_file(entity, record_id, self.pdf(file) if isinstance(file, int) else str(file), doc_type)

    def widths(self, path: str) -> list[int]:
        return [round(float(page.mediabox.width)) for page in PdfReader(path).pages]

    def printed(self, path: str) -> list[str]:
        """The text of each page on one line."""
        return [' '.join(page.extract_text().split()) for page in PdfReader(path).pages]

    def merge(self, *shipment_ids: int, **options) -> BundleResult:
        entries = [{'kind': 'shipment', 'id': shipment_id} for shipment_id in shipment_ids]
        return export_mixed_bundle_combined_pdf(self.repo, entries, str(self.target / 'dossier'), **options)

    def shipment(self, number: int, **changes) -> int:
        return self.repo.save_shipment(self.shipment_payload(export_no=f'{number:03}/2026', trailer_no=f'R-{number}', **changes))

    def customs(self, number: int, **changes) -> int:
        return self.repo.save_customs(self.customs_payload(trailer_no=f'R-{number}', **changes))


class MergedPdfTests(DocumentTestCase):
    def make_complete_shipment(self) -> int:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()
        payment_id = self.repo.save_payment(self.payment_payload(1000, invoice_id))
        customs_id = self.repo.save_customs(self.customs_payload())
        self.attach('invoice', invoice_id, 'FACTURE_PDF', 101)
        self.attach('partner_liquidation', liquidation_id, 'PDF_PARTENAIRE', 102)
        self.attach('payment', payment_id, 'RECU_VIREMENT', 103)
        self.attach('customs_clearance', customs_id, 'FACTURE_DOUANE', 104)
        self.attach('shipment', shipment_id, 'PHYTO', 106)
        self.attach('shipment', shipment_id, 'CMR', 105)
        return shipment_id

    def test_the_documents_follow_the_chosen_groups_and_types(self):
        shipment_id = self.make_complete_shipment()
        cases = (
            ({'shipment_doc_types': ('CMR', 'PHYTO')}, [101, 102, 103, 104, 105, 106]),
            ({'groups': ('customs', 'shipments', 'invoice'), 'shipment_doc_types': ('PHYTO', 'CMR')}, [104, 106, 105, 101]),
            ({'groups': ('invoice', 'shipments'), 'shipment_doc_types': ('CMR',)}, [101, 105]),
            ({'groups': ('invoice', 'shipments'), 'shipment_doc_types': ()}, [101]),
        )
        for options, expected in cases:
            with self.subTest(options):
                result = self.merge(shipment_id, **options)
                self.assertEqual(expected, self.widths(result.created[0]))
                self.assertEqual((len(expected), []), (result.documents, result.warnings))
        self.assertEqual(6, self.merge(shipment_id).documents)   # every type when none is named

    def test_an_invoice_and_a_liquidation_without_file_are_created(self):
        shipment_id, _liquidation_id, _invoice_id = self.make_invoiced_shipment()
        result = self.merge(shipment_id)
        self.assertEqual((2, True, []), (result.documents, result.without_excel, result.warnings))
        invoice, liquidation = self.printed(result.created[0])
        self.assertIn('F-001', invoice)
        self.assertIn('Liquidation partenaire', liquidation)

    def test_two_shipments_of_one_trailer_keep_their_own_customs_files(self):
        shipments = []
        for month in (1, 3):
            shipments.append(self.repo.save_shipment(self.shipment_payload(export_no=f'00{month}/2026', date=f'2026-0{month}-05')))
        for month, width in ((1, 201), (3, 203)):
            customs_id = self.repo.save_customs(self.customs_payload(invoice_no=f'D-00{month}', invoice_date=f'2026-0{month}-15'))
            self.attach('customs_clearance', customs_id, 'FACTURE_DOUANE', width)
        for shipment_id, width in zip(shipments, (201, 203)):
            self.assertEqual([width], self.widths(self.merge(shipment_id, groups=('customs',)).created[0]))
        self.assertEqual([1, 1], [row['customs_attachment_count'] for row in self.repo.merge_candidates()])

    def test_an_old_customs_file_is_found_by_trailer_and_company(self):
        shipment_id, customs_id = self.shipment(1), self.customs(1)
        self.db.exec('UPDATE customs_clearances SET shipment_id=NULL')
        self.assertEqual([customs_id], self.repo.customs_ids_for_shipment(shipment_id))
        self.db.exec("UPDATE customs_clearances SET company_id=company_id+1")
        self.assertEqual([], self.repo.customs_ids_for_shipment(shipment_id))

    def test_two_companies_may_use_the_same_invoice_number(self):
        self.db.exec("INSERT INTO companies(name,active) VALUES('Boreal Trade',1)")
        shipments = []
        for number, company in enumerate(('Atlas Export', 'Boreal Trade'), start=1):
            shipments.append(self.shipment(number, company_name=company))
            self.repo.save_invoice(self.invoice_payload(shipments[-1], company_name=company, invoice_no='001/2026'))
        pages = self.printed(self.merge(*shipments, groups=('invoice',)).created[0])
        self.assertEqual([True, False], ['Atlas Export' in page for page in pages])
        self.assertEqual([False, True], ['Boreal Trade' in page for page in pages])

    def test_files_that_cannot_be_added_are_named_and_the_others_are_kept(self):
        shipment_id, customs_id = self.shipment(1), self.customs(1)
        broken, text = self.folder / 'coupe.pdf', self.folder / 'note.docx'
        broken.write_bytes(Path(self.pdf(300)).read_bytes()[:150])
        text.write_text('texte')
        for file in (self.pdf(301, 'absent.pdf'), broken, text, self.pdf(302, 'secret.pdf', password='x'), self.pdf(303, 'bon.pdf')):
            self.attach('customs_clearance', customs_id, 'FACTURE_DOUANE', file)
        absent = next(file for file in self.repo.attachment_records('customs_clearance', customs_id) if file['filename'] == 'absent.pdf')
        Path(absent['path']).unlink()

        result = self.merge(shipment_id)
        self.assertEqual([303], self.widths(result.created[0]))
        self.assertEqual(1, result.documents)
        self.assertEqual(4, len(result.warnings))
        for name, reason in (('absent.pdf', 'introuvable'), ('coupe.pdf', ''), ('note.docx', 'ni un PDF'), ('secret.pdf', '')):
            with self.subTest(name):
                warning = next(warning for warning in result.warnings if name in warning)
                self.assertTrue(warning.startswith('R-1 : '))
                self.assertIn(reason, warning)

    def test_pictures_are_turned_like_the_picture(self):
        shipment_id, customs_id = self.shipment(1), self.customs(1)
        wide, turned, scan = self.folder / 'a.jpg', self.folder / 'b.jpg', self.folder / 'c.tif'
        Image.new('RGB', (400, 200), 'navy').save(wide)
        exif = Image.Exif()
        exif[274] = 6   # held upright: the 400x200 picture must be shown as 200x400
        Image.new('RGB', (400, 200), 'navy').save(turned, exif=exif)
        pages = [Image.new('RGB', size, 'red') for size in ((400, 200), (200, 400))]
        Image.new('RGB', (200, 4000), 'navy').save(scan, save_all=True, append_images=pages)
        for file in (wide, turned, scan):
            self.attach('customs_clearance', customs_id, 'FACTURE_DOUANE', file)
        result = self.merge(shipment_id)
        self.assertEqual((3, []), (result.documents, result.warnings))
        self.assertEqual([842, 595, 595, 842, 595], self.widths(result.created[0]))
        shapes = [next(iter(page.images)).image.size for page in PdfReader(result.created[0]).pages]
        self.assertEqual([2, 0.5, 0.05, 2, 0.5], [round(width / height, 2) for width, height in shapes])

    def test_one_file_per_row_keeps_the_files_of_an_earlier_export(self):
        shipments = [self.shipment(1), self.shipment(2), self.shipment(3)]
        for shipment_id, width in zip(shipments, (401, 402)):
            self.attach('shipment', shipment_id, 'CMR', width)
        entries = [{'kind': 'shipment', 'id': shipment_id} for shipment_id in shipments]
        first, second = (export_mixed_bundle_folder(self.repo, entries, str(self.target)) for _ in range(2))
        self.assertEqual(['Dossier - R-1.pdf', 'Dossier - R-2.pdf'], [Path(path).name for path in first.created])
        self.assertEqual(['Dossier - R-1_1.pdf', 'Dossier - R-2_1.pdf'], [Path(path).name for path in second.created])
        self.assertEqual([[401], [402]], [self.widths(path) for path in first.created])
        self.assertEqual((2, ['R-3 : aucun document à ajouter']), (first.documents, first.warnings))

    def test_a_cancelled_export_leaves_no_incomplete_file(self):
        shipments = [self.shipment(1), self.shipment(2)]
        for shipment_id in shipments:
            self.attach('shipment', shipment_id, 'CMR', 401)
        result = self.merge(*shipments, progress=lambda finished: finished < 1)
        self.assertEqual((True, []), (result.cancelled, result.created))
        self.assertEqual([], list(self.target.iterdir()))

    def test_an_advance_invoice_without_shipment_is_a_row_with_its_payment(self):
        advance_id = self.repo.save_invoice(self.invoice_payload(
            None, invoice_no='AV-01', items=[{'description': 'Avance sur vente', 'qty': 1, 'unit_price': 500, 'total': 500, 'qty_display': 'ff'}],
        ))
        payment_id = self.repo.save_payment(self.payment_payload(500, advance_id))
        self.attach('invoice', advance_id, 'FACTURE_PDF', 501)
        self.attach('payment', payment_id, 'RECU_VIREMENT', 502)
        row = self.repo.merge_candidates()[-1]
        self.assertEqual(('invoice', advance_id, 'AV-01', 1), (row['kind'], row['id'], row['invoice_no'], row['payment_attachment_count']))
        result = export_mixed_bundle_combined_pdf(self.repo, [row], str(self.target / 'avance.pdf'))
        self.assertEqual([501, 502], self.widths(result.created[0]))

    def test_the_suggested_name_tells_what_is_inside(self):
        shipments = [{'kind': 'shipment', 'id': self.shipment(number)} for number in (1, 2, 3)]
        self.assertEqual('Dossier - R-1.pdf', combined_mixed_bundle_filename(self.repo, shipments[:1]))
        self.assertEqual('Dossier - R-1 + R-2.pdf', combined_mixed_bundle_filename(self.repo, shipments[:2]))
        self.assertEqual('Dossier - R-1 + 2 autres.pdf', combined_mixed_bundle_filename(self.repo, shipments))


class LiquidationPdfTests(DocumentTestCase):
    def export(self, liquidation_id: int) -> str:
        path = generate_liquidation_pdf(self.repo, liquidation_id, str(self.target / 'liquidation'))
        self.assertTrue(path.endswith('liquidation.pdf'))
        return ' '.join(self.printed(path))

    def test_the_amounts_and_the_payments_are_those_of_the_program(self):
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(
            shipment_id, 10000, commercial_discount_rate=10, commission_rate=3, notes='Lot <A> & B',
        ))
        net = self.repo.liquidation_record_by_id(liquidation_id)['net_amount']
        self.assertAlmostEqual(8730, net)
        invoice_id = self.repo.save_invoice(self.invoice_payload(shipment_id, liquidation_id, net))
        self.repo.save_payment(self.payment_payload(3000, invoice_id, bank_ref='VIR-77'))

        printed = self.export(liquidation_id)
        for expected in ('Atlas Export', 'Client Nord', 'R-1001', 'F-001', 'Remise commerciale 10 % -1 000,00', 'Montant liquidation 9 000,00',
                         'Commission partenaire 3 % -270,00', 'Net à facturer 8 730,00', 'Reçu -3 000,00', 'Reste 5 730,00',
                         '20/01/2026 F-001 VIR-77 3 000,00', 'Lot <A> & B'):
            self.assertIn(expected, printed)

    def test_without_payment_nothing_is_said_to_be_received(self):
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(self.shipment(1)))
        printed = self.export(liquidation_id)
        self.assertIn('Reste 1 000,00', printed)
        self.assertNotIn('Reçu', printed)

    def test_a_deleted_liquidation_is_refused(self):
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(self.shipment(1)))
        self.repo.deactivate_liquidation(liquidation_id)
        with self.assertRaisesRegex(ValueError, 'introuvable'):
            self.export(liquidation_id)


class MergePageTests(DocumentTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(manager().set_lang, manager().lang)
        manager().set_lang('fr')
        self.shipments = [self.shipment(1), self.shipment(2)]
        for shipment_id, width in zip(self.shipments, (601, 602)):
            self.attach('shipment', shipment_id, 'CMR', width)
        self.page = AttachmentMergePage(self.repo)
        self.addCleanup(self.page.deleteLater)

    def positions(self) -> dict[str, int]:
        return {key: position.value() for key, (checkbox, position) in self.page._groups.items() if checkbox.isChecked()}

    def test_every_group_can_be_moved_to_every_place(self):
        self.assertEqual({'invoice': 1, 'liquidation': 2, 'payments': 3, 'customs': 4}, self.positions())
        self.page._groups['liquidation'][1].setValue(1)
        self.assertEqual({'invoice': 2, 'liquidation': 1, 'payments': 3, 'customs': 4}, self.positions())
        self.page._groups['liquidation'][1].setValue(4)
        self.assertEqual({'invoice': 1, 'liquidation': 4, 'payments': 2, 'customs': 3}, self.positions())
        self.page._groups['payments'][0].setChecked(False)
        self.page._groups['shipments'][0].setChecked(True)
        self.assertEqual({'invoice': 1, 'liquidation': 3, 'customs': 2, 'shipments': 4}, self.positions())

    def test_ticking_every_row_does_not_read_the_data_again(self):
        items = [self.page.table.item(row, 0) for row in range(2)]
        with mock.patch.object(self.repo, 'merge_candidates', side_effect=AssertionError):
            self.page.select_all_visible()
            self.assertEqual([Qt.Checked] * 2, [item.checkState() for item in items])
            self.assertEqual('2 cochée(s) / 2 ligne(s)', self.page.summary_label.text())
            self.page.clear_selection()
        self.assertEqual([], self.page.selected_records())

    def test_only_checked_rows_that_are_shown_are_exported(self):
        self.page.select_all_visible()
        self.page.search_edit.setText('r-2')
        self.assertEqual([self.shipments[1]], [record['id'] for record in self.page.selected_records()])
        self.page.search_edit.setText('')
        self.assertEqual(2, len(self.page.selected_records()))

    def test_an_unticked_paper_stays_unticked(self):
        self.page._groups['shipments'][0].setChecked(True)
        self.page._doc_types['CMR'].setChecked(False)
        self.page.select_all_visible()
        self.page.refresh()
        self.assertFalse(self.page._doc_types['CMR'].isChecked())
        self.assertEqual(['CMR'], [key for key, checkbox in self.page._doc_types.items() if not checkbox.isHidden()])

    def test_filters_follow_the_references(self):
        self.page.company_combo.setCurrentIndex(self.page.company_combo.findData('Atlas Export'))
        self.db.exec("INSERT INTO companies(name,active) VALUES('Boreal Trade',1)")
        self.page.refresh()
        self.assertEqual('Atlas Export', self.page.company_combo.currentData())
        self.assertGreater(self.page.company_combo.findData('Boreal Trade'), 0)
        manager().set_lang('ar')
        self.assertEqual('الكل', self.page.company_combo.itemText(0))
        self.assertEqual(2, self.page.table.rowCount())

    def export(self, action) -> list[tuple]:
        """What the user is told when the export ends."""
        told = []
        target = str(self.target / 'dossier.pdf')
        with mock.patch.object(QFileDialog, 'getSaveFileName', return_value=(target, '')), \
                mock.patch.object(QFileDialog, 'getExistingDirectory', return_value=str(self.target)), \
                mock.patch.object(attachment_merge_page, 'show_warning', lambda _page, _title, text: told.append((text,))), \
                mock.patch.object(attachment_merge_page, 'show_error', lambda _page, _title, text: told.append((text,))), \
                mock.patch.object(attachment_merge_page, 'show_result', lambda _page, _title, text, problems: told.append((text, problems))):
            action()
        return told

    def test_nothing_is_exported_without_a_checked_row(self):
        self.assertEqual([('Cochez au moins une ligne.',)], self.export(self.page.export_combined_pdf))
        self.assertEqual([], list(self.target.iterdir()))

    def test_the_result_names_the_file_and_the_problems(self):
        self.page._groups['shipments'][0].setChecked(True)
        self.page.select_all_visible()
        (text, problems), = self.export(self.page.export_combined_pdf)
        self.assertIn('Lignes : 2\nDocuments fusionnés : 2', text)
        self.assertIn('dossier.pdf', text)
        self.assertEqual([601, 602], self.widths(str(self.target / 'dossier.pdf')))
        self.assertEqual([], problems)

        self.page._doc_types['CMR'].setChecked(False)
        (text, problems), = self.export(self.page.export_folder)
        self.assertEqual('Aucun document à fusionner pour les lignes cochées.', text)
        self.assertEqual(['R-1 : aucun document à ajouter', 'R-2 : aucun document à ajouter'], problems)


class AttachmentCopyTests(DocumentTestCase):
    def test_copies_get_free_names_and_failures_are_named(self):
        self.shipment(1)
        customs_id = self.customs(1)
        for width in (701, 702, 703):
            self.attach('customs_clearance', customs_id, 'FACTURE_DOUANE', width)
        files = self.repo.attachment_records('customs_clearance', customs_id)
        Path(files[0]['path']).unlink()
        copied, failed = copy_attachments('customs_clearance', [('R-1', file) for file in files], str(self.target))
        self.assertEqual(2, copied)
        self.assertEqual(['Facture douane - R-1.pdf', 'Facture douane - R-1_1.pdf'], sorted(path.name for path in self.target.iterdir()))
        self.assertEqual(1, len(failed))
        self.assertTrue(failed[0].startswith(f"R-1 : {files[0]['filename']} : "))

    def test_the_first_attachment_can_be_added_from_the_button(self):
        self.shipment(1)
        page = ShipmentsPage(self.repo)
        self.addCleanup(page.deleteLater)
        self.assertIsNotNone(page.selected_record())
        self.assertTrue(page.btn_attachment_menu.isEnabled())
        self.attach('shipment', page.selected_record()['id'], 'PHYTO', 701)
        self.attach('shipment', page.selected_record()['id'], 'CMR', 702)
        page.refresh()
        self.assertTrue(page.attach_count_label.toolTip().endswith('CMR, ' + data_page.attachment_doc_label('shipment', 'PHYTO')))
        page.table.clearSelection()
        self.assertFalse(page.btn_attachment_menu.isEnabled())

    def test_long_lists_of_problems_are_shortened(self):
        shown = []
        with mock.patch.object(QMessageBox, 'warning', lambda _parent, _title, text: shown.append(text.splitlines())):
            compat.show_result(None, 'Export', 'Terminé.', [f'fichier {n}' for n in range(20)])
        self.assertEqual(['Terminé.', '', 'fichier 0'], shown[0][:3])
        self.assertEqual(18, len(shown[0]))
        self.assertIn('5', shown[0][-1])


class ExcelReportTests(DocumentTestCase):
    @unittest.skipUnless(sys.platform == 'win32', 'files in use can be replaced on this system')
    def test_a_report_that_is_still_open_is_saved_under_another_name(self):
        first = export_table_to_excel([['=1+1', 'a\x01b', 3]], ['A', 'B', 'C'], str(self.target / 'liste'))
        self.assertEqual(str(self.target / 'liste.xlsx'), first)
        with open(first, 'rb'):
            second = export_table_to_excel([['autre', '', 4]], ['A', 'B', 'C'], first)
        self.assertEqual(str(self.target / 'liste_1.xlsx'), second)
        sheet = load_workbook(first).active
        self.assertEqual((' =1+1', 'ab', 3), tuple(sheet.cell(7, column).value for column in (1, 2, 3)))

    def test_a_list_is_exported_with_its_totals_and_remembers_the_folder(self):
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        for amount, day in ((300, 25), (200, 20)):
            self.repo.save_payment(self.payment_payload(amount, invoice_id, date=f'2026-01-{day}'))
        page = PaymentsPage(self.repo)
        self.addCleanup(page.deleteLater)
        asked = []

        def choose(_parent, _title, suggested, file_filter):
            asked.append(Path(suggested).parent)
            return str(self.target / 'paiements.xlsx'), file_filter

        with mock.patch.object(QFileDialog, 'getSaveFileName', choose), mock.patch.object(data_page, 'open_local_path') as opened, \
                mock.patch.object(data_page, 'show_info'), mock.patch.object(data_page, 'show_error', side_effect=AssertionError):
            page.export_list_excel()
            page.export_list_excel()
        self.assertEqual([Path.home(), self.target], asked)
        self.assertEqual(2, opened.call_count)
        sheet = load_workbook(self.target / 'paiements.xlsx', data_only=True).active
        rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
        self.assertEqual(['Date', datetime(2026, 1, 20), datetime(2026, 1, 25), 'TOTAL'], [row[0] for row in rows[5:9]], 'real dates')
        self.assertEqual([300, 200, 500], sorted([row[7] for row in rows[6:9]], key=[300, 200, 500].index))
        figures = {label: value for label, value in zip(rows[2], rows[3]) if label}
        self.assertEqual({
            'Total virements': 500, 'Affecté liquidations': 500, 'Hors liquidations': 0, 'Frais bancaires': 0, 'Reçu banque': 500,
        }, figures)
        self.assertEqual(('A7', 'A6:L8'), (sheet.freeze_panes, sheet.auto_filter.ref))

    def test_totals_follow_the_filter_and_are_readable_without_calculation(self):
        columns = [Column('Client'), Column('Montant', 'money', total=True)]
        path = export_table_to_excel([['A', 10.5], ['B', 20]], columns, str(self.target / 'liste'), figures=[('Total', '30.50')])
        formulas, results = (load_workbook(path, data_only=flag).active for flag in (False, True))
        self.assertEqual(('=SUBTOTAL(109,B7:B8)', '=B9'), (formulas['B9'].value, formulas['A4'].value))
        self.assertEqual((30.5, 30.5), (results['B9'].value, results['A4'].value))

    def test_currencies_are_never_added_together(self):
        columns = [Column('Client'), Column('Montant', 'money', total=True)]
        path = export_table_to_excel([['A', 10], ['B', 20], ['C', 5]], columns, str(self.target / 'liste'), currencies=['EUR', 'USD', 'EUR'])
        rows = list(load_workbook(path, data_only=True).active.iter_rows(min_row=6, values_only=True))
        self.assertEqual([
            ('Client', 'Devise', 'Montant'), ('A', 'EUR', 10), ('B', 'USD', 20), ('C', 'EUR', 5), ('TOTAL EUR', None, 15), ('TOTAL USD', None, 20),
        ], rows)

    def test_an_arabic_list_is_written_from_right_to_left(self):
        manager().set_lang('ar')
        self.addCleanup(manager().set_lang, 'fr')
        self.make_invoiced_shipment()
        page = ShipmentsPage(self.repo)
        self.addCleanup(page.deleteLater)
        target = str(self.target / 'liste.xlsx')
        with mock.patch.object(QFileDialog, 'getSaveFileName', return_value=(target, '')), mock.patch.object(data_page, 'open_local_path'), \
                mock.patch.object(data_page, 'show_info'), mock.patch.object(data_page, 'show_error', side_effect=AssertionError):
            page.export_list_excel()
            sheet = load_workbook(target).active
            self.assertTrue(sheet.sheet_view.rightToLeft)
            self.assertEqual(1, sheet['A4'].alignment.readingOrder, 'amounts keep their order')

    def test_the_situation_of_the_liquidations_adds_up(self):
        shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.save_payment(self.payment_payload(400, invoice_id))
        self.repo.save_payment(self.payment_payload(50, payment_kind='UNASSIGNED'))
        rows, payments = self.repo.liquidation_records(), self.repo.payment_records()
        path = export_liquidations_situation_report(rows, str(self.target / 'situation'), {
            'payment_rows': payments, 'non_liquidation_payments': [row for row in payments if row['non_liquidation_amount']]})
        book = load_workbook(path, data_only=True)
        self.assertEqual(['Situation', 'Suivi paiements', 'Synthèse Atlas Export', 'Paiements non affectés'], book.sheetnames)
        labels = {row[0]: row[1:] for row in book['Synthèse Atlas Export'].iter_rows(values_only=True) if row[0]}
        expected = rows[0]['collection_target_amount']
        self.assertEqual(expected - 400, rows[0]['transfer_due'])
        self.assertEqual((expected - 400, -50, expected - 450), tuple(labels[name][0] for name in (
            'Total des restes par client', 'Moins : avances déjà reçues', 'Reste global à recevoir')))

    def test_the_lines_of_a_liquidation_stay_separate_rows(self):
        common = {'liquidation_id': 7, 'company': 'Atlas Export', 'client': 'Client Nord', 'liquidation_amount': 90, 'net_amount': 80}
        lines = [{**common, 'line_type': 'Vente', 'line_amount': 100}, {**common, 'line_type': 'Déduction avant commission', 'line_amount': 10}]
        book = load_workbook(export_liquidation_detail_report([common], lines, str(self.target / 'detail')), data_only=True)
        sheet = book['Détail']
        self.assertEqual([100, -10, 90], [sheet.cell(row, sheet.max_column).value for row in (7, 8, 9)])
        self.assertFalse([area for area in sheet.merged_cells.ranges if area.max_row > 6], 'merged cells cannot be filtered')

    def test_the_analysis_leaves_sales_without_weight_out_of_the_average_price(self):
        common = {'company': 'Atlas Export', 'client': 'Client Nord', 'doc_date': '2026-01-20', 'liquidation_amount': 1000, 'net_amount': 800}
        lines = [
            {**common, 'liquidation_id': 1, 'line_type': 'Vente', 'net_weight': 1000, 'line_amount': 900},
            {**common, 'liquidation_id': 1, 'line_type': 'Vente', 'net_weight': 0, 'line_amount': 100},
            {**common, 'liquidation_id': 2, 'line_type': 'Vente', 'net_weight': 1000, 'line_amount': 1100},
            {**common, 'liquidation_id': 2, 'line_type': 'Déduction avant commission', 'line_amount': 100},
        ]
        rows = [{**common, 'liquidation_id': number} for number in (1, 2)]
        book = load_workbook(export_liquidation_detail_report(rows, lines, str(self.target / 'analysis')), data_only=True)
        self.assertEqual([(1000, 0.9, None), (1000, 1.1, 0.8)], [row[-3:] for row in book['Synthèse'].iter_rows(7, 8, values_only=True)])
        client = next(row for row in book['Analyse'].iter_rows(values_only=True) if row[0] == 'Client Nord')
        self.assertEqual((2, 2000, 1.0, 2000), client[1:5])


class ClientAccountTests(DocumentTestCase):
    def test_money_received_without_a_trailer_is_taken_off_the_balance(self):
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.save_payment(self.payment_payload(400, invoice_id))
        self.repo.save_payment(self.payment_payload(50, payment_kind='UNASSIGNED'))
        account, = client_accounts(self.repo, today=date(2026, 3, 1))
        expected = account.total('expected')
        self.assertEqual((450, expected - 400, 50, expected - 450), (account.received, account.total('due'), account.to_deduct, account.balance))
        self.assertEqual(account.total('due'), sum(account.ages))
        self.assertEqual([], client_accounts(self.repo, 'Autre société'))

        sheet = load_workbook(export_client_balances_report([account], str(self.target / 'balance')), data_only=True)['Balance âgée']
        self.assertEqual((expected - 400, -50, expected - 450, 'À encaisser'), tuple(cell.value for cell in sheet[7])[7:11])
        printed = ' '.join(self.printed(write_client_statement(self.repo, account, str(self.target / 'releve'))))
        self.assertIn('Montants reçus non encore affectés à une remorque -50,00', printed)
        self.assertIn('Solde à payer', printed)

    def test_an_invoice_of_the_shipment_is_not_added_to_that_of_the_liquidation(self):
        shipment_id, _liquidation_id, _invoice_id = self.make_invoiced_shipment()
        other = self.repo.save_invoice(self.invoice_payload(shipment_id, None, 700, invoice_no='F-900'))
        self.db.exec('UPDATE invoices SET shipment_id=? WHERE id=?', (shipment_id, other))
        listed, debt = self.repo.liquidation_records()[0], self.repo.debt_records()[0]
        self.assertEqual((listed['invoice_total'], listed['transfer_due']), (debt['invoice_total'], debt['due']))

    def test_the_situation_of_a_shipment_says_what_comes_next(self):
        done, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        waiting = self.shipment(77)

        def steps() -> dict:
            return {row['id']: row for row in self.repo.shipment_situation_rows([done, waiting])}

        due = steps()[done]['due']
        self.assertGreater(due, 0)
        self.repo.save_payment(self.payment_payload(due, invoice_id))
        self.assertEqual((due, 0), (steps()[done]['received'], steps()[done]['due']))
        self.assertEqual((0, 0), (steps()[waiting]['has_liquidation'], steps()[waiting]['due']))


if __name__ == '__main__':
    unittest.main()
