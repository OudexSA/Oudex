# -*- coding: utf-8 -*-
"""Export helpers.

This project must remain install-friendly on Windows machines.
So we avoid heavy optional dependencies like pandas/xlsxwriter.

We rely on openpyxl only for Excel exports.
"""

from __future__ import annotations

import math
import os
import tempfile
from datetime import datetime
from typing import List

try:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
except ModuleNotFoundError:
    Workbook = ILLEGAL_CHARACTERS_RE = None
    Font = PatternFill = Alignment = Border = Side = get_column_letter = None

from app.output_files import deliver, with_extension


_WRAP_HEADER_TOKENS = (
    'note',
    'notes',
    'remark',
    'remarque',
    'comment',
    'commentaire',
    'observation',
    'observacion',
    'observations',
    'description',
    'adresse',
    'address',
    'scope',
    'perimetre',
    'périmètre',
    'ملاحظ',
)

_CENTER_HEADER_TOKENS = (
    'date',
    'statut',
    'status',
    'etat',
    'état',
    'estado',
    'state',
    'devise',
    'currency',
    'methode',
    'méthode',
    'method',
    'type',
    'liquidation',
    'facture douane',
    'facture client',
    'ordre de virement',
    'payment',
    'paid',
    'reste',
    'remaining',
)

_MONEY_HEADER_TOKENS = (
    'montant',
    'amount',
    'total',
    'prix',
    'price',
    'debit',
    'débit',
    'credit',
    'crédit',
    'frais',
    'fee',
    'cout',
    'coût',
    'net',
    'tva',
    'paid',
    'reste',
    'remaining',
    'transfer',
    'transfert',
    'recu',
    'reçu',
    'pu',
)


def _save(workbook, path: str) -> str:
    """Return the path the file really has: a report that is still open in Excel is not replaced."""
    with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder:
        built = os.path.join(folder, 'report.xlsx')
        workbook.save(built)
        return deliver(built, with_extension(path, '.xlsx'))


def _excel_text(value) -> str:
    return '' if value is None else str(value)


def _safe_text(value) -> str:
    """Text for a cell: Excel refuses control characters and reads "=..." as a formula."""
    text = ILLEGAL_CHARACTERS_RE.sub('', _excel_text(value))
    return f' {text}' if text.startswith('=') else text


def _normalized_header(value) -> str:
    return _excel_text(value).strip().casefold()


def _is_wrapped_header(header: str) -> bool:
    normalized = _normalized_header(header)
    return any(token in normalized for token in _WRAP_HEADER_TOKENS)


def _is_centered_header(header: str) -> bool:
    normalized = _normalized_header(header)
    return any(token in normalized for token in _CENTER_HEADER_TOKENS)


def _is_money_header(header: str) -> bool:
    normalized = _normalized_header(header)
    return any(token in normalized for token in _MONEY_HEADER_TOKENS)


def _column_width_bounds(header: str) -> tuple[int, int]:
    normalized = _normalized_header(header)
    if any(token in normalized for token in ('note', 'notes', 'remark', 'remarque', 'comment', 'description', 'adresse', 'address', 'scope', 'perimetre', 'périmètre')):
        return 18, 78
    if any(token in normalized for token in ('client', 'societe', 'société', 'company', 'partenaire', 'partner', 'supplier', 'fournisseur')):
        return 14, 34
    if any(token in normalized for token in ('facture', 'invoice', 'reference', 'réf', 'ref', 'trailer', 'remorque', 'remolque', 'export', 'expedition', 'expédition')):
        return 12, 30
    if _is_money_header(header):
        return 12, 18
    if _is_centered_header(header):
        return 10, 18
    return 10, 26


def _estimate_wrapped_lines(text: str, width_chars: float | int | None) -> int:
    cleaned = _excel_text(text).replace('\r\n', '\n').replace('\r', '\n')
    usable_width = max(int(float(width_chars or 10)) - 1, 8)
    line_count = 0
    for part in cleaned.split('\n') or ['']:
        part = part or ''
        line_count += max(1, math.ceil(len(part) / usable_width))
    return max(line_count, 1)


def _auto_fit_wrapped_rows(sheet, start_row: int = 1, end_row: int | None = None, min_height: float = 21.0, line_height: float = 14.0) -> None:
    end_row = end_row or sheet.max_row
    for row_idx in range(start_row, end_row + 1):
        target_lines = 1
        for col_idx in range(1, sheet.max_column + 1):
            cell = sheet.cell(row_idx, col_idx)
            if cell.value in (None, ''):
                continue
            text = _excel_text(cell.value)
            alignment = cell.alignment
            if '\n' not in text and not getattr(alignment, 'wrap_text', False):
                continue
            col_letter = get_column_letter(col_idx)
            width = sheet.column_dimensions[col_letter].width
            target_lines = max(target_lines, _estimate_wrapped_lines(text, width))
        if target_lines <= 1:
            continue
        current_height = sheet.row_dimensions[row_idx].height or min_height
        estimated_height = max(min_height, 8.0 + (target_lines * line_height))
        sheet.row_dimensions[row_idx].height = max(current_height, estimated_height)


def export_table_to_excel(data: List[list], columns: List[str], path: str, footer_rows: List[list] | None = None) -> str:
    """Export a table to Excel (XLSX) with professional formatting.

    - Header style + auto-filter
    - Freeze panes
    - Zebra rows
    - Numeric formats
    - Optional footer rows (totals)
    """
    if Workbook is None:
        raise ModuleNotFoundError('openpyxl')
    wb = Workbook()
    ws = wb.active
    ws.title = "Donnees"

    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    accent_fill = PatternFill("solid", fgColor="173A5B")
    footer_fill = PatternFill("solid", fgColor="FFF4D8")
    zebra_even = PatternFill("solid", fgColor="FFFFFF")
    zebra_odd = PatternFill("solid", fgColor="F6FAFE")
    footer_font = Font(bold=True, color="333333")
    thin = Side(style="thin", color="D6E0EA")
    header_side = Side(style="medium", color="173A5B")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_border = Border(left=header_side, right=header_side, top=header_side, bottom=header_side)
    left_align = Alignment(horizontal="left", vertical="center", wrap_text=False)
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=False)
    right_align = Alignment(horizontal="right", vertical="center", wrap_text=False)

    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "A2"
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.3
    ws.page_margins.right = 0.3
    ws.page_margins.top = 0.4
    ws.page_margins.bottom = 0.4

    ws.append(list(columns))
    ws.row_dimensions[1].height = 24
    for c in range(1, len(columns) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = header_font
        cell.fill = accent_fill if c == 1 else header_fill
        cell.alignment = center_align
        cell.border = header_border

    start_body_row = 2
    for r in data:
        ws.append([_safe_text(value) if isinstance(value, str) else value for value in r])

    data_end_row = ws.max_row
    footer_start = None
    if footer_rows:
        ws.append([])
        ws.row_dimensions[ws.max_row].height = 8
        footer_start = ws.max_row + 1
        for fr in footer_rows:
            ws.append([_safe_text(value) if isinstance(value, str) else value for value in fr])

    max_row = ws.max_row
    for row_idx in range(start_body_row, max_row + 1):
        if all(ws.cell(row=row_idx, column=c).value in (None, "") for c in range(1, len(columns) + 1)):
            continue
        is_footer = footer_start is not None and row_idx >= footer_start
        fill = footer_fill if is_footer else (zebra_even if ((row_idx - start_body_row) % 2 == 0) else zebra_odd)
        ws.row_dimensions[row_idx].height = 24
        for c in range(1, len(columns) + 1):
            header = columns[c - 1]
            cell = ws.cell(row=row_idx, column=c)
            cell.border = border
            cell.fill = fill
            if is_footer:
                cell.font = footer_font
            if isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0.00" if isinstance(cell.value, float) else "#,##0"
                cell.alignment = right_align
            elif _is_money_header(header):
                cell.alignment = right_align
            elif _is_centered_header(header):
                cell.alignment = center_align
            else:
                cell.alignment = left_align

    if data_end_row >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, data_end_row)}"

    for col_idx, col_name in enumerate(columns, start=1):
        min_width, max_width = _column_width_bounds(col_name)
        max_len = len(_excel_text(col_name))
        for row_idx in range(2, ws.max_row + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            text = _excel_text(value).replace('\r\n', '\n').replace('\r', '\n')
            longest = max((len(part) for part in text.split('\n')), default=len(text))
            max_len = max(max_len, longest)
        ws.column_dimensions[get_column_letter(col_idx)].width = max(min_width, min(max_len + 2, max_width))

    return _save(wb, path)


def export_shipments_situation_report(rows: List[dict], path: str, metadata: dict | None = None) -> str:
    """Export a polished shipment situation workbook driven by the current filtered shipments."""
    if Workbook is None:
        raise ModuleNotFoundError('openpyxl')

    metadata = metadata or {}
    wb = Workbook()
    ws = wb.active
    ws.title = 'Situation'

    title_fill = PatternFill('solid', fgColor='1F4E78')
    subtitle_fill = PatternFill('solid', fgColor='EAF2FB')
    header_fill = PatternFill('solid', fgColor='2F5F8F')
    accent_fill = PatternFill('solid', fgColor='173A5B')
    zebra_fill = PatternFill('solid', fgColor='D7E8FA')
    plain_fill = PatternFill('solid', fgColor='FFFFFF')
    money_fill = PatternFill('solid', fgColor='EEF6FF')
    label_fill = PatternFill('solid', fgColor='E3EDF7')
    total_fill = PatternFill('solid', fgColor='E6F4EA')
    regular_font = Font(name='Calibri', size=11)
    white_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    title_font = Font(name='Calibri', size=14, bold=True, color='FFFFFF')
    subtitle_font = Font(name='Calibri', size=11, italic=True, color='5B6570')
    bold_font = Font(name='Calibri', size=11, bold=True)
    thin = Side(style='thin', color='D0D7DE')
    medium = Side(style='medium', color='8EA9DB')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_border = Border(left=medium, right=medium, top=medium, bottom=medium)
    left = Alignment(horizontal='left', vertical='center')
    center = Alignment(horizontal='center', vertical='center')
    center_wrap = Alignment(horizontal='center', vertical='center', wrap_text=True)
    right = Alignment(horizontal='right', vertical='center')
    money_fmt = '#,##0.00;[Red]-#,##0.00;-'

    headers = [
        'Date de\nchargement',
        'Soci\u00e9t\u00e9',
        'Client',
        'Remorque',
        'Montant\nliquidation',
        'Montant\nd\u00e9douanement',
        'Commission',
        'Net \u00e0\nfacturer',
        'N\u00b0 facture',
        'Statut\nfacture',
    ]
    money_cols = {5, 6, 7, 8}

    def _safe_float(value) -> float:
        try:
            return float(value or 0)
        except Exception:
            return 0.0

    def _money_text(value) -> str:
        return f"{_safe_float(value):,.2f}".replace(',', ' ')

    def _display_text(cell) -> str:
        value = cell.value
        if value in (None, ''):
            return ''
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f'{float(value):,.2f}'
        return _safe_text(value)

    last_col = len(headers)
    end_letter = get_column_letter(last_col)
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = 'A8'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    try:
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    except Exception:
        pass
    ws.page_margins.left = 0.3
    ws.page_margins.right = 0.3
    ws.page_margins.top = 0.4
    ws.page_margins.bottom = 0.4

    ws.merge_cells(f'A1:{end_letter}1')
    ws['A1'] = _safe_text(metadata.get('title') or 'Situation des exp\u00e9ditions')
    ws['A1'].fill = title_fill
    ws['A1'].font = title_font
    ws['A1'].alignment = left
    ws.merge_cells(f'A2:{end_letter}2')
    ws['A2'] = _safe_text(metadata.get('subtitle') or 'Synth\u00e8se financi\u00e8re des exp\u00e9ditions visibles apr\u00e8s filtre.')
    ws['A2'].fill = subtitle_fill
    ws['A2'].font = subtitle_font
    ws['A2'].alignment = left
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 22

    export_time = _safe_text(metadata.get('exported_at') or datetime.now().strftime('%d/%m/%Y %H:%M'))
    meta_pairs = [
        ('Lignes export\u00e9es', str(len(rows))),
        ('Export g\u00e9n\u00e9r\u00e9 le', export_time),
        ('Filtre soci\u00e9t\u00e9', _safe_text(metadata.get('company') or 'Toutes')),
        ('Filtre client', _safe_text(metadata.get('client') or 'Tous')),
        ('Filtre statut', _safe_text(metadata.get('status') or 'Tous')),
        ('Filtre documents', _safe_text(metadata.get('documents') or 'Tous')),
    ]
    meta_positions = [(3, 1), (3, 4), (3, 7), (4, 1), (4, 4), (4, 7)]
    for (label, value), (row_idx, col_idx) in zip(meta_pairs, meta_positions):
        label_cell = ws.cell(row_idx, col_idx, label)
        value_cell = ws.cell(row_idx, col_idx + 1, value)
        label_cell.fill = label_fill
        label_cell.font = bold_font
        label_cell.alignment = center
        label_cell.border = border
        value_cell.font = regular_font
        value_cell.alignment = left
        value_cell.border = border
    for row_idx in (3, 4):
        ws.row_dimensions[row_idx].height = 20

    header_row = 6
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(header_row, col_idx, header)
        cell.fill = accent_fill if col_idx in money_cols else header_fill
        cell.font = white_font
        cell.alignment = center_wrap
        cell.border = header_border
    ws.row_dimensions[header_row].height = 36

    totals = {idx: 0.0 for idx in money_cols}
    data_start = header_row + 1
    for row_idx, row in enumerate(rows, start=data_start):
        fill = zebra_fill if (row_idx - data_start) % 2 else plain_fill
        values = [
            _safe_text(row.get('shipment_date')),
            _safe_text(row.get('company')),
            _safe_text(row.get('client')),
            _safe_text(row.get('trailer_no')),
            _safe_float(row.get('liquidation_amount')),
            _safe_float(row.get('customs_amount')),
            _safe_float(row.get('commission_amount')),
            _safe_float(row.get('net_amount')),
            _safe_text(row.get('invoice_no')),
            _safe_text(row.get('invoice_status')),
        ]
        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row_idx, col_idx, value)
            cell.font = regular_font
            cell.fill = money_fill if col_idx in money_cols else fill
            cell.border = border
            if col_idx in money_cols:
                cell.number_format = money_fmt
                cell.alignment = right
                totals[col_idx] += _safe_float(value)
            elif col_idx in (1, 4, 9, 10):
                cell.alignment = center
            else:
                cell.alignment = left
        ws.row_dimensions[row_idx].height = 21

    end_data_row = max(data_start, data_start + len(rows) - 1)
    total_row = end_data_row + 1
    ws.cell(total_row, 1, 'TOTAL')
    ws.cell(total_row, 1).font = bold_font
    ws.cell(total_row, 1).alignment = left
    for col_idx in range(1, last_col + 1):
        cell = ws.cell(total_row, col_idx)
        cell.fill = total_fill
        cell.border = border
        cell.font = bold_font
        if col_idx in totals:
            cell.value = totals[col_idx]
            cell.number_format = money_fmt
            cell.alignment = right
        elif col_idx != 1:
            cell.alignment = left
    ws.row_dimensions[total_row].height = 22

    if rows:
        ws.auto_filter.ref = f'A{header_row}:{end_letter}{end_data_row}'
    try:
        ws.print_title_rows = f'${header_row}:${header_row}'
    except Exception:
        pass

    minimums = {1: 13, 2: 18, 3: 22, 4: 13, 5: 14, 6: 15, 7: 12, 8: 13, 9: 22, 10: 16}
    maximums = {1: 16, 2: 28, 3: 36, 4: 18, 5: 17, 6: 18, 7: 15, 8: 16, 9: 34, 10: 24}
    for col_idx in range(1, last_col + 1):
        best = minimums.get(col_idx, 10)
        for row_idx in range(1, ws.max_row + 1):
            text = _display_text(ws.cell(row_idx, col_idx)).replace('\r\n', '\n').replace('\r', '\n')
            if not text:
                continue
            longest = max((len(part) for part in text.split('\n')), default=len(text))
            best = max(best, longest + 2)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(best, maximums.get(col_idx, 40))

    return _save(wb, path)


