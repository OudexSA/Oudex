"""Make a database of invented data, to try the program or to take pictures of it.

usage: python tools/make_demo_database.py FOLDER

The program then reads it when OUDEX_DATA is that folder, for example in PowerShell:
    $env:OUDEX_DATA = 'C:\\demo'; python main_qt.py

Every name, number and amount is invented. The data of the person who runs this are not read.
"""
from __future__ import annotations

import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMPANIES = (
    {'name': 'ATLAS DÉMO EXPORT', 'address': "12 avenue de l'Exemple, Nouakchott", 'nif': '00000001', 'rc': '0001/DEMO',
     'bank_name': 'Banque Démo', 'rib': '00000 00000 00000000001 00', 'swift': 'DEMOMRMRXXX'},
    {'name': 'SAHEL DÉMO AGRI', 'address': '7 rue du Modèle, Rosso', 'nif': '00000002', 'rc': '0002/DEMO',
     'bank_name': 'Banque Démo', 'rib': '00000 00000 00000000002 00', 'swift': 'DEMOMRMRXXX'},
)
CLIENTS = (
    {'name': 'Fruits Démo Nord', 'address': '1 rue du Marché', 'city': 'Perpignan', 'country': 'France', 'nif': 'FR00000000001'},
    {'name': 'Primeurs Démo Rhône', 'address': '2 quai des Halles', 'city': 'Lyon', 'country': 'France', 'nif': 'FR00000000002'},
    {'name': 'Frutas Demo Costa', 'address': 'Calle Ejemplo 3', 'city': 'Valencia', 'country': 'Espagne', 'nif': 'ES00000003'},
)
PARTNERS = (
    {'name': 'Comercial Demo Levante', 'address': 'Avenida Ejemplo 4', 'city': 'Almería', 'country': 'Espagne', 'nif': 'ES00000004'},
    {'name': 'Demo Fresh Partners', 'address': 'Voorbeeldstraat 5', 'city': 'Rotterdam', 'country': 'Pays-Bas', 'nif': 'NL00000005'},
)
BROKER = 'Transit Démo'
CARRIERS = ('Transport Démo Sahara', 'Routes Démo Express')
DRIVERS = ('Chauffeur Démo A', 'Chauffeur Démo B', 'Chauffeur Démo C', 'Chauffeur Démo D')
FIRST_DAY = date(2026, 1, 5)
SHIPMENTS = 30


