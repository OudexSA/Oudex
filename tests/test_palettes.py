"""The colours of the interface: the choice in the settings, and what stays readable with each set."""
from __future__ import annotations

import re
import unittest
from dataclasses import fields

import support

from PySide6.QtWidgets import QLabel

from app.qt_ui import palettes
from app.qt_ui.main_window import OudexMainWindow
from app.qt_ui.theme import build_stylesheet


def contrast(first: str, second: str) -> float:
    def light(colour: str) -> float:
        parts = [int(colour[place:place + 2], 16) / 255 for place in (1, 3, 5)]
        red, green, blue = (part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
    low, high = sorted((light(first), light(second)))
    return (high + 0.05) / (low + 0.05)


class PaletteTests(support.DatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        support.qt_app()
        self.addCleanup(palettes.manager().choose, palettes.manager().name)

    def test_the_first_palette_is_the_default(self) -> None:
        self.assertEqual(palettes.DEFAULT, next(iter(palettes.PALETTES)))
        self.assertEqual(palettes.DEFAULT, palettes.PaletteManager().name)

    def test_texts_are_readable_with_every_new_palette(self) -> None:
        for name, palette in palettes.PALETTES.items():
            if name == 'classic':   # kept as it was
                continue
            pairs = [('#FFFFFF', palette.accent), ('#FFFFFF', palette.accent_hover), (palette.sidebar_text, palette.sidebar), (palette.sidebar_muted, palette.sidebar)]
            texts = ('text', 'muted', 'note', 'highlight', 'value', 'mark', 'success', 'warning', 'danger', 'success_text', 'warning_text', 'danger_text')
            pairs += [(getattr(palette, text), back) for text in texts for back in (palette.card, palette.card_alt, palette.window)]
            for text, back in pairs:
                with self.subTest(palette=name, text=text, back=back):
                    self.assertGreaterEqual(contrast(text, back), 4.5)

    def test_every_palette_fills_the_style_sheet(self) -> None:
        for name in palettes.PALETTES:
            palettes.manager().choose(name)
            style = build_stylesheet()
            self.assertIn(palettes.current().accent, style)
            self.assertEqual([], re.findall(r'@\w+@|colours\.', style))
        self.assertTrue(all(getattr(palette, field.name) not in ('', None) for palette in palettes.PALETTES.values() for field in fields(palette)))

    def test_the_choice_changes_the_open_window_and_is_kept(self) -> None:
        window = OudexMainWindow(self.db)
        self.addCleanup(support.discard, window)
        window.switchTo(window._page_map['invoices'])   # opened before the choice
        opened = [window.current_page()._page, window._page_map['dashboard']._page]
        window.switchTo(window._page_map['settings'])
        page = window.current_page()._page
        for name in ('night', 'morning', 'classic', 'rind'):
            page.palette_buttons[name].click()
            colours = palettes.PALETTES[name]
            self.assertEqual(name, palettes.PaletteManager().name)   # what the next start reads
            self.assertEqual([name], [key for key, button in page.palette_buttons.items() if button.isChecked()])
            for styled in (window, page, *opened):
                self.assertEqual(build_stylesheet(), styled.styleSheet())
            self.assertIn(colours.note, page.info_label.styleSheet())
            self.assertIn(colours.sidebar, window.navigationInterface.panel.styleSheet())
        page.palette_buttons['rind'].click()
        self.assertTrue(page.palette_buttons['rind'].isChecked())

    def test_a_deleted_widget_is_forgotten(self) -> None:
        label = QLabel()
        palettes.paint(label, 'color: @text@;')
        support.discard(label)
        palettes.manager().choose('night')

    def test_an_unknown_choice_gives_the_default(self) -> None:
        from PySide6.QtCore import QSettings
        kept = QSettings('Oudex', 'Oudex').value('ui/palette')
        QSettings('Oudex', 'Oudex').setValue('ui/palette', 'removed')
        self.addCleanup(QSettings('Oudex', 'Oudex').setValue, 'ui/palette', kept or palettes.DEFAULT)
        self.assertEqual(palettes.DEFAULT, palettes.PaletteManager().name)


if __name__ == '__main__':
    unittest.main()
