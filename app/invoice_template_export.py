"""Client invoices as Excel workbooks and PDF files, printed on the company's own template.

Rules set by the business, to keep when changing this module:
- only the fixed templates are used (see ``invoice_templates``) and their formatting is kept;
- values are written, never formulas, exactly as they are recorded on the invoice;
- "Camion" is the trailer (remorque), centred;
- quantities have no decimals, unit prices three, amounts and the total two;
- on the company templates the first line is printed under the template's own designation
  ("Pastèque Delta"), whatever the line is called in the program;
- city and country are printed on one line.

Microsoft Excel does the work, because it alone keeps every picture of a template and turns
the sheet into a faithful PDF. Without Excel the workbook is filled in with openpyxl, and the
PDF is drawn on a simple model with the same content.
"""
from __future__ import annotations

import gc
import os
import re
import tempfile
import textwrap
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from typing import Any

from app.invoice_data import Invoice, InvoiceLine, address_lines, city_line, display_number, french_date, load_invoice, text
from app.invoice_templates import LINE_COLUMNS, InvoiceTemplate, load_templates, template_for_company
from app.output_files import deliver, safe_filename, with_extension

QUANTITY, SMALL_QUANTITY, PRICE, AMOUNT = '0', '0.00', '#,##0.000', '#,##0.00'

_FIELD = re.compile(r'\{(\w+)\}')
_ROW = re.compile(r'(?<=[A-Z])\d+')


@dataclass(frozen=True)
class ExportedInvoice:
    path: str
    without_excel: bool = False


class ExcelUnavailable(RuntimeError):
    """Microsoft Excel cannot be started on this computer."""


# ----------------------------------------------------------------------
# What is printed
# ----------------------------------------------------------------------
def export_invoice_filename(number: Any, extension: str) -> str:
    return safe_filename(display_number(number), 'Facture') + '.' + extension.lstrip('.')


def _fields(template: InvoiceTemplate, invoice: Invoice) -> dict[str, str]:
    company, recipient = invoice.company, invoice.recipient
    first, second = address_lines(recipient)
    bank = {'bank_name': text(company, 'bank_name'), 'bank_account': text(company, 'rib'), 'bank_swift': text(company, 'swift')}
    first_line = invoice.lines[0]
    advance = first_line.description if first_line.is_lump_sum and not template.lump_sum_designation else ''
    return {
        'number': invoice.title, 'date': french_date(invoice.date), 'currency': invoice.currency,
        'object': invoice.subject or advance or template.default_object,
        'trailer': ' | '.join(trailer.replace(' ', '\u00a0') for trailer in invoice.trailers),   # never cut in two
        'recipient_name': text(recipient, 'name'), 'recipient_address_1': first, 'recipient_address_2': second,
        'recipient_city': city_line(recipient), 'recipient_tax_id': text(recipient, 'nif'),
        'company_name': text(company, 'name'), 'company_address': ' '.join(text(company, 'address').split()),
        'company_tax_id': text(company, 'nif'), 'company_register': text(company, 'rc'),
        'bank_heading': 'RIB BANQUE' if any(bank.values()) else '', **bank,
    }


def _render(pattern: str, fields: dict[str, str]) -> str:
    """Fill in a pattern. A pattern, or a [part] of it, whose information is missing is left out."""
    parts = []
    for part in re.split(r'(\[[^\[\]]*\])', pattern):
        optional = part.startswith('[')
        part = part.strip('[]') if optional else part
        names = _FIELD.findall(part)
        if not names or any(fields[name] for name in names):
            parts.append(_FIELD.sub(lambda match: fields[match[1]], part))
    result = ''.join(parts)
    return result.strip(' -–') if '[' in pattern else result


def _printed_lines(template: InvoiceTemplate, invoice: Invoice) -> list[InvoiceLine]:
    lines = [*invoice.lines, *invoice.adjustments]
    if invoice.lines and invoice.lines[0].amount >= 0:
        first = copy(invoice.lines[0])
        product = template.lump_sum_designation if first.is_lump_sum else template.designation
        first.description = product or first.description
        lines[0] = first
    return lines


