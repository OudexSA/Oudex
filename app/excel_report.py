"""The look of every Excel report: a dark title band with the key figures, then clean tables.

``Report`` holds the workbook, ``Sheet`` writes one sheet from top to bottom. The colours are those of
the interface. Dates and amounts are real dates and numbers, totals follow the filter of the table, and
each sheet prints on A4 pages with its headings repeated.
"""
from __future__ import annotations

import math
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from itertools import groupby
from typing import Any, Iterable, Sequence

try:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties
except ModuleNotFoundError:
    Workbook = ILLEGAL_CHARACTERS_RE = Alignment = Border = Font = PatternFill = Side = get_column_letter = PageSetupProperties = None

from app import report_palette as palette
from app.output_files import deliver, with_extension

FONT, SIZE = 'Segoe UI', 10
FORMATS = {
    'money': '#,##0.00;-#,##0.00;"–"', 'due': '#,##0.00;-#,##0.00;"–"', 'number': '#,##0.##', 'weight': '#,##0;-#,##0;"–"',
    'price': '#,##0.00#;-#,##0.00#;"–"', 'int': '#,##0;-#,##0;"–"', 'account': '0', 'date': 'dd/mm/yyyy', 'percent': '0%', 'rate': '0.00%', 'average': '#,##0.000',
}
AMOUNTS = {'money', 'due', 'number', 'weight', 'price', 'int', 'percent', 'rate', 'average'}
CENTERED = {'date', 'status', 'account', 'currency', 'id'}
WIDEST = {'text': 32, 'long': 72, 'status': 28, 'code': 27}
NARROWEST = 68      # of a whole sheet, so that the title band has room for its texts
_ISO_DATE = re.compile(r'(\d{4})-(\d{2})-(\d{2})')


@dataclass(frozen=True)
class Column:
    """``kind`` says how the values look; ``total`` adds them up; an ``optional`` column is left out when it says nothing."""
    title: str
    kind: str = 'text'
    total: bool = False
    optional: bool = False


@dataclass(frozen=True)
class Sum:
    """A key figure of the title band: the total of a column of the first table."""
    label: str
    column: str


@dataclass(frozen=True)
class Words:
    """The words that the report adds by itself."""
    total: str = 'TOTAL'
    exported: str = 'Exporté le'
    rows: str = '{count} ligne(s)'
    page: str = 'Page'
    currency: str = 'Devise'


def number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def safe_text(value: Any) -> str:
    """Text for a cell: Excel refuses control characters and reads "=..." as a formula."""
    text = ILLEGAL_CHARACTERS_RE.sub('', '' if value is None else str(value))
    return f' {text}' if text.startswith('=') else text


def currency_of(row: dict) -> str:
    """The currency of a record. The oldest ones have none: they are in euros."""
    return safe_text(row.get('currency')).strip() or 'EUR'


def money_text(value: Any) -> str:
    return f'{number(value):,.2f}'.replace(',', ' ').replace('.', ',')


def _cell_value(value: Any, kind: str) -> Any:
    if isinstance(value, tuple):    # a formula and its result
        return value
    if kind in AMOUNTS and value not in (None, ''):
        try:
            return float(value) if not isinstance(value, int) else value
        except (TypeError, ValueError):
            return safe_text(value)
    if kind == 'account' and str(value).isdigit():
        return int(value)
    if kind == 'date':
        match = _ISO_DATE.match(str(value or ''))
        if match:
            try:
                return date(*map(int, match.groups()))
            except ValueError:
                pass
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return safe_text(value) or None


def _shown(value: Any, kind: str) -> str:
    """About what Excel shows, to measure it."""
    if isinstance(value, tuple):
        value = value[1]
    if value is None:
        return ''
    if isinstance(value, date):
        return '00/00/0000'
    if isinstance(value, (int, float)):
        decimals = {'money': 2, 'due': 2, 'price': 3, 'average': 3}.get(kind, 0)
        return f'{value:,.{decimals}f}'
    return str(value)


def _width(text: str, bold: bool = False) -> float:
    """Width of a text in the unit of Excel columns."""
    total = sum(0.55 if char in " .,;:'|()ijltfI/-" else 1.28 if char.isupper() or char in 'mw' else 1.06 for char in text)
    return total * (1.07 if bold else 1)


def _folded(text: str, width: float) -> list[str]:
    """The text cut into lines that fit a column of this width, never inside a word or a reference."""
    room, lines = max(4, width - 2.5), []
    for part in text.split('\n'):
        line = ''
        for word in part.split(' '):
            if line and _width(f'{line} {word}') > room:
                lines.append(line)
                line = word
            else:
                line = f'{line} {word}' if line else word
        lines.append(line)
    return lines


