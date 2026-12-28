"""The colours of the interface: four sets, chosen in the settings and kept for each Windows user.

A new colour is a field of ``Palette`` with a value in each set. The documents made by the program
do not follow this choice: see ``app/report_palette.py``.
"""
from __future__ import annotations

import weakref
from dataclasses import dataclass, fields

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid


@dataclass(frozen=True)
class Palette:
    # Surfaces
    window: str           # behind the pages
    base: str             # behind the dialogs
    sidebar: str
    card: str
    card_end: str         # bottom of the gradient of a card
    card_alt: str         # every second row
    card_soft: str        # under the mouse
    field: str
    field_focus: str
    button_top: str
    button_end: str
    head: str             # headings of the tables
    pressed: str
    divider: str
    # Text
    text: str
    muted: str
    note: str             # small explanations
    disabled: str
    sidebar_text: str
    sidebar_muted: str
    on_tint: str          # on a coloured button under the mouse
    # Accents
    accent: str           # main buttons, with white text
    accent_hover: str
    highlight: str        # headings, links, borders
    tint: str             # selected row, soft fills
    value: str            # amounts
    mark: str             # names of attachments, newer versions
    strip_top: str        # side of the figures of the dashboard
    strip_middle: str
    strip_end: str
    # States
    success: str
    warning: str
    danger: str
    success_text: str
    warning_text: str
    warning_hover: str
    danger_text: str
    veil: str             # thin lines drawn over any surface
    border: float         # how strong the lines around the cards are


RIND = Palette(
    window='#0E1F16', base='#0E1F16', sidebar='#08160E', card='#13291D', card_end='#10241A', card_alt='#183224', card_soft='#214230',
    field='#173022', field_focus='#1C3A29', button_top='#214230', button_end='#183224', head='#214230', pressed='#08160E', divider='#29503A',
    text='#F5ECDF', muted='#A9B8A6', note='#B7C4B2', disabled='#A9B8A6', sidebar_text='#F5ECDF', sidebar_muted='#A9B8A6', on_tint='#FFFFFF',
    accent='#1F7A41', accent_hover='#155C30', highlight='#8BD09A', tint='#8BD09A', value='#EBCF9F', mark='#EBCF9F',
    strip_top='#8BD09A', strip_middle='#3E9A5C', strip_end='#1F7A41', success='#4FC3A1', warning='#E3B341', danger='#F0808A',
    success_text='#7AD6BA', warning_text='#ECC76E', warning_hover='#F0CD78', danger_text='#F5A3AA', veil='#FFFFFF', border=0.11,
)
NIGHT = Palette(
    window='#161918', base='#161918', sidebar='#0F1110', card='#1E2220', card_end='#1B1F1D', card_alt='#242926', card_soft='#303733',
    field='#222724', field_focus='#282E2B', button_top='#303733', button_end='#242926', head='#303733', pressed='#0F1110', divider='#363E39',
    text='#F3EBDF', muted='#A5ABA4', note='#B3B8B1', disabled='#A5ABA4', sidebar_text='#F3EBDF', sidebar_muted='#A5ABA4', on_tint='#FFFFFF',
    accent='#1F7A41', accent_hover='#155C30', highlight='#8BD09A', tint='#8BD09A', value='#EBCF9F', mark='#EBCF9F',
    strip_top='#8BD09A', strip_middle='#3E9A5C', strip_end='#1F7A41', success='#4FC3A1', warning='#E3B341', danger='#F0808A',
    success_text='#7AD6BA', warning_text='#ECC76E', warning_hover='#F0CD78', danger_text='#F5A3AA', veil='#FFFFFF', border=0.11,
)
MORNING = Palette(
    window='#F8F1E6', base='#F8F1E6', sidebar='#0B3B20', card='#FEFBF6', card_end='#FCF8F1', card_alt='#F7F0E4', card_soft='#EDE3D2',
    field='#FEFBF6', field_focus='#FFFFFF', button_top='#F3EADB', button_end='#EDE3D2', head='#EDE3D2', pressed='#E0D4C0', divider='#2A5A3C',
    text='#1F2E24', muted='#56655A', note='#56655A', disabled='#56655A', sidebar_text='#FBF3EA', sidebar_muted='#B9CDB9', on_tint='#1F2E24',
    accent='#1F7A41', accent_hover='#155C30', highlight='#17653A', tint='#1F7A41', value='#8A4F12', mark='#8A4F12',
    strip_top='#8BD09A', strip_middle='#3E9A5C', strip_end='#1F7A41', success='#1C7350', warning='#85590F', danger='#B3343F',
    success_text='#1C6647', warning_text='#7A500B', warning_hover='#6B4508', danger_text='#A32B37', veil='#000000', border=0.22,
)
CLASSIC = Palette(   # until Oudex 4.7
    window='#131C2E', base='#080E1C', sidebar='#131C2E', card='#0E1628', card_end='#0C1422', card_alt='#111D30', card_soft='#172338',
    field='#111C32', field_focus='#13213A', button_top='#152133', button_end='#0E1A28', head='#0E1E30', pressed='#080E1C', divider='#283348',
    text='#DDE6F5', muted='#7A92B8', note='#A7B4C8', disabled='#8B9DC0', sidebar_text='#DDE6F5', sidebar_muted='#7A92B8', on_tint='#FFFFFF',
    accent='#0EA5E9', accent_hover='#0284C7', highlight='#38BDF8', tint='#0EA5E9', value='#FFD336', mark='#FFB900',
    strip_top='#818CF8', strip_middle='#6366F1', strip_end='#4F46E5', success='#10B981', warning='#F59E0B', danger='#EF4444',
    success_text='#6EE7B7', warning_text='#FFD08A', warning_hover='#FCD34D', danger_text='#FCA5A5', veil='#FFFFFF', border=0.09,
)
PALETTES = {'night': NIGHT, 'rind': RIND, 'morning': MORNING, 'classic': CLASSIC}   # as in the settings; the first is the default
DEFAULT = 'night'
_SETTING = 'ui/palette'