def export_liquidations_situation_report(rows: List[dict], path: str, metadata: dict | None = None) -> str:
    """Export a filtered liquidation collection situation workbook."""
    if Workbook is None:
        raise ModuleNotFoundError('openpyxl')

    metadata = metadata or {}
    wb = Workbook()
    ws = wb.active
    ws.title = 'Situation'

    title_fill = PatternFill('solid', fgColor='1F4E78')
    subtitle_fill = PatternFill('solid', fgColor='EAF2FB')
    header_fill = PatternFill('solid', fgColor='2F5F8F')
    accent_fill = PatternFill('solid', fgColor='173A5B')
    zebra_fill = PatternFill('solid', fgColor='D7E8FA')
    plain_fill = PatternFill('solid', fgColor='FFFFFF')
    money_fill = PatternFill('solid', fgColor='EEF6FF')
    due_fill = PatternFill('solid', fgColor='FFF1F1')
    paid_fill = PatternFill('solid', fgColor='E6F4EA')
    label_fill = PatternFill('solid', fgColor='E3EDF7')
    total_fill = PatternFill('solid', fgColor='E6F4EA')
    regular_font = Font(name='Calibri', size=11)
    white_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    title_font = Font(name='Calibri', size=14, bold=True, color='FFFFFF')
    subtitle_font = Font(name='Calibri', size=11, italic=True, color='5B6570')
    bold_font = Font(name='Calibri', size=11, bold=True)
    red_font = Font(name='Calibri', size=11, bold=True, color='C00000')
    green_font = Font(name='Calibri', size=11, bold=True, color='008000')
    thin = Side(style='thin', color='D0D7DE')
    medium = Side(style='medium', color='8EA9DB')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_border = Border(left=medium, right=medium, top=medium, bottom=medium)
    left = Alignment(horizontal='left', vertical='center')
    center = Alignment(horizontal='center', vertical='center')
    center_wrap = Alignment(horizontal='center', vertical='center', wrap_text=True)
    right = Alignment(horizontal='right', vertical='center')
    money_fmt = '#,##0.00;[Red]-#,##0.00;-'

    headers = [
        'Date de\nr\u00e9ception',
        'Soci\u00e9t\u00e9',
        'Partenaire',
        'Client',
        'Remorque',
        'N\u00b0\nexp\u00e9dition',
        'R\u00e9f.\nliquidation',
        'Facture\nli\u00e9e',
        'Statut\nfacture',
        'Montant\nliquidation',
        'Montant\ndouane',
        'Commission',
        'Net \u00e0\nfacturer',
        'Montant \u00e0\ntransf\u00e9rer',
        '\u00c9cart liq.\n/ facture',
        'Acomptes\naffect\u00e9s',
        'Montant\ntransf\u00e9r\u00e9',
        'Reste \u00e0\ntransf\u00e9rer',
        'Statut\npaiement',
        'D\u00e9tail\npaiement',
        'Observation',
    ]
    money_cols = {10, 11, 12, 13, 14, 15, 16, 17, 18}

    def _safe_float(value) -> float:
        try:
            return float(value or 0)
        except Exception:
            return 0.0

    def _money_text(value) -> str:
        return f"{_safe_float(value):,.2f}".replace(',', ' ')

    def _collection_target(row: dict) -> float:
        stored = row.get('collection_target_amount')
        if stored not in (None, ''):
            return _safe_float(stored)
        invoice_total = _safe_float(row.get('invoice_total'))
        return invoice_total if invoice_total > 0.000001 else _safe_float(row.get('net_amount'))

    def _liquidation_invoice_gap(row: dict, target: float) -> float:
        stored = row.get('liquidation_invoice_gap')
        if stored not in (None, ''):
            return _safe_float(stored)
        return round(_safe_float(row.get('net_amount')) - target, 2)

    def _payment_status_text(value) -> str:
        text = _safe_text(value).strip()
        folded = text.casefold()
        if folded in ('pay\u00e9e', 'payee', 'sold\u00e9e', 'soldee'):
            return 'Pay\u00e9e'
        if folded in ('non pay\u00e9e', 'non payee'):
            return 'Non pay\u00e9e'
        if folded == 'partielle':
            return 'Partielle'
        return text

    def _payment_detail(row: dict, target: float, due: float) -> str:
        paid = _safe_float(row.get('transfers_total'))
        parts: list[str] = []
        advance_detail = _safe_text(row.get('advance_detail')).strip()
        payment_detail = _safe_text(row.get('payment_detail')).strip()
        if advance_detail:
            parts.append(f'Acomptes affect\u00e9s: {advance_detail}')
        if payment_detail:
            parts.append(f'Paiements affect\u00e9s: {payment_detail}')
        if paid > 0.000001:
            parts.append(f'Total pay\u00e9: {paid:.2f} / {target:.2f}; reste: {due:.2f}')
        else:
            parts.append(f'Aucun paiement affect\u00e9; reste: {due:.2f}')
        return ' | '.join(parts)

    def _display_text(cell) -> str:
        value = cell.value
        if value in (None, ''):
            return ''
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f'{float(value):,.2f}'
        return _safe_text(value)

    sorted_rows = sorted(
        rows,
        key=lambda row: (
            _safe_text(row.get('client')).casefold(),
            _safe_text(row.get('doc_date')),
            _safe_text(row.get('trailer_no')).casefold(),
            _safe_text(row.get('partner_ref')).casefold(),
        ),
    )

    last_col = len(headers)
    end_letter = get_column_letter(last_col)
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = 'A7'
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    try:
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    except Exception:
        pass
    ws.page_margins.left = 0.3
    ws.page_margins.right = 0.3
    ws.page_margins.top = 0.4
    ws.page_margins.bottom = 0.4

    ws.merge_cells(f'A1:{end_letter}1')
    ws['A1'] = _safe_text(metadata.get('title') or 'Situation liquidations')
    ws['A1'].fill = title_fill
    ws['A1'].font = title_font
    ws['A1'].alignment = left
    ws.merge_cells(f'A2:{end_letter}2')
    ws['A2'] = _safe_text(metadata.get('subtitle') or 'Synth\u00e8se des liquidations visibles apr\u00e8s filtre.')
    ws['A2'].fill = subtitle_fill
    ws['A2'].font = subtitle_font
    ws['A2'].alignment = left
    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 22

    export_time = _safe_text(metadata.get('exported_at') or datetime.now().strftime('%d/%m/%Y %H:%M'))
    meta_pairs = [
        ('Lignes export\u00e9es', str(len(sorted_rows))),
        ('Export g\u00e9n\u00e9r\u00e9 le', export_time),
        ('Filtre soci\u00e9t\u00e9', _safe_text(metadata.get('company') or 'Toutes')),
        ('Filtre client', _safe_text(metadata.get('client') or 'Tous')),
        ('Filtre partenaire', _safe_text(metadata.get('partner') or 'Tous')),
        ('Filtre paiement', _safe_text(metadata.get('payment_status') or 'Tous')),
        ('Virements soci\u00e9t\u00e9', _money_text(_safe_float(metadata.get('payment_total_amount')))),
        ('Affect\u00e9 liquidations', _money_text(_safe_float(metadata.get('payment_liquidation_covered_amount')))),
        ('Hors liquidations', _money_text(_safe_float(metadata.get('payment_non_liquidation_amount')))),
    ]
    meta_positions = [(3, 1), (3, 5), (3, 9), (4, 1), (4, 5), (4, 9), (5, 1), (5, 5), (5, 9)]
    for (label, value), (row_idx, col_idx) in zip(meta_pairs, meta_positions):
        label_cell = ws.cell(row_idx, col_idx, label)
        value_cell = ws.cell(row_idx, col_idx + 1, value)
        label_cell.fill = label_fill
        label_cell.font = bold_font
        label_cell.alignment = center
        label_cell.border = border
        value_cell.font = regular_font
        value_cell.alignment = left
        value_cell.border = border
    for row_idx in (3, 4, 5):
        ws.row_dimensions[row_idx].height = 20

    header_row = 7
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(header_row, col_idx, header)
        cell.fill = accent_fill if col_idx in money_cols else header_fill
        cell.font = white_font
        cell.alignment = center_wrap
        cell.border = header_border
    ws.row_dimensions[header_row].height = 36

    totals = {idx: 0.0 for idx in money_cols}
    data_start = header_row + 1
    for row_idx, row in enumerate(sorted_rows, start=data_start):
        fill = zebra_fill if (row_idx - data_start) % 2 else plain_fill
        due = _safe_float(row.get('transfer_due'))
        target = _collection_target(row)
        gap = _liquidation_invoice_gap(row, target)
        values = [
            _safe_text(row.get('doc_date')),
            _safe_text(row.get('company')),
            _safe_text(row.get('partner')),
            _safe_text(row.get('client')),
            _safe_text(row.get('trailer_no')),
            _safe_text(row.get('export_no')),
            _safe_text(row.get('partner_ref')),
            _safe_text(row.get('invoice_no')),
            _safe_text(row.get('invoice_status')),
            _safe_float(row.get('gross_sales')),
            _safe_float(row.get('customs_amount')),
            _safe_float(row.get('commission_amount')),
            _safe_float(row.get('net_amount')),
            target,
            gap,
            _safe_float(row.get('advance_allocated')),
            _safe_float(row.get('transfers_total')),
            due,
            _payment_status_text(row.get('payment_status')),
            _payment_detail(row, target, due),
            _safe_text(row.get('customs_note')),
        ]
        for col_idx, value in enumerate(values, start=1):
            cell = ws.cell(row_idx, col_idx, value)
            cell.font = regular_font
            cell.fill = money_fill if col_idx in money_cols else fill
            cell.border = border
            if col_idx in money_cols:
                cell.number_format = money_fmt
                cell.alignment = right
                totals[col_idx] += _safe_float(value)
            elif col_idx in (1, 5, 6, 7, 8, 9, 19):
                cell.alignment = center
            else:
                cell.alignment = left if col_idx not in (20, 21) else Alignment(horizontal='left', vertical='center', wrap_text=True)
            if col_idx == 15 and abs(gap) > 0.000001:
                cell.font = red_font
            if col_idx == 18 and due > 0.000001:
                cell.fill = due_fill
                cell.font = red_font
            if col_idx == 19 and due <= 0.000001:
                cell.fill = paid_fill
                cell.font = green_font
        ws.row_dimensions[row_idx].height = 21

    end_data_row = max(data_start, data_start + len(sorted_rows) - 1)
    total_row = end_data_row + 1
    ws.cell(total_row, 1, 'TOTAL')
    ws.cell(total_row, 1).font = bold_font
    ws.cell(total_row, 1).alignment = left
    for col_idx in range(1, last_col + 1):
        cell = ws.cell(total_row, col_idx)
        cell.fill = total_fill
        cell.border = border
        cell.font = bold_font
        if col_idx in totals:
            cell.value = totals[col_idx]
            cell.number_format = money_fmt
            cell.alignment = right
        elif col_idx != 1:
            cell.alignment = left
    ws.row_dimensions[total_row].height = 22

    if sorted_rows:
        ws.auto_filter.ref = f'A{header_row}:{end_letter}{end_data_row}'
    try:
        ws.print_title_rows = f'${header_row}:${header_row}'
    except Exception:
        pass

    minimums = {1: 13, 2: 17, 3: 20, 4: 20, 5: 13, 6: 13, 7: 16, 8: 20, 9: 14, 10: 14, 11: 13, 12: 12, 13: 13, 14: 14, 15: 14, 16: 14, 17: 14, 18: 14, 19: 14, 20: 36, 21: 26}
    maximums = {1: 16, 2: 28, 3: 34, 4: 34, 5: 18, 6: 18, 7: 24, 8: 36, 9: 20, 10: 17, 11: 16, 12: 15, 13: 16, 14: 17, 15: 17, 16: 17, 17: 17, 18: 17, 19: 20, 20: 72, 21: 48}
    for col_idx in range(1, last_col + 1):
        best = minimums.get(col_idx, 10)
        for row_idx in range(1, ws.max_row + 1):
            text = _display_text(ws.cell(row_idx, col_idx)).replace('\r\n', '\n').replace('\r', '\n')
            if not text:
                continue
            longest = max((len(part) for part in text.split('\n')), default=len(text))
            best = max(best, longest + 2)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(best, maximums.get(col_idx, 40))

    def _sheet_name(base: str) -> str:
        clean = ''.join('_' if ch in r'[]:*?/\\' else ch for ch in _safe_text(base)).strip() or 'Synthese'
        clean = clean[:31]
        existing = {sheet.title for sheet in wb.worksheets}
        if clean not in existing:
            return clean
        stem = clean[:27].rstrip()
        idx = 2
        while True:
            candidate = f'{stem} {idx}'[:31]
            if candidate not in existing:
                return candidate
            idx += 1

    def _company_situation_sheets() -> None:
        if not sorted_rows:
            return
        payment_rows = list(metadata.get('payment_rows') or [])
        companies = sorted(
            {_safe_text(row.get('company')).strip() for row in sorted_rows if _safe_text(row.get('company')).strip()},
            key=lambda value: value.casefold(),
        )
        if not companies:
            return
        for company_name in companies:
            company_rows = [row for row in sorted_rows if _safe_text(row.get('company')).strip() == company_name]
            company_payments = [row for row in payment_rows if _safe_text(row.get('company')).strip() == company_name]
            non_liq = [row for row in company_payments if _safe_float(row.get('non_liquidation_amount')) > 0.009]
            ws_sum = wb.create_sheet(_sheet_name(f'Synthese {company_name}'))
            ws_sum.sheet_view.showGridLines = False

            gross_total = round(sum(_safe_float(row.get('gross_sales')) for row in company_rows), 2)
            net_total = round(sum(_safe_float(row.get('net_amount')) for row in company_rows), 2)
            target_total = round(sum(_collection_target(row) for row in company_rows), 2)
            payments_total = round(sum(_safe_float(row.get('amount')) for row in company_payments), 2)
            fee_total = round(sum(_safe_float(row.get('transfer_fee')) for row in company_payments), 2)
            bank_total = round(sum(_safe_float(row.get('received_bank')) for row in company_payments), 2)

            ws_sum.merge_cells('A1:E1')
            ws_sum['A1'] = f'Situation commerciale {company_name}'
            ws_sum['A1'].fill = title_fill
            ws_sum['A1'].font = title_font
            ws_sum['A1'].alignment = center
            ws_sum.row_dimensions[1].height = 28

            for row_idx in (3,):
                for col_idx in range(1, 6):
                    cell = ws_sum.cell(row_idx, col_idx)
                    cell.fill = header_fill
                    cell.font = white_font
                    cell.alignment = center_wrap
                    cell.border = header_border

            top_headers = ['Indicateur', 'Montant (€)', '', 'Lecture', '']
            for col_idx, value in enumerate(top_headers, start=1):
                ws_sum.cell(3, col_idx, value)
            indicators = [
                ("Chiffre d'affaires brut / Montant liquidation", gross_total, 'Total commercial brut des liquidations'),
                ('Net à facturer', net_total, 'Montant net issu des liquidations'),
                ('Montant attendu à recevoir / transférer', target_total, 'Base pratique : ce qui doit être envoyé à la société'),
                ('Virements reçus enregistrés', payments_total, 'Total des virements déjà reçus'),
                ('Frais bancaires', fee_total, 'Frais liés aux virements'),
                ('Reçu banque net', bank_total, 'Montant réellement reçu après frais'),
                ('Reste global réel à recevoir', '=B6-B7', 'Montant attendu - virements reçus'),
                ('Reste détaillé par client avant avances globales', '=SUM(E16:E26)', 'Somme des restes par client ci-dessous'),
                ('Avances / virements globaux reçus à répartir par client', '=B11-B10', "Ce montant réduit le reste global mais n'est pas attribué à un client précis"),
            ]
            for offset, (label, amount, note) in enumerate(indicators, start=4):
                ws_sum.cell(offset, 1, label)
                ws_sum.cell(offset, 2, amount)
                ws_sum.cell(offset, 4, note)
                if offset in (10, 12):
                    for col_idx in range(1, 6):
                        ws_sum.cell(offset, col_idx).fill = due_fill if offset == 10 else subtitle_fill
                        ws_sum.cell(offset, col_idx).font = bold_font
                for col_idx in (2,):
                    ws_sum.cell(offset, col_idx).number_format = money_fmt

            non_liq_start = 13
            if non_liq:
                for row_idx, pay in enumerate(non_liq, start=non_liq_start):
                    ws_sum.cell(row_idx, 2, _safe_float(pay.get('non_liquidation_amount')))
                    ws_sum.cell(row_idx, 4, _safe_text(pay.get('invoice_no') or pay.get('payment_kind') or 'Virement hors liquidations'))
                    ws_sum.cell(row_idx, 5, _safe_float(pay.get('non_liquidation_amount')))
                    ws_sum.cell(row_idx, 2).number_format = money_fmt
                    ws_sum.cell(row_idx, 5).number_format = money_fmt
                    for col_idx in range(1, 6):
                        ws_sum.cell(row_idx, col_idx).fill = PatternFill('solid', fgColor='FFF7D6')
                        ws_sum.cell(row_idx, col_idx).border = border

            client_header_row = max(15, non_liq_start + len(non_liq))
            client_headers = ['Client', 'Montant attendu (€)', '', 'Virements reçus (€)', 'Reste par client (€)']
            for col_idx, value in enumerate(client_headers, start=1):
                ws_sum.cell(client_header_row, col_idx, value)
                ws_sum.cell(client_header_row, col_idx).fill = header_fill
                ws_sum.cell(client_header_row, col_idx).font = white_font
                ws_sum.cell(client_header_row, col_idx).alignment = center_wrap
                ws_sum.cell(client_header_row, col_idx).border = header_border
            client_order = sorted(
                {_safe_text(row.get('client')).strip() or '-' for row in company_rows},
                key=lambda value: value.casefold(),
            )
            client_start = client_header_row + 1
            for row_idx, client_name in enumerate(client_order, start=client_start):
                c_rows = [row for row in company_rows if (_safe_text(row.get('client')).strip() or '-') == client_name]
                expected = round(sum(_collection_target(row) for row in c_rows), 2)
                paid = round(sum(_safe_float(row.get('transfers_total')) for row in c_rows), 2)
                ws_sum.cell(row_idx, 1, client_name)
                ws_sum.cell(row_idx, 2, expected)
                ws_sum.cell(row_idx, 4, paid)
                ws_sum.cell(row_idx, 5, f'=B{row_idx}-D{row_idx}')
                fill = zebra_fill if (row_idx - client_start) % 2 else plain_fill
                for col_idx in range(1, 6):
                    cell = ws_sum.cell(row_idx, col_idx)
                    cell.fill = fill
                    cell.border = border
                    cell.font = regular_font
                    cell.alignment = left if col_idx == 1 else right
                    if col_idx in (2, 4, 5):
                        cell.number_format = money_fmt
            total_row = client_start + len(client_order)
            ws_sum.cell(total_row, 1, 'TOTAL PAR CLIENTS')
            ws_sum.cell(total_row, 2, f'=SUM(B{client_start}:B{total_row-1})')
            ws_sum.cell(total_row, 4, f'=SUM(D{client_start}:D{total_row-1})')
            ws_sum.cell(total_row, 5, f'=SUM(E{client_start}:E{total_row-1})')
            ws_sum.cell(11, 2, f'=E{total_row}')
            ws_sum.cell(12, 2, '=B11-B10')
            for col_idx in range(1, 6):
                cell = ws_sum.cell(total_row, col_idx)
                cell.fill = total_fill
                cell.font = bold_font
                cell.border = border
                if col_idx in (2, 4, 5):
                    cell.number_format = money_fmt

            final_header = total_row + 3
            for col_idx, value in enumerate(['Rapprochement final', 'Montant (€)', '', 'Explication', ''], start=1):
                ws_sum.cell(final_header, col_idx, value)
                ws_sum.cell(final_header, col_idx).fill = header_fill
                ws_sum.cell(final_header, col_idx).font = white_font
                ws_sum.cell(final_header, col_idx).alignment = center_wrap
                ws_sum.cell(final_header, col_idx).border = header_border
            final_rows = [
                ('Total des restes par client', f'=E{total_row}', 'Détail client avant avances globales'),
                ('Moins : avances / virements globaux déjà reçus', '=-B12', 'À répartir plus tard selon instruction commerciale'),
                ('Reste global réel à recevoir', f'=B{final_header+1}+B{final_header+2}', 'Chiffre final à retenir'),
            ]
            for row_idx, (label, amount, note) in enumerate(final_rows, start=final_header + 1):
                ws_sum.cell(row_idx, 1, label)
                ws_sum.cell(row_idx, 2, amount)
                ws_sum.cell(row_idx, 4, note)
                for col_idx in range(1, 6):
                    cell = ws_sum.cell(row_idx, col_idx)
                    cell.fill = due_fill if row_idx == final_header + 3 else plain_fill
                    cell.border = border
                    cell.font = bold_font if row_idx == final_header + 3 else regular_font
                ws_sum.cell(row_idx, 2).number_format = money_fmt

            note_row = final_header + 5
            ws_sum.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=5)
            ws_sum.cell(note_row, 1, 'Note')
            ws_sum.cell(note_row, 1).fill = header_fill
            ws_sum.cell(note_row, 1).font = white_font
            ws_sum.merge_cells(start_row=note_row + 1, start_column=1, end_row=note_row + 1, end_column=5)
            ws_sum.cell(note_row + 1, 1, "Les avances globales reçues ne sont pas réparties arbitrairement entre clients dans cette synthèse.")
            ws_sum.merge_cells(start_row=note_row + 2, start_column=1, end_row=note_row + 2, end_column=5)
            ws_sum.cell(note_row + 2, 1, "Le détail par client reste basé uniquement sur les montants affectés aux liquidations.")
            for row_idx in range(3, note_row + 3):
                for col_idx in range(1, 6):
                    ws_sum.cell(row_idx, col_idx).border = border
            for row_idx in (note_row + 1, note_row + 2):
                ws_sum.cell(row_idx, 1).fill = subtitle_fill
                ws_sum.cell(row_idx, 1).font = subtitle_font
                ws_sum.cell(row_idx, 1).alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)

            for col_idx, width in enumerate((45, 18, 3, 42, 18), start=1):
                ws_sum.column_dimensions[get_column_letter(col_idx)].width = width
            for row_idx in range(1, note_row + 3):
                ws_sum.row_dimensions[row_idx].height = 22

    _company_situation_sheets()

    non_liquidation_payments = list(metadata.get('non_liquidation_payments') or [])
    if non_liquidation_payments:
        ws2 = wb.create_sheet('Paiements non affect\u00e9s')
        ws2.sheet_view.showGridLines = False
        headers2 = [
            'Date',
            'Soci\u00e9t\u00e9',
            'Client',
            'Facture',
            'Remorque',
            'Type',
            'Montant transfert',
            'Affect\u00e9 liquidations',
            'Hors liquidations',
            'R\u00e9f. bancaire',
            'Notes',
            'Action \u00e0 faire',
        ]
        end2 = get_column_letter(len(headers2))
        ws2.merge_cells(f'A1:{end2}1')
        ws2['A1'] = f"Paiements {_safe_text(metadata.get('company') or 'soci\u00e9t\u00e9')} / client non affect\u00e9s aux liquidations"
        ws2['A1'].fill = title_fill
        ws2['A1'].font = title_font
        ws2['A1'].alignment = left
        ws2.merge_cells(f'A2:{end2}2')
        ws2['A2'] = "Ces virements sont enregistr\u00e9s dans Paiements, mais ils ne diminuent aucun reste de liquidation tant qu'ils ne sont pas reli\u00e9s \u00e0 une exp\u00e9dition, une liquidation ou une allocation d'acompte."
        ws2['A2'].fill = subtitle_fill
        ws2['A2'].font = subtitle_font
        ws2['A2'].alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
        for col_idx, header in enumerate(headers2, start=1):
            cell = ws2.cell(4, col_idx, header)
            cell.fill = header_fill
            cell.font = white_font
            cell.alignment = center_wrap
            cell.border = header_border
        totals2 = {7: 0.0, 8: 0.0, 9: 0.0}
        for row_idx, row in enumerate(non_liquidation_payments, start=5):
            fill = zebra_fill if (row_idx - 5) % 2 else plain_fill
            values = [
                _safe_text(row.get('date')),
                _safe_text(row.get('company')),
                _safe_text(row.get('client')),
                _safe_text(row.get('invoice_no')),
                _safe_text(row.get('trailer_no')),
                _safe_text(row.get('payment_kind')),
                _safe_float(row.get('amount')),
                _safe_float(row.get('liquidation_covered_amount')),
                _safe_float(row.get('non_liquidation_amount')),
                _safe_text(row.get('bank_ref')),
                _safe_text(row.get('notes')),
                'Relier \u00e0 une liquidation / remorque ou corriger la ventilation',
            ]
            for col_idx, value in enumerate(values, start=1):
                cell = ws2.cell(row_idx, col_idx, value)
                cell.fill = fill
                cell.font = regular_font
                cell.border = border
                if col_idx in totals2:
                    cell.number_format = money_fmt
                    cell.alignment = right
                    totals2[col_idx] += _safe_float(value)
                else:
                    cell.alignment = left if col_idx not in (1,) else center
            ws2.row_dimensions[row_idx].height = 21
        total2 = 5 + len(non_liquidation_payments)
        ws2.cell(total2, 1, 'TOTAL')
        ws2.cell(total2, 1).font = bold_font
        for col_idx in range(1, len(headers2) + 1):
            cell = ws2.cell(total2, col_idx)
            cell.fill = total_fill
            cell.border = border
            cell.font = bold_font
            if col_idx in totals2:
                cell.value = totals2[col_idx]
                cell.number_format = money_fmt
                cell.alignment = right
        if non_liquidation_payments:
            ws2.auto_filter.ref = f'A4:{end2}{total2 - 1}'
        ws2.freeze_panes = 'A5'
        widths2 = {1: 13, 2: 20, 3: 28, 4: 28, 5: 18, 6: 24, 7: 17, 8: 18, 9: 17, 10: 18, 11: 42, 12: 42}
        for col_idx, width in widths2.items():
            ws2.column_dimensions[get_column_letter(col_idx)].width = width
        for row_idx in (1, 2, 4):
            ws2.row_dimensions[row_idx].height = 24 if row_idx != 2 else 34

    return _save(wb, path)