def _lines(text: str, width: float) -> int:
    # Excel also cuts a word that is longer than the column.
    return sum(max(1, math.ceil(_width(line) / max(4, width - 1.5) - 0.02)) for line in _folded(text, width))


def _fill(color: str):
    return PatternFill('solid', fgColor=color)


def _font(color: str = palette.INK, size: float = SIZE, bold: bool = False, italic: bool = False):
    return Font(name=FONT, size=size, bold=bold, italic=italic, color=color)


class Report:
    def __init__(self, title: str, words: Words | None = None, rtl: bool = False) -> None:
        if Workbook is None:
            raise ModuleNotFoundError('openpyxl')
        self.title, self.words, self.rtl = title, words or Words(), rtl
        self.workbook = Workbook()
        self.workbook.remove(self.workbook.active)
        self.workbook.properties.creator = 'Oudex'
        self.workbook.properties.title = title
        self.now = datetime.now()
        self.results: dict[str, dict[str, float]] = {}

    def sheet(self, name: str) -> Sheet:
        clean = re.sub(r"[\[\]:*?/\\']+", ' ', safe_text(name)).strip()[:31] or 'Rapport'
        taken = {title.casefold() for title in self.workbook.sheetnames}
        unique, count = clean, 2
        while unique.casefold() in taken:
            unique, count = f'{clean[:27].rstrip()} {count}', count + 1
        return Sheet(self, self.workbook.create_sheet(unique))

    def save(self, path: str) -> str:
        """Return the path the file really has: a report that is still open in Excel is not replaced."""
        with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder:
            draft, built = os.path.join(folder, 'draft.xlsx'), os.path.join(folder, 'report.xlsx')
            self.workbook.save(draft)
            self._add_results(draft, built)
            return deliver(built, with_extension(path, '.xlsx'))

    def _add_results(self, draft: str, built: str) -> None:
        """Write the result beside each formula: phones, previews and Excel's protected view do not calculate."""
        parts = {f'xl/worksheets/sheet{index}.xml': self.results.get(name, {}) for index, name in enumerate(self.workbook.sheetnames, 1)}
        formula = re.compile(r'(<c r="([A-Z]+\d+)"[^>]*>)(<f>[^<]*</f>)<v\s*(?:/>|></v>)')
        with zipfile.ZipFile(draft) as source, zipfile.ZipFile(built, 'w', zipfile.ZIP_DEFLATED) as target:
            for item in source.infolist():
                data = source.read(item)
                results = parts.get(item.filename)
                if results:
                    data = formula.sub(
                        lambda found: f'{found[1]}{found[3]}<v>{results[found[2]]!r}</v>' if found[2] in results else found[0],
                        data.decode('utf-8'),
                    ).encode('utf-8')
                target.writestr(item, data)


