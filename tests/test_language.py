"""Translations, and the interface shown from right to left in Arabic."""
from __future__ import annotations

import ast
import re
import string
import unittest
from unittest import mock

from support import ROOT, DatabaseTestCase, discard, qt_app

from PySide6.QtCore import QDate, QEvent, QPoint, Qt
from PySide6.QtGui import QFontDatabase, QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu, QToolTip

from app.qt_ui import i18n
from app.qt_ui.dialogs.common import NoWheelComboBox, StatusComboBox, date_edit, line, money_spin
from app.qt_ui.dialogs.shipment_form_dialog import ShipmentFormDialog
from app.qt_ui.models.table_model import RecordTableModel
from app.qt_ui.pages.invoices_page import InvoicesPage
from app.qt_ui.pages.payments_page import PaymentsPage
from app.qt_ui.pages.shipments_page import ShipmentsPage
from app.qt_ui.theme import _latin_stylesheet, build_stylesheet
from app.qt_ui.widgets.cards import SummaryChip
from app.qt_ui.widgets.table import DataTable

LANGUAGES = ('fr', 'en', 'es', 'ar')
LEFT_TO_RIGHT = '\u202a'   # what mixed_text() puts before Latin text


def placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


class TranslationTests(unittest.TestCase):
    def test_every_text_exists_in_the_four_languages(self) -> None:
        keys = set().union(*(i18n.TRANSLATIONS[lang] for lang in LANGUAGES))
        for lang in LANGUAGES:
            self.assertEqual(set(), {key for key in keys if not i18n.TRANSLATIONS[lang].get(key)}, lang)

    def test_every_text_has_the_same_placeholders_in_each_language(self) -> None:
        for key, french in i18n.TRANSLATIONS['fr'].items():
            for lang in LANGUAGES[1:]:
                self.assertEqual(placeholders(french), placeholders(i18n.TRANSLATIONS[lang][key]), f'{key} ({lang})')

    def test_every_text_used_by_the_program_is_defined(self) -> None:
        missing = []
        for path in (ROOT / 'app').rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
                if isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(node.func, 'attr', '')) == 'tr' and node.args:
                    key = node.args[0]
                    if isinstance(key, ast.Constant) and key.value and key.value not in i18n.TRANSLATIONS['fr']:
                        missing.append(f'{path.name}:{node.lineno}: {key.value}')
        self.assertEqual([], missing)
        self.assertEqual(set(), set(i18n.TEXT_KEYS.values()) - set(i18n.TRANSLATIONS['fr']))

    def test_no_file_contains_wrongly_decoded_text(self) -> None:
        """An accented letter turned into two others, or into U+FFFD: a file was saved in another encoding."""
        damaged = re.compile('\u00c3[\u0080-\u00bf]|\u00c2[\u00a0-\u00bf]|\u00e2\u20ac|\u00d8[\u00a7-\u00bf]|\ufffd')
        found = []
        for folder in ('app', 'tests', 'templates'):
            for path in (ROOT / folder).rglob('*'):
                if path.suffix in ('.py', '.md', '.json', '.svg'):
                    for number, text in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                        if damaged.search(text):
                            found.append(f'{path.name}:{number}: {text.strip()[:80]}')
        self.assertEqual([], found)


