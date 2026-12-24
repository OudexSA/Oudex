# -*- coding: utf-8 -*-
from __future__ import annotations

import re
from pathlib import Path

from .i18n import LATIN_SIZE, arabic_font, is_rtl

_ICONS = (Path(__file__).resolve().parent / 'assets' / 'icons').as_posix()


def build_stylesheet() -> str:
    """Style sheet of the program, in the font of the current language."""
    return _arabic_stylesheet(_latin_stylesheet()) if is_rtl() else _latin_stylesheet()


def _arabic_stylesheet(stylesheet: str) -> str:
    """The same style from right to left, in the Arabic typeface with every size enlarged alike."""
    family, size = arabic_font()
    stylesheet = re.sub(r'font-family:[^;]+;', f"font-family: '{family}';", stylesheet)
    stylesheet = re.sub(r'letter-spacing:[^;]+;', '', stylesheet)   # it would cut the joined letters
    stylesheet = re.sub(r'font-size: ([\d.]+)pt', lambda found: f'font-size: {float(found[1]) * size / LATIN_SIZE:.1f}pt', stylesheet)
    # Qt turns the layouts round, but not the margins and borders of a style sheet.
    other_side = {'left': 'right', 'right': 'left'}
    stylesheet = re.sub(r'(border|margin|padding)-(left|right):', lambda found: f'{found[1]}-{other_side[found[2]]}:', stylesheet)
    one = r'([^\s;]+)'
    return re.sub(rf'(padding|margin): {one} {one} {one} {one};', r'\1: \2 \5 \4 \3;', stylesheet)


