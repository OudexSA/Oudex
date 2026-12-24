"""The season as the partner sees it, across every company they sell for.

The other pages start from one company. A partner receives trailers from several companies, sells them to
their own clients, keeps a commission and transfers the rest. Five windows follow: what was received, what
was sold, what is still to pay to the companies, what the clients still have to pay, and the customs.

The liquidation says what a client owes; the operations say what really happened. For one sale:

    balance = sales + refunds - receipts - customs paid by the client

Above zero the client still owes it, below zero the partner has to give it back. An operation may close the
sale in spite of the difference (``settled``): the difference is then shown as a gap and nobody owes it.
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from datetime import date
from html import escape
from typing import Any

from app.client_account import CENT, client_accounts, days_since

TO_LIQUIDATE = 'À liquider'

# The Android application runs the same queries: no parameter, and no window function.
SHIPMENTS_SQL = """
    SELECT s.id, IFNULL(par.name,'') AS partner
      FROM shipments s JOIN clients par ON par.id=s.partner_id
     WHERE IFNULL(s.active,1)=1 AND (IFNULL(par.is_partner,0)=1 OR LOWER(IFNULL(par.role,''))='partner')
     ORDER BY s.id
"""
RECEIPT, REFUND, CUSTOMS = 'RECEIPT', 'REFUND', 'CUSTOMS'       # with a client: money in, money given back, customs the client paid
COMPANY = 'COMPANY'                                             # a transfer to a company: it is a payment of the company, not an operation
OPERATIONS_SQL = """
    SELECT o.id, IFNULL(o.kind,'RECEIPT') AS kind, IFNULL(o.date,'') AS date, IFNULL(par.name,'') AS partner, IFNULL(c.name,'') AS client,
           IFNULL(pl.id,0) AS liquidation_id, IFNULL(s.trailer_no,'') AS trailer_no, IFNULL(co.name,'') AS company,
           IFNULL(cu.code,'EUR') AS currency, IFNULL(o.amount,0) AS amount, IFNULL(o.settled,0) AS settled,
           IFNULL(o.bank_ref,'') AS bank_ref, IFNULL(o.notes,'') AS notes
      FROM partner_operations o
      LEFT JOIN clients par ON par.id=o.partner_id
      LEFT JOIN clients c ON c.id=o.client_id
      LEFT JOIN currencies cu ON cu.id=o.currency_id
      LEFT JOIN partner_liquidations pl ON pl.id=o.liquidation_id AND IFNULL(pl.active,1)=1
      LEFT JOIN shipments s ON s.id=pl.shipment_id
      LEFT JOIN companies co ON co.id=pl.company_id
     WHERE IFNULL(o.active,1)=1
     ORDER BY IFNULL(o.date,''), o.id
"""
# The customs of the trailers that are not liquidated yet.
CUSTOMS_SQL = """
    SELECT cc.shipment_id, ROUND(SUM(IFNULL(cc.amount,0)),2) AS amount
      FROM customs_clearances cc LEFT JOIN currencies cu ON cu.id=cc.currency_id
     WHERE IFNULL(cc.active,1)=1 AND cc.shipment_id IS NOT NULL AND IFNULL(cu.code,'EUR')='EUR'
     GROUP BY cc.shipment_id
