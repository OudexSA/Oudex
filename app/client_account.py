"""What each client really owes: the trailers still open, how old they are, and the money received that is not assigned yet.

The list of debts adds up what remains on each trailer. A client may also have sent money that no trailer
uses so far (advance, transfer to assign, trailer paid too much): the balance takes it into account.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from datetime import date
from html import escape
from typing import Any

from app.invoice_data import address_lines, city_line, french_date, text

AGES = ('0 à 30 jours', '31 à 60 jours', '61 à 90 jours', 'Plus de 90 jours')
CENT = 0.004


def days_since(value: Any, today: date | None = None) -> int | None:
    try:
        return max(0, ((today or date.today()) - date.fromisoformat(str(value or '')[:10])).days)
    except ValueError:
        return None


def age_band(days: int | None) -> int:
    """Position in ``AGES``. Without a date, a debt counts as old: it has to be looked at."""
    return 3 if days is None else 0 if days <= 30 else 1 if days <= 60 else 2 if days <= 90 else 3


@dataclass
class Account:
    """One client of one company, in one currency."""
    company: str
    client: str
    currency: str
    lines: list[dict] = field(default_factory=list)         # one per liquidation, with ``expected``, ``paid``, ``due`` and ``days``
    payments: list[dict] = field(default_factory=list)      # date, bank_ref, invoice_no, amount: only the part that is for this account

    @property
    def open_lines(self) -> list[dict]:
        return [line for line in self.lines if line['due'] > CENT]

    def total(self, key: str) -> float:
        return round(sum(line[key] for line in self.lines), 2)

    @property
    def received(self) -> float:
        return round(sum(payment['amount'] for payment in self.payments), 2)

    @property
    def balance(self) -> float:
        """What was asked less what was received. Below zero, the company owes the client."""
        return round(self.total('expected') - self.received, 2)

    @property
    def to_deduct(self) -> float:
        """Received, but not taken off any open trailer."""
        return round(self.total('due') - self.balance, 2)

    @property
    def ages(self) -> list[float]:
        bands = [0.0] * len(AGES)
        for line in self.open_lines:
            bands[age_band(line['days'])] += line['due']
        return [round(band, 2) for band in bands]


def client_accounts(repository, company: str = '', client: str = '', today: date | None = None) -> list[Account]:
    """The accounts with the highest balance first.

    Everything is read before the filters: one transfer may pay for several clients.
    """
    accounts: dict[tuple[str, str, str], Account] = {}

    def account(*key: str) -> Account:
        return accounts.setdefault(key, Account(*key))

    owner: dict[int, tuple[str, str, str]] = {}
    for row in repository.debt_records():
        key = (row['company'], row['client'], row['currency'] or 'EUR')
        owner[row['liquidation_id']] = key
        account(*key).lines.append({
            **row, 'expected': row['invoice_total'] if row['invoice_total'] > CENT else row['net_liquidation'], 'days': days_since(row['date'], today)})

    shares: dict[tuple[int, tuple[str, str, str]], float] = {}
    for row in repository.db.q('SELECT payment_id, liquidation_id, covered_amount FROM v_liquidation_payment_coverage'):
        key = owner.get(row['liquidation_id'])
        if key:
            shares[row['payment_id'], key] = shares.get((row['payment_id'], key), 0.0) + float(row['covered_amount'] or 0)
    payments = {row['id']: row for row in repository.payment_records()}
    for row in payments.values():       # what no liquidation uses belongs to the one who paid
        if row['non_liquidation_amount'] > CENT:
            key = (row['company'], row['payer'], row['currency'] or 'EUR')
            shares[row['id'], key] = shares.get((row['id'], key), 0.0) + row['non_liquidation_amount']
    for (payment_id, key), amount in shares.items():
        row = payments.get(payment_id) or {}
        if abs(amount) > CENT:
            account(*key).payments.append({
                **{name: row.get(name) or '' for name in ('date', 'bank_ref', 'invoice_no', 'trailer_no', 'payment_kind')}, 'amount': round(amount, 2)})
    for item in accounts.values():
        item.payments.sort(key=lambda payment: payment['date'])
    return sorted(
        (item for item in accounts.values() if (item.lines or item.payments)
         and (company in _ALL or item.company == company) and (client in _ALL or item.client == client)),
        key=lambda item: (item.currency, -item.balance, item.client.casefold(), item.company.casefold()))


_ALL = {'', 'Tous', 'Toutes', 'All', 'Todos', 'Todas', 'الكل'}


def write_client_statement(repository, account: Account, requested: str) -> str:
    """The statement sent to a client, as a PDF. Return the path the file really has."""
    from app.output_files import deliver, with_extension
    from app.pdf_generator import amount, figures, gap, letterhead, pairs, table, write_pdf

    db, currency = repository.db, account.currency
    company = db.one('SELECT * FROM companies WHERE name=? ORDER BY IFNULL(active,1) DESC, id', (account.company,))
    company = dict(company) if company else {'name': account.company}
    party = db.one('SELECT * FROM clients WHERE name=? ORDER BY IFNULL(active,1) DESC, id', (account.client,))
    party = dict(party) if party else {}
    logo = db.company_logo_abs(company['id']) if company.get('id') else ''

    def section(title: str, content: str) -> str:
        return f'{gap(8)}<p style="font-size:11pt;font-weight:600;margin:0 0 4px 0">{escape(title)}</p>{gap(2)}{content}'

    owed, balance, settled = account.open_lines, account.balance, len(account.lines) - len(account.open_lines)
    first, second = address_lines(party) if party else ('', '')
    parts = [
        letterhead(company, 'Relevé de compte', f'Arrêté au {date.today():%d/%m/%Y}', logo if logo and os.path.isfile(logo) else ''),
        gap(8),
        figures([
            ('Total à payer', f"{amount(account.total('expected'))} {currency}"), ('Reçu', f'{amount(account.received)} {currency}'),
            ('Solde à payer' if balance >= 0 else 'Solde en votre faveur', f'{amount(abs(balance))} {currency}'),
        ]),
        gap(4),
        pairs([
            ('Client', account.client), ('Adresse', ', '.join(filter(None, [first, second, city_line(party)])) if party else ''),
            ('Remorques', f'{len(account.lines)}, dont {settled} soldée(s)'), ('Devise', currency),
        ]),
    ]
    if owed:
        lines = [
            (french_date(line['date']), line['remorque'], '\n'.join(part.strip() for part in line['invoice_no'].split('|')) or 'À facturer',
             amount(line['expected']), amount(line['paid']), amount(line['due']), '' if line['days'] is None else str(line['days']))
            for line in owed
        ]
        total = ('Total', '', '', *(amount(sum(line[key] for line in owed)) for key in ('expected', 'paid', 'due')), '')
        parts.append(section('Remorques à régler', table(
            ('Réception', 'Remorque', 'Facture', 'Montant', 'Reçu', 'Reste', 'Jours'), lines, (13, 14, 22, 15, 15, 14, 7), 'lllrrrr', total=total)))
        parts.append(section('Ancienneté du reste', table(AGES, [[amount(band) for band in account.ages]], (25, 25, 25, 25), 'rrrr')))
    if account.payments:
        lines = [
            (french_date(payment['date']), payment['bank_ref'], '\n'.join(part.strip() for part in payment['invoice_no'].split('|')), amount(payment['amount']))
            for payment in account.payments
        ]
        parts.append(section('Virements reçus', table(('Date', 'Référence bancaire', 'Facture', currency), lines, (16, 30, 34, 20), 'lllr', total=('Total', '', '', amount(account.received)))))
    steps = [('Reste sur les remorques', amount(account.total('due')))]
    if abs(account.to_deduct) > CENT:
        steps.append(('Montants reçus non encore affectés à une remorque', amount(-account.to_deduct)))
    steps.append(('Solde à payer' if balance >= 0 else 'Solde en votre faveur', amount(abs(balance))))
    parts.append(section('Solde', table(('Calcul', currency), steps, (72, 28), 'lr', strong=[len(steps) - 1])))
    bank = [(label, text(company, key)) for label, key in (('Banque', 'bank_name'), ('RIB', 'rib'), ('SWIFT', 'swift')) if text(company, key)]
    if bank and balance > CENT:
        parts.append(section('Coordonnées bancaires', pairs(bank, columns=len(bank))))

    with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder:
        built = os.path.join(folder, 'releve.pdf')
        write_pdf(''.join(parts), built, footer=account.company, title=f'Relevé de compte {account.client}')
        return deliver(built, with_extension(requested, '.pdf'))
