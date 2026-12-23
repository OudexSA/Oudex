"""Run the whole workflow, from the shipment to the carrier, on a copy of a database.

    python validate_qt_migration.py                    a new, empty database
    python validate_qt_migration.py trade_manager.db   a copy of this database, which is only read

It shows that a database made by an earlier version opens, migrates and still gives the right amounts.
"""
from __future__ import annotations

import argparse
import atexit
import logging
import os
import shutil
import sqlite3
import tempfile
import time

# The program keeps attachments and settings in the profile of the user: use a temporary one.
WORK_FOLDER = tempfile.mkdtemp(prefix='oudex_validate_')
os.environ['OUDEX_DATA'] = WORK_FOLDER

from app.db import DB, today_ymd  # noqa: E402
from app.qt_ui.services.repositories import Repository  # noqa: E402


def _pick_or_create(repo: Repository, kind: str, options: list[str], name: str, **payload) -> str:
    if options:
        return options[0]
    data = {'name': name, **payload}
    repo.save_partner(kind, data)
    if kind == 'clients':
        return (repo.partner_names() if payload.get('is_partner') else repo.client_names())[0]
    if kind == 'suppliers':
        return repo.supplier_names()[0]
    return repo.transporter_names()[0]


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _round2(v) -> float:
    return round(float(v or 0), 2)


def _find_by_id(rows, key, value):
    for row in rows:
        try:
            if int(row.get(key) or 0) == int(value):
                return row
        except Exception:
            continue
    return None