class ArabicTestCase(DatabaseTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = qt_app()

    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(i18n.set_lang, 'fr')
        i18n.set_lang('ar')


class ArabicStyleTests(ArabicTestCase):
    def test_the_whole_interface_uses_the_formal_typeface_in_one_scale(self) -> None:
        family, size = i18n.arabic_font()
        arabic, latin = build_stylesheet(), _latin_stylesheet()
        self.assertEqual({f"'{family}'"}, set(re.findall(r'font-family: ([^;]+);', arabic)))
        self.assertNotIn('letter-spacing', arabic, 'it cuts the joined letters')
        sizes = [[float(value) for value in re.findall(r'font-size: ([\d.]+)pt', style)] for style in (latin, arabic)]
        self.assertEqual(len(sizes[0]), len(sizes[1]))
        for before, after in zip(*sizes):
            self.assertAlmostEqual(before * size / i18n.LATIN_SIZE, after, delta=0.051)
        self.assertEqual(family, self.app.font().family())

    def test_margins_and_borders_change_sides(self) -> None:
        arabic, latin = build_stylesheet(), _latin_stylesheet()
        for one, other in (('left', 'right'), ('right', 'left')):
            for kind in ('border', 'margin', 'padding'):
                self.assertEqual(latin.count(f'{kind}-{one}:'), arabic.count(f'{kind}-{other}:'))
        for four in re.findall(r'padding:' + r' ([^\s;]+)' * 4 + ';', latin):
            self.assertIn('padding: {0} {3} {2} {1};'.format(*four), arabic)

    def test_latin_languages_keep_their_font(self) -> None:
        i18n.set_lang('en')
        self.assertEqual(_latin_stylesheet(), build_stylesheet())
        self.assertNotEqual(i18n.arabic_font()[0], self.app.font().family())

    def test_a_computer_without_the_first_typeface_uses_the_next_formal_one(self) -> None:
        self.addCleanup(i18n.arabic_font.cache_clear)
        for installed, expected in (
            (['Arial', 'Traditional Arabic', 'Times New Roman'], 'Traditional Arabic'),
            (['Arial', 'Tahoma'], 'Times New Roman'),
        ):
            i18n.arabic_font.cache_clear()
            with mock.patch.object(i18n, 'QFontDatabase', mock.Mock(spec=QFontDatabase, families=lambda names=installed: names)):
                self.assertEqual(expected, i18n.arabic_font()[0])


class ArabicTextTests(ArabicTestCase):
    def test_latin_names_and_amounts_keep_their_own_order(self) -> None:
        for text in ('13 200.00', '055/2026 | R 3413 BCN', 'Client Nord'):
            self.assertEqual(LEFT_TO_RIGHT + text, i18n.mixed_text(text)[:1 + len(text)])
        self.assertEqual('الشحنات', i18n.mixed_text('الشحنات'))
        i18n.set_lang('fr')
        self.assertEqual('13 200.00', i18n.mixed_text('13 200.00'))

    def test_fields_start_on_the_right_and_dates_stay_in_iso_order(self) -> None:
        for field in (line('R-1001'), money_spin(2, 5), date_edit('2026-08-04')):
            self.assertTrue(field.alignment() & Qt.AlignRight, type(field).__name__)
            self.assertTrue(field.alignment() & Qt.AlignAbsolute, type(field).__name__)
        date = date_edit('2026-08-04')
        self.assertEqual('2026-08-04', date.text())
        self.assertEqual(Qt.LeftToRight, date.layoutDirection(), 'from right to left Qt shows 04-08-2026')
        self.assertEqual(QDate(2026, 8, 4), date.date())
        i18n.set_lang('fr')
        self.assertTrue(line('x').alignment() & Qt.AlignLeft)

    def test_statuses_are_translated_but_stored_in_french(self) -> None:
        model = RecordTableModel([{'key': 'status'}, {'key': 'client'}], [{'status': 'Non Payée', 'client': 'Partielle'}])
        self.assertEqual(i18n.TRANSLATIONS['ar']['status_value_unpaid'], model.index(0, 0).data())
        self.assertEqual('Partielle', model.index(0, 1).data(), 'the name of a client is never translated')
        statuses = StatusComboBox(['Payée', 'Non Payée'])
        statuses.setCurrentIndex(1)
        self.assertEqual('Non Payée', statuses.currentText())

    def test_totals_stand_one_currency_per_line_on_the_right(self) -> None:
        chip = SummaryChip('المجموع', '120.00 EUR | 50.00 MAD')
        self.assertEqual('120.00 EUR\n50.00 MAD', chip.value_lbl.text())
        self.assertTrue(chip.value_lbl.alignment() & Qt.AlignRight)


class ListTests(ArabicTestCase):
    def open(self, page_class):
        page = page_class(self.repo)
        self.addCleanup(discard, page)
        page.resize(1126, 700)
        page.show()
        self.app.processEvents()
        return page

    def two_shipments(self) -> tuple[int, int]:
        first = self.repo.save_shipment(self.shipment_payload())
        return first, self.repo.save_shipment(self.shipment_payload(export_no='002/2026', trailer_no='R-2002', date='2026-01-06'))

    def test_the_saved_row_is_selected_in_every_language(self) -> None:
        _first, second = self.two_shipments()
        page = self.open(ShipmentsPage)
        for lang in LANGUAGES:
            with self.subTest(lang=lang):
                i18n.set_lang(lang)
                page.table.clearSelection()
                page.refresh(select_id=second)
                self.assertEqual(second, page.selected_record()['id'])
                self.assertEqual(1, len(page.table.selectionModel().selectedRows()))

    def test_a_right_click_selects_the_row_under_the_mouse(self) -> None:
        self.two_shipments()
        page = self.open(ShipmentsPage)
        clicked = page.proxy.index(1, 0)

        class ClosedMenu(QMenu):
            def exec(self, _position):
                pass

        with mock.patch('app.qt_ui.pages.shipments_page.QMenu', ClosedMenu):
            page._open_context_menu(page.table.visualRect(clicked).center())
        self.assertEqual(clicked.data(Qt.UserRole)['id'], page.selected_record()['id'])

    def test_a_width_chosen_by_the_user_survives_a_refresh(self) -> None:
        self.two_shipments()
        page = self.open(ShipmentsPage)
        column = next(i for i, spec in enumerate(page.columns) if not spec.get('stretch'))
        page.table.setColumnWidth(column, 251)
        page.refresh()
        self.assertEqual(251, page.table.columnWidth(column))

    def test_the_status_stays_inside_the_window_and_whole(self) -> None:
        for page_class in (ShipmentsPage, InvoicesPage):
            page = self.open(page_class)
            page.resize(1330, 700)
            self.app.processEvents()
            table = page.table
            status = next(i for i, spec in enumerate(page.columns) if spec['key'] == 'status')
            self.assertGreaterEqual(table.columnWidth(status), table.horizontalHeader().sectionSizeHint(status), page_class)
            self.assertEqual(table.viewport().width(), sum(table.columnWidth(i) for i in range(len(page.columns))), page_class)

    def test_the_shipment_statuses_of_a_new_database_are_translated(self) -> None:
        for language in ('en', 'es', 'ar'):
            i18n.set_lang(language)
            for status in self.repo.shipment_status_labels():
                self.assertNotEqual(status, i18n.tr_text(status), language)

    def test_columns_are_wider_with_the_larger_arabic_letters(self) -> None:
        page = self.open(PaymentsPage)
        fixed = [i for i, spec in enumerate(page.columns) if spec.get('width') and not spec.get('stretch')]
        arabic = [page.table.columnWidth(i) for i in fixed]
        i18n.set_lang('fr')
        self.app.processEvents()
        french = [page.table.columnWidth(i) for i in fixed]
        self.assertTrue(all(wide >= narrow for wide, narrow in zip(arabic, french)), (arabic, french))

    def test_only_a_cut_cell_shows_its_text_beside_the_mouse(self) -> None:
        table = DataTable()
        self.addCleanup(discard, table)
        table.setModel(RecordTableModel([{'key': 'a'}, {'key': 'b'}], [{'a': 'a very long name that does not fit', 'b': 'x'}]))
        table.apply_columns([{'key': 'a', 'width': 80}, {'key': 'b', 'width': 80}])
        table.resize(400, 200)
        table.show()
        for column, expected in ((0, True), (1, False)):
            QToolTip.hideText()
            QTest.qWait(400)   # a hidden tip stays for a moment
            position = table.visualRect(table.model().index(0, column)).center()
            table.viewportEvent(QHelpEvent(QEvent.ToolTip, position, table.viewport().mapToGlobal(position)))
            self.assertEqual(expected, 'very long name' in QToolTip.text() and QToolTip.isVisible(), column)


class WindowWidthTests(ArabicTestCase):
    def test_a_long_entry_widens_the_opened_list_but_not_the_window(self) -> None:
        short, long = NoWheelComboBox(), NoWheelComboBox()
        short.addItems(['A'])
        long.addItems(['A', 'a client whose name is much longer than any of the others ' * 3])
        self.assertEqual(short.sizeHint().width(), long.sizeHint().width())

    def test_the_shipment_window_fits_on_a_laptop_screen(self) -> None:
        dialog = ShipmentFormDialog(self.repo)
        self.addCleanup(discard, dialog)
        self.assertLessEqual(dialog.minimumWidth(), 1366 - 60)
        self.assertLessEqual(dialog.minimumHeight(), 728 - 60)
        self.assertEqual(QPoint(0, 0), dialog.rect().topLeft())


if __name__ == '__main__':
    unittest.main()
