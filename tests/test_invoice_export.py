"""Client invoices: which template a company gets, and what is printed on it."""
from __future__ import annotations

import json
import re
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, DatabaseTestCase, qt_app, real_home

from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QPainter, QPalette
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.invoice_data import address_lines, city_line, display_number, load_invoice
from app.invoice_template_export import ExcelSession, ExcelUnavailable, export_invoice_excel, export_invoice_filename, export_invoice_pdf
from app.invoice_templates import STANDARD_CODE, company_key, load_templates, template_for_company, user_folder
from app.qt_ui.dialogs.company_form_dialog import CompanyFormDialog


class ExportTestCase(DatabaseTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = qt_app()

    def setUp(self) -> None:
        super().setUp()
        self.db.exec(
            "UPDATE companies SET address='12 rue du Port, Nouakchott', nif='00112233', rc='778/2026', bank_name='Banque Demo', "
            "rib='00018000010000000000123', swift='DEMOMRMR' WHERE id=?", (self.company_id,),
        )
        self.db.exec(
            "UPDATE clients SET address='Calle Mayor 9, 4B 08001', city='Barcelona', country='Spain', nif='B123' WHERE id=?", (self.client_id,),
        )

    def make_invoice(self, items: list[dict] | None = None, trailer: str = 'R-1001', **changes) -> int:
        shipment_id = self.repo.save_shipment(self.shipment_payload(trailer_no=trailer))
        items = items or [{'description': 'Tomates', 'unit': 'Kg', 'qty': 23456, 'unit_price': 0.8095, 'total': 18987.63}]
        items = [{**item, 'shipment_id': shipment_id} for item in items]
        payload = self.invoice_payload(shipment_id, None, items=items, invoice_no='ATL-N°12-2026', **changes)
        return self.repo.save_invoice(payload)

    def add_template(self, name: str, **changes) -> Path:
        """A template of the user's own, made from the standard one."""
        folder = user_folder(self.db)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / 'templates' / 'Template_Standard.xlsx', folder / f'{name}.xlsx')
        data = json.loads((ROOT / 'templates' / 'Template_Standard.json').read_text(encoding='utf-8'))
        data.update({'code': name.upper(), 'workbook': f'{name}.xlsx', **changes})
        path = folder / f'{name}.json'
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return path

    def sheet(self, invoice_id: int):
        path = export_invoice_excel(self.db, invoice_id, str(self.folder / 'facture.xlsx')).path
        return load_workbook(path)['FACTURE']


class TemplateChoiceTests(ExportTestCase):
    def chosen(self, **company) -> str:
        templates, problems = load_templates(self.db)
        self.assertEqual([], problems)
        return template_for_company({'name': 'Atlas Export', **company}, templates).code

    def test_every_template_of_the_program_can_be_used(self):
        templates, problems = load_templates(self.db)
        self.assertEqual([], problems)
        self.assertEqual(STANDARD_CODE, templates[0].code)
        for template in templates:
            with self.subTest(template.code):
                self.assertIn(template.sheet, load_workbook(template.workbook, read_only=True).sheetnames)

    def test_a_company_without_letterhead_gets_the_standard_model(self):
        self.assertEqual(STANDARD_CODE, self.chosen())
        self.assertEqual(STANDARD_CODE, self.chosen(invoice_template='UNKNOWN'))

    def test_a_letterhead_is_found_by_name_or_by_tax_number(self):
        self.add_template('Atlas', companies=['ATLAS EXPORT'], tax_ids=['00112233'])
        self.assertEqual('ATLAS', self.chosen())
        self.assertEqual('ATLAS', self.chosen(name='Atlas-Export S.A.R.L'))
        self.assertEqual('ATLAS', self.chosen(name='Nouveau nom', nif='0011 2233'))

    def test_a_letterhead_is_never_used_for_another_company(self):
        """The bank account printed on it is not theirs."""
        self.add_template('Atlas', companies=['ATLAS EXPORT'])
        self.add_template('Boreal', companies=['BOREAL TRADE'])
        self.assertEqual(STANDARD_CODE, self.chosen(name='Cap Vert', invoice_template='ATLAS'))
        self.assertEqual('BOREAL', self.chosen(name='Boreal Trade', invoice_template='ATLAS'))

    def test_a_model_without_letterhead_can_be_chosen_by_any_company(self):
        self.add_template('Simple', aliases=['ANCIEN'])
        self.assertEqual('SIMPLE', self.chosen(invoice_template='simple'))
        self.assertEqual('SIMPLE', self.chosen(invoice_template='ANCIEN'))

    def test_the_users_template_replaces_the_one_of_the_program(self):
        self.add_template('Standard')
        template = template_for_company({'name': 'Atlas Export'}, load_templates(self.db)[0])
        self.assertEqual(user_folder(self.db) / 'Standard.xlsx', Path(template.workbook))

    def test_an_unusable_description_is_reported_and_the_others_still_load(self):
        self.add_template('Champ', cells={'B2': '{unknown_field}'})
        self.add_template('Cellule', total='F-22')
        self.add_template('Classeur', workbook='absent.xlsx')
        (user_folder(self.db) / 'Casse.json').write_text('{"code": ', encoding='utf-8')
        templates, problems = load_templates(self.db)
        self.assertIn(STANDARD_CODE, [template.code for template in templates])
        self.assertEqual(['Casse.json', 'Cellule.json', 'Champ.json', 'Classeur.json'], [problem.split(' : ')[0] for problem in problems])
        self.assertIn('unknown_field', problems[2])

    def test_legal_forms_do_not_change_the_company(self):
        self.assertEqual(company_key('ATLAS S.A'), company_key('Atlas'))
        self.assertNotEqual(company_key('ATLAS EXPORT'), company_key('ATLAS IMPORT'))
        self.assertNotEqual('', company_key('S.A'))