def _fill(sheet, template: InvoiceTemplate, invoice: Invoice, logo: str = '') -> None:
    lines = _printed_lines(template, invoice)
    columns = {name: template.lines[name] for name in LINE_COLUMNS}
    first_row, last_row = template.lines['first_row'], template.lines['last_row']
    added = max(0, len(lines) - (last_row - first_row + 1))
    if added:
        sheet.add_rows(last_row, added)

    def at(reference: str) -> str:
        """Where a cell is now that rows were added above it."""
        return _ROW.sub(lambda match: str(int(match[0]) + (added if int(match[0]) > last_row else 0)), reference)

    fields = _fields(template, invoice)
    for reference, value in template.fixed_texts.items():
        sheet.write_text(at(reference), value)
    for reference, pattern in template.cells.items():
        value = _render(pattern, fields)
        sheet.write_text(at(reference), value)
        if ':' in reference or '{trailer}' in pattern:
            sheet.wrap(at(reference), value)
    for reference in template.centered:
        sheet.center(at(reference))

    for row, line in enumerate(lines, start=first_row):
        # A deduction, a discount or VAT is only a label and an amount.
        detailed = line.amount >= 0 and row - first_row < len(invoice.lines)
        cell = {name: f'{column}{row}' for name, column in columns.items()}
        sheet.write_text(cell['description'], line.description)
        sheet.wrap(cell['description'], line.description)
        sheet.write_text(cell['unit'], line.unit if detailed else '', center=True)
        if line.quantity_text or not detailed or not line.quantity:
            sheet.write_text(cell['quantity'], line.quantity_text if detailed else '', center=True)
        else:
            whole = line.quantity >= 100 or line.quantity == round(line.quantity)
            sheet.write_number(cell['quantity'], line.quantity, QUANTITY if whole else SMALL_QUANTITY)
        if detailed and line.unit_price:
            sheet.write_number(cell['unit_price'], line.unit_price, PRICE)
        else:
            sheet.write_text(cell['unit_price'], '')
        sheet.write_number(cell['amount'], line.amount, AMOUNT)
    sheet.write_number(at(template.total), invoice.total, AMOUNT)

    if invoice.currency.upper() != 'EUR':
        for reference in template.currency_cells:
            sheet.replace(at(reference), 'Euro', invoice.currency)
    if invoice.with_vat and template.total_label:
        sheet.replace(at(template.total_label), 'Hors Taxes', 'TTC')
    if logo and template.logo:
        sheet.place_logo(template.logo, logo)


def _text_lines(value: str, width: float, size: float) -> list[str]:
    """The text cut into lines that fit a cell of this width (in points), never inside a trailer number."""
    if not value:
        return []
    widths = (0.3 if char in " .,;:'|()ijl" else 0.7 if char.isupper() else 0.55 for char in value)
    letter = size * sum(widths) / len(value)
    return textwrap.wrap(value, max(4, int((width - 6) / letter)), break_on_hyphens=False)


def _logo_box(spec: dict[str, Any], width: float, height: float) -> tuple[float, float, float]:
    """Width, height and left offset that fit a picture into the place reserved for the logo."""
    scale = min(float(spec['width']) / width, float(spec['height']) / height)
    left = float(spec['width']) - width * scale if spec.get('align') == 'right' else 0.0
    return width * scale, height * scale, left