def run_regression(repo: Repository) -> None:
    if not repo.company_names():
        repo.save_company({'name': 'QT SOCIETE AUTO'})
    company = repo.company_names()[0]
    client = _pick_or_create(repo, 'clients', repo.client_names(), 'QT CLIENT AUTO', company_name=company, is_partner=False)
    partner = _pick_or_create(repo, 'clients', repo.partner_names(), 'QT PARTNER AUTO', company_name=company, is_partner=True)
    supplier = _pick_or_create(repo, 'suppliers', repo.supplier_names(), 'QT SUPPLIER AUTO', company_name=company, category_label='Divers')
    transporter = _pick_or_create(repo, 'transporters', repo.transporter_names(), 'QT TRANSPORT AUTO', company_name=company)

    currencies = repo.currency_codes()
    currency = 'EUR' if 'EUR' in currencies else currencies[0]
    payment_method = repo.payment_method_labels()[0]
    shipment_status = repo.shipment_status_labels()[0]
    invoice_status_labels = repo.invoice_status_labels()
    invoice_status = next((label for label in invoice_status_labels if str(label).casefold() in {'non payee', 'non payée'}), invoice_status_labels[0])
    brand = repo.brand_labels()[0] if repo.brand_labels() else ''
    expense_category = repo.expense_category_labels()[0]

    stamp = str(int(time.time() * 1000))[-8:]
    today = today_ymd()

    # 1) Shipment + reception
    shipment_id = repo.save_shipment({
        'company_name': company,
        'export_no': f'QTEXP-{stamp}',
        'dest_kind': 'CLIENT',
        'dest_name': client,
        'sale_mode': 'Consignation',
        'date': today,
        'transporter_name': transporter,
        'truck_no': f'TRK-{stamp[-4:]}',
        'trailer_no': f'REM-{stamp[-4:]}',
        'plomb': f'PLB-{stamp[-4:]}',
        'commodity': 'Marchandise test Qt',
        'package_type': 'BOX',
        'gross_weight': 1000,
        'box_count': 100,
        'status_label': shipment_status,
        'brand_label': brand,
        'currency_code': currency,
        'unit_price': 4.5,
    })
    repo.receive_shipment(shipment_id, 980)
    shipment = repo.shipment_record_by_id(shipment_id)
    _assert(shipment is not None, 'Shipment missing after create')
    _assert(_round2(shipment.get('arrival_weight')) == 980.0, 'Shipment reception weight not stored')

    # 2) Liquidation linked to the trailer
    liquidation_id = repo.save_liquidation({
        'company_name': company,
        'partner_name': partner,
        'client_name': client,
        'shipment_id': shipment_id,
        'partner_ref': f'LQ-{stamp}',
        'doc_date': today,
        'currency_code': currency,
        'gross_sales': 5000,
        'commission_rate': 10,
        'tva_amount': 0,
        'sale_lines': [{
            'description': 'Vente test Qt',
            'final_client_name': client,
            'boxes': 100,
            'net_weight': 980,
            'gross_weight': 1000,
            'unit_price': 5.0,
            'amount': 4900,
        }],
        'fee_lines': [{
            'category_label': expense_category,
            'description': 'Frais test Qt',
            'amount': 50,
        }],
    })
    liq = repo.liquidation_record_by_id(liquidation_id)
    _assert(liq is not None, 'Liquidation missing after create')
    _assert(_round2(liq.get('gross_sales')) == 4900.0, 'Liquidation gross sales not recalculated from sale lines')
    _assert(_round2(liq.get('manual_fees')) == 50.0, 'Liquidation manual fees mismatch')
    _assert(_round2(liq.get('commission_amount')) == 436.0, 'Liquidation commission mismatch')
    _assert(_round2(liq.get('net_amount')) == 3924.0, 'Liquidation net mismatch')
    liq_payload = repo.liquidation_invoice_payload(liquidation_id)
    _assert(liq_payload is not None, 'Liquidation invoice payload missing')
    _assert(_round2(liq_payload.get('suggested_qty')) == 980.0, 'Liquidation suggested qty mismatch')

    # 3) Invoice linked to the liquidation
    invoice_id = repo.save_invoice({
        'company_name': company,
        'client_name': client,
        'currency_code': currency,
        'status_label': invoice_status,
        'invoice_no': f'QTFAC-{stamp}',
        'date': today,
        'shipment_id': shipment_id,
        'linked_from_shipment': False,
        'vat_rate': 0,
        'discount_rate': 0,
        'is_ht': True,
        'notes': 'Facture test Qt',
        'liquidation_id': liquidation_id,
        'items': [{
            'description': 'Vente (Liquidation) - test Qt',
            'brand_label': brand,
            'unit': liq_payload.get('suggested_unit') or 'Kg',
            'qty': liq_payload.get('suggested_qty') or 980,
            'unit_price': 3924 / (liq_payload.get('suggested_qty') or 980),
            'total': 3924,
            'from_shipment': False,
            'shipment_id': shipment_id,
            'frigo': '',
            'plomb': shipment.get('plomb') or '',
            'nb_colis': 100,
            'emb': 'BOX',
            'poids_brut': 1000,
            'poids_net': 980,
            'objet': 'Test Qt',
            'variety': '',
        }],
    })
    inv = repo.invoice_record_by_id(invoice_id)
    _assert(inv is not None, 'Invoice missing after create')
    _assert(inv.get('linked_liquidation_id') == liquidation_id, 'Missing invoice/liquidation link')
    _assert(_round2(inv.get('total_ttc')) == 3924.0, 'Invoice total mismatch')

    # 4) Payments: direct invoice + advance allocated on shipment
    direct_payment_id = repo.save_payment({
        'client_name': client,
        'company_name': company,
        'currency_code': currency,
        'method_label': payment_method,
        'amount': 2000,
        'payment_kind': 'INVOICE',
        'invoice_id': invoice_id,
        'date': today,
        'notes': 'Paiement facture test Qt',
    })
    advance_payment_id = repo.save_payment({
        'client_name': client,
        'company_name': company,
        'currency_code': currency,
        'method_label': payment_method,
        'amount': 400,
        'payment_kind': 'ADVANCE',
        'date': today,
        'notes': 'Acompte test Qt',
        'invoice_allocations': [],
        'shipment_allocations': [{'shipment_id': shipment_id, 'amount': 400}],
    })
    _assert(direct_payment_id and advance_payment_id, 'Payments not created')
    debts = repo.debt_records(search=f'QTEXP-{stamp}', company=company, kind='all')
    debt_row = _find_by_id(debts, 'shipment_id', shipment_id)
    _assert(debt_row is not None, 'Client debt row missing for test shipment')
    _assert(_round2(debt_row.get('net_liquidation')) == 3924.0, 'Debt liquidation net mismatch')
    _assert(_round2(debt_row.get('paid')) == 2400.0, 'Debt paid amount mismatch')
    _assert(_round2(debt_row.get('due')) == 1524.0, 'Debt due mismatch after payments')

    # 5) Customs => supplier invoice auto-linked internally + invoice resync
    customs_id = repo.save_customs({
        'company_name': company,
        'client_name': client,
        'supplier_name': supplier,
        'trailer_no': shipment.get('trailer_no') or f'REM-{stamp[-4:]}',
        'invoice_no': f'DOUANE-{stamp}',
        'invoice_date': today,
        'amount': 150,
        'currency_code': currency,
        'tva_auto_amount': 0,
        'notes': 'Dedouanement test Qt',
    })
    customs = repo.customs_record_by_id(customs_id)
    _assert(customs is not None, 'Customs record missing after create')
    _assert(int(customs.get('supplier_invoice_id') or 0) > 0, 'Internal supplier invoice missing for customs')
    fd, custom_att_path = tempfile.mkstemp(prefix='tm_qt_customs_', suffix='.pdf')
    os.close(fd)
    try:
        with open(custom_att_path, 'wb') as handle:
            handle.write(b'%PDF-1.4\n%tm_qt_validate\n')
        repo.add_attachment_file('customs_clearance', customs_id, custom_att_path, 'GENERIC')
        customs_attachments = repo.attachment_records('customs_clearance', customs_id)
        _assert(
            any(
                str(att.get('filename') or '') == os.path.basename(custom_att_path)
                and str(att.get('doc_type') or '') == 'FACTURE_DOUANE'
                for att in customs_attachments
            ),
            'Legacy customs attachment type not normalized to FACTURE_DOUANE',
        )
    finally:
        if os.path.exists(custom_att_path):
            os.unlink(custom_att_path)
    liq_after_customs = repo.liquidation_record_by_id(liquidation_id)
    _assert(liq_after_customs is not None, 'Liquidation missing after customs')
    _assert(_round2(liq_after_customs.get('net_amount')) == 3774.0, 'Liquidation net not recomputed after customs')
    inv_after_customs = repo.invoice_record_by_id(invoice_id)
    _assert(inv_after_customs is not None, 'Invoice missing after customs')
    _assert(_round2(inv_after_customs.get('total_ttc')) == 3774.0, 'Linked invoice not synced after customs')
    debts_after_customs = repo.debt_records(search=f'QTEXP-{stamp}', company=company, kind='all')
    debt_after_customs = _find_by_id(debts_after_customs, 'shipment_id', shipment_id)
    _assert(debt_after_customs is not None, 'Debt row missing after customs')
    _assert(_round2(debt_after_customs.get('invoice_total')) == 3774.0, 'Debt invoice total not refreshed after customs')
    _assert(_round2(debt_after_customs.get('due')) == 1374.0, 'Debt due mismatch after customs')

    # 6) Expense
    expense_id = repo.save_expense({
        'company_name': company,
        'category_label': expense_category,
        'supplier_name': supplier,
        'currency_code': currency,
        'amount': 75,
        'paid_amount': 25,
        'method_label': payment_method,
        'bank_ref': f'EXP-{stamp}',
        'date': today,
        'notes': 'Depense test Qt',
    })
    expense = repo.expense_record_by_id(expense_id)
    _assert(expense is not None, 'Expense missing after create')
    _assert(_round2(expense.get('amount')) == 75.0, 'Expense amount mismatch')

    # 7) Carrier debt
    repo.save_carrier_debt(shipment_id, {
        'currency_code': currency,
        'transport_cost': 900,
        'transfer_fee': 25,
        'advance_amount': 150,
        'advance_amount2': 50,
        'advance_fee1': 10,
        'advance_date1': today,
        'advance_note1': 'Avance 1 Qt',
        'advance_fee2': 5,
        'advance_date2': today,
        'advance_note2': 'Avance 2 Qt',
        'extra_payments': [{'amount': 100, 'transfer_fee': 8, 'pay_date': today, 'note': 'Transfert Qt'}],
        'closed_flag': False,
    })
    carrier = repo.carrier_debt_record_by_shipment(shipment_id)
    _assert(carrier is not None, 'Carrier debt missing after save')
    _assert(_round2(carrier.get('transport_cost')) == 900.0, 'Carrier transport cost mismatch')
    _assert(len(carrier.get('extra_payment_rows') or []) == 1, 'Carrier extra payment detail missing')