def _latin_stylesheet() -> str:
    # ── Premium "Deep Slate + Cyan/Teal" palette ─────────────────────────────
    # Deep rich graphite-slate backgrounds with vivid sky-teal accent system.
    # Cards lift off with warm slate gradients.
    # Clean, modern, enterprise-grade aesthetic.

    BG          = '#080E1C'   # deepest graphite-navy — premium, rich
    CARD        = '#0E1628'   # floating card background — warm slate
    CARD_ALT    = '#111D30'   # alternate rows / inner panels
    CARD_SOFT   = '#172338'   # hover-level surfaces
    CARD_GRAD   = '#0C1422'   # card gradient end — deep-rich bottom
    BORDER      = 'rgba(56,189,248,0.09)'    # ultra-subtle teal card border
    BORDER_BTN  = 'rgba(56,189,248,0.25)'    # teal-tinted button border
    BORDER_INPUT= 'rgba(56,189,248,0.20)'    # teal-tinted input border
    TEXT        = '#DDE6F5'   # cool-white — sharp on dark slate
    MUTED       = '#7A92B8'   # slate-blue muted secondary text
    ACCENT      = '#0EA5E9'   # vivid sky-teal — the hero accent
    ACCENT2     = '#38BDF8'   # lighter sky-teal for highlights
    ACCENT_HOVER= '#0284C7'   # deeper teal on hover / pressed
    ACCENT_SOFT = 'rgba(14,165,233,0.14)'    # very soft teal fill
    ACCENT_MED  = 'rgba(14,165,233,0.28)'    # medium teal fill
    SUCCESS     = '#10B981'   # vivid emerald green
    SUCCESS_SOFT= 'rgba(16,185,129,0.15)'
    WARNING     = '#F59E0B'   # rich amber
    WARNING_SOFT= 'rgba(245,158,11,0.15)'
    DANGER      = '#EF4444'   # clear red
    DANGER_SOFT = 'rgba(239,68,68,0.15)'
    SEL_ROW     = 'rgba(14,165,233,0.20)'
    HOV_ROW     = 'rgba(14,165,233,0.09)'

    font_family = "'Segoe UI', 'Inter', 'Arial'"
    base_font_size = f'{LATIN_SIZE}pt'
    small_font_size = '9pt'
    section_font_size = '10.5pt'
    page_title_size = '14pt'
    app_title_size = '16pt'

    return f"""
/* ── Base ──────────────────────────────────────────────────── */
QWidget {{
    color: {TEXT};
    font-family: {font_family};
    font-size: {base_font_size};
    selection-background-color: {ACCENT};
    selection-color: white;
    background: transparent;
}}
QMainWindow, QDialog, #RootWidget {{
    background-color: {BG};
}}
QDialog > QWidget,
QDialog QScrollArea,
QDialog QScrollArea > QWidget > QWidget {{
    background-color: {BG};
}}
QScrollArea#PageScrollArea,
QScrollArea#DialogScrollArea,
QScrollArea#SidebarScrollArea {{
    border: none;
    background: transparent;
}}
QWidget#PageScrollContent,
QWidget#SideBar {{
    background: transparent;
}}
QFrame, QLabel {{
    background: transparent;
}}

/* ── Sidebar: same background as window, NO border ─────────── */
#SideBar {{
    background: {BG};
    border: none;
}}

/* ── qfluentwidgets NavigationInterface: unified bg, no borders */
NavigationInterface,
NavigationPanel,
NavigationWidget {{
    background: {BG};
    border: none;
}}

/* ── Nav items: compact height & tighter spacing ──────────────── */
NavigationPushButton {{
    font-family: {font_family};
    font-size: {small_font_size};
    font-weight: 600;
    color: {TEXT};
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    min-height: 34px;
    max-height: 34px;
    padding: 0 10px;
    margin: 1px 5px;
    text-align: left;
}}
NavigationPushButton:hover {{
    background: {ACCENT_SOFT};
    border-color: {ACCENT_MED};
    color: {TEXT};
}}
NavigationPushButton:pressed {{
    background: {ACCENT_MED};
}}
NavigationSeparator {{
    background: {BORDER};
    max-height: 1px;
    margin: 3px 10px;
}}

/* ── Section titles ─────────────────────────────────────────── */
#SectionTitle {{
    font-size: {section_font_size};
    font-weight: 700;
    color: {TEXT};
    background: transparent;
    padding-top: 10px;
    padding-bottom: 8px;
    margin-top: 4px;
    letter-spacing: 0.5px;
    border-bottom: 1px solid {BORDER};
}}

/* ── PanelCard: premium floating card ─────────────────────── */
#PanelCard, #MetricCard, #DetailCard, #ToolbarFrame {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {CARD}, stop:1 {CARD_GRAD});
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
#TopBar {{
    background: transparent;
    border: none;
    border-radius: 0px;
}}
#MetricCard {{
    min-height: 72px;
    border-left: 3px solid {ACCENT};
}}
#MetricCard[compact='true'] {{
    min-height: 62px;
    border-left: 3px solid {ACCENT};
}}
#MetricCard:hover, #PanelCard:hover {{
    border-color: {ACCENT};
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {CARD_SOFT}, stop:1 {CARD_GRAD});
}}
#InlineFilterHost, #AttachmentFilterHost, #ActionHost {{
    background: transparent;
    border: none;
}}
QToolTip {{
    background: {CARD};
    color: {TEXT};
    border: 1px solid {BORDER_BTN};
    border-radius: 6px;
    padding: 5px 10px;
    font-size: {small_font_size};
}}

/* ── Typography ─────────────────────────────────────────────── */
#FieldLabel {{
    color: {MUTED};
    font-size: {small_font_size};
    font-weight: 600;
    background: transparent;
    padding: 0 2px;
}}
#AppTitle {{
    font-size: {app_title_size};
    font-weight: 800;
    color: {TEXT};
    letter-spacing: 0.5px;
}}
#AppIdentity {{
    background: transparent;
    border-bottom: 1px solid rgba(255,255,255,0.06);
    margin-bottom: 2px;
}}
#AppSubtitle {{
    font-size: 8.2pt;
    font-weight: 600;
    color: {MUTED};
    letter-spacing: 0.15px;
}}
#PageTitle {{
    font-size: {page_title_size};
    font-weight: 700;
    color: {TEXT};
    letter-spacing: 0.3px;
}}
#SectionTitle {{
    font-size: {section_font_size};
    font-weight: 700;
    color: {TEXT};
    letter-spacing: 0.5px;
}}
#Muted {{
    color: {MUTED};
    font-size: {small_font_size};
}}
#MetricTitle {{
    color: {MUTED};
    font-size: 8.8pt;
    font-weight: 600;
    letter-spacing: 0.4px;
}}
#MetricTitleCompact {{
    color: {MUTED};
    font-size: 8.4pt;
    font-weight: 600;
    letter-spacing: 0.3px;
}}
#MetricPrefix {{
    color: {MUTED};
    font-size: {small_font_size};
    font-weight: 600;
}}
#SidebarFooter {{
    color: {TEXT};
    font-size: 8.8pt;
    font-weight: 600;
}}
#SidebarFooterMuted {{
    color: {MUTED};
    font-size: 8.3pt;
}}
#SidebarLanguage {{
    background: transparent;
    border: none;
    color: {MUTED};
    font-size: {small_font_size};
    font-weight: 600;
    padding: 0 4px 0 0;
    text-align: left;
    min-height: 22px;
}}
#SidebarLanguage:hover {{
    background: transparent;
    border: none;
    color: {TEXT};
}}
#Success {{ color: {SUCCESS}; font-weight: 700; }}
#Warning {{ color: {WARNING}; font-weight: 700; }}
#Danger  {{ color: {DANGER};  font-weight: 700; }}
#MetricValue {{
    font-size: 18pt;
    font-weight: 800;
    color: #FFD336;
}}
#MetricValueCompact {{
    font-size: 16pt;
    font-weight: 800;
    color: #FFD336;
}}
#MetricSubtitle {{
    font-size: 9.4pt;
    font-weight: 700;
}}
#MetricSubtitle[tone='success'] {{
    color: {SUCCESS};
}}
#MetricSubtitle[tone='muted'] {{
    color: {MUTED};
}}
#MetricSubtitleCompact {{
    font-size: 8.8pt;
    font-weight: 700;
}}
#MetricSubtitleCompact[tone='success'] {{
    color: {SUCCESS};
}}
#MetricSubtitleCompact[tone='muted'] {{
    color: {MUTED};
}}
#SummaryValue {{
    font-size: 10pt;
    font-weight: 800;
    color: #FFD336;
}}
#SummaryChip {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 {CARD_ALT}, stop:1 {CARD});
    border: 1px solid {BORDER};
    border-radius: 10px;
}}

/* ── Nav buttons (fallback sidebar) ────────────────────────── */
#NavButton {{
    text-align: left;
    padding: 9px 12px;
    border-radius: 10px;
    border: 1px solid transparent;
    background: transparent;
    color: {TEXT};
    font-weight: 600;
}}
#NavButton:hover {{
    background: {ACCENT_SOFT};
    border-color: {ACCENT_MED};
}}
#NavButton[active='true'] {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 {ACCENT}, stop:1 {ACCENT_HOVER});
    color: white;
}}

/* ── Push buttons ───────────────────────────────────────────── */
QPushButton {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #152133, stop:1 #0E1A28);
    border: 1px solid {BORDER_BTN};
    border-radius: 8px;
    padding: 0 14px;
    font-weight: 600;
    font-size: {small_font_size};
    color: {TEXT};
    min-height: 32px;
    max-height: 32px;
    min-width: 0px;
    letter-spacing: 0.2px;
}}
QPushButton#WideAction {{
    min-width: 220px;
}}
QPushButton#TopBarBtn {{
    background: transparent;
    border: 1px solid {BORDER_BTN};
    color: {MUTED};
    padding: 0 12px;
    border-radius: 8px;
    font-size: {small_font_size};
}}
QPushButton#TopBarBtn:hover {{
    background: {CARD_SOFT};
    border-color: {ACCENT};
    color: {TEXT};
}}
QPushButton#RefreshBtn {{
    background: transparent;
    border: 1px solid {BORDER_BTN};
    color: {MUTED};
    border-radius: 7px;
    font-size: 12pt;
    font-weight: 700;
    padding: 0;
}}
QPushButton#RefreshBtn:hover {{
    background: {CARD_SOFT};
    border-color: {ACCENT};
    color: {ACCENT};
}}
#DevFooterFrame {{
    border-top: 1px solid {BORDER};
    padding-top: 4px;
    margin-top: 4px;
}}
#SidebarFooter {{
    font-size: {small_font_size};
    font-weight: 600;
    color: {TEXT};
}}
#SidebarFooterMuted {{
    font-size: 8pt;
    color: {MUTED};
}}
QPushButton:hover {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {CARD_SOFT}, stop:1 #172338);
    border-color: {ACCENT};
    color: {TEXT};
}}
QPushButton:pressed {{
    background: #080E1C;
}}
QPushButton#PrimaryBtn, QPushButton#PrimaryAction {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 {ACCENT}, stop:1 {ACCENT_HOVER});
    border-color: {ACCENT};
    color: white;
    letter-spacing: 0.3px;
}}
QPushButton#PrimaryBtn:hover, QPushButton#PrimaryAction:hover {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 {ACCENT2}, stop:1 {ACCENT});
    border-color: {ACCENT2};
}}
QPushButton#AttentionAction {{
    color: {WARNING};
    font-weight: 700;
}}
QPushButton#AttentionAction:hover {{
    color: #FCD34D;
    border-color: {WARNING};
    background: {WARNING_SOFT};
}}
QPushButton#DangerBtn {{
    background: {DANGER_SOFT};
    border-color: rgba(239,68,68,0.45);
    color: #FCA5A5;
    font-weight: 700;
}}
QPushButton#DangerBtn:hover {{
    background: rgba(239,68,68,0.28);
    border-color: {DANGER};
    color: white;
}}
QPushButton#SuccessBtn, QPushButton#NewBtn {{
    background: {SUCCESS_SOFT};
    border-color: rgba(16,185,129,0.45);
    color: #6EE7B7;
    font-weight: 700;
}}
QPushButton#SuccessBtn:hover, QPushButton#NewBtn:hover {{
    background: rgba(16,185,129,0.28);
    border-color: {SUCCESS};
    color: white;
}}
QPushButton#SidebarLanguage {{
    background: transparent;
    border: none;
    color: {MUTED};
    font-size: {small_font_size};
    font-weight: 600;
    padding: 0 4px 0 0;
    text-align: left;
    min-height: 22px;
}}
QPushButton#SidebarLanguage:hover {{
    background: transparent;
    border: none;
    color: {TEXT};
}}

/* ── Inputs ─────────────────────────────────────────────────── */
QLineEdit, QPlainTextEdit, QTextEdit, QDateEdit, QSpinBox, QDoubleSpinBox {{
    background: #111C32;
    border: 1px solid {BORDER_INPUT};
    border-radius: 9px;
    padding: 0 10px;
    color: {TEXT};
    min-height: 32px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
QDateEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1.5px solid {ACCENT};
    border-color: {ACCENT};
    background: #13213A;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    width: 20px;
    border: none;
    background: transparent;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; }}
QDateEdit::drop-down {{
    subcontrol-origin: border;
    subcontrol-position: center right;
    width: 26px;
    border: none;
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{_ICONS}/chevron-up.svg"); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{_ICONS}/chevron-down.svg"); width: 9px; height: 9px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url("{_ICONS}/chevron-down.svg"); width: 12px; height: 12px; }}
QSpinBox#TinyOrderSpin {{
    min-width: 54px;
    max-width: 54px;
    min-height: 24px;
    max-height: 26px;
    padding: 0 4px;
    font-size: 8.6pt;
    font-weight: 700;
}}
QSpinBox#TinyOrderSpin::up-button,
QSpinBox#TinyOrderSpin::down-button {{
    width: 13px;
}}
#OrderHintLabel {{
    color: {MUTED};
    font-size: 8.7pt;
    font-weight: 600;
}}
#OrderHelpLabel {{
    color: {MUTED};
    font-size: 8.8pt;
    font-weight: 600;
    padding-left: 2px;
}}
QPlainTextEdit {{
    padding: 8px 10px;
    min-height: 72px;
}}

/* ── Form labels (left side of QFormLayout) ─────────────────── */
QFormLayout QLabel {{
    color: {MUTED};
    font-size: 9.5pt;
    padding-right: 6px;
    background: transparent;
}}

/* ── QDialogButtonBox ────────────────────────────────────────── */
QDialogButtonBox {{
    background: transparent;
    border-top: 1px solid {BORDER};
    padding-top: 8px;
}}

/* ── QCheckBox ───────────────────────────────────────────────── */
QCheckBox {{
    spacing: 8px;
    color: {TEXT};
}}
QCheckBox::indicator, QTableView::indicator {{
    width: 17px;
    height: 17px;
    border-radius: 9px;
    border: 1px solid {BORDER_BTN};
    background: {CARD};
}}
QCheckBox::indicator:checked, QTableView::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
}}
QCheckBox::indicator:hover:!checked {{
    border-color: {ACCENT};
    background: {ACCENT_SOFT};
}}

/* ── Filter buttons ─────────────────────────────────────────── */
QPushButton#FilterButton {{
    min-width: 100px;
    min-height: 32px;
    max-height: 32px;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {CARD_ALT}, stop:1 {CARD});
    border: 1px solid {BORDER_BTN};
    border-radius: 8px;
    padding: 0 16px;
    font-size: {small_font_size};
    font-weight: 600;
    text-align: center;
}}
QPushButton#FilterButton:hover {{
    background: {CARD_SOFT};
    border-color: {ACCENT};
    color: {TEXT};
}}
QPushButton#FilterButton::menu-indicator {{
    image: none;
    width: 0px;
    height: 0px;
}}
#DocFilterGroup {{
    background: transparent;
    border: none;
    padding: 0;
}}
#DocFilterTitle {{
    color: {WARNING};
    font-weight: 700;
    font-size: {small_font_size};
    padding: 0 6px 0 4px;
    background: transparent;
    border: none;
}}
QPushButton#DocFilterButton {{
    border: 1px solid rgba(245,158,11,0.40);
    background: rgba(245,158,11,0.12);
    color: {WARNING};
    border-radius: 8px;
    font-weight: 700;
    font-size: {small_font_size};
    padding: 0 12px;
    min-height: 32px;
    max-height: 32px;
    text-align: center;
}}
QPushButton#DocFilterButton:hover {{
    background: rgba(245,158,11,0.22);
    border-color: rgba(245,158,11,0.70);
    color: #FFD08A;
}}
QPushButton#DocFilterButton:pressed {{
    background: rgba(245,158,11,0.30);
}}
QMenu#FilterMenu {{
    background: {CARD};
    border: 1px solid {BORDER_BTN};
    border-radius: 10px;
    color: {TEXT};
    padding: 4px;
}}
QMenu#FilterMenu::item {{
    padding: 7px 14px;
    border-radius: 7px;
}}
QMenu#FilterMenu::item:selected {{
    background: {ACCENT_SOFT};
    color: {TEXT};
}}
QMenu#FilterMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 4px 8px;
}}
QPushButton#FilterAction {{
    min-height: 32px;
    max-height: 32px;
}}

/* ── ComboBox ───────────────────────────────────────────────── */
QComboBox {{
    background: #111C32;
    border: 1px solid {BORDER_INPUT};
    border-radius: 9px;
    padding: 0 28px 0 10px;
    color: {TEXT};
    min-height: 32px;
}}
QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: {CARD};
    border: 1px solid {BORDER_BTN};
    border-radius: 9px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    outline: none;
}}

/* ── Tables: premium floating ────────────────────────────────── */
QTableView, QTableWidget {{
    background: {CARD};
    alternate-background-color: {CARD_ALT};
    border: 1px solid {BORDER};
    border-radius: 14px;
    outline: none;
    gridline-color: transparent;
    selection-background-color: {SEL_ROW};
    selection-color: {TEXT};
}}
QTableView::item, QTableWidget::item {{
    padding: 8px 12px;
    border: none;
}}
QTableView::item:hover, QTableWidget::item:hover {{
    background: {HOV_ROW};
}}
QHeaderView::section {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #0E1E30, stop:1 {CARD_ALT});
    color: {ACCENT2};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 9px 12px;
    font-weight: 700;
    font-size: 8.8pt;
    letter-spacing: 0.5px;
}}
QTableCornerButton::section {{
    background: {CARD_ALT};
    border: none;
    border-bottom: 1px solid {BORDER};
    border-right: 1px solid {BORDER};
}}

/* ── Tabs ───────────────────────────────────────────────────── */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 0 0 12px 12px;
    background: {CARD};
    top: -1px;
}}
QTabBar::tab {{
    background: {CARD_ALT};
    color: {MUTED};
    border: 1px solid {BORDER};
    border-bottom: none;
    border-radius: 9px 9px 0 0;
    padding: 8px 16px;
    margin-right: 3px;
    font-weight: 600;
    min-width: 92px;
    letter-spacing: 0.2px;
}}
QTabBar::tab:selected {{
    background: {CARD};
    color: {ACCENT2};
    border-bottom: 2px solid {ACCENT};
}}
QTabBar::tab:hover:!selected {{
    background: {CARD_SOFT};
    color: {TEXT};
}}

QTabWidget#ReferenceOuterTabs::pane {{
    border: 1px solid {BORDER};
    border-radius: 12px;
    background: {CARD};
    top: 6px;
}}
QTabWidget#ReferenceOuterTabs QTabBar {{
    qproperty-drawBase: 0;
}}
QTabWidget#ReferenceOuterTabs QTabBar::tab {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {CARD_ALT}, stop:1 {CARD});
    color: {TEXT};
    border: 1px solid {BORDER_BTN};
    border-radius: 8px;
    padding: 0 16px;
    margin-right: 8px;
    margin-bottom: 8px;
    min-width: 108px;
    min-height: 32px;
    max-height: 32px;
    font-size: {small_font_size};
    font-weight: 700;
}}
QTabWidget#ReferenceOuterTabs QTabBar::tab:selected {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 {ACCENT}, stop:1 {ACCENT_HOVER});
    border-color: {ACCENT};
    color: white;
}}
QTabWidget#ReferenceOuterTabs QTabBar::tab:hover:!selected {{
    background: {CARD_SOFT};
    border-color: {ACCENT};
    color: {TEXT};
}}

QTabWidget#ReferenceInnerTabs::pane {{
    border: none;
    background: transparent;
    top: 0px;
}}
QTabWidget#ReferenceInnerTabs QTabBar {{
    qproperty-drawBase: 0;
}}
QTabWidget#ReferenceInnerTabs QTabBar::tab {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {CARD_ALT}, stop:1 {CARD});
    color: {TEXT};
    border: 1px solid {BORDER_BTN};
    border-radius: 8px;
    padding: 0 12px;
    margin-right: 8px;
    margin-bottom: 8px;
    min-width: 84px;
    min-height: 32px;
    max-height: 32px;
    max-width: 142px;
    font-size: {small_font_size};
    font-weight: 650;
}}
QTabWidget#ReferenceInnerTabs QTabBar::tab:selected {{
    border: 1px solid rgba(245,158,11,0.40);
    background: rgba(245,158,11,0.12);
    color: {WARNING};
    font-weight: 700;
}}
QTabWidget#ReferenceInnerTabs QTabBar::tab:hover:!selected {{
    background: {CARD_SOFT};
    border-color: {ACCENT};
    color: {TEXT};
}}
QTabWidget#ReferenceInnerTabs QToolButton {{
    background: transparent;
    border: 1px solid rgba(245,158,11,0.30);
    border-radius: 8px;
    color: {WARNING};
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
    margin-bottom: 8px;
}}
QTabWidget#ReferenceInnerTabs QToolButton:hover {{
    background: rgba(245,158,11,0.22);
    border-color: rgba(245,158,11,0.70);
    color: #FFD08A;
}}

/* ── List ───────────────────────────────────────────────────── */
QListWidget {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 4px;
}}
QListWidget::item {{
    padding: 8px 8px;
    border-radius: 8px;
}}
QListWidget::item:selected {{
    background: {SEL_ROW};
    color: {TEXT};
}}
QListWidget::item:hover:!selected {{
    background: {HOV_ROW};
}}

/* ── Misc ───────────────────────────────────────────────────── */
QSplitter::handle {{
    background: transparent;
    width: 8px;
    height: 8px;
}}
QScrollBar:vertical {{
    border: none;
    background: transparent;
    width: 10px;
    margin: 4px 1px;
}}
QScrollBar::handle:vertical {{
    background: rgba(56,189,248,0.24);
    border: 1px solid rgba(56,189,248,0.18);
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(56,189,248,0.42);
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    border: none;
}}
QScrollBar:horizontal {{
    border: none;
    background: transparent;
    height: 10px;
    margin: 1px 4px;
}}
QScrollBar::handle:horizontal {{
    background: rgba(56,189,248,0.24);
    border: 1px solid rgba(56,189,248,0.18);
    border-radius: 5px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: rgba(56,189,248,0.42);
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    border: none;
}}
QStatusBar {{
    background: {BG};
    border-top: 1px solid {BORDER};
    color: {MUTED};
}}
QMenuBar {{
    background: {BG};
    color: {TEXT};
}}
QMenuBar::item:selected {{
    background: {CARD_ALT};
    border-radius: 6px;
}}
QMenu {{
    background: {CARD};
    border: 1px solid {BORDER_BTN};
    border-radius: 10px;
    padding: 5px;
}}
QMenu::item {{
    padding: 7px 16px;
    border-radius: 7px;
}}
QMenu::item:selected {{
    background: {ACCENT_SOFT};
    color: {TEXT};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 4px 8px;
}}

/* ── Content area: same background as window ─────────────────── */
QStackedWidget {{
    background-color: {BG};
    background: {BG};
    border: none;
}}

/* ── BasePage root ───────────────────────────────────────────── */
BasePage, QWidget#dashboard, QWidget#shipments,
QWidget#customs, QWidget#liquidations, QWidget#invoices,
QWidget#payments, QWidget#client_debts, QWidget#carrier_debts, QWidget#partner_view,
QWidget#partners, QWidget#settings {{
    background-color: {BG};
}}


#SidebarSearchEdit {{
    background: transparent;
    border: none;
    border-bottom: 1px solid rgba(255,255,255,0.07);
    border-radius: 0px;
    color: {TEXT};
    padding: 4px 2px 6px 2px;
    font-size: {small_font_size};
    selection-background-color: {ACCENT_SOFT};
}}
#SidebarSearchEdit:focus {{
    border: none;
    border-bottom: 1.5px solid {ACCENT};
    background: transparent;
}}
#SidebarSearchEdit::placeholder {{
    color: {MUTED};
}}
QPushButton#SearchIconBtn {{
    background: transparent;
    border: none;
    border-radius: 7px;
    color: {MUTED};
    font-size: 13pt;
    padding: 0;
}}
QPushButton#SearchIconBtn:hover {{
    border: none;
    color: {ACCENT2};
    background: transparent;
}}

/* ── qfluentwidgets NavigationInterface: unified bg, no borders */
NavigationInterface,
NavigationInterface > QFrame,
NavigationPanel,
NavigationPanel > QFrame,
NavigationWidget,
QFrame#NavigationPanel {{
    background: {BG};
    background-color: {BG};
    border: none;
    border-right: none;
}}

/* ── Permanently kill the Fluent hamburger / toggle button ──── */
NavigationToolButton {{
    max-width: 0px;
    max-height: 0px;
    min-width: 0px;
    min-height: 0px;
    border: none;
    padding: 0;
    margin: 0;
}}

/* ── QCalendarWidget ────────────────────────────────────────── */
QCalendarWidget {{
    background: {CARD};
    color: {TEXT};
}}
QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background: {BG};
    border-bottom: 1px solid rgba(255,255,255,0.08);
    padding: 4px;
}}
QCalendarWidget QToolButton {{
    background: transparent;
    color: {TEXT};
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 4px 8px;
    font-weight: 600;
    min-width: 24px;
    max-height: 28px;
}}
QCalendarWidget QToolButton:hover {{
    background: {ACCENT_SOFT};
    border-color: {ACCENT};
}}
QCalendarWidget QToolButton::menu-indicator {{ image: none; width: 0; }}
QCalendarWidget QSpinBox {{
    background: {CARD};
    border: 1px solid rgba(255,255,255,0.18);
    border-radius: 6px;
    color: {TEXT};
    padding: 2px 6px;
    min-height: 24px;
    selection-background-color: {ACCENT};
}}
QCalendarWidget QMenu {{
    background: {CARD};
    border: 1px solid rgba(255,255,255,0.20);
    border-radius: 10px;
    color: {TEXT};
    padding: 4px;
}}
QCalendarWidget QMenu::item {{ padding: 5px 14px; border-radius: 6px; }}
QCalendarWidget QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QCalendarWidget QAbstractItemView {{
    background: {CARD};
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: white;
    outline: none;
}}
QCalendarWidget QAbstractItemView:enabled {{
    background: {CARD};
    color: {TEXT};
    font-size: 9.5pt;
}}
QCalendarWidget QAbstractItemView:disabled {{
    color: rgba(139,157,192,0.30);
}}
QCalendarWidget QWidget {{ alternate-background-color: {CARD}; }}
QCalendarWidget QAbstractItemView::item {{
    border-radius: 6px;
    padding: 2px;
}}
QCalendarWidget QAbstractItemView::item:hover {{
    background: {ACCENT_SOFT};
}}
QCalendarWidget QAbstractItemView::item:selected {{
    background: {ACCENT};
    color: white;
}}

"""