class Demo:
    """One season: each trailer goes a little further in the process than the next one."""

    def __init__(self, repo, papers: Path) -> None:
        self.repo = repo
        self.random = random.Random(2026)   # the same data every time
        self.paper = papers / 'Document de démonstration.pdf'
        self._make_paper()

    def _make_paper(self) -> None:
        from pypdf import PdfWriter

        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        with self.paper.open('wb') as file:
            writer.write(file)

    def attach(self, kind: str, record_id: int, *doc_types: str) -> None:
        for doc_type in doc_types:
            self.repo.add_attachment_file(kind, record_id, str(self.paper), doc_type)

    def build(self) -> None:
        for company in COMPANIES:
            self.repo.save_company(company)
        for client in CLIENTS:
            self.repo.save_partner('clients', client)
        for partner in PARTNERS:
            self.repo.save_partner('clients', {**partner, 'is_partner': True})
        self.repo.save_partner('suppliers', {'name': BROKER, 'category_label': 'Douane', 'city': 'Algésiras', 'country': 'Espagne'})
        for carrier in CARRIERS:
            self.repo.save_partner('transporters', {'name': carrier})

        invoices = [invoice for number in range(1, SHIPMENTS + 1) if (invoice := self.shipment(number))]
        self.payments(invoices)

    def partner_money(self, number: int, liquidation_id: int, partner: str, client: str, sales: float, day: date) -> None:
        """What the client paid to the partner: everything, a part, too much, or nothing yet."""
        def record(kind: str, amount: float) -> None:
            self.repo.save_partner_operation({
                'kind': kind, 'partner_name': partner, 'client_name': client, 'liquidation_id': liquidation_id, 'date': day.isoformat(),
                'amount': amount, 'currency_code': 'EUR', 'bank_ref': f'VIR-{500 + number}'})

        if number % 7 == 0:
            record('CUSTOMS', 1200)
        if number <= 17:
            record('RECEIPT', {2: sales - 5000, 5: sales + 350}.get(number % 10, sales))

    def shipment(self, number: int) -> dict | None:
        """A trailer and what follows it. Returns its invoice, when it has one."""
        pick = self.random
        day = FIRST_DAY + timedelta(days=4 * number)
        company = COMPANIES[number % 3 == 0]['name']
        consignment = number % 3 != 1
        customer = (PARTNERS if consignment else CLIENTS)[number % 2]['name']
        final_client = CLIENTS[number % 3]['name']
        trailer = f'R-{1000 + number}'
        weight, boxes = pick.randrange(22000, 24500, 20), pick.randrange(44, 53)
        status = 'Déchargé' if number <= 24 else 'En Route' if number <= 28 else 'Chargé'
        shipment_id = self.repo.save_shipment({
            'company_name': company, 'export_no': f'{number:03}/2026', 'date': day.isoformat(),
            'dest_kind': 'PARTNER' if consignment else 'CLIENT', 'dest_name': customer,
            'sale_mode': 'Consignation' if consignment else 'Directe', 'status_label': status, 'currency_code': 'EUR',
            'transporter_name': CARRIERS[number % 2], 'driver_name': DRIVERS[number % 4], 'truck_no': f'C-{200 + number}',
            'trailer_no': trailer, 'plomb': f'P{70000 + number}', 'destination_text': 'Perpignan' if number % 2 else 'Valencia',
            'commodity': 'Pastèque', 'brand_label': ('Sultana', 'Malika')[number % 2], 'package_type': 'Palox',
            'box_count': boxes, 'gross_weight': weight + 45 * boxes, 'arrival_weight': weight if status == 'Déchargé' else None,
        })
        self.attach('shipment', shipment_id, *('PACKING_LIST', 'PHYTO', 'CMR_DECHARGE')[:3 if status == 'Déchargé' else 1])
        self.repo.save_carrier_debt(shipment_id, {
            'currency_code': 'EUR', 'transport_cost': pick.randrange(5200, 6100, 50), 'transfer_fee': 0, 'closed_flag': number <= 14,
            'advance_amount': 2000, 'advance_fee1': 15, 'advance_date1': day.isoformat(), 'advance_note1': 'Départ',
            'advance_amount2': 1500 if number <= 20 else 0, 'advance_fee2': 15 if number <= 20 else 0,
            'advance_date2': (day + timedelta(days=6)).isoformat() if number <= 20 else '',
        })
        if number > 24:
            return None

        customs_id = self.repo.save_customs({
            'company_name': company, 'client_name': customer, 'supplier_name': BROKER, 'currency_code': 'EUR', 'trailer_no': trailer,
            'invoice_no': f'TD-{400 + number}', 'invoice_date': (day + timedelta(days=5)).isoformat(), 'amount': pick.randrange(380000, 520000, 25) / 100,
        })
        self.attach('customs_clearance', customs_id, 'FACTURE_DOUANE')
        if number > 22:
            return None

        price = pick.randrange(70, 96) / 100
        liquidation_id = self.repo.save_liquidation({
            'company_name': company, 'currency_code': 'EUR', 'shipment_id': shipment_id,
            'sale_mode': 'Consignation' if consignment else 'Directe', 'doc_date': (day + timedelta(days=12)).isoformat(),
            'client_name': final_client if consignment else customer, 'partner_name': customer if consignment else '',
            'partner_ref': f'LQ-{300 + number}' if consignment else '', 'commercial_discount_rate': 0,
            'commission_rate': 8 if consignment else 0,
            'sale_lines': [{
                'description': 'Vente', 'boxes': boxes, 'gross_weight': weight + 45 * boxes, 'net_weight': weight,
                'unit_price': price, 'amount': round(weight * price, 2),
            }],
        })
        self.attach('partner_liquidation', liquidation_id, 'PDF_PARTENAIRE')
        if consignment:
            self.partner_money(number, liquidation_id, customer, final_client, round(weight * price, 2), day + timedelta(days=20))
        if number > 20:
            return None

        payload = self.repo.liquidation_invoice_payload(liquidation_id)
        buyer = payload['client_name'] or payload['partner_name']
        invoice_id = self.repo.save_invoice({
            'company_name': company, 'client_name': buyer, 'currency_code': 'EUR', 'shipment_id': shipment_id, 'liquidation_id': liquidation_id,
            'invoice_no': f'{"SDA" if number % 3 == 0 else "ADE"}-N°{number:02}-2026', 'date': (day + timedelta(days=13)).isoformat(),
            'items': [self.repo.liquidation_invoice_line(payload)],
        })
        self.attach('invoice', invoice_id, 'FACTURE_PDF')
        return {'id': invoice_id, 'day': day + timedelta(days=25), 'company_name': company, 'client_name': buyer,
                'due': self.repo.db.get_invoice_due(invoice_id)}

    def payments(self, invoices: list[dict]) -> None:
        """Paid in full, paid together by one transfer, paid in part, not paid; and one transfer without an invoice."""
        def pay(first: dict, amount: float, **details) -> None:
            payment_id = self.repo.save_payment({
                'company_name': first['company_name'], 'client_name': first['client_name'], 'currency_code': 'EUR', 'method_label': 'Virement',
                'date': first['day'].isoformat(), 'amount': round(amount, 2), 'transfer_fee': 12.5, 'bank_ref': f'VIR-{first["id"]:04}', **details,
            })
            self.attach('payment', payment_id, 'RECU_VIREMENT')

        for invoice in invoices[:10]:
            pay(invoice, invoice['due'], payment_kind='INVOICE', invoice_id=invoice['id'])
        group = [invoice for invoice in invoices[10:16] if invoice['company_name'] == invoices[10]['company_name']]
        group = [invoice for invoice in group if invoice['client_name'] == group[0]['client_name']]
        pay(group[0], sum(invoice['due'] for invoice in group), payment_kind='ADVANCE',
            invoice_allocations=[{'invoice_id': invoice['id'], 'amount': invoice['due']} for invoice in group])
        pay(invoices[16], 8000, payment_kind='INVOICE', invoice_id=invoices[16]['id'])
        pay(invoices[17], 10000, payment_kind='UNASSIGNED', notes='Avance reçue avant la facture')


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    folder = Path(sys.argv[1]).resolve()
    if (folder / 'Oudex').exists():
        print(f'{folder} already holds an Oudex folder: choose another one.')
        return 1
    (folder / 'Oudex').mkdir(parents=True)
    os.environ['OUDEX_DATA'] = str(folder)   # before importing the program, which looks for its data there
    sys.path.insert(0, str(ROOT))
    from app.db import DB
    from app.qt_ui.services.repositories import Repository

    db = DB(str(folder / 'Oudex' / 'trade_manager.db'))
    try:
        demo = Demo(Repository(db), folder)
        demo.build()
        demo.paper.unlink()
        counts = {table: db.val(f'SELECT COUNT(*) FROM {table}') for table in ('shipments', 'customs_clearances', 'partner_liquidations', 'invoices', 'payments')}
    finally:
        db.close()
    print(f'Demo database in {folder}: ' + ', '.join(f'{count} {table}' for table, count in counts.items()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