def _copy_database(source: str, target: str) -> None:
    """Copy through SQLite, so that a database in use is copied whole, and only read."""
    reader = sqlite3.connect(f'file:{os.path.abspath(source)}?mode=ro', uri=True)
    writer = sqlite3.connect(target)
    try:
        reader.backup(writer)
    finally:
        writer.close()
        reader.close()


def _remove_work_folder() -> None:
    logging.shutdown()   # releases errors.log
    shutil.rmtree(WORK_FOLDER, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or '').splitlines()[0])
    parser.add_argument('database', nargs='?', help='database to check; without it, a new empty one')
    source = parser.parse_args().database
    atexit.register(_remove_work_folder)
    test_db = os.path.join(WORK_FOLDER, 'validate.db')
    if source:
        if not os.path.isfile(source):
            print('Base introuvable :', source)
            return 1
        _copy_database(source, test_db)
    db = DB(test_db)
    repo = Repository(db)
    try:
        print('companies:', len(repo.company_names()))
        print('clients:', len(repo.client_names()) + len(repo.partner_names()))
        print('shipments:', len(repo.shipment_records()))
        print('liquidations:', len(repo.liquidation_records()))
        print('invoices:', len(repo.invoice_records()))
        print('payments:', len(repo.payment_records()))
        print('expenses:', len(repo.expense_records()))
        print('customs:', len(repo.customs_records()))
        print('debts:', len(repo.debt_records()))
        print('carrier_debts:', len(repo.carrier_debt_records()))
        run_regression(repo)
        print('Validation SQLite/Repository/Workflow: OK')
        return 0
    finally:
        db.close()


if __name__ == '__main__':
    raise SystemExit(main())
