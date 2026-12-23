"""The three user guides, and the one the program opens."""
from __future__ import annotations

import sys
import unittest

from support import ROOT, DatabaseTestCase, discard, qt_app

sys.path.insert(0, str(ROOT / 'tools'))
import make_user_guides  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from app.branding import USER_GUIDES  # noqa: E402
from app.qt_ui import i18n, main_window  # noqa: E402
from app.qt_ui.dialogs.update_center_dialog import UpdateCenterDialog  # noqa: E402
from app.qt_ui.widgets.attachments import AttachmentManagerDialog  # noqa: E402
from app.version import APP_VERSION  # noqa: E402


class LanguageTestCase(DatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        qt_app()
        self.addCleanup(i18n.set_lang, i18n.get_lang())


class GuideTests(LanguageTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guides = {}
        for language in USER_GUIDES:
            guide = make_user_guides.Guide(language)
            guide.text = guide.html() + guide.cover()   # a label that does not exist stops here
            cls.guides[language] = guide

    def test_the_three_texts_have_the_same_chapters_figures_tables_and_labels(self) -> None:
        english = self.guides['en']
        for language, guide in self.guides.items():
            for name in ('shape', 'figures', 'keys'):
                self.assertEqual(getattr(english, name), getattr(guide, name), f'{language}: {name}')

    def test_no_mark_of_the_texts_is_left_on_the_pages(self) -> None:
        for language, guide in self.guides.items():
            for mark in ('[[', '{ref', '**', '`', '{version}'):
                self.assertNotIn(mark, guide.text.split('</style>', 1)[1], f'{language}: {mark}')

    def test_the_printed_guides_are_those_of_this_version(self) -> None:
        for language, name in USER_GUIDES.items():
            document = PdfReader(ROOT / 'docs' / name)
            self.assertEqual(language, document.root_object['/Lang'])
            self.assertIn(APP_VERSION, document.pages[0].extract_text(), name)
            self.assertEqual(len(self.guides[language].chapters), sum(not isinstance(item, list) for item in document.outline))

    def test_the_program_opens_the_guide_of_its_language(self) -> None:
        for language, name in (*USER_GUIDES.items(), ('es', USER_GUIDES['en'])):
            i18n.set_lang(language)
            self.assertTrue(str(main_window._resolve_user_guide_path()).endswith(name), language)


class WindowTextTests(LanguageTestCase):
    def assert_buttons_are_whole(self, dialog, language: str) -> None:
        dialog.show()
        qt_app().processEvents()
        for button in dialog.findChildren(QPushButton):
            if button.isVisible():
                needed = button.fontMetrics().horizontalAdvance(button.text())
                self.assertLess(needed, button.width(), f'{language}: {button.text()}')

    def test_no_button_is_cut_in_any_language(self) -> None:
        shipment = self.repo.save_shipment(self.shipment_payload())
        for language in ('fr', 'en', 'es', 'ar'):
            i18n.set_lang(language)
            for make in (lambda: AttachmentManagerDialog(self.repo, 'shipment', shipment, '001/2026'), lambda: UpdateCenterDialog(self.db)):
                dialog = make()
                try:
                    self.assert_buttons_are_whole(dialog, language)
                finally:
                    discard(dialog)

    def test_a_value_inserted_in_an_arabic_text_keeps_its_order(self) -> None:
        i18n.set_lang('ar')
        self.assertEqual('\u206813 200.00 EUR\u2069', i18n.isolated('13 200.00 EUR'))
        self.assertIn('\u2068R-1001\u2069', i18n.tr('dlg_attachment_manager_head', entity='R-1001'))
        i18n.set_lang('fr')
        self.assertEqual('13 200.00 EUR', i18n.isolated('13 200.00 EUR'))


if __name__ == '__main__':
    unittest.main()