# ----------------------------------------------------------------------
# With Microsoft Excel
# ----------------------------------------------------------------------
class ExcelSession:
    """A hidden Excel of our own, started at the first invoice and closed with the session."""

    def __init__(self):
        self._app = None
        self._missing = ''

    def __enter__(self) -> ExcelSession:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    @property
    def app(self):
        if self._app is None and not self._missing:
            try:
                import pythoncom
                import win32com.client

                pythoncom.CoInitialize()
                app = win32com.client.DispatchEx('Excel.Application')
            except Exception as exc:   # pywin32 absent, or Excel not installed
                self._missing = str(exc) or type(exc).__name__
            else:
                self._app = app
                app.Visible = app.DisplayAlerts = app.ScreenUpdating = app.EnableEvents = app.AskToUpdateLinks = False
                app.AutomationSecurity = 3   # no macro runs, whatever the template contains
        if self._app is None:
            raise ExcelUnavailable(self._missing)
        return self._app

    def close(self) -> None:
        app, self._app = self._app, None
        if app is not None:
            try:
                app.Quit()
            finally:
                del app
                gc.collect()   # Excel only ends once every reference to it is gone

    @contextmanager
    def _filled(self, template: InvoiceTemplate, invoice: Invoice, logo: str):
        app, workbook = self.app, None
        try:
            workbook = app.Workbooks.Open(template.workbook, 0, True)   # links not updated, read-only
            sheet = _ExcelSheet(workbook.Worksheets(template.sheet))
            _fill(sheet, template, invoice, logo)
            sheet.fit_page()
            yield workbook, sheet.sheet
        except Exception as exc:
            message = _excel_message(exc)
            if message:
                raise RuntimeError(f'Excel : {message}') from exc
            raise
        finally:
            if workbook is not None:
                workbook.Close(False)

    def write_workbook(self, template: InvoiceTemplate, invoice: Invoice, path: str, logo: str = '') -> None:
        with self._filled(template, invoice, logo) as (workbook, _sheet):
            workbook.SaveAs(path, 51)   # .xlsx

    def write_pdf(self, template: InvoiceTemplate, invoice: Invoice, path: str, logo: str = '') -> None:
        with self._filled(template, invoice, logo) as (_workbook, sheet):
            sheet.ExportAsFixedFormat(0, path)   # .pdf


def _excel_message(exc: Exception) -> str:
    """Excel's own sentence, which a COM error hides in a tuple of codes."""
    details = getattr(exc, 'excepinfo', None)
    return str(details[2] or '') if details and len(details) > 2 else ''


class _ExcelSheet:
    CENTER, DOWN = -4108, -4121
    ENGLISH, PROPERTY_PUT = 1033, 4

    def __init__(self, sheet):
        self.sheet = sheet

    def _first(self, reference: str):
        return self.sheet.Range(reference.split(':')[0])

    def write_text(self, reference: str, value: str, center: bool = False) -> None:
        cell = self._first(reference)
        cell.NumberFormat = '@'   # otherwise Excel reads the trailer 1905-07 as a month
        cell.Value = value
        if center:
            self.center(reference)

    def write_number(self, reference: str, value: float, number_format: str) -> None:
        cell = self._first(reference)
        # Excel reads a format code in the language of the call. pywin32 leaves the language
        # out, and a French Excel would then take the comma of "#,##0.00" for the decimal one.
        code = cell._oleobj_.GetIDsOfNames(self.ENGLISH, 'NumberFormat')
        cell._oleobj_.Invoke(code, self.ENGLISH, self.PROPERTY_PUT, False, number_format)
        cell.Value = value
        self.center(reference)

    def replace(self, reference: str, old: str, new: str) -> None:
        cell = self._first(reference)
        cell.Value = str(cell.Value or '').replace(old, new)

    def center(self, reference: str) -> None:
        cell = self._first(reference)
        cell.HorizontalAlignment, cell.IndentLevel = self.CENTER, 0

    def wrap(self, reference: str, value: str) -> None:
        area = self.sheet.Range(reference)
        area = area if ':' in reference else area.MergeArea
        size = float(area.Cells(1, 1).Font.Size or 11)
        lines = _text_lines(value, area.Width, size)
        if len(lines) > 1:
            if ':' in reference and not area.MergeCells:
                area.Merge()
            area.Cells(1, 1).Value = '\n'.join(lines)
            area.WrapText = True
            row = self.sheet.Rows(area.Row)
            row.RowHeight = max(row.RowHeight, min(409, len(lines) * size * 1.3 + 4))
            row.VerticalAlignment = self.CENTER

    def add_rows(self, after: int, number: int) -> None:
        for _ in range(number):
            self.sheet.Rows(after + 1).Insert(self.DOWN)
            self.sheet.Rows(after).Copy(self.sheet.Rows(after + 1))

    def place_logo(self, spec: dict[str, Any], path: str) -> None:
        cell = self.sheet.Range(spec['cell'])
        picture = self.sheet.Shapes.AddPicture(path, False, True, cell.Left, cell.Top, -1, -1)
        picture.LockAspectRatio = False
        picture.Width, picture.Height, left = _logo_box(spec, picture.Width, picture.Height)
        picture.Left = cell.Left + left

    def fit_page(self) -> None:
        setup = self.sheet.PageSetup
        try:
            setup.Zoom = False
            setup.FitToPagesWide = 1
            setup.FitToPagesTall = 1
        except Exception:   # Excel needs a printer to change the page setup; the template keeps its own
            pass