class InvoiceDataTests(ExportTestCase):
    def test_the_company_letters_are_not_printed_in_the_number(self):
        self.assertEqual('Facture N°12-2026', display_number('ATL-N°12-2026'))
        self.assertEqual('Facture 015/2026', display_number('FACTURE 015/2026').capitalize())
        self.assertEqual('Facture N°12-NORD-2026.pdf', export_invoice_filename('ATL-N°12-NORD-2026', '.pdf'))
        self.assertEqual('Facture 015-2026.xlsx', export_invoice_filename('015/2026', 'xlsx'))

    def test_addresses_are_split_without_cutting_a_flat_number(self):
        self.assertEqual(('Calle Mayor 9, 4B', '08001'), address_lines({'address': 'Calle Mayor 9, 4B 08001'}))
        self.assertEqual(('Ligne un', 'Ligne deux'), address_lines({'address': 'Ligne un\nLigne deux'}))
        self.assertEqual(('', ''), address_lines({}))

    def test_the_country_is_not_repeated_after_the_city(self):
        self.assertEqual('Barcelona Spain', city_line({'city': 'Barcelona', 'country': 'Spain'}))
        self.assertEqual('Barcelona, SPAIN', city_line({'city': 'Barcelona, SPAIN', 'country': 'Spain'}))

    def test_the_invoice_is_addressed_to_the_partner_when_asked(self):
        invoice_id = self.make_invoice()
        self.assertEqual('Client Nord', load_invoice(self.db, invoice_id).recipient['name'])
        self.db.exec("UPDATE invoices SET invoice_recipient_mode='partner', invoice_recipient_id=? WHERE id=?", (self.partner_id, invoice_id))
        self.assertEqual('Partenaire Sud', load_invoice(self.db, invoice_id).recipient['name'])

    def test_discount_and_vat_are_part_of_the_total(self):
        invoice_id = self.make_invoice([{'description': 'Vente', 'qty': 1000, 'unit_price': 1, 'total': 1000}])
        self.db.exec("UPDATE invoices SET total_ht=1000, discount_rate=10, vat_rate=20, is_ht=0 WHERE id=?", (invoice_id,))
        invoice = load_invoice(self.db, invoice_id)
        self.assertEqual([('Remise 10 %', -100.0), ('TVA 20 %', 180.0)], [(line.description, line.amount) for line in invoice.adjustments])
        self.assertEqual(1080.0, invoice.total)
        self.assertTrue(invoice.with_vat)

    def test_the_word_objet_is_not_printed_twice(self):
        self.assertEqual('Vente tomates', load_invoice(self.db, self.make_invoice(notes='Objet:  Vente\ntomates')).subject)