def rgba(colour: str, opacity: float) -> str:
    """``#RRGGBB`` seen through, for a style sheet."""
    red, green, blue = (int(colour[place:place + 2], 16) for place in (1, 3, 5))
    return f'rgba({red},{green},{blue},{opacity:.2f})'


class PaletteManager(QObject):
    paletteChanged = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        name = str(QSettings('Oudex', 'Oudex').value(_SETTING, DEFAULT) or DEFAULT)
        self.name = name if name in PALETTES else DEFAULT
        self._painted: list[tuple[weakref.ref, str]] = []

    def choose(self, name: str) -> None:
        if name not in PALETTES or name == self.name:
            return
        self.name = name
        QSettings('Oudex', 'Oudex').setValue(_SETTING, name)
        self._painted = self._still_there()
        for widget, style in self._painted:
            widget().setStyleSheet(_filled(style))
        self.paletteChanged.emit(name)

    def _still_there(self, but: QWidget | None = None) -> list[tuple[weakref.ref, str]]:
        return [(widget, style) for widget, style in self._painted if widget() is not None and widget() is not but and isValid(widget())]

    def paint(self, widget: QWidget, style: str) -> None:
        self._painted = self._still_there(but=widget)
        self._painted.append((weakref.ref(widget), style))
        widget.setStyleSheet(_filled(style))


_MANAGER = PaletteManager()


def manager() -> PaletteManager:
    return _MANAGER


def current() -> Palette:
    return PALETTES[_MANAGER.name]


def _filled(style: str) -> str:
    palette = current()
    for field in fields(palette):
        style = style.replace(f'@{field.name}@', str(getattr(palette, field.name)))
    return style


def paint(widget: QWidget, style: str) -> None:
    """A style of its own for one widget, where ``@muted@`` is that colour of the palette. It follows the choice of the user."""
    _MANAGER.paint(widget, style)