# ----------------------------------------------------------------------
# Without Excel
# ----------------------------------------------------------------------
class _OpenpyxlSheet:
    def __init__(self, sheet):
        self.sheet = sheet

    def _first(self, reference: str):
        return self.sheet[reference.split(':')[0]]

    def _align(self, reference: str, **changes) -> None:
        cell = self._first(reference)
        alignment = copy(cell.alignment)
        for name, value in changes.items():
            setattr(alignment, name, value)
        cell.alignment = alignment

    def write_text(self, reference: str, value: str, center: bool = False) -> None:
        cell = self._first(reference)
        cell.value, cell.number_format = value or None, '@'
        if value:
            cell.data_type = 's'   # a text that starts with "=" is not a formula
        if center:
            self.center(reference)

    def write_number(self, reference: str, value: float, number_format: str) -> None:
        cell = self._first(reference)
        cell.value, cell.number_format = value, number_format
        self.center(reference)

    def replace(self, reference: str, old: str, new: str) -> None:
        cell = self._first(reference)
        cell.value = str(cell.value or '').replace(old, new)

    def center(self, reference: str) -> None:
        self._align(reference, horizontal='center', indent=0)

    def _area(self, reference: str) -> str:
        """The merged range a cell belongs to, or the reference itself."""
        first = reference.split(':')[0]
        return next((str(area) for area in self.sheet.merged_cells.ranges if first in area), reference)

    def _width(self, reference: str) -> float:
        from openpyxl.utils import get_column_letter, range_boundaries

        left, _top, right, _bottom = range_boundaries(reference)
        widths = (self.sheet.column_dimensions[get_column_letter(column)].width or 8.43 for column in range(left, right + 1))
        return sum(width * 5.25 + 3.75 for width in widths)

    def wrap(self, reference: str, value: str) -> None:
        area = reference if ':' in reference else self._area(reference)
        cell = self._first(area)
        size = float(cell.font.sz or 11)
        lines = _text_lines(value, self._width(area), size)
        if len(lines) > 1:
            cell.value = '\n'.join(lines)
            if ':' in area and area not in {str(merged) for merged in self.sheet.merged_cells.ranges}:
                self.sheet.merge_cells(area)
            self._align(area, wrap_text=True)
            row = self.sheet.row_dimensions[cell.row]
            row.height = max(row.height or 15.0, min(409, len(lines) * size * 1.3 + 4))
            for neighbour in self.sheet[cell.row]:
                if neighbour.value is not None:
                    self._align(neighbour.coordinate, vertical='center')

    def add_rows(self, after: int, number: int) -> None:
        from openpyxl.utils import get_column_letter

        sheet = self.sheet
        last_row, last_column = sheet.max_row, sheet.max_column
        merged = list(sheet.merged_cells.ranges)
        rows = {row: (sheet.row_dimensions[row].height, sheet.row_dimensions[row].hidden) for row in range(after, last_row + 1)}
        sheet.move_range(f'A{after + 1}:{get_column_letter(last_column)}{last_row}', rows=number)
        for area in merged:
            if area.min_row > after:
                sheet.merged_cells.remove(area)
                area.shift(row_shift=number)
                sheet.merged_cells.add(area)
        for row, (height, hidden) in rows.items():
            for target in [row + number] if row > after else range(after + 1, after + number + 1):
                sheet.row_dimensions[target].height, sheet.row_dimensions[target].hidden = height, hidden
        for row in range(after + 1, after + number + 1):
            for column in range(1, last_column + 1):
                source = sheet.cell(after, column)
                if source.has_style:
                    sheet.cell(row, column)._style = copy(source._style)
            for area in merged:
                if area.min_row == area.max_row == after:
                    sheet.merge_cells(start_row=row, end_row=row, start_column=area.min_col, end_column=area.max_col)
        for picture in sheet._images:
            for marker in (getattr(picture.anchor, '_from', None), getattr(picture.anchor, 'to', None)):
                if marker is not None and marker.row >= after:
                    marker.row += number
        if sheet.print_area:
            first, _colon, last = str(sheet.print_area).split('!')[-1].replace('$', '').partition(':')
            sheet.print_area = f'{first}:{_ROW.sub(lambda match: str(int(match[0]) + number), last)}'

    def place_logo(self, spec: dict[str, Any], path: str) -> None:
        from openpyxl.drawing.image import Image
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D

        picture, cell = Image(path), self.sheet[spec['cell']]
        width, height, left = (int(value * 12700) for value in _logo_box(spec, picture.width, picture.height))
        corner = AnchorMarker(col=cell.column - 1, colOff=left, row=cell.row - 1)
        picture.anchor = OneCellAnchor(_from=corner, ext=XDRPositiveSize2D(width, height))
        self.sheet.add_image(picture)


