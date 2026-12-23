"""Files made from several records: merged PDF, liquidation PDF, copies of attachments, Excel reports."""
from __future__ import annotations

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
from app.exporters import export_table_to_excel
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
        self.assertEqual((' =1+1', 'ab', 3), tuple(sheet.cell(2, column).value for column in (1, 2, 3)))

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
        rows = [[cell.value for cell in row] for row in load_workbook(self.target / 'paiements.xlsx').active.iter_rows()]
        self.assertEqual(['2026-01-20', '2026-01-25'], [row[0] for row in rows[1:3]])
        self.assertEqual([
            ['Indicateur', 'Valeur'], ['Total virements', '500.00'], ['Affecté liquidations', '500.00'], ['Hors liquidations', '0.00'],
            ['Frais bancaires', '0.00'], ['Reçu banque', '500.00'],
        ], [row[-2:] for row in rows[4:]])


if __name__ == '__main__':
    unittest.main()