def export_payments_accounting_report(records: List[dict], path: str, metadata: dict | None = None) -> str:
    """Export a polished accounting workbook for customer bank transfers."""
    if Workbook is None:
        raise ModuleNotFoundError('openpyxl')

    metadata = metadata or {}
    wb = Workbook()
    ws = wb.active
    ws.title = 'Synthese'

    dark_fill = PatternFill('solid', fgColor='173A5B')
    title_fill = PatternFill('solid', fgColor='1F4E78')
    header_fill = PatternFill('solid', fgColor='2B5C8A')
    soft_fill = PatternFill('solid', fgColor='E8F0F8')
    zebra_fill = PatternFill('solid', fgColor='DCEBFA')
    money_fill = PatternFill('solid', fgColor='EEF6FF')
    caution_fill = PatternFill('solid', fgColor='FFF4D8')
    total_fill = PatternFill('solid', fgColor='E6F4EA')
    note_fill = PatternFill('solid', fgColor='F4F7FA')
    block_fill = PatternFill('solid', fgColor='E3EDF7')
    thin = Side(style='thin', color='D0D7DE')
    medium = Side(style='medium', color='8EA9DB')
    strong = Side(style='thick', color='5B9BD5')
    title_font = Font(bold=True, size=14, color='FFFFFF')
    header_font = Font(bold=True, color='FFFFFF')
    soft_header_font = Font(bold=True, color='000000')
    bold_font = Font(bold=True)
    sub_font = Font(italic=True, color='666666')
    center = Alignment(horizontal='center', vertical='center')
    left = Alignment(horizontal='left', vertical='center')
    right = Alignment(horizontal='right', vertical='center')
    wrap = Alignment(horizontal='left', vertical='center', wrap_text=False)
    money_fmt = '#,##0.00;[Red]-#,##0.00;-'

    def _safe_float(value) -> float:
        try:
            return float(value or 0)
        except Exception:
            return 0.0

    def _money_text(value) -> str:
        return f"{_safe_float(value):,.2f}".replace(',', ' ')

    def _money(cell):
        cell.number_format = money_fmt
        cell.alignment = right

    def _set_border(cell, *, left_side=None, right_side=None, top_side=None, bottom_side=None):
        cell.border = Border(
            left=left_side or thin,
            right=right_side or thin,
            top=top_side or thin,
            bottom=bottom_side or thin,
        )

    def _apply_range_border(sheet, start_row: int, end_row: int, start_col: int, end_col: int, outer_side=medium):
        for row_idx in range(start_row, end_row + 1):
            for col_idx in range(start_col, end_col + 1):
                left_side = outer_side if col_idx == start_col else thin
                right_side = outer_side if col_idx == end_col else thin
                top_side = outer_side if row_idx == start_row else thin
                bottom_side = outer_side if row_idx == end_row else thin
                _set_border(sheet.cell(row_idx, col_idx), left_side=left_side, right_side=right_side, top_side=top_side, bottom_side=bottom_side)

    def _prepare_sheet(sheet, title_range: str, title: str, subtitle_range: str, subtitle: str, freeze_ref: str, filter_ref: str | None = None) -> None:
        sheet.merge_cells(title_range)
        title_cell = sheet[title_range.split(':')[0]]
        title_cell.value = title
        title_cell.fill = title_fill
        title_cell.font = title_font
        title_cell.alignment = left
        sheet.merge_cells(subtitle_range)
        subtitle_cell = sheet[subtitle_range.split(':')[0]]
        subtitle_cell.value = subtitle
        subtitle_cell.font = sub_font
        subtitle_cell.alignment = left
        sheet.freeze_panes = freeze_ref
        if filter_ref:
            sheet.auto_filter.ref = filter_ref
        sheet.sheet_view.showGridLines = False
        sheet.print_options.horizontalCentered = False
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        try:
            sheet.sheet_properties.pageSetUpPr.fitToPage = True
        except Exception:
            pass
        sheet.page_margins.left = 0.3
        sheet.page_margins.right = 0.3
        sheet.page_margins.top = 0.55
        sheet.page_margins.bottom = 0.45
        sheet.page_margins.header = 0.2
        sheet.page_margins.footer = 0.2

    def _group_band(sheet, row_idx: int, bands: list[tuple[int, int, str]]) -> None:
        for start_col, end_col, label in bands:
            start_letter = get_column_letter(start_col)
            end_letter = get_column_letter(end_col)
            sheet.merge_cells(f'{start_letter}{row_idx}:{end_letter}{row_idx}')
            cell = sheet.cell(row_idx, start_col, label)
            cell.fill = soft_fill
            cell.font = soft_header_font
            cell.alignment = center
            _apply_range_border(sheet, row_idx, row_idx, start_col, end_col, outer_side=medium)

    def _table_header(sheet, row_idx: int, headers: list[str], money_cols: tuple[int, ...] = ()) -> None:
        for col_idx, header in enumerate(headers, 1):
            cell = sheet.cell(row_idx, col_idx, header)
            cell.font = header_font
            cell.fill = dark_fill if col_idx in money_cols else header_fill
            cell.alignment = center
            _set_border(cell, left_side=medium if col_idx == 1 else None, right_side=medium if col_idx == len(headers) else None, top_side=medium, bottom_side=medium)

    def _format_table(sheet, first_row: int, last_row: int, money_cols: tuple[int, ...], wrap_cols: tuple[int, ...] = (), total_row: int | None = None):
        for row_idx in range(first_row, last_row + 1):
            is_total = total_row is not None and row_idx == total_row
            for col_idx in range(1, sheet.max_column + 1):
                cell = sheet.cell(row_idx, col_idx)
                if is_total:
                    cell.fill = total_fill
                    cell.font = bold_font
                elif row_idx % 2 == 0:
                    cell.fill = money_fill if col_idx in money_cols else zebra_fill
                elif col_idx in money_cols:
                    cell.fill = money_fill
                cell.alignment = right if col_idx in money_cols else left
                _set_border(cell)
                if col_idx in money_cols and cell.value not in (None, ''):
                    _money(cell)
            sheet.row_dimensions[row_idx].height = 21
        _apply_range_border(sheet, first_row, last_row, 1, sheet.max_column, outer_side=medium)

    def _best_width(sheet, col_idx: int, minimum: int = 12, maximum: int = 42) -> int:
        best = minimum
        for row in range(1, sheet.max_row + 1):
            value = sheet.cell(row, col_idx).value
            if value in (None, ''):
                continue
            text = _safe_text(value)
            longest = max((len(part) for part in text.split('\n')), default=len(text))
            best = max(best, min(longest + 2, maximum))
        return min(best, maximum)

    def _set_widths(sheet, widths: dict[str, int]):
        for letter, width in widths.items():
            sheet.column_dimensions[letter].width = width

    def _comment_from_record(rec: dict) -> str:
        if _safe_text(rec.get('invoice_no')):
            return 'Règlement direct facture'
        if _safe_float(rec.get('unallocated_amount')) > 0.009:
            return 'Acompte partiellement affecté'
        return 'Acompte affecté / en attente selon ventilation'

    def _operation_title(rec: dict) -> str:
        parts = []
        if _safe_text(rec.get('invoice_no')):
            parts.append(f"Facture: {_safe_text(rec.get('invoice_no'))}")
        else:
            parts.append(f"Paiement #{_safe_text(rec.get('id'))}")
        if _safe_text(rec.get('trailer_no')):
            parts.append(f"Remorque: {_safe_text(rec.get('trailer_no'))}")
        if _safe_text(rec.get('client')):
            parts.append(f"Client: {_safe_text(rec.get('client'))}")
        if _safe_text(rec.get('bank_ref')):
            parts.append(f"Pièce: {_safe_text(rec.get('bank_ref'))}")
        return ' | '.join(parts)

    records = sorted(records, key=lambda r: (_safe_text(r.get('date')), _safe_text(r.get('client')), _safe_text(r.get('invoice_no')), _safe_text(r.get('bank_ref'))))
    gross_total = sum(_safe_float(r.get('amount')) for r in records)
    fee_total = sum(_safe_float(r.get('transfer_fee')) for r in records)
    net_total = sum(_safe_float(r.get('received_bank')) for r in records)
    unique_clients = len({(_safe_text(r.get('client')).strip()) for r in records if _safe_text(r.get('client')).strip()})
    unique_companies = len({(_safe_text(r.get('company')).strip()) for r in records if _safe_text(r.get('company')).strip()})
    unique_invoices = len({(_safe_text(r.get('invoice_no')).strip()) for r in records if _safe_text(r.get('invoice_no')).strip()})

    def _metric_card(sheet, label_range: str, value_range: str, label: str, value, *, money: bool = False, caution: bool = False):
        sheet.merge_cells(label_range)
        label_cell = sheet[label_range.split(':')[0]]
        label_cell.value = label
        label_cell.fill = soft_fill
        label_cell.font = bold_font
        label_cell.alignment = center
        sheet.merge_cells(value_range)
        value_cell = sheet[value_range.split(':')[0]]
        value_cell.value = value
        value_cell.alignment = center if not money else right
        value_cell.font = Font(bold=True, size=12)
        value_cell.fill = caution_fill if caution else (money_fill if money else note_fill)
        if money:
            _money(value_cell)
        start_col = sheet[value_range.split(':')[0]].column
        end_col = sheet[value_range.split(':')[1]].column
        start_row = int(''.join(ch for ch in label_range.split(':')[0] if ch.isdigit()))
        end_row = int(''.join(ch for ch in value_range.split(':')[1] if ch.isdigit()))
        _apply_range_border(sheet, start_row, end_row, start_col, end_col, outer_side=medium)

    def _compact_summary_card(sheet, cell_range: str, label: str, value, *, money: bool = False, caution: bool = False):
        sheet.merge_cells(cell_range)
        cell = sheet[cell_range.split(':')[0]]
        display_value = _money_text(value) if money else _safe_text(value)
        cell.value = f'{label} : {display_value}'.strip(' :')
        cell.fill = caution_fill if caution else (money_fill if money else note_fill)
        cell.font = bold_font
        cell.alignment = left
        start_ref, end_ref = cell_range.split(':')
        start_col = sheet[start_ref].column
        end_col = sheet[end_ref].column
        row_idx = int(''.join(ch for ch in start_ref if ch.isdigit()))
        _apply_range_border(sheet, row_idx, row_idx, start_col, end_col, outer_side=medium)

    control_gap = round(gross_total - fee_total - net_total, 2)

    # Sheet 1 - Synthese
    _prepare_sheet(
        ws,
        'A1:L1',
        metadata.get('title') or 'Rapport comptable des virements clients',
        'A2:L2',
        metadata.get('subtitle') or "Montant reçu banque = montant transfert - frais d'envoi. Le montant transfert reste la base de lettrage client.",
        'A6',
        'A5:L5',
    )

    _metric_card(ws, 'A4:B4', 'A5:B5', 'Date export', metadata.get('export_date') or datetime.now().strftime('%Y-%m-%d %H:%M'))
    _metric_card(ws, 'C4:F4', 'C5:F5', 'Périmètre', metadata.get('scope') or 'Paiements visibles / filtrés')
    _metric_card(ws, 'G4:H4', 'G5:H5', 'Total transferts', gross_total, money=True)
    _metric_card(ws, 'I4:J4', 'I5:J5', 'Frais bancaires', fee_total, money=True)
    _metric_card(ws, 'K4:L4', 'K5:L5', 'Reçu banque', net_total, money=True)

    _metric_card(ws, 'A7:C7', 'A8:C8', 'Nb lignes', len(records))
    _metric_card(ws, 'D7:F7', 'D8:F8', 'Nb sociétés', unique_companies)
    _metric_card(ws, 'G7:I7', 'G8:I8', 'Nb clients', unique_clients)
    _metric_card(ws, 'J7:L7', 'J8:L8', 'Nb factures', unique_invoices)
    _metric_card(ws, 'A10:C10', 'A11:C11', 'Écart contrôle', control_gap, money=True, caution=abs(control_gap) > 0.009)
    ws.merge_cells('D10:L11')
    ws['D10'] = 'Lecture comptable : le transfert brut sert au lettrage client ; les frais restent distincts et le reçu banque doit égaler transfert - frais.'
    ws['D10'].fill = note_fill
    ws['D10'].font = bold_font
    ws['D10'].alignment = wrap
    _apply_range_border(ws, 10, 11, 4, 12, outer_side=medium)

    _group_band(ws, 12, [(1, 6, 'Identification / Références'), (7, 10, 'Analyse bancaire'), (11, 12, 'Observations')])
    headers = ['Date', 'Société', 'Client', 'Type', 'Facture', 'Remorque', 'Devise', 'Montant transfert', "Frais d'envoi", 'Reçu banque', 'Réf. bancaire', 'Note']
    _table_header(ws, 13, headers, money_cols=(8, 9, 10))
    for row_idx, rec in enumerate(records, start=14):
        values = [
            *(_safe_text(rec.get(key)) for key in ('date', 'company', 'client', 'payment_kind', 'invoice_no', 'trailer_no', 'currency')),
            _safe_float(rec.get('amount')), _safe_float(rec.get('transfer_fee')), _safe_float(rec.get('received_bank')),
            _safe_text(rec.get('bank_ref')), _safe_text(rec.get('notes')),
        ]
        for col_idx, value in enumerate(values, 1):
            ws.cell(row_idx, col_idx, value)
    total_row = 14 + len(records)
    ws.cell(total_row, 1, 'TOTAL GÉNÉRAL')
    ws.cell(total_row, 8, gross_total)
    ws.cell(total_row, 9, fee_total)
    ws.cell(total_row, 10, net_total)
    _format_table(ws, 14, total_row, money_cols=(8, 9, 10), wrap_cols=(), total_row=total_row)
    _set_widths(ws, {
        'A': 12, 'B': 18, 'C': 26, 'D': 20, 'E': 28, 'F': 16, 'G': 10,
        'H': 18, 'I': 16, 'J': 18, 'K': _best_width(ws, 11, 18, 42), 'L': _best_width(ws, 12, 24, 64),
    })
    for merged_range in list(ws.merged_cells.ranges):
        if merged_range.min_row >= 3 and merged_range.max_row <= 12:
            ws.unmerge_cells(str(merged_range))
    ws.delete_rows(3, 10)
    ws.insert_rows(3, 2)
    ws.freeze_panes = 'A6'
    ws.auto_filter.ref = f'A5:L{ws.max_row}'
    _compact_summary_card(ws, 'A3:B3', 'Date export', metadata.get('export_date') or datetime.now().strftime('%Y-%m-%d %H:%M'))
    _compact_summary_card(ws, 'C3:F3', 'Périmètre', metadata.get('scope') or 'Paiements visibles / filtres')
    _compact_summary_card(ws, 'G3:H3', 'Total transferts', gross_total, money=True)
    _compact_summary_card(ws, 'I3:J3', 'Frais bancaires', fee_total, money=True)
    _compact_summary_card(ws, 'K3:L3', 'Reçu banque', net_total, money=True)
    _compact_summary_card(ws, 'A4:B4', 'Nb lignes', len(records))
    _compact_summary_card(ws, 'C4:D4', 'Nb sociétés', unique_companies)
    _compact_summary_card(ws, 'E4:F4', 'Nb clients', unique_clients)
    _compact_summary_card(ws, 'G4:H4', 'Nb factures', unique_invoices)
    _compact_summary_card(ws, 'I4:J4', 'Écart contrôle', control_gap, money=True, caution=abs(control_gap) > 0.009)
    _compact_summary_card(ws, 'K4:L4', 'Lecture', 'Transfert brut = base client ; frais bancaires séparés.')

    # Sheet 2 - Lettrage
    ws2 = wb.create_sheet('Lettrage')
    _prepare_sheet(
        ws2,
        'A1:L1',
        'Lettrage paiements / factures / avances',
        'A2:L2',
        'Le transfert brut pilote le lettrage client. Les frais restent une charge bancaire séparée. La remorque est reprise quand elle est disponible.',
        'A7',
        'A6:L6',
    )
    _group_band(ws2, 5, [(1, 5, 'Identification commerciale'), (6, 11, 'Montants et affectation'), (12, 12, 'Analyse')])
    headers2 = ['Date', 'Société', 'Client', 'Facture', 'Remorque', 'Type', 'Transfert', 'Frais', 'Reçu banque', 'Affecté', 'Non affecté', 'Commentaire']
    _table_header(ws2, 6, headers2, money_cols=(7, 8, 9, 10, 11))
    for row_idx, rec in enumerate(records, start=7):
        allocated = _safe_float(rec.get('allocated_amount'))
        unallocated = _safe_float(rec.get('unallocated_amount'))
        values = [
            *(_safe_text(rec.get(key)) for key in ('date', 'company', 'client', 'invoice_no', 'trailer_no', 'payment_kind')),
            _safe_float(rec.get('amount')), _safe_float(rec.get('transfer_fee')), _safe_float(rec.get('received_bank')),
            allocated, unallocated, _comment_from_record(rec),
        ]
        for col_idx, value in enumerate(values, 1):
            ws2.cell(row_idx, col_idx, value)
    total_row2 = 7 + len(records)
    ws2.cell(total_row2, 1, 'TOTAL GÉNÉRAL')
    for col_idx, value in ((7, gross_total), (8, fee_total), (9, net_total), (10, sum(_safe_float(r.get('allocated_amount')) for r in records)), (11, sum(_safe_float(r.get('unallocated_amount')) for r in records))):
        ws2.cell(total_row2, col_idx, value)
    _format_table(ws2, 7, total_row2, money_cols=(7, 8, 9, 10, 11), wrap_cols=(), total_row=total_row2)
    _set_widths(ws2, {
        'A': 12, 'B': 18, 'C': 24, 'D': 28, 'E': 16, 'F': 18,
        'G': 16, 'H': 14, 'I': 16, 'J': 14, 'K': 14, 'L': _best_width(ws2, 12, 24, 58),
    })

    # Sheet 3 - Journal entries (grouped blocks)
    ws3 = wb.create_sheet('Ecritures_proposees')
    _prepare_sheet(
        ws3,
        'A1:G1',
        'Écritures comptables',
        'A2:G2',
        'Présentation groupée par pièce / facture : chaque opération est encadrée dans un bloc unique pour lecture comptable rapide.',
        'A6',
        None,
    )
    ws3.merge_cells('A4:G4')
    ws3['A4'] = 'Plan comptable : 512 Banque | 627 Frais bancaires | 411 Clients | 4191 Avances et acomptes reçus'
    ws3['A4'].fill = note_fill
    ws3['A4'].font = bold_font
    ws3['A4'].alignment = wrap
    _apply_range_border(ws3, 4, 4, 1, 7, outer_side=medium)

    row3 = 6
    debit_total = 0.0
    credit_total = 0.0
    entry_headers = ['Date', 'Journal', 'Compte', 'Intitulé compte', 'Libellé écriture', 'Débit', 'Crédit']
    libelle_max_len = len('Libellé écriture')
    compte_name_max_len = len('Intitulé compte')
    for rec in records:
        amount = _safe_float(rec.get('amount'))
        fee = _safe_float(rec.get('transfer_fee'))
        net = _safe_float(rec.get('received_bank'))
        client = _safe_text(rec.get('client'))
        piece = _safe_text(rec.get('bank_ref') or rec.get('invoice_no') or rec.get('id'))
        base_label = f"{_safe_text(rec.get('payment_kind'))} {client}".strip()
        # Money received before it settles an invoice is an advance, as in the comment column.
        credit_account = '411' if _safe_text(rec.get('invoice_no')) else '4191'
        credit_name = 'Clients - avances et acomptes reçus' if credit_account == '4191' else 'Clients'
        entry_lines = [
            [rec.get('date', ''), 'BQ', '512', 'Banque', f'Encaissement net - {base_label}', net, None],
        ]
        if fee > 0.009:
            entry_lines.append([rec.get('date', ''), 'BQ', '627', 'Frais bancaires', f'Frais sur virement - {base_label}', fee, None])
        entry_lines.append([rec.get('date', ''), 'BQ', credit_account, credit_name, f'Contrepartie client - {base_label}', None, amount])
        for line in entry_lines:
            compte_name_max_len = max(compte_name_max_len, len(_safe_text(line[3])))
            libelle_max_len = max(libelle_max_len, len(_safe_text(line[4])))

        title_row = row3
        header_row = row3 + 1
        first_line_row = row3 + 2
        last_line_row = first_line_row + len(entry_lines) - 1

        ws3.merge_cells(start_row=title_row, start_column=1, end_row=title_row, end_column=7)
        ws3.cell(title_row, 1, _operation_title({**rec, 'bank_ref': piece})).fill = title_fill
        ws3.cell(title_row, 1).font = title_font
        ws3.cell(title_row, 1).alignment = left

        for col_idx, header in enumerate(entry_headers, 1):
            cell = ws3.cell(header_row, col_idx, header)
            cell.fill = block_fill
            cell.font = bold_font
            cell.alignment = center

        cur_row = first_line_row
        for line in entry_lines:
            for col_idx, value in enumerate(line, 1):
                ws3.cell(cur_row, col_idx, value)
                if col_idx in (6, 7) and value not in (None, ''):
                    _money(ws3.cell(cur_row, col_idx))
                    ws3.cell(cur_row, col_idx).fill = money_fill
                else:
                    ws3.cell(cur_row, col_idx).alignment = left
            debit_total += _safe_float(line[5])
            credit_total += _safe_float(line[6])
            cur_row += 1

        _apply_range_border(ws3, title_row, last_line_row, 1, 7, outer_side=medium)
        for row_idx in range(header_row, last_line_row + 1):
            for col_idx in range(1, 8):
                cell = ws3.cell(row_idx, col_idx)
                if row_idx > header_row and row_idx % 2 == 0 and col_idx not in (6, 7):
                    cell.fill = zebra_fill
                _set_border(cell)
        row3 = last_line_row + 2

    ws3.merge_cells(start_row=row3, start_column=1, end_row=row3, end_column=5)
    ws3.cell(row3, 1, 'TOTAL GÉNÉRAL').fill = total_fill
    ws3.cell(row3, 1).font = bold_font
    ws3.cell(row3, 1).alignment = left
    ws3.cell(row3, 6, debit_total)
    ws3.cell(row3, 7, credit_total)
    _money(ws3.cell(row3, 6)); _money(ws3.cell(row3, 7))
    for col_idx in range(1, 8):
        cell = ws3.cell(row3, col_idx)
        cell.fill = total_fill
        cell.font = bold_font
    _apply_range_border(ws3, row3, row3, 1, 7, outer_side=strong)

    _set_widths(ws3, {
        'A': 12, 'B': 10, 'C': 12,
        'D': min(max(compte_name_max_len + 3, 24), 36),
        'E': min(max(libelle_max_len + 4, 34), 80),
        'F': 16, 'G': 16,
    })

    for sheet, title_rows in ((ws, '$1:$5'), (ws2, '$1:$6'), (ws3, '$1:$6')):
        for row in range(1, sheet.max_row + 1):
            if row == 1:
                sheet.row_dimensions[row].height = 24
            elif row == 2:
                sheet.row_dimensions[row].height = 22
            elif sheet is ws and row in (3, 4):
                sheet.row_dimensions[row].height = 22
            elif sheet is ws and row == 5:
                sheet.row_dimensions[row].height = 24
            else:
                sheet.row_dimensions[row].height = max(sheet.row_dimensions[row].height or 0, 21)
        try:
            sheet.print_title_rows = title_rows
        except Exception:
            pass

    return _save(wb, path)