def _write_without_excel(template: InvoiceTemplate, invoice: Invoice, path: str, logo: str) -> None:
    from openpyxl import load_workbook

    workbook = load_workbook(template.workbook, rich_text=True)
    sheet = workbook[template.sheet]
    _fill(_OpenpyxlSheet(sheet), template, invoice, logo)
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = sheet.page_setup.fitToHeight = 1
    workbook.save(path)


# ----------------------------------------------------------------------
# Public functions
# ----------------------------------------------------------------------
def _export(db, invoice_id: int, requested: str, extension: str, excel: ExcelSession | None) -> ExportedInvoice:
    invoice = load_invoice(db, invoice_id)
    if not invoice.lines:
        raise ValueError('Cette facture ne contient aucune ligne.')
    templates, _problems = load_templates(db)
    template = template_for_company(invoice.company, templates)
    logo = db.company_logo_abs(invoice.company['id']) if template.logo and invoice.company.get('id') else ''
    logo = logo if logo and os.path.isfile(logo) else ''
    session = excel or ExcelSession()
    without_excel = False
    try:
        with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder:
            built = os.path.join(folder, 'facture' + extension)
            try:
                write = session.write_pdf if extension == '.pdf' else session.write_workbook
                write(template, invoice, built, logo)
            except ExcelUnavailable:
                without_excel = True
                if extension == '.pdf':
                    from app.pdf_generator import write_invoice_pdf

                    write_invoice_pdf(invoice, built, logo)
                else:
                    _write_without_excel(template, invoice, built, logo)
            return ExportedInvoice(deliver(built, with_extension(requested, extension)), without_excel)
    finally:
        if excel is None:
            session.close()


def export_invoice_excel(db, invoice_id: int, requested: str, excel: ExcelSession | None = None) -> ExportedInvoice:
    return _export(db, invoice_id, requested, '.xlsx', excel)


def export_invoice_pdf(db, invoice_id: int, requested: str, excel: ExcelSession | None = None) -> ExportedInvoice:
    """Pass the same ``excel`` session when exporting several invoices: starting Excel takes seconds."""
    return _export(db, invoice_id, requested, '.pdf', excel)
