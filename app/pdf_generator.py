"""PDF documents drawn by the program itself, without Excel: the page printer and the simple invoice.

Qt lays the pages out, so long texts wrap, tables continue on the next page under their own
headings, and Arabic names are printed correctly.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from html import escape
from typing import Any, Iterable

from app import report_palette as palette
from app.invoice_data import Invoice, InvoiceLine, address_lines, city_line, french_date, text

NIGHT, HEADER, LEAF, RULE, GOLD, MUTED, INK, GREY, LINE, STRIPE, TOTAL = (
    f'#{color}' for color in (
        palette.NIGHT, palette.HEADER, palette.LEAF, palette.RULE, palette.GOLD, palette.MUTED, palette.INK, palette.GREY, palette.LINE, palette.STRIPE, palette.TOTAL))


def amount(value: Any, decimals: int = 2) -> str:
    """12345.6 as "12 345,60", rounded like Excel (0.8095 is 0,810), with spaces that never break the line."""
    rounded = Decimal(str(float(value or 0))).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    return f'{rounded:,.{decimals}f}'.replace(',', '\u00a0').replace('.', ',')


def write_pdf(html: str, path: str, footer: str = '', title: str = '') -> None:
    """Print an HTML page on A4 sheets, with a footer and the page number on each."""
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
    from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument

    writer = QPdfWriter(path)
    writer.setCreator('Oudex')
    writer.setTitle(title)
    writer.setResolution(300)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(15, 14, 15, 12), QPageLayout.Unit.Millimeter)

    fonts = ['Segoe UI', 'Arial', 'Noto Sans', 'DejaVu Sans']
    document = QTextDocument()
    font = QFont(fonts)
    font.setPointSizeF(9.5)
    document.setDefaultFont(font)
    document.setDocumentMargin(0)
    document.documentLayout().setPaintDevice(writer)
    # Without a colour the text takes the one of the Windows theme: white on white in dark mode.
    document.setHtml(f'<body style="color:{INK}">{html}</body>')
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
            painter.setPen(QColor(GREY))
            area = QRectF(0, height, width, footer_height)
            painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, footer)
            painter.drawText(area, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, f'Page {page + 1} / {document.pageCount()}')
    finally:
        painter.end()


def table(headings: Iterable[str], rows: Iterable[Iterable[str]], widths: Iterable[int], align: str, total: Iterable[str] = (), strong: Iterable[int] = ()) -> str:
    """Rows under dark headings, with thin lines. ``align`` has one letter per column: l, c or r. Cells are plain text.

    The rows numbered in ``strong`` are results: they look like the total.
    """
    names = {'l': 'left', 'c': 'center', 'r': 'right'}
    widths, strong = list(widths), set(strong)

    def line(cells: Iterable[str], tag: str = 'td', style: str = '') -> str:
        return '<tr>' + ''.join(
            f'<{tag} width="{width}%" align="{names[side]}" valign="middle" style="{style}">{escape(str(cell)).replace(chr(10), "<br>")}</{tag}>'
            for cell, width, side in zip(cells, widths, align)
        ) + '</tr>'

    result = f'background-color:{TOTAL};font-weight:600;border-top:1px solid {RULE}'
    body = ''.join(
        line(row, style=result if position in strong else f"border-bottom:1px solid {LINE}{f';background-color:{STRIPE}' if position % 2 else ''}")
        for position, row in enumerate(rows)
    )
    return (
        '<table width="100%" cellspacing="0" cellpadding="6" style="border-collapse:collapse">'
        f"<thead>{line(headings, 'th', f'background-color:{HEADER};color:{LEAF};font-weight:600;border-bottom:2px solid {RULE}')}</thead>"
        + body + (line(total, style=result) if total else '') + '</table>'
    )


def pairs(rows: Iterable[tuple[str, str]], columns: int = 2) -> str:
    """Labels and values side by side; empty values are left out."""
    shown = [(label, value) for label, value in rows if value not in (None, '')]
    width = 100 // columns
    cells = [
        f'<td width="{width}%" style="border-bottom:1px solid {LINE}"><span style="color:{GREY};font-size:8pt">{escape(label)}</span><br>{escape(str(value))}</td>'
        for label, value in shown
    ]
    cells += ['<td></td>'] * (-len(cells) % columns)
    lines = ''.join(f"<tr>{''.join(cells[start:start + columns])}</tr>" for start in range(0, len(cells), columns))
    return f'<table width="100%" cellspacing="0" cellpadding="5" style="border-collapse:collapse">{lines}</table>'


def figures(values: Iterable[tuple[str, str]]) -> str:
    """The key figures on a dark band, as on the dashboard."""
    values = list(values)
    cells = ''.join(
        f'<td width="{100 // len(values) + (index < 100 % len(values))}%" style="background-color:{NIGHT};border-left:3px solid {RULE}">'
        f'<span style="color:{MUTED};font-size:8pt">{escape(label)}</span><br><span style="color:{GOLD};font-size:13pt;font-weight:600">{escape(value)}</span></td>'
        for index, (label, value) in enumerate(values)
    )
    return f'<table width="100%" cellspacing="0" cellpadding="8" style="border-collapse:collapse"><tr>{cells}</tr></table>'


def letterhead(company: Any, title: str, subtitle: str = '', logo: str = '') -> str:
    """The company on the left, the name of the document on the right, over a coloured line."""
    details = [text(company, 'address'), *(f'{label} : {text(company, key)}' for label, key in (('NIF', 'nif'), ('RC', 'rc')) if text(company, key))]
    picture = f'{_logo_tag(logo)}<br>' if logo else ''
    return (
        '<table width="100%" cellspacing="0" cellpadding="4" style="border-collapse:collapse"><tr>'
        f'<td width="55%" valign="bottom" style="border-bottom:2px solid {RULE}">{picture}<span style="font-size:15pt;font-weight:600;color:{NIGHT}">{escape(text(company, "name"))}</span>'
        f'<br><span style="color:{GREY};font-size:8.5pt">{"<br>".join(escape(line) for line in details if line)}</span></td>'
        f'<td width="45%" align="right" valign="bottom" style="border-bottom:2px solid {RULE}"><span style="font-size:15pt;font-weight:600;color:{NIGHT}">{escape(title)}</span>'
        f'<br><span style="color:{GREY};font-size:9pt">{escape(subtitle)}</span></td></tr></table>'
    )


def gap(points: int = 10) -> str:
    """Space between two blocks. Qt ignores the margins of a table."""
    return f'<p style="font-size:{points}pt;margin:0">&nbsp;</p>'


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
    first, second = address_lines(recipient)
    tax_id = text(recipient, 'nif')
    addressee = [first, second, city_line(recipient), f'NIF : {tax_id}' if tax_id else '']
    bank = [(label, text(company, key)) for label, key in (('Banque', 'bank_name'), ('RIB', 'rib'), ('SWIFT', 'swift')) if text(company, key)]
    about = [('Objet', invoice.subject), ('Camion', ' | '.join(invoice.trailers))]

    def block(title: str, lines: Iterable[str]) -> str:
        content = '<br>'.join(line for line in lines if line)
        return f'<span style="color:{GREY};font-size:8pt">{title}</span><br>{content}' if content else ''

    lines = [_invoice_row(line, line.amount >= 0) for line in invoice.lines] + [_invoice_row(line, False) for line in invoice.adjustments]
    label = f"MONTANT TOTAL {'TTC' if invoice.with_vat else 'Hors Taxes'} en {invoice.currency}"
    html = f'''
      {letterhead(company, invoice.title, f'Date : {french_date(invoice.date)}', logo)}
      {gap()}
      <table width="100%" cellspacing="0" cellpadding="4"><tr>
        <td width="55%">{block('Attention', [f"<b>{escape(text(recipient, 'name'))}</b>", *map(escape, addressee)])}</td>
        <td width="45%">{block('Référence', [f'{name} : <b>{escape(value)}</b>' for name, value in about if value])}</td>
      </tr></table>
      {gap()}
      {table(('Désignation', 'Unité', 'Qté', 'Prix unitaire', 'Prix total'), lines, (44, 10, 13, 15, 18), 'lcrrr')}
      <table width="100%" cellspacing="0" cellpadding="8" style="border-collapse:collapse"><tr>
        <td width="70%" valign="middle" style="background-color:{TOTAL};font-weight:600;border-top:2px solid {RULE}">{escape(label)}</td>
        <td width="30%" align="right" style="background-color:{TOTAL};font-weight:600;font-size:12pt;border-top:2px solid {RULE}">{escape(amount(invoice.total))}</td>
      </tr></table>
      {gap(14)}
      <table width="100%" cellspacing="0" cellpadding="4"><tr>
        <td width="65%">{block('Coordonnées bancaires', [escape(f'{name} : {value}') for name, value in bank])}</td>
        <td width="35%" align="right">Le Directeur</td>
      </tr></table>
    '''
    write_pdf(html, path, footer=text(company, 'name'), title=invoice.title)