"""

# window -> what its trailers are added up by
WINDOWS = {'received': 'company', 'sold': 'client', 'to_pay': 'company', 'to_collect': 'client', 'customs': 'client'}
_TOTALS = ('net_weight', 'gross_sales', 'commission_amount', 'customs_amount', 'deductions', 'net_amount', 'paid', 'due', 'client_paid', 'client_due',
           'client_back', 'gap', 'customs_client', 'customs_partner')


@dataclass
class Season:
    trailers: list[dict]                                                            # one per sale, then one per trailer still to liquidate
    advances: dict[tuple[str, str, str], float] = field(default_factory=dict)       # (partner, company, currency) -> transferred, on no trailer yet
    credits: dict[tuple[str, str, str], float] = field(default_factory=dict)        # (partner, client, currency) -> money of the client on no sale

    def only(self, partner: str = '', company: str = '', client: str = '') -> Season:
        """A part of the season. An advance belongs to a whole company and a credit to a whole client, so a smaller part has none."""
        return Season(
            [row for row in self.trailers if partner in ('', row['partner']) and company in ('', row['company']) and client in ('', row['client'])],
            {} if client else {key: amount for key, amount in self.advances.items() if partner in ('', key[0]) and company in ('', key[1])},
            {} if company else {key: amount for key, amount in self.credits.items() if partner in ('', key[0]) and client in ('', key[1])})

    def rows(self, window: str) -> list[dict]:
        if window == 'received':
            return list(self.trailers)
        if window == 'customs':
            return [row for row in self.trailers if row['customs_amount'] > CENT or row['customs_client'] > CENT]
        sold = [row for row in self.trailers if row['statut'] != TO_LIQUIDATE]
        if window == 'to_pay':
            return [row for row in sold if row['due'] > CENT]
        return [row for row in sold if row['client_due'] > CENT or row['client_back'] > CENT] if window == 'to_collect' else sold

    def groups(self, window: str) -> list[dict]:
        extra = self.advances if window == 'to_pay' else self.credits if window == 'to_collect' else {}
        return partner_groups(self.rows(window), WINDOWS[window], extra)


def _number(value: Any) -> float:
    return float(value or 0)


def _weight(shipment: dict) -> float:
    return _number(shipment.get('arrival_weight')) or _number(shipment.get('gross_weight'))


def partner_season(repository, today: date | None = None) -> Season:
    trailers = _trailers(repository, today)
    partners = {row['partner'] for row in trailers}
    advances = {(item.client, item.company, item.currency): item.to_deduct for item in client_accounts(repository)
                if item.client in partners and abs(item.to_deduct) > CENT}
    return Season(trailers, advances, _collect(trailers, [dict(row) for row in repository.db.q(OPERATIONS_SQL)]))


def _trailers(repository, today: date | None) -> list[dict]:
    shipments = {row['id']: row for row in repository.shipment_records()}
    debts = {row['liquidation_id']: row for row in repository.debt_records()}
    liquidations = repository.liquidation_records()

    # A trailer sold to several clients has several liquidations: its weight is shared like its sales.
    shares: dict[int, list[float]] = {}
    for row in liquidations:
        shares.setdefault(debts.get(row['id'], {}).get('shipment_id') or 0, []).append(_number(row['gross_sales']))

    rows = []
    for row in liquidations:
        if not row['partner']:
            continue
        debt = debts.get(row['id'], {})
        shipment_id = debt.get('shipment_id') or 0
        shipment, sales = shipments.get(shipment_id, {}), shares[shipment_id]
        share = 0 if not shipment else _number(row['gross_sales']) / sum(sales) if sum(sales) > CENT else 1 / len(sales)
        gross, commission, customs, net = (_number(row[key]) for key in ('gross_sales', 'commission_amount', 'customs_amount', 'net_amount'))
        rows.append({
            'id': len(rows) + 1, 'shipment_id': shipment_id, 'liquidation_id': row['id'], 'partner': row['partner'], 'company': row['company'],
            'client': row['client'], 'date': shipment.get('date') or row['doc_date'], 'export_no': row['export_no'], 'trailer_no': row['trailer_no'],
            'currency': row['currency'] or 'EUR', 'net_weight': round(_weight(shipment) * share, 2), 'gross_sales': gross, 'commission_amount': commission,
            'customs_amount': customs, 'deductions': round(gross - commission - customs - net, 2), 'net_amount': net,
            'invoice_no': row['invoice_no'], 'paid': _number(debt.get('paid')), 'due': _number(debt.get('due')), 'statut': row['payment_status'],
        })
    settled = {debt['shipment_id'] for debt in debts.values()}
    cleared = {row['shipment_id']: _number(row['amount']) for row in repository.db.q(CUSTOMS_SQL)}
    for sent in repository.db.q(SHIPMENTS_SQL):
        shipment = shipments.get(sent['id'])
        if not shipment or sent['id'] in settled:
            continue
        rows.append({
            'id': len(rows) + 1, 'shipment_id': sent['id'], 'liquidation_id': 0, 'partner': sent['partner'], 'company': shipment['company'],
            'client': '' if shipment['client'] == sent['partner'] else shipment['client'], 'date': shipment['date'], 'export_no': shipment['export_no'],
            'trailer_no': shipment['trailer_no'], 'currency': 'EUR', 'net_weight': _weight(shipment),
            **dict.fromkeys(('gross_sales', 'commission_amount', 'deductions', 'net_amount'), 0.0), 'customs_amount': cleared.get(sent['id'], 0.0),
            'invoice_no': '', 'paid': 0.0, 'due': 0.0, 'statut': TO_LIQUIDATE,
        })
    for row in rows:
        row['days'] = days_since(row['date'], today)
    return rows


def _collect(trailers: list[dict], operations: list[dict]) -> dict[tuple[str, str, str], float]:
    """Give the money of the clients to the sales, and return what is on no sale.

    An operation with a trailer stays on it, so that a wrong amount is seen where it happened. The money
    without a trailer (an advance) pays the oldest sales, and what is left waits for the next ones.
    """
    sales = {row['liquidation_id']: row for row in trailers if row['liquidation_id']}
    for row in trailers:
        row.update(client_paid=0.0, customs_client=0.0, closed=False)
    left: dict[tuple[str, str, str], float] = {}
    for item in operations:
        key, amount = (item['partner'], item['client'], item['currency']), _number(item['amount'])
        row = sales.get(item['liquidation_id'])
        if not row or (row['partner'], row['client'], row['currency']) != key:
            left[key] = left.get(key, 0.0) + (-amount if item['kind'] == REFUND else amount)
            continue
        if item['kind'] == CUSTOMS:
            row['customs_client'] += amount
        else:
            row['client_paid'] += -amount if item['kind'] == REFUND else amount
        row['closed'] = row['closed'] or bool(item['settled'])
    for row in sorted(sales.values(), key=lambda row: (str(row['date'] or ''), row['liquidation_id'])):
        key = (row['partner'], row['client'], row['currency'])
        balance, money = _client_balance(row), left.get(key, 0.0)
        used = 0.0 if row['closed'] else min(money, max(0.0, balance)) if money > 0 else max(money, min(0.0, balance))
        if used:
            row['client_paid'] += used
            left[key] = money - used
    for row in trailers:
        balance, closed = _client_balance(row), row.pop('closed')
        for name in ('client_paid', 'customs_client'):
            row[name] = round(row[name], 2)
        row['client_due'], row['client_back'] = (0.0, 0.0) if closed else (max(0.0, balance), max(0.0, -balance))
        row['gap'] = round(-balance, 2) if closed else 0.0
        row['customs_partner'] = round(max(0.0, row['customs_amount'] - row['customs_client']), 2)
        row['client_status'] = (
            '' if row['statut'] == TO_LIQUIDATE else 'Soldé avec écart' if abs(row['gap']) > CENT else 'À rendre' if row['client_back'] > CENT
            else 'Encaissé' if row['client_due'] <= CENT else 'Partiel' if row['client_paid'] > CENT or row['customs_client'] > CENT else 'Non encaissé')
    return {key: round(amount, 2) for key, amount in left.items() if abs(amount) > CENT}


def _client_balance(row: dict) -> float:
    return round(max(0.0, row['gross_sales']) - row['client_paid'] - row['customs_client'], 2)


def partner_movements(repository) -> list[dict]:
    """Everything the partner received, gave back or transferred, by date."""
    rows = []
    for item in repository.db.q(OPERATIONS_SQL):
        item = dict(item)
        rows.append({**item, 'operation_id': item['id'], 'payment_id': 0, 'money_in': item['amount'] if item['kind'] == RECEIPT else 0.0,
                     'money_out': item['amount'] if item['kind'] == REFUND else 0.0, 'customs_client': item['amount'] if item['kind'] == CUSTOMS else 0.0})
    partners = set(repository.partner_names())
    for item in repository.payment_records():
        if item['payer'] in partners:
            rows.append({
                'kind': COMPANY, 'operation_id': 0, 'payment_id': item['id'], 'date': item['date'], 'partner': item['payer'], 'client': '', 'company': item['company'],
                'liquidation_id': 0, 'trailer_no': item['trailer_no'], 'currency': item['currency'] or 'EUR', 'amount': item['amount'], 'settled': 0,
                'bank_ref': item['bank_ref'], 'notes': item['notes'], 'money_in': 0.0, 'money_out': item['amount'], 'customs_client': 0.0})
    rows.sort(key=lambda row: str(row['date'] or ''))
    return [{**row, 'id': number} for number, row in enumerate(rows, 1)]


def partner_groups(rows: list[dict], by: str, extra: dict[tuple[str, str, str], float] | None = None) -> list[dict]:
    """The trailers added up by company or client. Currencies are never added together.

    ``extra`` is the money of each group that is on no trailer: it lowers the balance.
    """
    groups: dict[tuple[str, str, str], dict] = {}
    trailers: dict[tuple[str, str, str], set] = {}
    sold: dict[tuple[str, str, str], float] = {}

    def group_of(key: tuple[str, str, str]) -> dict:
        return groups.setdefault(key, {
            'id': len(groups) + 1, 'partner': key[0], by: key[1], 'trailers': 0, 'to_liquidate': 0, **dict.fromkeys(_TOTALS, 0.0),
            'avg_price': 0.0, 'advance_left': 0.0, 'balance': 0.0, 'days': None, 'currency': key[2]})

    for row in rows:
        key = (row['partner'], row[by] or '', row['currency'])
        group = group_of(key)
        for name in _TOTALS:
            group[name] += row[name]
        # Without a shipment, each liquidation counts as a trailer.
        trailers.setdefault(key, set()).add(row['shipment_id'] or -row['liquidation_id'])
        if row['days'] is not None:
            group['days'] = max(group['days'] or 0, row['days'])
        if row['statut'] == TO_LIQUIDATE:
            group['to_liquidate'] += 1
        elif row['gross_sales'] > CENT:
            sold[key] = sold.get(key, 0.0) + row['net_weight']
    for key, amount in (extra or {}).items():
        group_of(key)['advance_left'] = amount
    for key, group in groups.items():
        for name in _TOTALS:
            group[name] = round(group[name], 2)
        group['trailers'] = len(trailers.get(key, ()))
        group['avg_price'] = round(group['gross_sales'] / sold[key], 3) if sold.get(key) else 0.0
        group['balance'] = round((group['due'] if by == 'company' else group['client_due'] - group['client_back']) - group['advance_left'], 2)
    return sorted(groups.values(), key=lambda group: (group['currency'], -group['gross_sales'], group[by].casefold()))


# ----------------------------------------------------------------------
# The statement of a window: (title, name of the group, columns of the summary, columns of the trailers, figures)
# A column is (heading, key, kind, width). The Excel report and the PDF print the same ones.
# ----------------------------------------------------------------------
_GROUP = {'company': 'Société', 'client': 'Client'}
_COUNT, _WEIGHT = ('Remorques', 'trailers', 'int', 13), ('Poids net (kg)', 'net_weight', 'weight', 14)
_DATE, _TRAILER = ('Date', 'date', 'date', 14), ('Remorque', 'trailer_no', 'code', 13)
_SALES, _DAYS = ('Ventes', 'gross_sales', 'money', 15), ('Jours', 'days', 'int', 9)
STATEMENTS = {
    'received': ('Remorques reçues des sociétés',
                 [_COUNT, ('À liquider', 'to_liquidate', 'int', 10), _WEIGHT, _SALES, ('Net pour la société', 'net_amount', 'money', 17)],
                 [_DATE, _TRAILER, ('N° expédition', 'export_no', 'code', 15), ('Client', 'client', 'text', 26), _WEIGHT, ('Statut', 'statut', 'status', 15)],
                 ('trailers', 'net_weight', 'net_amount')),
    'sold': ('Remorques vendues aux clients',
             [_COUNT, _WEIGHT, ('Prix / kg', 'avg_price', 'price', 10), _SALES, ('Commission', 'commission_amount', 'money', 13), ('Net pour la société', 'net_amount', 'money', 17)],
             [_DATE, _TRAILER, ('Société', 'company', 'text', 22), _WEIGHT, _SALES, ('Commission', 'commission_amount', 'money', 12), ('Net pour la société', 'net_amount', 'money', 15)],
             ('trailers', 'gross_sales', 'commission_amount')),
    'to_pay': ('À payer aux sociétés',
               [_COUNT, ('Payé', 'paid', 'money', 15), ('Reste', 'due', 'due', 15), ('Avances non déduites', 'advance_left', 'money', 17), ('Solde à payer', 'balance', 'due', 16)],
               [_DATE, _TRAILER, ('Facture', 'invoice_no', 'code', 22), ('Net pour la société', 'net_amount', 'money', 16), ('Payé', 'paid', 'money', 15), ('Reste', 'due', 'due', 15), _DAYS],
               ('due', 'advance_left', 'balance')),
    'to_collect': ('À encaisser des clients',
                   [('Nb', 'trailers', 'int', 7), ('Ventes', 'gross_sales', 'money', 17), ('Encaissé', 'client_paid', 'money', 14), ('Douane client', 'customs_client', 'money', 12), ('Reste', 'client_due', 'due', 17),
                    ('À rendre', 'client_back', 'money', 12), ('Avance', 'advance_left', 'money', 12), ('Solde', 'balance', 'due', 17)],
                   [_DATE, _TRAILER, ('Société', 'company', 'text', 17), _SALES, ('Encaissé', 'client_paid', 'money', 14), ('Douane client', 'customs_client', 'money', 12),
                    ('Reste', 'client_due', 'due', 14), ('À rendre', 'client_back', 'money', 12)],
                   ('gross_sales', 'client_due', 'balance')),
    'customs': ('Frais de douane',
                [_COUNT, ('Douane', 'customs_amount', 'money', 14), ('Payée par le partenaire', 'customs_partner', 'money', 17), ('Payée par le client', 'customs_client', 'money', 17), ('À rendre', 'client_back', 'money', 14)],
                [_DATE, _TRAILER, ('Société', 'company', 'text', 22), ('Douane', 'customs_amount', 'money', 14), ('Payée par le partenaire', 'customs_partner', 'money', 16),
                 ('Payée par le client', 'customs_client', 'money', 16), ('À rendre', 'client_back', 'money', 13)],
                ('customs_amount', 'customs_partner', 'customs_client')),
}


def write_partner_statement(repository, season: Season, window: str, requested: str, details: list[tuple[str, str]] | None = None) -> str:
    """The statement of one window as a PDF: the totals, then the trailers of each company or client. Return the path the file really has."""
    from app.invoice_data import french_date
    from app.output_files import deliver, with_extension
    from app.pdf_generator import amount, figures, gap, letterhead, pairs, table, write_pdf

    title, summary, columns, keys = STATEMENTS[window]
    by, partners = WINDOWS[window], sorted({row['partner'] for row in season.trailers})

    def shown(value: Any, kind: str) -> str:
        if value in (None, ''):
            return ''
        if kind == 'date':
            return french_date(value)
        return amount(value, {'int': 0, 'weight': 0, 'price': 3}.get(kind, 2)) if kind in ('int', 'weight', 'price', 'money', 'due') else str(value)

    def sheet(first: str, first_width: int, wanted: list[tuple], rows: list[tuple[str, dict]], total: dict | None) -> str:
        headings = [*([first] if first else []), *(column[0] for column in wanted)]
        lines = [[*([name] if first else []), *(shown(row[key], kind) for _title, key, kind, _width in wanted)] for name, row in rows]
        end = [*(['Total'] if first else []), *(shown(total[key], kind) if key in total and kind in ('int', 'weight', 'money', 'due') and key != 'days' else '' for _title, key, kind, _width in wanted)] if total else []
        if end and not first:
            end[0] = 'Total'
        widths = [*([first_width] if first else []), *(column[3] for column in wanted)]
        shares = [round(100 * width / sum(widths)) for width in widths]
        shares[-1] += 100 - sum(shares)
        align = ('l' if first else '') + ''.join('r' if kind in ('int', 'weight', 'price', 'money', 'due') else 'l' for _title, _key, kind, _width in wanted)
        return table(headings, lines, shares, align, total=end)

    parts, named = [], len(partners) > 1
    for partner in partners:
        part = season.only(partner=partner)
        groups = part.groups(window)
        if not groups:
            continue
        party = repository.db.one('SELECT * FROM clients WHERE name=? ORDER BY IFNULL(active,1) DESC, id', (partner,))
        if parts:
            parts.append('<p style="page-break-before:always"></p>')
        parts += [letterhead(dict(party) if party else {'name': partner}, title, f'Arrêté au {date.today():%d/%m/%Y}'), gap(6)]
        if details:
            parts += [pairs(details), gap(4)]
        for currency in sorted({group['currency'] for group in groups}):
            chosen = [group for group in groups if group['currency'] == currency]
            total = {key: round(sum(_number(group[key]) for group in chosen), 2) for key in (*_TOTALS, 'trailers', 'to_liquidate', 'advance_left', 'balance')}
            names = {key: heading for heading, key, _kind, _width in summary}
            kinds = {key: kind for _heading, key, kind, _width in summary}
            parts += [figures([(names[key], shown(total[key], kinds[key]) + (f' {currency}' if kinds[key] in ('money', 'due') else '')) for key in keys]), gap(4),
                      sheet(_GROUP[by], 21, summary, [(group[by] or 'Non renseigné', group) for group in chosen], total if len(chosen) > 1 else None)]
            for group in chosen:
                rows = sorted((row for row in part.rows(window) if (row[by] or '', row['currency']) == (group[by], currency)), key=lambda row: str(row['date'] or ''))
                if rows:
                    parts += [gap(8), f'<p style="font-size:11pt;font-weight:600;margin:0 0 4px 0">{escape(group[by] or "Non renseigné")}</p>', gap(2),
                              sheet('', 0, columns, [('', row) for row in rows], group if len(rows) > 1 else None)]
    with tempfile.TemporaryDirectory(prefix='oudex_', ignore_cleanup_errors=True) as folder:
        built = os.path.join(folder, 'etat.pdf')
        write_pdf(''.join(parts), built, footer=title if named else partners[0] if partners else '', title=title)
        return deliver(built, with_extension(requested, '.pdf'))
