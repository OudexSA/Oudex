"""One client invoice with everything that is printed on it.

Every export (company template, simple Excel sheet, simple PDF) reads the invoice here, so
that they all show the same lines, the same recipient and the same total.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class InvoiceLine:
    description: str
    unit: str = ''
    quantity: float = 0.0
    quantity_text: str = ''   # what is printed instead of the quantity, "ff" for a lump sum
    unit_price: float = 0.0
    amount: float = 0.0

    @property
    def is_lump_sum(self) -> bool:
        return bool(self.quantity_text) or self.unit.casefold() == 'ff'


@dataclass
class Invoice:
    id: int
    number: str
    date: str
    currency: str
    notes: str
    company: dict[str, Any]
    recipient: dict[str, Any]
    lines: list[InvoiceLine] = field(default_factory=list)
    adjustments: list[InvoiceLine] = field(default_factory=list)   # discount and VAT
    trailers: list[str] = field(default_factory=list)
    total: float = 0.0
    with_vat: bool = False

    @property
    def title(self) -> str:
        return display_number(self.number)

    @property
    def subject(self) -> str:
        """The invoice's notes, without the word "Objet" that the user may have typed."""
        return re.sub(r'^objet\s*:?\s*', '', ' '.join(self.notes.split()), flags=re.IGNORECASE)


def text(row: dict[str, Any] | None, key: str) -> str:
    value = (row or {}).get(key)
    return '' if value is None else str(value).strip()


def display_number(number: Any) -> str:
    """The number as printed: "ATL-N°12-NORD-2026" becomes "Facture N°12-NORD-2026".

    The letters before "N°" only tell the companies apart inside the program.
    """
    shown = re.sub(r'^[A-Za-z]+-(?=N[°º])', '', str(number or '').strip())
    if not shown or shown.lower().startswith('facture'):
        return shown
    return f'Facture {shown}'


def french_date(value: Any) -> str:
    raw = str(value or '').strip()
    try:
        return datetime.strptime(raw[:10], '%Y-%m-%d').strftime('%d/%m/%Y')
    except ValueError:
        return raw


def city_line(party: dict[str, Any]) -> str:
    """City and country on one line; the city field sometimes holds the country already."""
    city, country = text(party, 'city'), text(party, 'country')
    if country and country.casefold() in city.casefold():
        return city
    return f'{city} {country}'.strip()


def address_lines(party: dict[str, Any]) -> tuple[str, str]:
    """The address on two lines, with a flat number such as "4B" kept beside the street."""
    address = text(party, 'address')
    parts = [part.strip() for part in address.splitlines() if part.strip()]
    if len(parts) > 1:
        first, second = parts[0], ' '.join(parts[1:])
    else:
        first, _comma, second = (part.strip() for part in address.partition(','))
    flat = re.match(r'([A-Za-z0-9-]{1,8})(?:\s*,\s*|\s+)(.+)$', second)
    if flat and any(char.isdigit() for char in flat[1]) and any(char.isalpha() for char in flat[1]):
        return f'{first}, {flat[1]}', flat[2].strip()
    return first, second


def _recipient(db, invoice: dict[str, Any]) -> dict[str, Any]:
    """Who the invoice is addressed to: the partner in "partner" mode, otherwise the client."""
    client_id = invoice.get('client_id')
    if text(invoice, 'invoice_recipient_mode').lower() == 'partner':
        partner_id = invoice.get('invoice_recipient_id') or db.val(
            "SELECT partner_id FROM partner_liquidations WHERE invoice_id=? AND partner_id IS NOT NULL AND IFNULL(active,1)=1 ORDER BY id DESC LIMIT 1",
            (invoice['id'],),
        )
        client_id = partner_id or client_id
    row = db.one("SELECT * FROM clients WHERE id=?", (client_id,))
    return dict(row) if row else {}


def _trailers(db, invoice: dict[str, Any]) -> list[str]:
    rows = db.q(
        """
        SELECT s.trailer_no FROM invoice_shipment_links isl JOIN shipments s ON s.id=isl.shipment_id
         WHERE isl.invoice_id=? AND IFNULL(isl.active,1)=1 ORDER BY isl.id
        """,
        (invoice['id'],),
    ) or db.q("SELECT trailer_no FROM shipments WHERE id=?", (invoice.get('shipment_id'),))
    names = (str(row['trailer_no'] or '').strip() for row in rows)
    return list(dict.fromkeys(name for name in names if name))


def percent(rate: Any) -> str:
    return f'{float(rate or 0):g} %'.replace('.', ',')


def load_invoice(db, invoice_id: int) -> Invoice:
    row = db.one("SELECT * FROM invoices WHERE id=?", (int(invoice_id),))
    if not row:
        raise ValueError('Facture introuvable.')
    data = dict(row)
    company = db.one("SELECT * FROM companies WHERE id=?", (data.get('company_id'),))
    lines = [
        InvoiceLine(
            description=text(item, 'description'), unit=text(item, 'unit'), quantity=float(item['qty'] or 0),
            quantity_text=text(item, 'qty_display'), unit_price=float(item['unit_price'] or 0), amount=float(item['total'] or 0),
        )
        for item in map(dict, db.q("SELECT * FROM invoice_items WHERE invoice_id=? AND IFNULL(active,1)=1 ORDER BY id", (data['id'],)))
    ]

    before_tax = float(data.get('total_ht') or 0) or sum(line.amount for line in lines)
    discount_rate = float(data.get('discount_rate') or 0)
    vat_rate = 0.0 if data.get('is_ht') else float(data.get('vat_rate') or 0)
    discount = round(before_tax * discount_rate / 100, 2)
    vat = round((before_tax - discount) * vat_rate / 100, 2)
    adjustments = []
    if discount:
        adjustments.append(InvoiceLine(f'Remise {percent(discount_rate)}', amount=-discount))
    if vat:
        adjustments.append(InvoiceLine(f'TVA {percent(vat_rate)}', amount=vat))

    return Invoice(
        id=int(data['id']), number=text(data, 'invoice_no') or str(data['id']), date=text(data, 'date'),
        currency=str(db.val("SELECT code FROM currencies WHERE id=?", (data.get('currency_id'),)) or 'EUR'),
        notes=text(data, 'notes'), company=dict(company) if company else {}, recipient=_recipient(db, data),
        lines=lines, adjustments=adjustments, trailers=_trailers(db, data),
        total=round(before_tax - discount + vat, 2), with_vat=bool(vat),
    )