class WorkbookTests(ExportTestCase):
    """The workbook as it is filled in on a computer without Excel."""

    def setUp(self) -> None:
        super().setUp()
        self.without_excel()

    def test_values_are_written_where_the_template_wants_them(self):
        sheet = self.sheet(self.make_invoice(notes='Vente tomates'))
        expected = {
            'B2': 'Atlas Export', 'B6': 'Facture N°12-2026', 'E8': 'Date : 12/01/2026', 'B11': 'Client Nord', 'B12': 'Calle Mayor 9, 4B',
            'B13': '08001', 'B14': 'Barcelona Spain', 'B15': 'NIF : B123', 'B17': 'Objet : Vente tomates', 'E17': 'Camion : R-1001',
            'B20': 'Tomates', 'C20': 'Kg', 'D20': 23456, 'E20': 0.8095, 'F20': 18987.63, 'F22': 18987.63,
            'B24': 'RIB BANQUE', 'B25': 'Banque : Banque Demo', 'B26': 'RIB : 00018000010000000000123', 'B27': 'SWIFT : DEMOMRMR',
            'A32': 'NIF : 00112233  -  RC : 778/2026',
        }
        self.assertEqual(expected, {cell: sheet[cell].value for cell in expected})
        self.assertEqual(['0', '#,##0.000', '#,##0.00', '#,##0.00'], [sheet[cell].number_format for cell in ('D20', 'E20', 'F20', 'F22')])

    def test_the_result_says_that_excel_was_missing(self):
        result = export_invoice_excel(self.db, self.make_invoice(), str(self.folder / 'sans extension'))
        self.assertTrue(result.without_excel)
        self.assertEqual(str(self.folder / 'sans extension.xlsx'), result.path)

    def test_missing_information_leaves_no_empty_label(self):
        self.db.exec("UPDATE companies SET rc=NULL, bank_name='', rib=NULL, swift=NULL WHERE id=?", (self.company_id,))
        self.db.exec("UPDATE clients SET nif='', city='', country='' WHERE id=?", (self.client_id,))
        sheet = self.sheet(self.make_invoice())
        self.assertEqual([None] * 6, [sheet[cell].value for cell in ('B14', 'B15', 'B24', 'B25', 'B26', 'B27')])
        self.assertEqual('NIF : 00112233', sheet['A32'].value)

    def test_texts_stay_texts(self):
        sheet = self.sheet(self.make_invoice([{'description': '=1+1', 'unit': 'Kg', 'qty': 10, 'unit_price': 1, 'total': 10}], trailer='1905-07'))
        self.assertEqual(('=1+1', 's'), (sheet['B20'].value, sheet['B20'].data_type))
        self.assertEqual('Camion : 1905-07', sheet['E17'].value)

    def test_more_lines_than_the_template_move_the_rest_down(self):
        items = [{'description': f'Produit {n}', 'unit': 'Kg', 'qty': 100, 'unit_price': n, 'total': 100.0 * n} for n in range(1, 6)]
        sheet = self.sheet(self.make_invoice(items))
        self.assertEqual([f'Produit {n}' for n in range(1, 6)], [sheet[f'B{row}'].value for row in range(20, 25)])
        self.assertEqual(1500, sheet['F26'].value)
        self.assertIn('MONTANT TOTAL', sheet['B26'].value)
        self.assertEqual('RIB BANQUE', sheet['B28'].value)
        self.assertEqual(sheet['F20'].border.bottom.style, sheet['F24'].border.bottom.style)

    def test_a_deduction_is_only_a_label_and_an_amount(self):
        sheet = self.sheet(self.make_invoice([
            {'description': 'Vente', 'unit': 'Kg', 'qty': 1000, 'unit_price': 20, 'total': 20000},
            {'description': 'Déduction avance', 'unit': 'FF', 'qty': 1, 'unit_price': -15000, 'total': -15000},
        ]))
        self.assertEqual(['Déduction avance', None, None, None, -15000], [sheet[f'{column}21'].value for column in 'BCDEF'])
        self.assertEqual(5000, sheet['F23'].value)

    def test_the_template_names_the_product_of_the_first_line_only(self):
        self.add_template('Atlas', companies=['ATLAS EXPORT'], designation='Produit maison')
        sheet = self.sheet(self.make_invoice([
            {'description': 'Vente', 'unit': 'Kg', 'qty': 1000, 'unit_price': 1, 'total': 1000},
            {'description': 'Emballage', 'unit': 'Kg', 'qty': 10, 'unit_price': 1, 'total': 10},
        ]))
        self.assertEqual(['Produit maison', 'Emballage'], [sheet['B20'].value, sheet['B21'].value])

    def test_the_currency_and_the_vat_are_printed(self):
        invoice_id = self.make_invoice(currency_code='USD')
        self.db.exec("UPDATE invoices SET vat_rate=20, is_ht=0 WHERE id=?", (invoice_id,))
        sheet = self.sheet(invoice_id)
        labels = ' '.join(str(sheet[cell].value) for cell in ('E19', 'F19', 'B23'))
        self.assertIn('USD', labels)
        self.assertNotIn('Euro', labels)
        self.assertIn('TTC', labels)

    def test_a_trailer_is_never_cut_in_two(self):
        """Long lists wrap between two trailers, not inside "R 7073 BCH"."""
        invoice_id = self.make_invoice(trailer='R 7073 BCH')
        for number in range(8001, 8007):
            other = self.repo.save_shipment(self.shipment_payload(export_no=f'{number}/2026', trailer_no=f'R {number} BCH'))
            self.db.exec("INSERT INTO invoice_shipment_links(invoice_id,shipment_id,active) VALUES(?,?,1)", (invoice_id, other))
        value = self.sheet(invoice_id)['E17'].value
        self.assertIn('\n', value)
        self.assertEqual(6, len(re.findall(r'R\u00a080\d\d\u00a0BCH', value)))

    def test_the_logo_is_placed_on_the_standard_model(self):
        invoice_id = self.make_invoice()
        self.assertEqual(0, len(self.sheet(invoice_id)._images))
        Image.new('RGB', (400, 100), 'navy').save(self.folder / 'marque.jpg')
        self.db.set_company_logo(self.company_id, str(self.folder / 'marque.jpg'))
        picture = self.sheet(invoice_id)._images[0]
        self.assertEqual(4.0, round(picture.anchor.ext.width / picture.anchor.ext.height, 1))

    def test_an_invoice_without_lines_is_refused(self):
        invoice_id = self.make_invoice()
        self.db.exec("UPDATE invoice_items SET active=0 WHERE invoice_id=?", (invoice_id,))
        with self.assertRaisesRegex(ValueError, 'aucune ligne'):
            self.sheet(invoice_id)

    @unittest.skipUnless(sys.platform == 'win32', 'files in use can be replaced on this system')
    def test_a_file_open_in_another_program_is_not_lost(self):
        target = self.folder / 'facture.xlsx'
        target.write_bytes(b'open elsewhere')
        with open(target, 'rb'):
            result = export_invoice_excel(self.db, self.make_invoice(), str(target))
        self.assertEqual(str(self.folder / 'facture_1.xlsx'), result.path)
        self.assertEqual(b'open elsewhere', target.read_bytes())
        self.assertEqual([], list(self.folder.glob('*.part')))


