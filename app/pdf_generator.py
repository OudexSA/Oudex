"""PDF documents drawn by the program itself, without Excel: the page printer and the simple invoice.

Qt lays the pages out, so long texts wrap, tables continue on the next page under their own
headings, and Arabic names are printed correctly.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from html import escape
from typing import Any, Iterable

from app.invoice_data import Invoice, InvoiceLine, address_lines, city_line, french_date, text

BLUE, LINE, SHADE = '#1f4e79', '#b8c4d0', '#eef3f8'


def amount(value: Any, decimals: int = 2) -> str:
    """12345.6 as "12 345,60", rounded like Excel (0.8095 is 0,810), with spaces that never break the line."""
    rounded = Decimal(str(float(value or 0))).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    return f'{rounded:,.{decimals}f}'.replace(',', '\u00a0').replace('.', ',')


def write_pdf(html: str, path: str, footer: str = '', title: str = '') -> None:
    """Print an HTML page on A4 sheets, with a footer and the page number on each."""
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
    from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument

    writer = QPdfWriter(path)
    writer.setCreator('Oudex')
    writer.setTitle(title)
    writer.setResolution(300)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(15, 14, 15, 12), QPageLayout.Unit.Millimeter)

    fonts = ['Arial', 'Segoe UI', 'Noto Sans', 'DejaVu Sans']
    document = QTextDocument()
    font = QFont(fonts)
    font.setPointSizeF(10)
    document.setDefaultFont(font)
    document.setDocumentMargin(0)
    document.documentLayout().setPaintDevice(writer)
    # Without a colour the text takes the one of the Windows theme: white on white in dark mode.
    document.setHtml(f'<body style="color:#000000">{html}</body>')
    width, footer_height = writer.width(), round(9 * writer.resolution() / 25.4)
    height = writer.height() - footer_height
    document.setPageSize(QSizeF(width, height))

    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(f"Impossible d'écrire le fichier : {path}")
    try:
        small = QFont(fonts)
        small.setPointSizeF(8)
        for page in range(document.pageCount()):
            if page:
                writer.newPage()
            painter.save()
            painter.translate(0, -page * height)
            document.drawContents(painter, QRectF(0, page * height, width, height))
            painter.restore()
            painter.setFont(small)
            area = QRectF(0, height, width, footer_height)
            painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, footer)
            painter.drawText(area, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, f'Page {page + 1} / {document.pageCount()}')
    finally:
        painter.end()


def table(headings: Iterable[str], rows: Iterable[Iterable[str]], widths: Iterable[int], align: str, total: Iterable[str] = ()) -> str:
    """A bordered table. ``align`` has one letter per column: l, c or r. Cells are plain text."""
    names = {'l': 'left', 'c': 'center', 'r': 'right'}

    def line(cells: Iterable[str], tag: str = 'td', style: str = '') -> str:
        return '<tr>' + ''.join(
            f'<{tag} width="{width}%" align="{names[side]}" style="{style}">{escape(str(cell))}</{tag}>'
            for cell, width, side in zip(cells, widths, align)
        ) + '</tr>'

    widths = list(widths)
    return (
        f'<table width="100%" cellspacing="0" cellpadding="5" border="1" style="border-collapse:collapse;border-style:solid;border-color:{LINE}">'
        f"<thead>{line(headings, 'th', f'background-color:{SHADE}')}</thead>"
        + ''.join(map(line, rows))
        + (line(total, style=f'background-color:{SHADE};font-weight:600') if total else '')
        + '</table>'
    )


def pairs(rows: Iterable[tuple[str, str]], label_width: int = 30) -> str:
    """A two-column table of labels and values; empty values are left out."""
    lines = ''.join(
        f'<tr><td width="{label_width}%" style="background-color:{SHADE};font-weight:600">{escape(label)}</td><td>{escape(str(value))}</td></tr>'
        for label, value in rows if value not in (None, '')
    )
    return f'<table width="100%" cellspacing="0" cellpadding="4" border="1" style="border-collapse:collapse;border-style:solid;border-color:{LINE}">{lines}</table>'


def _logo_tag(path: str) -> str:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QImageReader

    size = QImageReader(path).size()
    if not size.isValid() or size.isEmpty():
        return ''
    scale = min(170 / size.width(), 65 / size.height())
    return f'<img src="{QUrl.fromLocalFile(path).toString()}" width="{round(size.width() * scale)}" height="{round(size.height() * scale)}">'


def _invoice_row(line: InvoiceLine, detailed: bool) -> list[str]:
    if not detailed:
        return [line.description, '', '', '', amount(line.amount)]
    whole = line.quantity >= 100 or line.quantity == round(line.quantity)
    quantity = line.quantity_text or (amount(line.quantity, 0 if whole else 2) if line.quantity else '')
    return [line.description, line.unit, quantity, amount(line.unit_price, 3) if line.unit_price else '', amount(line.amount)]


def write_invoice_pdf(invoice: Invoice, path: str, logo: str = '') -> None:
    """The invoice on a plain model filled in from the company's record."""
    company, recipient = invoice.company, invoice.recipient
    name = text(company, 'name')
    details = [text(company, 'address'), *(f'{label} : {text(company, key)}' for label, key in (('NIF', 'nif'), ('RC', 'rc')) if text(company, key))]
    first, second = address_lines(recipient)
    tax_id = text(recipient, 'nif')
    addressee = [text(recipient, 'name'), first, second, city_line(recipient), f'NIF : {tax_id}' if tax_id else '']
    bank = [(label, text(company, key)) for label, key in (('Banque', 'bank_name'), ('RIB', 'rib'), ('SWIFT', 'swift')) if text(company, key)]

    def joined(lines: Iterable[str]) -> str:
        return '<br>'.join(escape(line) for line in lines if line)

    lines = [_invoice_row(line, line.amount >= 0) for line in invoice.lines] + [_invoice_row(line, False) for line in invoice.adjustments]
    label = f"MONTANT TOTAL {'TTC' if invoice.with_vat else 'Hors Taxes'} en {invoice.currency}"
    html = f'''
      <table width="100%"><tr>
        <td width="60%"><span style="font-size:17pt;font-weight:600;color:{BLUE}">{escape(name)}</span><br>{joined(details)}</td>
        <td width="40%" align="right">{_logo_tag(logo) if logo else ''}</td>
      </tr></table>
      <hr>
      <h2 align="center" style="color:{BLUE}">{escape(invoice.title)}</h2>
      <p align="right">Date : {escape(french_date(invoice.date))}</p>
      <p><b>Attention :</b><br>{joined(addressee)}</p>
      <p>{joined([f'Objet : {invoice.subject}' if invoice.subject else '', f"Camion : {' | '.join(invoice.trailers)}" if invoice.trailers else ''])}</p>
      {table(('Désignation', 'Unité', 'Qté', 'Prix unitaire', 'Prix total'), lines, (44, 10, 13, 15, 18), 'lcrrr',
             total=(label, '', '', '', amount(invoice.total)))}
      <p>{'<b>Coordonnées bancaires</b><br>' if bank else ''}{joined(f'{label} : {value}' for label, value in bank)}</p>
      <p align="right" style="margin-top:24px">Le Directeur</p>
    '''
    write_pdf(html, path, footer=name, title=invoice.title)