def export_liquidation_detail_report(summary_rows: List[dict], detail_rows: List[dict], path: str, metadata: dict | None = None) -> str:
    """Export a two-sheet liquidation workbook driven by the current filtered list."""
    if Workbook is None:
        raise ModuleNotFoundError('openpyxl')

    metadata = metadata or {}
    wb = Workbook()
    ws = wb.active
    ws.title = str(metadata.get('summary_sheet') or 'Synthese')
    ws2 = wb.create_sheet(str(metadata.get('detail_sheet') or 'Detail'))

    title_fill = PatternFill('solid', fgColor='1F4E78')
    subtitle_fill = PatternFill('solid', fgColor='EAF2FB')
    header_fill = PatternFill('solid', fgColor='2F5F8F')
    accent_fill = PatternFill('solid', fgColor='173A5B')
    zebra_fill = PatternFill('solid', fgColor='D7E8FA')
    plain_fill = PatternFill('solid', fgColor='FFFFFF')
    money_fill = PatternFill('solid', fgColor='EEF6FF')
    label_fill = PatternFill('solid', fgColor='E3EDF7')
    total_fill = PatternFill('solid', fgColor='E6F4EA')
    regular_font = Font(name='Calibri', size=11)
    white_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    title_font = Font(name='Calibri', size=14, bold=True, color='FFFFFF')
    subtitle_font = Font(name='Calibri', size=11, italic=True, color='5B6570')
    bold_font = Font(name='Calibri', size=11, bold=True)
    thin = Side(style='thin', color='D0D7DE')
    medium = Side(style='medium', color='8EA9DB')
    left = Alignment(horizontal='left', vertical='center')
    center = Alignment(horizontal='center', vertical='center')
    center_wrap = Alignment(horizontal='center', vertical='center', wrap_text=True)
    right = Alignment(horizontal='right', vertical='center')
    money_fmt = '#,##0.00;[Red]-#,##0.00;-'
    qty_fmt = '#,##0.00'
    int_fmt = '#,##0'

    summary_headers = [
        'Date de\nréception',
        'Société',
        'Mode de\nvente',
        'Client',
        'Remorque',
        'N°\nexpédition',
        'Montant\nliquidation',
        'Montant\ncommission',
        'Montant\ndédouanement',
        'Net à\nfacturer',
        'Montant\nrapprochement',
    ]
    detail_headers = [
        'Date de\nréception',
        'Société',
        'Mode de\nvente',
        'Client',
        'Remorque',
        'N°\nexpédition',
        'Type\nligne',
        'Colis',
        'P. brut',
        'P. net',
        'PU',
        'Montant\nligne',
        'Montant\nremise',
        'Frais\nmanuels',
        'TVA\nrécupérable',
        'Montant\nliquidation',
        'Montant\ncommission',
        'Montant\ndédouanement',
        'Montant\nrapprochement',
        'Net à\nfacturer',
    ]

    def _safe_float(value) -> float:
        try:
            return float(value or 0)
        except Exception:
            return 0.0

    def _set_border(cell, *, left_side=None, right_side=None, top_side=None, bottom_side=None):
        cell.border = Border(
            left=left_side or thin,
            right=right_side or thin,
            top=top_side or thin,
            bottom=bottom_side or thin,
        )

    def _apply_range_border(sheet, start_row: int, end_row: int, start_col: int, end_col: int, outer_side=medium):
        for row_idx in range(start_row, end_row + 1):
            for col_idx in range(start_col, end_col + 1):
                _set_border(
                    sheet.cell(row_idx, col_idx),
                    left_side=outer_side if col_idx == start_col else thin,
                    right_side=outer_side if col_idx == end_col else thin,
                    top_side=outer_side if row_idx == start_row else thin,
                    bottom_side=outer_side if row_idx == end_row else thin,
                )

    def _display_text(cell) -> str:
        value = cell.value
        if value in (None, ''):
            return ''
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            fmt = _safe_text(cell.number_format)
            if fmt == int_fmt:
                return f'{int(round(value)):,}'
            if fmt in (qty_fmt, money_fmt):
                return f'{float(value):,.2f}'
        return _safe_text(value)

    def _best_width(sheet, col_idx: int, minimum: int = 8, maximum: int = 40, data_start_row: int = 1) -> int:
        best = minimum
        for row_idx in range(data_start_row, sheet.max_row + 1):
            cell = sheet.cell(row_idx, col_idx)
            text = _display_text(cell)
            if not text:
                continue
            longest = max((len(part) for part in text.split('\n')), default=len(text))
            padding = 3 if row_idx == 5 else 2
            best = max(best, min(longest + padding, maximum))
        return min(best, maximum)

    def _prepare_sheet(sheet, headers: list[str], title: str, subtitle: str):
        last_col = len(headers)
        end_letter = get_column_letter(last_col)
        sheet.merge_cells(f'A1:{end_letter}1')
        sheet['A1'] = title
        sheet['A1'].fill = title_fill
        sheet['A1'].font = title_font
        sheet['A1'].alignment = left
        sheet.merge_cells(f'A2:{end_letter}2')
        sheet['A2'] = subtitle
        sheet['A2'].fill = subtitle_fill
        sheet['A2'].font = subtitle_font
        sheet['A2'].alignment = left
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = 'A6'
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        try:
            sheet.sheet_properties.pageSetUpPr.fitToPage = True
        except Exception:
            pass
        sheet.page_margins.left = 0.3
        sheet.page_margins.right = 0.3
        sheet.page_margins.top = 0.4
        sheet.page_margins.bottom = 0.4
        sheet.row_dimensions[1].height = 24
        sheet.row_dimensions[2].height = 22

    def _write_meta(sheet, headers: list[str], rows_count: int):
        end_col = len(headers)
        export_time = _safe_text(metadata.get('exported_at') or datetime.now().strftime('%d/%m/%Y %H:%M'))
        pairs = [
            ('Lignes exportées', str(rows_count)),
            ('Export généré le', export_time),
            ('Filtre société', _safe_text(metadata.get('company') or 'Toutes')),
            ('Filtre client', _safe_text(metadata.get('client') or 'Tous')),
            ('Filtre partenaire', _safe_text(metadata.get('partner') or 'Tous')),
            ('Recherche', _safe_text(metadata.get('search') or '')),
        ]
        row_start = 3
        if end_col >= 20:
            block_starts = [1, 5, 13]
        elif end_col >= 11:
            block_starts = [1, 4, 8]
        else:
            block_starts = [1, max(3, end_col // 2)]
        pair_index = 0
        current_row = row_start
        while pair_index < len(pairs):
            for start_col in block_starts:
                if pair_index >= len(pairs):
                    break
                label, value = pairs[pair_index]
                pair_index += 1
                if not value or start_col > end_col:
                    continue
                value_col = min(end_col, start_col + 1)
                label_cell = sheet.cell(current_row, start_col, label)
                label_cell.fill = label_fill
                label_cell.font = bold_font
                label_cell.alignment = center
                _set_border(label_cell)
                value_cell = sheet.cell(current_row, value_col, value)
                value_cell.font = regular_font
                value_cell.alignment = left
                _set_border(value_cell)
            current_row += 1
        _apply_range_border(sheet, row_start, max(row_start, current_row - 1), 1, end_col, outer_side=medium)

    def _table_header(sheet, row_idx: int, headers: list[str], money_cols: tuple[int, ...] = ()):
        for col_idx, header in enumerate(headers, start=1):
            cell = sheet.cell(row_idx, col_idx, header)
            cell.fill = accent_fill if col_idx in money_cols else header_fill
            cell.font = white_font
            cell.alignment = center_wrap
            _set_border(
                cell,
                left_side=medium if col_idx == 1 else thin,
                right_side=medium if col_idx == len(headers) else thin,
                top_side=medium,
                bottom_side=medium,
            )

    def _append_summary(sheet, rows: list[dict]):
        start_row = 6
        money_cols = (7, 8, 9, 10, 11)
        emphasized_cols = (7, 10)
        numeric_totals = {idx: 0.0 for idx in money_cols}
        for row_idx, row in enumerate(rows, start=start_row):
            values = [
                _safe_text(row.get('doc_date')),
                _safe_text(row.get('company')),
                _safe_text(row.get('sale_mode')),
                _safe_text(row.get('client')),
                _safe_text(row.get('trailer_no')),
                _safe_text(row.get('export_no')),
                _safe_float(row.get('liquidation_amount')),
                _safe_float(row.get('commission_amount')),
                _safe_float(row.get('customs_amount')),
                _safe_float(row.get('net_amount')),
                _safe_float(row.get('rapprochement_amount')),
            ]
            for col_idx, value in enumerate(values, start=1):
                cell = sheet.cell(row_idx, col_idx, value)
                cell.font = bold_font if col_idx in emphasized_cols else regular_font
                if col_idx in money_cols:
                    cell.number_format = money_fmt
                    cell.alignment = right
                    numeric_totals[col_idx] += _safe_float(value)
                    cell.fill = money_fill if row_idx % 2 else zebra_fill
                else:
                    cell.alignment = left
                    if row_idx % 2 == 0:
                        cell.fill = zebra_fill
                _set_border(cell)
        end_row = max(start_row, start_row + len(rows) - 1)
        total_row = end_row + 1
        sheet.cell(total_row, 1, 'TOTAL')
        sheet.cell(total_row, 1).font = bold_font
        sheet.cell(total_row, 1).alignment = left
        for col_idx in range(2, len(summary_headers) + 1):
            cell = sheet.cell(total_row, col_idx)
            if col_idx in money_cols:
                cell.value = numeric_totals[col_idx]
                cell.number_format = money_fmt
                cell.alignment = right
            else:
                cell.alignment = left
            cell.fill = total_fill
            cell.font = bold_font
            _set_border(cell)
        sheet.cell(total_row, 1).fill = total_fill
        _set_border(sheet.cell(total_row, 1))
        _apply_range_border(sheet, 5, total_row, 1, len(summary_headers), outer_side=medium)

    def _append_detail(sheet, rows: list[dict]):
        start_row = 6
        money_cols = (9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20)
        int_cols = (8,)
        emphasized_cols = (16, 20)
        numeric_totals = {12: 0.0}
        liquidation_totals = {idx: 0.0 for idx in (13, 14, 15, 16, 17, 18, 19, 20)}
        seen_liquidations: set[int] = set()
        group_indexes: dict[object, int] = {}
        for row_idx, row in enumerate(rows, start=start_row):
            liquidation_id = 0
            try:
                liquidation_id = int(row.get('liquidation_id') or 0)
            except Exception:
                liquidation_id = 0
            group_key = liquidation_id if liquidation_id else f'row-{row_idx}'
            if group_key not in group_indexes:
                group_indexes[group_key] = len(group_indexes)
            group_fill = zebra_fill if group_indexes[group_key] % 2 else plain_fill
            line_type = _safe_text(row.get('line_type'))
            line_amount = _safe_float(row.get('line_amount'))
            normalized_line_type = line_type.casefold()
            if 'commission' in normalized_line_type and ('duction' in normalized_line_type or normalized_line_type.startswith('d')):
                line_amount = -abs(line_amount)
            values = [
                _safe_text(row.get('doc_date')),
                _safe_text(row.get('company')),
                _safe_text(row.get('sale_mode')),
                _safe_text(row.get('client')),
                _safe_text(row.get('trailer_no')),
                _safe_text(row.get('export_no')),
                line_type,
                row.get('boxes'),
                _safe_float(row.get('gross_weight')),
                _safe_float(row.get('net_weight')),
                _safe_float(row.get('unit_price')),
                line_amount,
                _safe_float(row.get('discount_amount')),
                _safe_float(row.get('manual_fees')),
                _safe_float(row.get('tva_amount')),
                _safe_float(row.get('liquidation_amount')),
                _safe_float(row.get('commission_amount')),
                _safe_float(row.get('customs_amount')),
                _safe_float(row.get('rapprochement_amount')),
                _safe_float(row.get('net_amount')),
            ]
            for col_idx, value in enumerate(values, start=1):
                cell = sheet.cell(row_idx, col_idx, value)
                cell.font = bold_font if col_idx in emphasized_cols else regular_font
                if col_idx in int_cols:
                    cell.number_format = int_fmt
                    cell.alignment = center
                    cell.fill = group_fill
                elif col_idx in money_cols:
                    cell.number_format = qty_fmt if col_idx in (9, 10, 11) else money_fmt
                    cell.alignment = right
                    if col_idx == 12:
                        numeric_totals[col_idx] += _safe_float(value)
                    elif col_idx in liquidation_totals and liquidation_id and liquidation_id not in seen_liquidations:
                        liquidation_totals[col_idx] += _safe_float(value)
                    cell.fill = group_fill
                    if col_idx == 12 and _safe_float(value) < 0:
                        cell.font = Font(name='Calibri', size=11, bold=False, color='FF0000')
                else:
                    cell.alignment = left
                    cell.fill = group_fill
                _set_border(cell)
            if liquidation_id:
                seen_liquidations.add(liquidation_id)
        end_row = max(start_row, start_row + len(rows) - 1)
        merge_columns = (1, 2, 3, 4, 5, 6, 13, 14, 15, 16, 17, 18, 19, 20)
        group_start = start_row
        previous_liquidation = None
        for row_idx, row in enumerate(rows, start=start_row):
            current_liquidation = row.get('liquidation_id')
            if previous_liquidation is None:
                previous_liquidation = current_liquidation
                group_start = row_idx
                continue
            if current_liquidation != previous_liquidation:
                if row_idx - 1 > group_start:
                    for col_idx in merge_columns:
                        sheet.merge_cells(start_row=group_start, start_column=col_idx, end_row=row_idx - 1, end_column=col_idx)
                        top_cell = sheet.cell(group_start, col_idx)
                        top_cell.alignment = right if col_idx >= 13 else left
                        if col_idx in emphasized_cols:
                            top_cell.font = bold_font
                previous_liquidation = current_liquidation
                group_start = row_idx
        if rows and end_row > group_start:
            for col_idx in merge_columns:
                sheet.merge_cells(start_row=group_start, start_column=col_idx, end_row=end_row, end_column=col_idx)
                top_cell = sheet.cell(group_start, col_idx)
                top_cell.alignment = right if col_idx >= 13 else left
                if col_idx in emphasized_cols:
                    top_cell.font = bold_font
        type_merge_start = start_row
        previous_liquidation = None
        previous_type = None
        for row_idx, row in enumerate(rows, start=start_row):
            current_liquidation = row.get('liquidation_id')
            current_type = _safe_text(row.get('line_type')).strip()
            if previous_liquidation is None:
                previous_liquidation = current_liquidation
                previous_type = current_type
                type_merge_start = row_idx
                continue
            if current_liquidation != previous_liquidation or current_type != previous_type:
                if row_idx - 1 > type_merge_start and previous_type.casefold() == 'vente':
                    sheet.merge_cells(start_row=type_merge_start, start_column=7, end_row=row_idx - 1, end_column=7)
                    sheet.cell(type_merge_start, 7).alignment = left
                previous_liquidation = current_liquidation
                previous_type = current_type
                type_merge_start = row_idx
        if rows and end_row > type_merge_start and _safe_text(previous_type).casefold() == 'vente':
            sheet.merge_cells(start_row=type_merge_start, start_column=7, end_row=end_row, end_column=7)
            sheet.cell(type_merge_start, 7).alignment = left
        total_row = end_row + 1
        sheet.cell(total_row, 1, 'TOTAL')
        sheet.cell(total_row, 1).font = bold_font
        sheet.cell(total_row, 1).alignment = left
        for col_idx in range(2, len(detail_headers) + 1):
            cell = sheet.cell(total_row, col_idx)
            if col_idx in numeric_totals:
                cell.value = numeric_totals[col_idx]
                cell.number_format = money_fmt
                cell.alignment = right
            elif col_idx in liquidation_totals:
                cell.value = liquidation_totals[col_idx]
                cell.number_format = money_fmt
                cell.alignment = right
            cell.fill = total_fill
            cell.font = bold_font
            _set_border(cell)
        sheet.cell(total_row, 1).fill = total_fill
        _set_border(sheet.cell(total_row, 1))
        _apply_range_border(sheet, 5, total_row, 1, len(detail_headers), outer_side=medium)

    def _set_widths(
        sheet,
        data_start_row: int = 3,
        minimums: dict[int, int] | None = None,
        maximums: dict[int, int] | None = None,
    ):
        minimums = minimums or {}
        maximums = maximums or {}
        for col_idx in range(1, sheet.max_column + 1):
            width = _best_width(
                sheet,
                col_idx,
                minimum=minimums.get(col_idx, 8),
                maximum=maximums.get(col_idx, 40),
                data_start_row=data_start_row,
            )
            sheet.column_dimensions[get_column_letter(col_idx)].width = width

    _prepare_sheet(
        ws,
        summary_headers,
        str(metadata.get('title') or 'Détail liquidation'),
        str(metadata.get('subtitle') or 'Synthèse des liquidations visibles après filtre.'),
    )
    _write_meta(ws, summary_headers, len(summary_rows))
    _table_header(ws, 5, summary_headers, money_cols=(7, 8, 9, 10, 11))
    _append_summary(ws, summary_rows)
    _set_widths(ws, data_start_row=3)

    _prepare_sheet(
        ws2,
        detail_headers,
        str(metadata.get('detail_title') or 'Détail des lignes de liquidation'),
        str(metadata.get('detail_subtitle') or 'Chaque ligne de vente reprend aussi les montants calculés de la liquidation.'),
    )
    _write_meta(ws2, detail_headers, len(detail_rows))
    _table_header(ws2, 5, detail_headers, money_cols=(10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21))
    _append_detail(ws2, detail_rows)
    _set_widths(
        ws2,
        data_start_row=3,
        minimums={8: 6, 9: 8, 10: 8, 11: 6},
        maximums={
            8: 7,
            9: 10,
            10: 10,
            11: 7,
            12: 13,
            13: 13,
            14: 12,
            15: 12,
            16: 13,
            17: 14,
            18: 14,
            19: 14,
            20: 13,
        },
    )

    for sheet in (ws, ws2):
        for row_idx in range(1, sheet.max_row + 1):
            if row_idx == 5:
                sheet.row_dimensions[row_idx].height = 36
            elif row_idx >= 6:
                sheet.row_dimensions[row_idx].height = max(sheet.row_dimensions[row_idx].height or 0, 21)
            elif row_idx in (3, 4):
                sheet.row_dimensions[row_idx].height = 20
        try:
            sheet.print_title_rows = '$1:$5'
        except Exception:
            pass

    return _save(wb, path)
