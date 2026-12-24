"""The Excel reports: what each one contains. How they look is decided in excel_report.py.

The program must stay easy to install on Windows, so only openpyxl is used.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable, Sequence

from app.client_account import AGES, Account, days_since
from app.excel_report import Column, Report, Sum, Words, currency_of, money_text, number, safe_text
from app.partner_view import STATEMENTS, WINDOWS, Season

_AMOUNT = re.compile(r'-?[\d ]+\.\d\d')      # as the lists show it
_PLAIN_AMOUNT = re.compile(r'(?<![\w.])\d+\.\d\d(?!\w)')
_ISO_DATE = re.compile(r'\b(\d{4})-(\d\d)-(\d\d)\b')
_ALL = {'', 'tous', 'toutes', 'all', 'todos', 'todas', 'الكل'}


def _details(metadata: dict, *names: tuple[str, str]) -> list[tuple[str, str]]:
    """The filters that were really used."""
    values = ((label, safe_text(metadata.get(key)).strip()) for label, key in names)
    return [(label, value) for label, value in values if value.casefold() not in _ALL]


def _only(currencies: Iterable[str]) -> str:
    """The currency of the report when there is only one."""
    codes = set(currencies)
    return codes.pop() if len(codes) == 1 else ''


def export_table_to_excel(
    data: Sequence[Sequence[Any]], columns: Sequence[Column | str], path: str, *, title: str = '', details: Sequence[tuple[str, Any]] = (),
    figures: Sequence[Any] = (), currencies: Sequence[str] = (), words: Words | None = None, rtl: bool = False,
) -> str:
    """The rows of a list as they are on the screen."""
    title = title or 'Export'
    report = Report(title, words, rtl)
    sheet = report.sheet(title)
    sheet.table([column if isinstance(column, Column) else Column(column) for column in columns], data, currencies=currencies)
    shown = []
    for label, value in figures:
        if isinstance(value, str) and _AMOUNT.fullmatch(value):
            value = float(value.replace(' ', ''))
            # The same amount as a column: the figure then follows the filter too.
            same = next((name for name, (_cell, result) in sheet.totals.items() if abs(result - value) < 0.005), None)
            value = Sum(label, same) if same else value
        elif isinstance(value, str) and '|' in value:      # one amount per currency
            value = value.replace('.', ',')
        shown.append(value if isinstance(value, Sum) else (label, value))
    sheet.finish(title, details, shown, _only(currencies))
    sheet.keep_headings()
    return report.save(path)


def _next_step(row: dict) -> str:
    """What the shipment is waiting for."""
    if not row.get('has_liquidation'):
        return 'À liquider' if row.get('has_customs') else 'À dédouaner'
    if not safe_text(row.get('invoice_no')).strip():
        return 'À facturer'
    return 'À encaisser' if number(row.get('due')) > 0.004 else 'Terminé'


def export_shipments_situation_report(rows: list[dict], path: str, metadata: dict | None = None) -> str:
    """Where each shipment stands: its amounts, what was received and what it is waiting for."""
    metadata = metadata or {}
    title = metadata.get('title') or 'Situation expéditions'
    report = Report(title)
    sheet = report.sheet('Situation')
    # A shipment without liquidation has no currency yet: it follows the others.
    known = {currency_of(row) for row in rows if row.get('currency')}
    usual = 'EUR' if len(known) != 1 else next(iter(known))
    currencies = [currency_of(row) if row.get('currency') else usual for row in rows]
    steps = [_next_step(row) for row in rows]
    sheet.table([
        Column('Date de chargement', 'date'), Column('Société'), Column('Client'), Column('Remorque', 'code'),
        Column('Marque', optional=True), Column('Poids net (kg)', 'weight', total=True, optional=True),
        Column('Montant liquidation', 'money', total=True), Column('Dédouanement', 'money', total=True),
        Column('Commission', 'money', total=True), Column('Net à facturer', 'money', total=True),
        Column('N° facture', 'code'), Column('Reçu', 'money', total=True), Column('Reste', 'due', total=True),
        Column('Étape suivante', 'status'), Column('Jours', 'int', optional=True),
    ], [
        [row.get('shipment_date'), row.get('company'), row.get('client'), row.get('trailer_no'), row.get('brand'), number(row.get('net_weight')), number(row.get('liquidation_amount')),
         number(row.get('customs_amount')), number(row.get('commission_amount')), number(row.get('net_amount')),
         row.get('invoice_no'), number(row.get('received')), number(row.get('due')), step, None if step == 'Terminé' else days_since(row.get('shipment_date'))]
        for row, step in zip(rows, steps)
    ], currencies=currencies)
    waiting = Counter(steps)
    sheet.note('Étape suivante : ' + ', '.join(f'{step} {waiting[step]}' for step in ('À dédouaner', 'À liquider', 'À facturer', 'À encaisser', 'Terminé') if waiting[step])
               + '. Jours : depuis le chargement, tant que le dossier n’est pas terminé.')
    details = _details(metadata, ('Société', 'company'), ('Client', 'client'), ('Statut', 'status'), ('Documents', 'documents'))
    sheet.finish(title, details or [('Périmètre', 'toutes les expéditions affichées')], [
        Sum('Montant liquidation', 'Montant liquidation'), Sum('Net à facturer', 'Net à facturer'), Sum('Reçu', 'Reçu'), Sum('Reste', 'Reste'),
    ], _only(currencies))
    sheet.keep_headings()
    return report.save(path)


# ----------------------------------------------------------------------
# Situation of the liquidations
# ----------------------------------------------------------------------
def _added(rows: Iterable[dict], key: str) -> float:
    return round(sum(number(row.get(key)) for row in rows), 2)


def _expected(row: dict) -> float:
    """What has to be paid: the invoice when there is one, otherwise the net amount of the liquidation."""
    stored = row.get('collection_target_amount')
    if stored not in (None, ''):
        return number(stored)
    invoiced = number(row.get('invoice_total'))
    return invoiced if invoiced > 0.000001 else number(row.get('net_amount'))


def _gap(row: dict) -> float:
    """Difference between the liquidation and its invoice."""
    stored = row.get('liquidation_invoice_gap')
    gap = number(stored) if stored not in (None, '') else round(number(row.get('net_amount')) - _expected(row), 2)
    return gap if abs(gap) > 0.000001 else 0.0


def _payment_status(value: Any) -> str:
    text = safe_text(value).strip()
    folded = text.casefold()
    if folded in ('payée', 'payee', 'soldée', 'soldee'):
        return 'Payée'
    return 'Non payée' if folded in ('non payée', 'non payee') else text


def _payment_detail(row: dict) -> str:
    parts = [safe_text(row.get(key)).strip() for key in ('advance_detail', 'payment_detail')]
    text = _ISO_DATE.sub(r'\3/\2/\1', '\n'.join(filter(None, parts)))
    return _PLAIN_AMOUNT.sub(lambda found: money_text(found[0]), text) or 'Aucun paiement affecté'


def export_liquidations_situation_report(rows: list[dict], path: str, metadata: dict | None = None) -> str:
    """What each client still has to pay on the liquidations, with one summary per company."""
    metadata = metadata or {}
    title = metadata.get('title') or 'Situation liquidations'
    report = Report(title)
    rows = sorted(rows, key=lambda row: (
        safe_text(row.get('client')).casefold(), safe_text(row.get('doc_date')),
        safe_text(row.get('trailer_no')).casefold(), safe_text(row.get('partner_ref')).casefold(),
    ))
    currencies = [currency_of(row) for row in rows]
    details = _details(
        metadata, ('Société', 'company'), ('Client', 'client'), ('Partenaire', 'partner'), ('Paiement', 'payment_status'), ('Recherche', 'search'))
    details = details or [('Périmètre', 'toutes les liquidations affichées')]
    invoiced_otherwise = any(_gap(row) for row in rows)

    sheet = report.sheet('Situation')
    sheet.table([
        Column('Date de réception', 'date'), Column('Société'), Column('Client'), Column('Remorque', 'code'), Column('N° expédition', 'code'),
        Column('Facture liée', 'code'), Column('Montant liquidation', 'money', total=True), Column('Douane', 'money', total=True),
        Column('Commission', 'money', total=True), Column('Net à facturer', 'money', total=True),
        *([Column('Montant à transférer', 'money', total=True)] if invoiced_otherwise else []),
        Column('Montant transféré', 'money', total=True), Column('Reste à transférer', 'due', total=True), Column('Statut paiement', 'status'),
    ], [
        [row.get('doc_date'), row.get('company'), row.get('client'), row.get('trailer_no'), row.get('export_no'), row.get('invoice_no'),
         number(row.get('gross_sales')), number(row.get('customs_amount')), number(row.get('commission_amount')), number(row.get('net_amount')),
         *([_expected(row)] if invoiced_otherwise else []),
         number(row.get('transfers_total')), number(row.get('transfer_due')), _payment_status(row.get('payment_status'))]
        for row in rows
    ], currencies=currencies)
    sheet.finish(title, details, [
        Sum('Montant liquidation', 'Montant liquidation'), Sum('Net à facturer', 'Net à facturer'),
        Sum('Montant transféré', 'Montant transféré'), Sum('Reste à transférer', 'Reste à transférer'),
    ], _only(currencies))
    sheet.keep_headings()

    follow = report.sheet('Suivi paiements')
    follow.table([
        Column('Client'), Column('Partenaire', optional=True), Column('Remorque', 'code'), Column('Réf. liquidation', 'code', optional=True),
        Column('Facture liée', 'code'), Column('Statut facture', 'status'), Column('Montant à transférer', 'money', total=True),
        Column('Écart liquidation / facture', 'money', total=True, optional=True), Column('Acomptes affectés', 'money', total=True, optional=True),
        Column('Montant transféré', 'money', total=True), Column('Reste à transférer', 'due', total=True), Column('Jours', 'int', optional=True),
        Column('Détail paiement', 'long'), Column('Observation', 'long', optional=True),
    ], [
        [row.get('client'), row.get('partner'), row.get('trailer_no'), row.get('partner_ref'), row.get('invoice_no'), _payment_status(row.get('invoice_status')),
         _expected(row), _gap(row), number(row.get('advance_allocated')), number(row.get('transfers_total')), number(row.get('transfer_due')),
         days_since(row.get('doc_date')) if number(row.get('transfer_due')) > 0.004 else None, _payment_detail(row), row.get('customs_note')]
        for row in rows
    ], currencies=currencies)
    follow.finish('Suivi des paiements', details, [
        Sum('Montant à transférer', 'Montant à transférer'), Sum('Montant transféré', 'Montant transféré'), Sum('Reste à transférer', 'Reste à transférer'),
    ], _only(currencies))
    follow.keep_headings()

    payments = list(metadata.get('payment_rows') or [])
    companies = sorted({safe_text(row.get('company')).strip() for row in rows} - {''}, key=str.casefold)
    for company in companies:
        own = [row for row in rows if safe_text(row.get('company')).strip() == company]
        received = [row for row in payments if safe_text(row.get('company')).strip() == company]
        codes = sorted({currency_of(row) for row in own})
        for code in codes:
            _company_summary(
                report, company, code, [row for row in own if currency_of(row) == code], [row for row in received if currency_of(row) == code],
                name=f'Synthèse {company}' if len(codes) == 1 else f'Synthèse {code} {company}',
            )

    unassigned = list(metadata.get('non_liquidation_payments') or [])
    if unassigned:
        _unassigned_payments(report, unassigned, _details(metadata, ('Société', 'company'), ('Client', 'client')))
    return report.save(path)


def _company_summary(report: Report, company: str, code: str, rows: list[dict], payments: list[dict], name: str) -> None:
    """One page for a company: what it expects, what it received, what each client still owes."""
    expected = round(sum(map(_expected, rows)), 2)
    transfers = _added(payments, 'amount')
    remaining = round(expected - transfers, 2)
    sheet = report.sheet(name)

    figures, _last, _total = sheet.table([Column('Indicateur'), Column(f'Montant ({code})', 'money'), Column('Lecture', 'free'), Column('', 'free'), Column('', 'free')], [
        ["Chiffre d'affaires brut / Montant liquidation", _added(rows, 'gross_sales'), 'Total commercial brut des liquidations'],
        ['Net à facturer', _added(rows, 'net_amount'), 'Montant net issu des liquidations'],
        ['Montant attendu', expected, 'Ce qui doit être envoyé à la société'],
        ['Virements reçus', transfers, 'Total des virements enregistrés'],
        ['Frais bancaires', _added(payments, 'transfer_fee'), 'Frais liés aux virements'],
        ['Reçu en banque', _added(payments, 'received_bank'), 'Montant réellement reçu après frais'],
    ], title='Indicateurs')

    clients: dict[str, list[dict]] = {}
    for row in rows:
        clients.setdefault(safe_text(row.get('client')).strip() or '-', []).append(row)
    lines = []
    first = sheet.row + 2       # after the title and the headings
    for position, client in enumerate(sorted(clients, key=str.casefold), first):
        wanted, paid = round(sum(map(_expected, clients[client])), 2), _added(clients[client], 'transfers_total')
        lines.append([client, wanted, paid, (f'=B{position}-C{position}', round(wanted - paid, 2)),
                      (f'=IF(B{position}=0,0,C{position}/B{position})', paid / wanted if wanted else 0.0)])
    _first, _last, total = sheet.table([
        Column('Client'), Column('Montant attendu', 'money', total=True), Column('Montant affecté', 'money', total=True),
        Column('Reste par client', 'due', total=True), Column('Payé', 'percent'),
    ], lines, title='Situation par client')
    owed = round(sum(line[3][1] for line in lines), 2)

    advances = [row for row in payments if number(row.get('non_liquidation_amount')) > 0.009]
    if advances:
        sheet.table([Column('Virement'), Column('Montant hors liquidations', 'money', total=True), Column('Date', 'date'), Column('Client', 'free'), Column('', 'free')], [
            [' '.join(filter(None, [safe_text(row.get('invoice_no') or row.get('payment_kind') or 'Virement hors liquidations'), safe_text(row.get('bank_ref'))])),
             number(row.get('non_liquidation_amount')), row.get('date'), row.get('client'), None]
            for row in advances
        ], title='Avances et virements à répartir')

    start = sheet.row + 2
    sheet.table([Column('Rapprochement final'), Column(f'Montant ({code})', 'money'), Column('Explication', 'free'), Column('', 'free'), Column('', 'free')], [
        ['Total des restes par client', (f'=D{total}', owed), 'Détail client avant avances globales'],
        ['Moins : avances déjà reçues', (f'=B{start + 2}-B{start}', round(remaining - owed, 2)), 'À répartir selon instruction commerciale'],
        ['Reste global à recevoir', (f'=B{figures + 2}-B{figures + 3}', remaining), 'Montant attendu − virements reçus'],
    ], title='Rapprochement', strong=(2,))
    sheet.note('Les avances globales ne sont pas réparties arbitrairement entre les clients.')
    sheet.note('Le détail par client repose uniquement sur les montants affectés aux liquidations.')
    sheet.finish(company, [('Situation commerciale', f'montants en {code}')], [
        ('Montant attendu', expected), ('Virements reçus', transfers), ('Reste global à recevoir', remaining)], code, counted=False)


def _unassigned_payments(report: Report, payments: list[dict], details: list[tuple[str, str]]) -> None:
    currencies = [currency_of(row) for row in payments]
    sheet = report.sheet('Paiements non affectés')
    sheet.table([
        Column('Date', 'date'), Column('Société'), Column('Client'), Column('Facture', 'code', optional=True), Column('Remorque', 'code', optional=True),
        Column('Type'), Column('Montant transfert', 'money', total=True), Column('Affecté liquidations', 'money', total=True),
        Column('Hors liquidations', 'due', total=True), Column('Réf. bancaire', 'code'), Column('Notes', 'long', optional=True),
    ], [
        [row.get('date'), row.get('company'), row.get('client'), row.get('invoice_no'), row.get('trailer_no'), row.get('payment_kind'),
         number(row.get('amount')), number(row.get('liquidation_covered_amount')), number(row.get('non_liquidation_amount')), row.get('bank_ref'), row.get('notes')]
        for row in payments
    ], currencies=currencies)
    sheet.note("Ces virements ne diminuent aucun reste tant qu'ils ne sont pas reliés à une expédition, une facture ou une liquidation.")
    sheet.finish('Paiements non affectés', details or [('À faire', 'relier à une liquidation / remorque ou corriger la ventilation')], [
        Sum('Montant transfert', 'Montant transfert'), Sum('Affecté liquidations', 'Affecté liquidations'), Sum('Hors liquidations', 'Hors liquidations'),
    ], _only(currencies))
    sheet.keep_headings()


# ----------------------------------------------------------------------
# Accounting report of the payments
# ----------------------------------------------------------------------
def _matching(row: dict) -> str:
    if safe_text(row.get('invoice_no')):
        return 'Règlement direct facture'
    if number(row.get('unallocated_amount')) > 0.009:
        return 'Acompte partiellement affecté' if number(row.get('allocated_amount')) > 0.009 else 'Non affecté'
    return 'Acompte affecté / en attente selon ventilation'


def _allocation(row: dict) -> str:
    """How much of a transfer went to each invoice or trailer, one per line."""
    text = safe_text(row.get('allocation_summary')).replace(' | ', '\n')
    return re.sub(r'\((-?\d+\.\d\d)\)', lambda found: f': {money_text(found[1])}', text)


def _entries(row: dict) -> list[tuple]:
    """The entry proposed for a payment: account, name, wording, debit, credit."""
    label = f"{safe_text(row.get('payment_kind'))} {safe_text(row.get('client'))}".strip()
    fee = number(row.get('transfer_fee'))
    # Money received before it settles an invoice is an advance.
    account, name = ('411', 'Clients') if safe_text(row.get('invoice_no')) else ('4191', 'Clients - avances et acomptes reçus')
    return [
        ('512', 'Banque', f'Encaissement net - {label}', number(row.get('received_bank')), None),
        *([('627', 'Frais bancaires', f'Frais sur virement - {label}', fee, None)] if fee > 0.009 else []),
        (account, name, f'Contrepartie client - {label}', None, number(row.get('amount'))),
    ]


def export_payments_accounting_report(records: list[dict], path: str, metadata: dict | None = None) -> str:
    """For the accountant: the transfers, what they settle and the entries to record."""
    metadata = metadata or {}
    title = metadata.get('title') or 'Rapport comptable des virements clients'
    report = Report(title)
    records = sorted(records, key=lambda row: tuple(safe_text(row.get(key)) for key in ('date', 'client', 'invoice_no', 'bank_ref')))
    currencies = [currency_of(row) for row in records]
    currency = _only(currencies)
    details = [('Périmètre', metadata.get('scope') or 'Paiements affichés')]

    sheet = report.sheet('Virements')
    sheet.table([
        Column('Date', 'date'), Column('Société'), Column('Client'), Column('Type'), Column('Facture', 'code'), Column('Remorque', 'code'),
        Column('Montant transfert', 'money', total=True), Column("Frais d'envoi", 'money', total=True), Column('Reçu banque', 'money', total=True),
        Column('Réf. bancaire', 'code'), Column('Note', 'long', optional=True),
    ], [
        [*(row.get(key) for key in ('date', 'company', 'client', 'payment_kind', 'invoice_no', 'trailer_no')),
         number(row.get('amount')), number(row.get('transfer_fee')), number(row.get('received_bank')), row.get('bank_ref'), row.get('notes')]
        for row in records
    ], currencies=currencies)
    gap = round(sum(number(row.get('amount')) - number(row.get('transfer_fee')) - number(row.get('received_bank')) for row in records), 2)
    sheet.finish(title, details, [
        Sum('Total transferts', 'Montant transfert'), Sum('Frais bancaires', "Frais d'envoi"), Sum('Reçu banque', 'Reçu banque'),
        ('Écart de contrôle', gap + 0.0),
    ], currency)
    sheet.keep_headings()

    matching = report.sheet('Lettrage')
    matching.table([
        Column('Date', 'date'), Column('Société'), Column('Client'), Column('Facture', 'code'), Column('Remorque', 'code'), Column('Type'),
        Column('Transfert', 'money', total=True), Column('Affecté', 'money', total=True), Column('Non affecté', 'due', total=True),
        Column('Commentaire', 'status'), Column('Détail affectation', 'long', optional=True),
    ], [
        [*(row.get(key) for key in ('date', 'company', 'client', 'invoice_no', 'trailer_no', 'payment_kind')),
         number(row.get('amount')), number(row.get('allocated_amount')), number(row.get('unallocated_amount')), _matching(row), _allocation(row)]
        for row in records
    ], currencies=currencies)
    matching.finish('Lettrage paiements / factures / avances', details, [
        Sum('Total transferts', 'Transfert'), Sum('Affecté', 'Affecté'), Sum('Non affecté', 'Non affecté')], currency)
    matching.keep_headings()

    # One line per account, without blank lines nor repeated headings, so that it can be filtered or copied into the accounts.
    lines = [(position, row, entry) for position, row in enumerate(records) for entry in _entries(row)]
    entries = report.sheet('Écritures')
    entries.table([
        Column('Date', 'date'), Column('Journal', 'id'), Column('Pièce', 'code'), Column('Compte', 'account'), Column('Intitulé du compte'),
        Column('Libellé', 'long'), Column('Facture', 'code'), Column('Remorque', 'code'),
        Column('Débit', 'money', total=True), Column('Crédit', 'money', total=True),
    ], [
        [row.get('date'), 'BQ', row.get('bank_ref') or row.get('invoice_no') or row.get('id'), account, name, label, row.get('invoice_no'), row.get('trailer_no'), debit, credit]
        for _position, row, (account, name, label, debit, credit) in lines
    ], currencies=[currency_of(row) for _position, row, _entry in lines], groups=[position for position, _row, _entry in lines])
    entries.finish('Écritures proposées', [('Plan comptable', '512 Banque, 627 Frais bancaires, 411 Clients, 4191 Avances et acomptes reçus')], [
        Sum('Total débit', 'Débit'), Sum('Total crédit', 'Crédit')], currency)
    entries.keep_headings()

    months: dict[tuple[str, str, str], list[dict]] = {}
    for row in records:
        months.setdefault((safe_text(row.get('date'))[:7], safe_text(row.get('company')), currency_of(row)), []).append(row)
    by_month = report.sheet('Par mois')
    by_month.table([
        Column('Mois', 'id'), Column('Société'), Column('Virements', 'int', total=True), Column('Montant transfert', 'money', total=True),
        Column("Frais d'envoi", 'money', total=True), Column('Frais / transfert', 'rate'), Column('Reçu banque', 'money', total=True),
        Column('Factures (411)', 'money', total=True), Column('Avances (4191)', 'money', total=True),
    ], [
        [f'{month[5:]}/{month[:4]}' if month else '-', company, len(rows), (sent := _added(rows, 'amount')), (fees := _added(rows, 'transfer_fee')),
         fees / sent if sent else None, _added(rows, 'received_bank'), (invoices := _added([row for row in rows if safe_text(row.get('invoice_no'))], 'amount')), round(sent - invoices, 2)]
        for (month, company, _code), rows in sorted(months.items())
    ], currencies=[code for _month, _company, code in sorted(months)])
    by_month.finish('Virements par mois', details, [
        Sum('Total transferts', 'Montant transfert'), Sum('Frais bancaires', "Frais d'envoi"), Sum('Reçu banque', 'Reçu banque')], currency)
    by_month.keep_headings()
    return report.save(path)


# ----------------------------------------------------------------------
# Detail of the liquidations
# ----------------------------------------------------------------------
def export_liquidation_detail_report(summary_rows: list[dict], detail_rows: list[dict], path: str, metadata: dict | None = None) -> str:
    """One sheet with the amounts of each liquidation, one with its sale lines."""
    metadata = metadata or {}
    title = metadata.get('title') or 'Détail liquidation'
    report = Report(title)
    details = _details(
        metadata, ('Société', 'company'), ('Client', 'client'), ('Partenaire', 'partner'), ('Paiement', 'payment_status'), ('Recherche', 'search'))
    details = details or [('Périmètre', 'toutes les liquidations affichées')]
    others = {row.get('liquidation_id'): row for row in detail_rows}
    currencies = [currency_of(row) for row in summary_rows]
    identity = ('doc_date', 'company', 'client', 'trailer_no', 'export_no')
    sold: dict[Any, list[dict]] = {}
    for row in detail_rows:
        if not _is_deduction(row):
            sold.setdefault(row.get('liquidation_id'), []).append(row)

    sheet = report.sheet(metadata.get('summary_sheet') or 'Synthèse')
    sheet.table([
        Column('Date de réception', 'date'), Column('Société'), Column('Client'), Column('Remorque', 'code'), Column('N° expédition', 'code'),
        Column('Mode de vente'), Column('Remise', 'money', total=True, optional=True), Column('Frais manuels', 'money', total=True, optional=True),
        Column('TVA récupérable', 'money', total=True, optional=True), Column('Montant liquidation', 'money', total=True),
        Column('Commission', 'money', total=True), Column('Dédouanement', 'money', total=True),
        Column('Rapprochement', 'money', total=True, optional=True), Column('Net à facturer', 'money', total=True),
        Column('Poids vendu (kg)', 'weight', total=True, optional=True), Column('Prix moyen / kg', 'average', optional=True), Column('Net / kg', 'average', optional=True),
    ], [
        [*(row.get(key) for key in identity), row.get('sale_mode'),
         *(number(others.get(row.get('liquidation_id'), {}).get(key)) for key in ('discount_amount', 'manual_fees', 'tva_amount')),
         *(number(row.get(key)) for key in ('liquidation_amount', 'commission_amount', 'customs_amount', 'rapprochement_amount', 'net_amount')),
         *_per_kilo(sold.get(row.get('liquidation_id'), []), number(row.get('net_amount')))]
        for row in summary_rows
    ], currencies=currencies)
    sheet.finish(title, details, [
        Sum('Montant liquidation', 'Montant liquidation'), Sum('Commission', 'Commission'),
        Sum('Dédouanement', 'Dédouanement'), Sum('Net à facturer', 'Net à facturer')], _only(currencies))
    sheet.keep_headings()

    def line_amount(row: dict) -> float:
        amount = number(row.get('line_amount'))
        return -abs(amount) if _is_deduction(row) else amount

    lines = report.sheet(metadata.get('detail_sheet') or 'Détail')
    lines.table([
        Column('Date de réception', 'date'), Column('Société'), Column('Client'), Column('Remorque', 'code'), Column('N° expédition', 'code'),
        Column('Type de ligne'), Column('Désignation', optional=True), Column('Client final', optional=True), Column('Colis', 'int', total=True),
        Column('Poids brut (kg)', 'weight', total=True), Column('Poids net (kg)', 'weight', total=True), Column('Prix unitaire', 'price'),
        Column('Montant ligne', 'money', total=True),
    ], [
        [*(row.get(key) for key in identity), row.get('line_type'), row.get('description'), row.get('final_client'), row.get('boxes'),
         number(row.get('gross_weight')), number(row.get('net_weight')), number(row.get('unit_price')), line_amount(row)]
        for row in detail_rows
    ], currencies=[currency_of(row) for row in detail_rows], groups=[row.get('liquidation_id') or f'row {position}' for position, row in enumerate(detail_rows)])
    lines.finish(metadata.get('detail_title') or 'Détail des lignes de liquidation', details, [Sum('Montant des lignes', 'Montant ligne')], _only(currencies))
    lines.keep_headings()
    _analysis(report, summary_rows, sold, details)
    return report.save(path)


def _is_deduction(row: dict) -> bool:
    return safe_text(row.get('line_type')).casefold().startswith('déduction')


def _per_kilo(lines: list[dict], net: float | None = None) -> tuple:
    """Weight sold, average price, and net amount per kilo when it can be known.

    Some lines are sold for a fixed amount, without a weight: they are left out of the average price, and
    the net amount per kilo is not given.
    """
    weighed = [line for line in lines if number(line.get('net_weight')) > 0]
    weight = _added(weighed, 'net_weight')
    if not weight:
        return None, None, None
    return weight, _added(weighed, 'line_amount') / weight, net / weight if net is not None and len(weighed) == len(lines) else None


def _analysis(report: Report, liquidations: list[dict], sold: dict[Any, list[dict]], details: list[tuple[str, str]]) -> None:
    """The same liquidations added up by client, month, company and final client."""
    currencies = [currency_of(row) for row in liquidations]
    sheet = report.sheet('Analyse')

    def grouped(label: str, key, title: str, kind: str = 'text') -> None:
        groups: dict[tuple[str, str], list[dict]] = {}
        for row, code in zip(liquidations, currencies):
            groups.setdefault((key(row), code), []).append(row)
        ordered = sorted(groups) if kind == 'id' else sorted(groups, key=lambda group: (group[1], -_added(groups[group], 'net_amount')))
        lines = []
        for name, code in ordered:
            rows = groups[name, code]
            gross, net = _added(rows, 'liquidation_amount'), _added(rows, 'net_amount')
            weight, price, per_kilo = _per_kilo([line for row in rows for line in sold.get(row.get('liquidation_id'), [])], net)
            shown = f'{name[5:]}/{name[:4]}' if kind == 'id' and len(name) == 7 else name or '-'
            lines.append([shown, len(rows), weight, price, gross, _added(rows, 'customs_amount'), _added(rows, 'commission_amount'), net,
                          net / gross if gross else None, per_kilo])
        sheet.table([
            Column(label), Column('Liquidations', 'int', total=True), Column('Poids vendu (kg)', 'weight', total=True), Column('Prix moyen / kg', 'average'),
            Column('Montant liquidation', 'money', total=True), Column('Dédouanement', 'money', total=True), Column('Commission', 'money', total=True),
            Column('Net à facturer', 'money', total=True), Column('Part nette', 'rate'), Column('Net / kg', 'average'),
        ], lines, title=title, currencies=[code for _name, code in ordered])

    grouped('Client', lambda row: safe_text(row.get('client')).strip(), 'Par client')
    grouped('Mois', lambda row: safe_text(row.get('doc_date'))[:7], 'Par mois', 'id')
    if len({row.get('company') for row in liquidations}) > 1:
        grouped('Société', lambda row: safe_text(row.get('company')).strip(), 'Par société')

    buyers: dict[tuple[str, str], list[dict]] = {}
    for line in (line for lines in sold.values() for line in lines):
        if safe_text(line.get('final_client')).strip():
            buyers.setdefault((safe_text(line['final_client']).strip(), currency_of(line)), []).append(line)
    if buyers:
        ordered = sorted(buyers, key=lambda group: (group[1], -_added(buyers[group], 'line_amount')))
        sheet.table([
            Column('Client final'), Column('Ventes', 'int', total=True), Column('Poids vendu (kg)', 'weight', total=True), Column('Prix moyen / kg', 'average'),
            Column('Montant des ventes', 'money', total=True),
        ], [[name, len(buyers[name, code]), *_per_kilo(buyers[name, code])[:2], _added(buyers[name, code], 'line_amount')] for name, code in ordered],
            title='Par client final (lignes qui le précisent)', currencies=[code for _name, code in ordered])
    sheet.note('Prix moyen : ventes au poids seulement. Part nette : net à facturer / montant liquidation. Net / kg : vide si une vente est sans poids.')
    sheet.finish('Analyse des liquidations', details, [
        Sum('Montant liquidation', 'Montant liquidation'), Sum('Net à facturer', 'Net à facturer')], _only(currencies), counted=False)


# ----------------------------------------------------------------------
# Accounts of the clients
# ----------------------------------------------------------------------
def export_client_balances_report(accounts: list[Account], path: str, metadata: dict | None = None) -> str:
    """Who really owes money, since when, and which trailers to ask about first."""
    metadata = metadata or {}
    title = 'Balance âgée des clients'
    report = Report(title)
    details = _details(metadata, ('Société', 'company'), ('Client', 'client')) or [('Périmètre', 'tous les clients')]
    currencies = [account.currency for account in accounts]

    def state(account: Account) -> str:
        return 'À encaisser' if account.balance > 0.004 else 'Créditeur' if account.balance < -0.004 else 'À jour'

    sheet = report.sheet('Balance âgée')
    sheet.table([
        Column('Client'), Column('Société'), Column('Remorques ouvertes', 'int', total=True), *(Column(age, 'money', total=True) for age in AGES),
        Column('Reste sur remorques', 'money', total=True), Column('Reçu non affecté', 'money', total=True), Column('Solde réel', 'due', total=True),
        Column('Situation', 'status'), Column('Plus ancien (jours)', 'int', optional=True), Column('Dernier virement', 'date'),
    ], [
        [account.client, account.company, len(account.open_lines), *account.ages, account.total('due'), -account.to_deduct + 0.0, account.balance, state(account),
         max((line['days'] for line in account.open_lines if line['days'] is not None), default=None), max((payment['date'] for payment in account.payments), default='')]
        for account in accounts
    ], currencies=currencies)
    sheet.note('Solde réel = reste sur les remorques, moins les montants reçus qui ne sont pas encore affectés à une remorque. Négatif : la société doit au client.')
    sheet.note('Ancienneté : jours depuis la réception. À faire : affecter les montants reçus dans la page Paiements.')
    sheet.finish(title, details, [
        Sum('Reste sur remorques', 'Reste sur remorques'), Sum('Reçu non affecté', 'Reçu non affecté'), Sum('Solde réel', 'Solde réel')], _only(currencies))
    sheet.keep_headings()

    owed = sorted(((account, line) for account in accounts for line in account.open_lines), key=lambda pair: (pair[1]['date'], pair[0].client.casefold()))
    if owed:
        chase = report.sheet('Remorques à suivre')
        chase.table([
            Column('Réception', 'date'), Column('Jours', 'int'), Column('Client'), Column('Société'), Column('Remorque', 'code'), Column('N° expédition', 'code'),
            Column('Facture', 'code'), Column('Montant', 'money', total=True), Column('Reçu', 'money', total=True), Column('Reste', 'due', total=True), Column('À faire', 'status'),
        ], [
            [line['date'], line['days'], account.client, account.company, line['remorque'], line['export_no'], line['invoice_no'], line['expected'], line['paid'], line['due'],
             'À vérifier' if line['manual_review_count'] else 'À encaisser' if safe_text(line['invoice_no']).strip() else 'À facturer']
            for account, line in owed
        ], currencies=[account.currency for account, _line in owed])
        chase.finish('Remorques à suivre, de la plus ancienne à la plus récente', details, [
            Sum('Montant', 'Montant'), Sum('Reçu', 'Reçu'), Sum('Reste', 'Reste')], _only(account.currency for account, _line in owed))
        chase.keep_headings()
    return report.save(path)


# ----------------------------------------------------------------------
# The season of a partner
# ----------------------------------------------------------------------
def export_partner_report(season: Season, path: str, metadata: dict | None = None) -> str:
    """The windows of the partner: for each one the totals, then the trailers."""
    title = 'Rapport partenaire'
    report = Report(title)
    details = _details(metadata or {}, ('Partenaire', 'partner'), ('Société', 'company'), ('Client', 'client')) or [('Périmètre', 'toute la saison')]
    names = {'received': 'Reçues', 'sold': 'Vendues', 'to_pay': 'À payer', 'to_collect': 'À encaisser', 'customs': 'Douane'}

    def column(heading: str, key: str, kind: str) -> Column:
        return Column(heading, kind, total=kind in ('money', 'due', 'weight') or key in ('trailers', 'to_liquidate'))

    for window, (heading, totals, trailers, figures) in STATEMENTS.items():
        by = WINDOWS[window]
        first = 'Société' if by == 'company' else 'Client'
        groups = season.groups(window)
        if not groups:
            continue
        shown = {key: name for name, key, _kind, _width in totals}
        sums = [Sum(shown[key], shown[key]) for key in figures if key != 'trailers']
        sheet = report.sheet(names[window])
        sheet.table([Column(first), *(column(name, key, kind) for name, key, kind, _width in totals), Column('Partenaire')],
                    [[group[by] or 'Non renseigné', *(group[key] for _name, key, _kind, _width in totals), group['partner']] for group in groups],
                    currencies=[group['currency'] for group in groups])
        if window == 'to_pay':
            sheet.note('Solde à payer = reste sur les remorques, moins les avances déjà transférées et non encore déduites.')
        if window == 'to_collect':
            sheet.note('Encaissé : les montants saisis dans l’onglet Mouvements. Une avance sans remorque règle les ventes les plus anciennes.')
        sheet.finish(heading, details, sums, _only(group['currency'] for group in groups))
        sheet.keep_headings()

        rows = sorted(season.rows(window), key=lambda row: (row[by].casefold(), str(row['date'] or '')))
        if rows:
            listed = {name for name, _key, _kind, _width in trailers}
            sheet = report.sheet(f'{names[window]} - remorques')
            sheet.table([Column(first), *(column(name, key, kind) for name, key, kind, _width in trailers)],
                        [[row[by] or 'Non renseigné', *(row[key] for _name, key, _kind, _width in trailers)] for row in rows],
                        currencies=[row['currency'] for row in rows])
            sheet.finish(f'{heading} : détail', details, [item for item, key in zip(sums, [key for key in figures if key != 'trailers']) if shown[key] in listed], _only(row['currency'] for row in rows))
            sheet.keep_headings()
    return report.save(path)