class Sheet:
    """One sheet, written from top to bottom: ``table`` as often as needed, then ``finish`` with the title band."""

    BAND = 5    # rows above the first table: title, details, labels, figures, space

    def __init__(self, report: Report, sheet) -> None:
        self.report, self.sheet = report, sheet
        self.row = self.BAND + 1
        self.widths: dict[int, float] = {}
        self.totals: dict[str, tuple[str, float]] = {}      # column title -> cell and result, of the first table
        self.by_currency: dict[str, dict[str, float]] = {}
        self.count = 0
        self.flexible: set[int] = set()      # columns of texts, which may be widened
        self.first_table: tuple[int, int] | None = None

    # -- cells ----------------------------------------------------------
    def formula(self, row: int, column: int, text: str, result: float):
        cell = self.sheet.cell(row, column, text)
        self.report.results.setdefault(self.sheet.title, {})[cell.coordinate] = round(float(result), 10)
        return cell

    def _align(self, kind: str, wrap: bool = False):
        horizontal = 'center' if kind in CENTERED else 'right' if kind in AMOUNTS or self.report.rtl else 'left'
        return Alignment(horizontal=horizontal, vertical='center', wrap_text=wrap, indent=0 if horizontal == 'center' else 1)

    def _band_align(self, side: str, digits: bool = False):
        # An amount always reads from left to right: otherwise "100 070,00" is shown as "070,00 100".
        return Alignment(horizontal=side, vertical='center', indent=1, readingOrder=2 if self.report.rtl and not digits else 1)

    # -- tables ----------------------------------------------------------
    def table(
        self, columns: Sequence[Column], rows: Iterable[Sequence[Any]], *, title: str = '', currencies: Sequence[str] = (),
        groups: Sequence[Any] = (), total: bool = True, strong: Iterable[int] = (),
    ) -> tuple[int, int, int]:
        """Write a table and return its first row, its last row and its first total row.

        ``currencies`` names the currency of each row: amounts in different currencies are never added
        together. ``groups`` keeps the rows of one document together. ``strong`` rows are results.
        """
        columns = list(columns)
        rows = [[*row, *[None] * (len(columns) - len(row))] for row in rows]
        codes = sorted(set(currencies))
        if len(codes) > 1 and all(column.kind != 'currency' for column in columns):
            place = next((index for index, column in enumerate(columns) if column.kind in ('money', 'due')), len(columns))
            columns.insert(place, Column(self.report.words.currency, 'currency'))
            for row, code in zip(rows, currencies):
                row.insert(place, code)
        kept = [
            index for index, column in enumerate(columns)
            if not column.optional or any(row[index] not in (None, '', 0, 0.0) for row in rows)
        ]
        columns = [columns[index] for index in kept]
        rows = [[_cell_value(row[index], column.kind) for index, column in zip(kept, columns)] for row in rows]
        sheet, first_table = self.sheet, self.first_table is None

        if title:
            cell = sheet.cell(self.row, 1, title)
            cell.font, cell.alignment = _font(size=11.5, bold=True), self._align('text')
            sheet.row_dimensions[self.row].height = 24
            self.row += 1
        header = self.row
        line = Side(style='medium', color=palette.RULE)
        for index, column in enumerate(columns, 1):
            cell = sheet.cell(header, index, column.title or None)
            cell.font, cell.fill = _font(palette.LEAF, bold=True), _fill(palette.HEADER)
            cell.alignment, cell.border = self._align(column.kind, wrap=True), Border(bottom=line)
        self._measure(columns, rows, filtered=first_table and total)
        lines = max(_lines(column.title, self.widths[index] - 2) for index, column in enumerate(columns, 1))
        sheet.row_dimensions[header].height = max(26, 10 + 14 * lines)

        first = header + 1
        starts = set()
        if groups:
            position = 0
            for _key, members in groupby(groups):
                starts.add(position)
                position += len(list(members))
        band = -1
        strong = set(strong)
        for position, row in enumerate(rows):
            band += position in starts if groups else 1
            self._body_row(first + position, columns, row, band % 2 == 1, bool(groups) and position in starts and position > 0, position in strong)
        last = first + len(rows) - 1
        self.row = last + 1
        if first_table:
            self.count, self.first_table = len(rows), (header, last)
        if total and rows and any(column.total for column in columns):
            self._total_rows(columns, rows, first, last, codes, filtered=first_table)
        result = first, last, last + 1
        self.row += 1
        return result

    def _measure(self, columns: list[Column], rows: list[list], filtered: bool) -> None:
        for index, column in enumerate(columns, 1):
            if column.kind == 'free':      # may run over the next columns
                self.widths.setdefault(index, 12)
                continue
            arrow = 3 if filtered else 1
            heading = max((_width(word, bold=True) for word in column.title.split()), default=0) + arrow + 1.5
            texts = [_shown(row[index - 1], column.kind) for row in rows]
            content = max((_width(part) for text in texts for part in text.split('\n')), default=0) + 3
            if column.total and rows:
                content = max(content, _width(_shown(sum(number(row[index - 1][1] if isinstance(row[index - 1], tuple) else row[index - 1]) for row in rows), column.kind), bold=True) + 3)
            if column.kind in ('text', 'long'):
                self.flexible.add(index)
            widest = WIDEST.get(column.kind, 60)
            self.widths[index] = max(self.widths.get(index, 0), 6, heading, min(widest, content))

    def _body_row(self, number_of_row: int, columns: list[Column], values: list, striped: bool, separated: bool, strong: bool) -> None:
        sheet = self.sheet
        border = Border(bottom=Side(style='thin', color=palette.LINE), top=Side(style='thin', color=palette.MUTED) if separated else None)
        back = _fill(palette.TOTAL if strong else palette.STRIPE) if strong or striped else None
        plain, height = _font(bold=strong), 1
        for index, (column, value) in enumerate(zip(columns, values), 1):
            cell = sheet.cell(number_of_row, index)
            if isinstance(value, tuple):        # a formula and its result
                self.formula(number_of_row, index, *value)
                value = value[1]
            else:
                cell.value = value
            text = _shown(value, column.kind)
            wrap = column.kind in ('text', 'long', 'status', 'code') and (_width(text) + 2.5 > self.widths[index] or '\n' in text)
            if wrap and column.kind == 'code':      # Excel would cut "ADE-N°12-2026" after a hyphen
                cell.value = text = '\n'.join(_folded(text, self.widths[index]))
            if wrap:
                height = max(height, _lines(text, self.widths[index]))
            cell.font, cell.border, cell.alignment = plain, border, self._align(column.kind, wrap)
            if back:
                cell.fill = back
            if column.kind in FORMATS and not isinstance(value, str):
                cell.number_format = FORMATS[column.kind]
            shade = palette.TONES.get(palette.tone(value)) if column.kind == 'status' else None
            if shade:
                cell.font, cell.fill = _font(shade[0], bold=True), _fill(shade[1])
            elif column.kind == 'due' and number(value) > 0.004:
                cell.font = _font(palette.RED, bold=True)
            elif column.kind in AMOUNTS and number(value) < 0:
                cell.font = _font(palette.RED, bold=strong)
            elif column.kind == 'free':
                cell.font = _font(palette.GREY, bold=False)
        sheet.row_dimensions[number_of_row].height = 5 + 15 * height

    def _total_rows(self, columns: list[Column], rows: list[list], first: int, last: int, codes: list[str], filtered: bool) -> None:
        currency = next((index for index, column in enumerate(columns, 1) if column.kind == 'currency'), 0)
        for code in codes if len(codes) > 1 else ['']:
            self.sheet.row_dimensions[self.row].height = 23
            for index, column in enumerate(columns, 1):
                cell = self.sheet.cell(self.row, index)
                if column.total:
                    letter = get_column_letter(index)
                    area = f'{letter}{first}:{letter}{last}'
                    result = sum(number(row[index - 1][1] if isinstance(row[index - 1], tuple) else row[index - 1]) for row in rows if not code or row[currency - 1] == code)
                    if code:
                        place = get_column_letter(currency)
                        text = f'=SUMIF({place}{first}:{place}{last},"{code}",{area})'
                    else:   # 109 leaves out the rows that the filter hides
                        text = f'=SUBTOTAL(109,{area})' if filtered else f'=SUM({area})'
                    cell = self.formula(self.row, index, text, result)
                    cell.number_format = FORMATS[column.kind]
                    if filtered:
                        self.totals.setdefault(column.title, (cell.coordinate, result))
                        self.by_currency.setdefault(column.title, {})[code] = result
                elif index == 1:
                    cell.value = f'{self.report.words.total} {code}'.strip()
                cell.font = _font(bold=True)
                cell.fill, cell.alignment = _fill(palette.TOTAL), self._align('text' if index == 1 else column.kind)
                cell.border = Border(top=Side(style='medium' if code in ('', *codes[:1]) else 'thin', color=palette.RULE))
            self.row += 1

    def note(self, text: str) -> None:
        cell = self.sheet.cell(self.row, 1, safe_text(text))
        cell.font, cell.alignment = _font(palette.GREY, 9, italic=True), self._align('text')
        self.sheet.row_dimensions[self.row].height = 17
        self.row += 1

    # -- title band and page ----------------------------------------------------------
    def finish(self, title: str, details: Iterable[tuple[str, Any]] = (), figures: Sequence[Any] = (), currency: str = '', counted: bool = True) -> None:
        """The band above the table: the title, the filters that were used and the key figures.

        A figure is a ``Sum`` or a pair (label, value); numbers are amounts, texts are shown as they are.
        """
        sheet, words = self.sheet, self.report.words
        last = max(self.widths, default=1)
        missing = max(NARROWEST, 1.75 * _width(title, bold=True) + 4) - sum(self.widths.values())
        if missing > 0:
            stretched = [index for index in sorted(self.flexible) if index <= 3] or [last]
            for index in stretched:
                self.widths[index] += missing / len(stretched)
        for index, width in self.widths.items():
            sheet.column_dimensions[get_column_letter(index)].width = round(width + 0.7, 2)

        for row, height in ((1, 30), (2, 19), (3, 19), (4, 27), (5, 8)):
            sheet.row_dimensions[row].height = height
            if row < 5:
                for index in range(1, last + 1):
                    sheet.cell(row, index).fill = _fill(palette.NIGHT)
        details = [(label, value) for label, value in details if value]
        start, end = ('right', 'left') if self.report.rtl else ('left', 'right')

        def write(row: int, index: int, text: Any, font, side: str):
            cell = sheet.cell(row, index, text)
            cell.font, cell.alignment = font, self._band_align(side)
            return cell

        write(1, 1, safe_text(title), _font('FFFFFF', 16, bold=True), start)
        write(2, 1, safe_text('   ·   '.join(f'{label} : {value}' for label, value in details)), _font(palette.MUTED, 9), start)
        mark = '\u200e' if self.report.rtl else ''      # keeps the time after the date
        about = [f'{words.exported} {mark}{self.report.now:%d/%m/%Y}{mark} {self.report.now:%H:%M}{mark}']
        if counted:
            about.insert(0, words.rows.format(count=self.count))
        # Beside the title when there is room, otherwise after the filters.
        if last > 1 and _width(title, bold=True) * 1.7 + 45 < sum(self.widths.values()):
            write(1, last, '   ·   '.join(about), _font(palette.MUTED, 9), end)
        else:
            details_cell = sheet.cell(2, 1)
            details_cell.value = '   ·   '.join(filter(None, [details_cell.value, *about]))
        if not sheet.cell(2, 1).value:
            sheet.row_dimensions[2].height = 5
        self._figures(figures, currency, last, start)
        sheet.print_area = f'A1:{get_column_letter(last)}{sheet.max_row}'
        self._page(title)

    def _figures(self, figures: Sequence[Any], currency: str, last: int, start: str) -> None:
        shown = [(figure.label, figure) if isinstance(figure, Sum) else figure for figure in figures]
        texts = []
        for label, value in shown:
            if isinstance(value, Sum):
                by_currency = self.by_currency.get(value.column, {})
                if len(by_currency) > 1:
                    value = '  |  '.join(f'{money_text(amount)} {code}' for code, amount in by_currency.items())
                else:
                    value = self.totals.get(value.column, ('', 0.0))
            texts.append((label, value))
        if not texts:
            for row in (3, 4):
                self.sheet.row_dimensions[row].height = 3
            return
        needed = [max(_width(label) + 2, 1.35 * _width(value if isinstance(value, str) else f'{money_text(value[1] if isinstance(value, tuple) else value)} €', True) + 3) for label, value in texts]
        spare = max(0.0, (sum(self.widths.values()) - sum(needed)) / len(needed))
        column, bar = 1, Side(style='thick', color=palette.RULE)
        for position, ((label, value), need) in enumerate(zip(texts, needed)):
            if column > last:
                break
            stop, width = column, self.widths[column]
            while stop < last and (position == len(texts) - 1 or width < need + 0.5 * spare):
                stop += 1
                width += self.widths[stop]
            result = value[1] if isinstance(value, tuple) else None
            head, body = self.sheet.cell(3, column, safe_text(label)), self.sheet.cell(4, column)
            if isinstance(value, tuple):
                if value[0]:
                    self.formula(4, column, f'={value[0]}', result)
                else:
                    body.value = 0
            else:
                body.value = value if isinstance(value, (int, float)) else safe_text(value)
            if not isinstance(value, str):
                sign = {'EUR': '€', 'USD': '$'}.get(currency, currency)
                body.number_format = f'#,##0.00 "{sign}"' if sign else '#,##0.00'
            head.font, body.font = _font(palette.MUTED, 9), _font(palette.GOLD, 13 if len(str(value)) < 40 else 10, bold=True)
            for cell in (head, body):
                cell.alignment = self._band_align(start, digits=cell is body)
                cell.border = Border(left=bar)      # Excel turns it with the sheet
            if stop > column:
                for row in (3, 4):
                    self.sheet.merge_cells(start_row=row, start_column=column, end_row=row, end_column=stop)
            column = stop + 1

    def _page(self, title: str) -> None:
        sheet, words = self.sheet, self.report.words
        sheet.sheet_view.showGridLines = False
        sheet.sheet_view.rightToLeft = self.report.rtl
        sheet.sheet_properties.tabColor = palette.RULE
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.orientation = 'landscape' if sum(self.widths.values()) > 100 else 'portrait'
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.print_options.horizontalCentered = True
        margins = sheet.page_margins
        margins.left = margins.right = 0.35
        margins.top, margins.bottom, margins.footer = 0.4, 0.55, 0.25
        footer = sheet.oddFooter
        footer.left.text, footer.center.text = title.replace('&', '&&'), f'{words.page} &P / &N'
        footer.right.text = f'{self.report.now:%d/%m/%Y}'
        for part in (footer.left, footer.center, footer.right):
            part.size, part.color = 8, palette.GREY

    def keep_headings(self) -> None:
        """For a sheet with one long table: the headings stay visible, filter the rows and are printed on every page."""
        header, last = self.first_table
        self.sheet.freeze_panes = f'A{header + 1}'
        self.sheet.print_title_rows = f'{header}:{header}'
        if last > header:
            self.sheet.auto_filter.ref = f'A{header}:{get_column_letter(max(self.widths))}{last}'
