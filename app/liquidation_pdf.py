"""A partner liquidation as a PDF: its lines, the amounts in the order they are calculated, what was paid."""
from __future__ import annotations

import os
import tempfile
from html import escape

from app.invoice_data import french_date, percent, text
from app.output_files import deliver, with_extension
from app.pdf_generator import amount, figures, gap, letterhead, pairs, table, write_pdf


def _section(title: str, content: str) -> str:
    return f'{gap(8)}<p style="font-size:11pt;font-weight:600;margin:0 0 4px 0">{escape(title)}</p>{gap(2)}{content}'


def _calculation(currency: str, steps: list[tuple[str, float, bool]]) -> str:
    """From the gross sales to what is still owed, in one column. Steps of zero are left out, results never."""
    steps = [step for step in steps if step[1] or step[2]]
    lines = [(label, amount(value)) for label, value, _result in steps]
    return table(('Calcul', currency), lines, (72, 28), 'lr', strong=[index for index, step in enumerate(steps) if step[2]])


def _sale_lines(record: dict, currency: str) -> str:
    lines = [
        (
            text(line, 'description'), text(line, 'final_client_name'), f"{line['boxes']:g}" if line['boxes'] else '',
            amount(line['net_weight']) if line['net_weight'] else '',
            amount(line['unit_price'], 3) if line['unit_price'] else '', amount(line['amount']),
        )
        for line in record['sale_lines']
    ]
    headings = ('Désignation', 'Client final', 'Colis', 'Poids net (kg)', 'Prix unitaire', currency)
    total = ()
    if len(lines) > 1:
        boxes, weight = (sum(line[key] or 0 for line in record['sale_lines']) for key in ('boxes', 'net_weight'))
        total = ('Total', '', f'{boxes:g}' if boxes else '', amount(weight) if weight else '', '', amount(sum(line['amount'] or 0 for line in record['sale_lines'])))
    return table(headings, lines, (29, 22, 8, 14, 12, 15), 'llrrrr', total=total)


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

    company = repository.db.one('SELECT * FROM companies WHERE name=?', (summary['company'],))
    logo = repository.db.company_logo_abs(company['id']) if company else ''

    target, received, net = summary['collection_target_amount'], summary['transfers_total'], record['net_amount']
    steps = [
        ('Vente brute', record['gross_sales'], False),
        (f"Remise commerciale {percent(record['commercial_discount_rate'])}", -record['commercial_discount_amount'], False),
        ('Frais liquidation', -record['manual_fee_amount'], False),
        ('TVA récupérable', record['tva_amount'], False),
        ('Montant liquidation', record['montant_liquidation'], True),
        (f"Commission partenaire {percent(record['commission_rate'])}", -record['commission_amount'], False),
        ('Dédouanement', -record['customs_amount'], False),
        ('Montant rapprochement', record['other_manual_fee_amount'], False),
        ('Net à facturer', net, True),
        # Only said when the invoice asks for something else than the net amount.
        ('Montant à encaisser', target if abs(target - net) > 0.004 else 0, False),
        ('Reçu', -received, False),
        ('Reste', summary['transfer_due'], True),
    ]
    title = f'Liquidation partenaire N° {liquidation_id}'
    parts = [
        letterhead(dict(company) if company else {'name': summary['company']}, 'Liquidation partenaire', f"N° {liquidation_id}  ·  {french_date(summary['doc_date'])}",
                   logo if logo and os.path.isfile(logo) else ''),
        gap(8),
        figures([
            (label, f'{amount(value)} {currency}') for label, value in (
                ('Montant liquidation', record['montant_liquidation']), ('Net à facturer', net), *([('Reçu', received)] if received else []), ('Reste à encaisser', summary['transfer_due']))
        ]),
        gap(4),
        pairs([
            ('Date de réception', french_date(summary['doc_date'])),
            ('Client', summary['client']),
            ('Partenaire', summary['partner']),
            ('Remorque', summary['trailer_no']),
            ('N° Expédition', summary['export_no']),
            ('Facture', summary['invoice_no']),
            ('Réf. partenaire', summary['partner_ref']),
            ('Devise', currency),
        ], columns=4),
    ]
    if record['sale_lines']:
        parts.append(_section('Détail des ventes', _sale_lines(record, currency)))
    parts.append(_section('Récapitulatif', _calculation(currency, steps)))
    if record['fee_lines']:
        fees = [(text(line, 'description') or text(line, 'category_label'), amount(line['amount'])) for line in record['fee_lines']]
        parts.append(_section('Détail des frais', table(('Libellé', currency), fees, (72, 28), 'lr')))
    if received:
        parts.append(_section('Paiements reçus', _payments(repository.db, liquidation_id, currency, received)))
    if text(summary, 'notes'):
        parts.append(_section('Notes', f"<p style=\"margin:0\">{escape(text(summary, 'notes')).replace(chr(10), '<br>')}</p>"))

    with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder:
        built = os.path.join(folder, 'liquidation.pdf')
        write_pdf(''.join(parts), built, footer=summary['company'], title=title)
        return deliver(built, with_extension(requested, '.pdf'))
