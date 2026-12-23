"""A partner liquidation as a PDF: its lines, the amounts in the order they are calculated, what was paid."""
from __future__ import annotations

import os
import tempfile
from html import escape

from app.invoice_data import french_date, percent, text
from app.output_files import deliver, with_extension
from app.pdf_generator import amount, pairs, table, write_pdf


def _section(title: str, content: str) -> str:
    return f'<h3>{escape(title)}</h3>{content}'


def _amounts(title: str, currency: str, rows: list[tuple[str, float]], total: tuple[str, float]) -> str:
    """Labels and amounts under one another. Rows of zero are left out."""
    lines = [(label, amount(value)) for label, value in rows if value]
    return table((title, currency), lines, (72, 28), 'lr', total=(total[0], amount(total[1])))


def _sale_lines(record: dict, currency: str) -> str:
    lines = [
        (
            text(line, 'description'), text(line, 'final_client_name'),
            amount(line['net_weight']) if line['net_weight'] else '',
            amount(line['unit_price'], 3) if line['unit_price'] else '', amount(line['amount']),
        )
        for line in record['sale_lines']
    ]
    headings = ('Désignation', 'Client final', 'Poids net (kg)', 'Prix unitaire', currency)
    return table(headings, lines, (32, 24, 14, 12, 18), 'llrrr')


def _payments(db, liquidation_id: int, currency: str, received: float) -> str:
    rows = db.q(
        """
        SELECT p.date, IFNULL(i.invoice_no,'') AS invoice_no, IFNULL(p.bank_ref,'') AS bank_ref, c.covered_amount
          FROM v_liquidation_payment_coverage c
          JOIN payments p ON p.id=c.payment_id
          LEFT JOIN invoices i ON i.id=COALESCE(c.invoice_id, p.invoice_id)
         WHERE c.liquidation_id=? AND c.covered_amount>0.004
         ORDER BY p.date, p.id
        """,
        (liquidation_id,),
    )
    lines = [(french_date(row['date']), row['invoice_no'], row['bank_ref'], amount(row['covered_amount'])) for row in rows]
    return table(('Date', 'Facture', 'Référence bancaire', currency), lines, (16, 34, 30, 20), 'lllr', total=('Reçu', '', '', amount(received)))


def generate_liquidation_pdf(repository, liquidation_id: int, requested: str) -> str:
    """Return the path of the file: its name gets a number when the requested one is open elsewhere."""
    liquidation_id = int(liquidation_id)
    listed = repository.liquidation_records(record_id=liquidation_id)
    if not listed:
        raise ValueError('Liquidation introuvable.')
    # The list knows what was invoiced and paid, the record how the amounts were calculated.
    summary, record = listed[0], repository.liquidation_record_by_id(liquidation_id)
    currency = summary['currency']

    details = pairs([
        ('Date de réception', french_date(summary['doc_date'])),
        ('Société', summary['company']),
        ('Partenaire', summary['partner']),
        ('Client', summary['client']),
        ('Remorque', summary['trailer_no']),
        ('N° Expédition', summary['export_no']),
        ('Facture', summary['invoice_no']),
        ('Réf. partenaire', summary['partner_ref']),
        ('Devise', currency),
    ])
    liquidation_amount = record['montant_liquidation']
    base = _amounts('Vente', currency, [
        ('Vente brute', record['gross_sales']),
        (f"Remise commerciale {percent(record['commercial_discount_rate'])}", -record['commercial_discount_amount']),
        ('Frais liquidation', -record['manual_fee_amount']),
        ('TVA récupérable', record['tva_amount']),
    ], ('Montant liquidation', liquidation_amount))
    net = _amounts('Net', currency, [
        ('Montant liquidation', liquidation_amount),
        (f"Commission partenaire {percent(record['commission_rate'])}", -record['commission_amount']),
        ('Dédouanement', -record['customs_amount']),
        ('Montant rapprochement', record['other_manual_fee_amount']),
    ], ('Net à facturer', record['net_amount']))
    due = _amounts('Paiement', currency, [
        ('Montant à encaisser', summary['collection_target_amount']),
        ('Reçu', -summary['transfers_total']),
    ], ('Reste', summary['transfer_due']))

    title = f'Liquidation partenaire N° {liquidation_id}'
    parts = [f'<h2 align="center">{escape(title)}</h2>', details]
    if record['sale_lines']:
        parts.append(_section('Détail des ventes', _sale_lines(record, currency)))
    parts.append(_section('Récapitulatif', f'{base}<br>{net}<br>{due}'))
    if record['fee_lines']:
        fees = [(text(line, 'description') or text(line, 'category_label'), amount(line['amount'])) for line in record['fee_lines']]
        parts.append(_section('Détail des frais', table(('Libellé', currency), fees, (72, 28), 'lr')))
    if summary['transfers_total']:
        parts.append(_section('Paiements reçus', _payments(repository.db, liquidation_id, currency, summary['transfers_total'])))
    if text(summary, 'notes'):
        parts.append(_section('Notes', f"<p>{escape(text(summary, 'notes')).replace(chr(10), '<br>')}</p>"))

    with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder:
        built = os.path.join(folder, 'liquidation.pdf')
        write_pdf(''.join(parts), built, footer=summary['company'], title=title)
        return deliver(built, with_extension(requested, '.pdf'))