class SimplePdfTests(ExportTestCase):
    """The PDF drawn by the program itself when Excel is missing."""

    def setUp(self) -> None:
        super().setUp()
        self.without_excel()

    def export(self, invoice_id: int) -> str:
        return export_invoice_pdf(self.db, invoice_id, str(self.folder / 'facture.pdf')).path

    def test_everything_is_printed(self):
        printed = ' '.join(PdfReader(self.export(self.make_invoice(notes='Vente tomates'))).pages[0].extract_text().split())
        for expected in ('Atlas Export', 'Facture N°12-2026', '12/01/2026', 'Client Nord', 'Objet : Vente tomates', 'R-1001',
                         'Tomates', '23 456', '0,810', '18 987,63', 'RIB : 00018000010000000000123'):
            self.assertIn(expected, printed)

    def test_the_text_is_black_when_windows_is_in_dark_mode(self):
        previous = self.app.palette()
        dark = QPalette(previous)
        dark.setColor(QPalette.Text, QColor('white'))
        dark.setColor(QPalette.WindowText, QColor('white'))
        self.app.setPalette(dark)
        self.addCleanup(self.app.setPalette, previous)

        document = QPdfDocument()
        self.addCleanup(document.close)
        document.load(self.export(self.make_invoice()))
        page = QImage(QSize(1200, 1700), QImage.Format_RGB32)   # large enough for thin letters to be drawn in full
        page.fill(QColor('white'))
        painter = QPainter(page)
        painter.drawImage(0, 0, document.render(0, page.size()))
        painter.end()
        black = sum(page.pixelColor(x, y).lightness() < 60 for x in range(60, 1140) for y in range(300, 1000))
        self.assertGreater(black, 500)

    def test_a_long_invoice_continues_under_its_headings(self):
        items = [{'description': f'Produit {n}', 'unit': 'Kg', 'qty': 100, 'unit_price': 1, 'total': 100} for n in range(60)]
        pages = [page.extract_text() for page in PdfReader(self.export(self.make_invoice(items))).pages]
        with_lines = [page for page in pages if 'Produit' in page.replace('\t', ' ')]
        self.assertGreater(len(with_lines), 1)
        for page in with_lines:
            self.assertIn('Désignation', page)


class ExcelTests(ExportTestCase):
    """The same invoice through Microsoft Excel, when this computer has it."""

    def test_formats_and_texts(self):
        with real_home():
            session = ExcelSession()
            self.addCleanup(session.close)
            try:
                session.app
            except ExcelUnavailable as exc:
                self.skipTest(f'Microsoft Excel: {exc}')
            invoice_id = self.make_invoice(trailer='1905-07')
            workbook = export_invoice_excel(self.db, invoice_id, str(self.folder / 'facture.xlsx'), session)
            document = export_invoice_pdf(self.db, invoice_id, str(self.folder / 'facture.pdf'), session)
        self.assertFalse(workbook.without_excel or document.without_excel)

        sheet = load_workbook(workbook.path)['FACTURE']
        self.assertEqual((23456, 0.8095, 18987.63), tuple(sheet[cell].value for cell in ('D20', 'E20', 'F20')))
        self.assertEqual(['0', '#,##0.000', '#,##0.00'], [sheet[cell].number_format for cell in ('D20', 'E20', 'F20')])
        self.assertEqual('Camion : 1905-07', sheet['E17'].value)

        pages = PdfReader(document.path).pages
        self.assertEqual(1, len(pages))
        printed = pages[0].extract_text()
        self.assertIn('1905-07', printed)
        self.assertRegex(printed, r'18\D?987[.,]63')   # in the notation of this Windows
        self.assertRegex(printed, r'(?<!\d)0[.,]810(?!\d)')


class CompanyWindowTests(ExportTestCase):
    @staticmethod
    def picture_size(path: str) -> tuple[int, int]:
        with Image.open(path) as picture:
            return picture.size

    def setUp(self) -> None:
        super().setUp()
        self.messages: list[str] = []
        for level in ('critical', 'warning'):
            patcher = mock.patch.object(QMessageBox, level, lambda _parent, _title, text, *_: self.messages.append(str(text)))
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_window_names_the_template_really_used(self):
        self.add_template('Atlas', companies=['ATLAS EXPORT'])
        self.add_template('Boreal', companies=['BOREAL TRADE'])
        window = CompanyFormDialog(self.repo, self.company_id)
        self.assertIn('ATLAS (ATLAS EXPORT)', window.template_hint.text())
        window.invoice_template.setCurrentText('BOREAL')
        self.assertIn('BOREAL', window.template_hint.text())
        self.assertIn('ATLAS (ATLAS EXPORT)', window.template_hint.text())
        window.name.setText('Cap Vert')
        self.assertIn(STANDARD_CODE, window.template_hint.text())
        self.assertNotIn('ATLAS (', window.template_hint.text())

    def test_a_template_that_no_longer_exists_stays_recorded(self):
        self.db.exec("UPDATE companies SET invoice_template='ANCIEN' WHERE id=?", (self.company_id,))
        CompanyFormDialog(self.repo, self.company_id).accept()
        self.assertEqual('ANCIEN', self.db.val('SELECT invoice_template FROM companies WHERE id=?', (self.company_id,)))

    def test_the_logo_is_kept_replaced_and_removed(self):
        def open_with(path) -> CompanyFormDialog:
            window = CompanyFormDialog(self.repo, self.company_id)
            with mock.patch.object(QFileDialog, 'getOpenFileName', return_value=(str(path), '')):
                window.logo.choose_button.click()
            window.accept()
            return window

        Image.new('RGB', (300, 90), 'green').save(self.folder / 'un.png')
        open_with(self.folder / 'un.png')
        stored = self.db.company_logo_abs(self.company_id)
        self.assertEqual((300, 90), self.picture_size(stored))

        CompanyFormDialog(self.repo, self.company_id).accept()   # nothing touched: the logo stays
        self.assertEqual(stored, self.db.company_logo_abs(self.company_id))

        (self.folder / 'faux.png').write_text('not a picture', encoding='utf-8')
        open_with(self.folder / 'faux.png')
        self.assertEqual(1, len(self.messages))
        self.assertIn('faux.png', self.messages[0])
        self.assertEqual((300, 90), self.picture_size(stored))

        window = CompanyFormDialog(self.repo, self.company_id)
        window.logo.remove_button.click()
        window.accept()
        self.assertEqual('', self.db.company_logo_abs(self.company_id) or '')
        self.assertFalse(Path(stored).exists())


if __name__ == '__main__':
    unittest.main()
