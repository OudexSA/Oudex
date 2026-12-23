"""Business rules of shipments, liquidations, invoices, payments and customs."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from support import DatabaseTestCase

from app.db import DB
from app.qt_ui.services.repositories import Repository


class DeletionTests(DatabaseTestCase):
    def test_deleted_invoice_stays_deleted_when_the_shipment_is_saved(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()

        self.repo.deactivate_invoice(invoice_id)
        self.repo.save_shipment(self.shipment_payload(notes='corrigée'), mode='edit', shipment_id=shipment_id)
        self.repo.save_customs(self.customs_payload(trailer_no='R-1001', amount=100))

        self.assertEqual(0, self.invoice_row(invoice_id)['active'])
        self.assertIsNone(self.db.val("SELECT invoice_id FROM partner_liquidations WHERE id=?", (liquidation_id,)))

    def test_invoice_deleted_by_an_older_version_is_not_revived(self) -> None:
        shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        # Older versions left the links in place.
        self.db.exec("UPDATE invoices SET active=0 WHERE id=?", (invoice_id,))

        self.repo.save_shipment(self.shipment_payload(notes='corrigée'), mode='edit', shipment_id=shipment_id)

        self.assertEqual(0, self.invoice_row(invoice_id)['active'])
        self.assertEqual(1, len(self.repo.available_liquidations_for_invoice(shipment_id=shipment_id)))
        self.assertEqual(0, self.repo.shipment_records()[0]['invoice_count'])
        row = self.repo.liquidation_records()[0]
        self.assertEqual('', row['invoice_no'])
        self.assertEqual(0, row['invoice_total'])

    def test_deleting_an_invoice_releases_its_liquidation(self) -> None:
        shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.assertEqual([], self.repo.liquidation_options_for_invoice(shipment_id=shipment_id))

        self.repo.deactivate_invoice(invoice_id)

        self.assertEqual(1, len(self.repo.liquidation_options_for_invoice(shipment_id=shipment_id)))

    def test_paid_invoice_cannot_be_deleted(self) -> None:
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        payment_id = self.repo.save_payment(self.payment_payload(400, invoice_id))

        with self.assertRaisesRegex(ValueError, 'paiements'):
            self.repo.deactivate_invoice(invoice_id)
        self.assertEqual(1, self.invoice_row(invoice_id)['active'])

        self.repo.deactivate_payment(payment_id)
        self.repo.deactivate_invoice(invoice_id)
        self.assertEqual(0, self.invoice_row(invoice_id)['active'])

    def test_invoiced_liquidation_cannot_be_deleted(self) -> None:
        _shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()

        with self.assertRaisesRegex(ValueError, 'F-001'):
            self.repo.deactivate_liquidation(liquidation_id)

        self.repo.deactivate_invoice(invoice_id)
        self.repo.deactivate_liquidation(liquidation_id)
        self.assertEqual([], self.repo.liquidation_records())

    def test_money_received_on_a_shipment_follows_its_next_liquidation(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        first = self.repo.save_liquidation(self.liquidation_payload(shipment_id))
        self.repo.save_payment(self.payment_payload(
            300, payment_kind='ADVANCE', shipment_allocations=[{'shipment_id': shipment_id, 'amount': 300}],
        ))
        self.assertEqual(300, self.repo.liquidation_records()[0]['transfers_total'])

        self.repo.deactivate_liquidation(first)
        self.repo.save_liquidation(self.liquidation_payload(shipment_id))

        row = self.repo.liquidation_records()[0]
        self.assertEqual((300, 700), (row['transfers_total'], row['transfer_due']))

    def test_shipment_in_use_cannot_be_deleted(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()

        with self.assertRaisesRegex(ValueError, 'liquidations : 1, factures : 1'):
            self.repo.deactivate_shipment(shipment_id)

        self.repo.deactivate_invoice(invoice_id)
        self.repo.deactivate_liquidation(liquidation_id)
        self.repo.deactivate_shipment(shipment_id)
        self.assertEqual([], self.repo.shipment_records())

    def test_number_of_a_deleted_shipment_can_be_used_again(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload(partner_ref='REF-1'))
        self.repo.deactivate_shipment(shipment_id)

        self.repo.save_shipment(self.shipment_payload(partner_ref='REF-1'))

        self.assertEqual(['001/2026'], [row['export_no'] for row in self.repo.shipment_records()])

    def test_deleting_customs_removes_its_supplier_invoice(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        customs_id = self.repo.save_customs(self.customs_payload(amount=120))
        self.assertEqual(1, len(self.repo.supplier_invoice_records()))

        self.repo.deactivate_customs(customs_id)

        self.assertEqual([], self.repo.supplier_invoice_records())

    def test_settled_supplier_invoice_survives_the_customs_deletion(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        customs_id = self.repo.save_customs(self.customs_payload(amount=120))
        supplier_invoice_id = self.repo.supplier_invoice_records()[0]['id']
        self.repo.save_supplier_payment({'supplier_invoice_id': supplier_invoice_id, 'amount': 50, 'currency_code': 'EUR'})

        self.repo.deactivate_customs(customs_id)

        self.assertEqual([supplier_invoice_id], [row['id'] for row in self.repo.supplier_invoice_records()])

    def test_deleting_customs_updates_liquidation_and_invoice(self) -> None:
        shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        customs_id = self.repo.save_customs(self.customs_payload(amount=120))
        self.assertEqual(880, self.repo.liquidation_records()[0]['net_amount'])
        self.assertEqual(880, self.invoice_row(invoice_id)['total_ttc'])

        self.repo.deactivate_customs(customs_id)

        self.assertEqual(1000, self.repo.liquidation_records()[0]['net_amount'])
        self.assertEqual(1000, self.invoice_row(invoice_id)['total_ttc'])

    def test_a_deleted_record_cannot_be_saved_from_a_stale_window(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()
        payment_id = self.repo.save_payment(self.payment_payload(100, invoice_id))
        self.repo.deactivate_payment(payment_id)
        self.repo.deactivate_invoice(invoice_id)
        self.repo.deactivate_liquidation(liquidation_id)

        with self.assertRaisesRegex(ValueError, 'supprimé'):
            self.repo.save_payment(self.payment_payload(100, invoice_id), 'edit', payment_id)
        with self.assertRaisesRegex(ValueError, 'supprimé'):
            self.repo.save_invoice(self.invoice_payload(shipment_id), 'edit', invoice_id)
        with self.assertRaisesRegex(ValueError, 'supprimé'):
            self.repo.save_liquidation(self.liquidation_payload(shipment_id), 'edit', liquidation_id)


class PaymentTests(DatabaseTestCase):
    def test_status_follows_the_invoice_total(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.save_payment(self.payment_payload(1000, invoice_id))
        self.assertEqual('Payée', self.invoice_row(invoice_id)['status'])

        self.repo.save_invoice(
            self.invoice_payload(shipment_id, liquidation_id, 1500, status_label='Payée'), 'edit', invoice_id)
        self.assertEqual('Partielle', self.invoice_row(invoice_id)['status'])

        self.repo.save_invoice(
            self.invoice_payload(shipment_id, liquidation_id, 1000, status_label='Partielle'), 'edit', invoice_id)
        self.assertEqual('Payée', self.invoice_row(invoice_id)['status'])

    def test_status_follows_a_total_changed_by_customs(self) -> None:
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        customs_id = self.repo.save_customs(self.customs_payload(amount=200))
        self.repo.save_payment(self.payment_payload(800, invoice_id))
        self.assertEqual('Payée', self.invoice_row(invoice_id)['status'])

        self.repo.deactivate_customs(customs_id)

        self.assertEqual({'active': 1, 'total_ttc': 1000, 'status': 'Partielle'}, self.invoice_row(invoice_id))

    def test_status_chosen_by_hand_is_kept_without_any_payment(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.save_invoice(
            self.invoice_payload(shipment_id, liquidation_id, status_label='Payée'), 'edit', invoice_id)

        self.repo.save_shipment(self.shipment_payload(notes='x'), mode='edit', shipment_id=shipment_id)

        self.assertEqual('Payée', self.invoice_row(invoice_id)['status'])

    def test_tolerance_needs_a_real_payment(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        small = self.repo.save_invoice(self.invoice_payload(shipment_id, amount=2.5))
        self.assertEqual('Non Payée', self.invoice_row(small)['status'])

        usual = self.repo.save_invoice(self.invoice_payload(shipment_id, amount=1000, invoice_no='F-002'))
        self.repo.save_payment(self.payment_payload(997.5, usual))
        self.assertEqual('Payée', self.invoice_row(usual)['status'])

    def test_payment_in_another_currency_is_refused(self) -> None:
        shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        attempts = (
            self.payment_payload(1000, invoice_id, currency_code='MRU'),
            self.payment_payload(1000, currency_code='MRU', payment_kind='ADVANCE',
                                 invoice_allocations=[{'invoice_id': invoice_id, 'amount': 1000}]),
            self.payment_payload(1000, currency_code='MRU', payment_kind='ADVANCE',
                                 shipment_allocations=[{'shipment_id': shipment_id, 'amount': 1000}]),
        )
        for payload in attempts:
            with self.subTest(kind=payload.get('payment_kind', 'INVOICE')), self.assertRaisesRegex(ValueError, 'devise'):
                self.repo.save_payment(payload)
        self.assertEqual([], self.repo.payment_records())
        self.assertEqual('Non Payée', self.invoice_row(invoice_id)['status'])

    def test_currency_of_a_paid_invoice_is_frozen(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        invoice_id = self.repo.save_invoice(self.invoice_payload(shipment_id))
        self.repo.save_payment(self.payment_payload(100, invoice_id))

        with self.assertRaisesRegex(ValueError, 'devise'):
            self.repo.save_invoice(self.invoice_payload(shipment_id, currency_code='MRU'), 'edit', invoice_id)

    def test_overpayment_is_refused(self) -> None:
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        with self.assertRaisesRegex(ValueError, 'reste dû'):
            self.repo.save_payment(self.payment_payload(1000.5, invoice_id))

    def test_kind_of_a_full_payment_can_be_changed(self) -> None:
        _shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        payment_id = self.repo.save_payment(self.payment_payload(1000, invoice_id))

        self.repo.save_payment(self.payment_payload(
            1000, payment_kind='ADVANCE', invoice_allocations=[{'invoice_id': invoice_id, 'amount': 1000}],
        ), 'edit', payment_id)
        self.assertEqual(0, self.db.get_invoice_due(invoice_id))
        self.repo.save_payment(self.payment_payload(1000, invoice_id), 'edit', payment_id)

        self.assertEqual(0, self.db.get_invoice_due(invoice_id))
        self.assertEqual('Payée', self.invoice_row(invoice_id)['status'])

    def test_advance_shared_between_invoices_leaves_the_rest_visible(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        first = self.repo.save_invoice(self.invoice_payload(shipment_id, amount=1000))
        second = self.repo.save_invoice(self.invoice_payload(shipment_id, amount=500, invoice_no='F-002'))

        self.repo.save_payment(self.payment_payload(900, payment_kind='ADVANCE', invoice_allocations=[
            {'invoice_id': first, 'amount': 700}, {'invoice_id': second, 'amount': 200},
        ]))

        self.assertEqual((300, 300), (self.db.get_invoice_due(first), self.db.get_invoice_due(second)))
        self.assertEqual('Partielle', self.invoice_row(first)['status'])

    def test_supplier_settlement_uses_the_currency_of_the_invoice(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        self.repo.save_customs(self.customs_payload(amount=120))
        invoice_id = self.repo.supplier_invoice_records()[0]['id']

        with self.assertRaisesRegex(ValueError, 'devise'):
            self.repo.save_supplier_payment({'supplier_invoice_id': invoice_id, 'amount': 50, 'currency_code': 'MRU'})
        with self.assertRaisesRegex(ValueError, 'reste dû'):
            self.repo.save_supplier_payment({'supplier_invoice_id': invoice_id, 'amount': 121, 'currency_code': 'EUR'})


class LiquidationTests(DatabaseTestCase):
    def test_net_amount_formula(self) -> None:
        self.repo.save_shipment(self.shipment_payload(sale_mode='Consignation'))
        self.repo.save_customs(self.customs_payload(amount=50))
        shipment_id = self.repo.shipment_records()[0]['id']
        self.repo.save_liquidation(self.liquidation_payload(
            shipment_id, 1000, sale_mode='Consignation', partner_name='Partenaire Sud',
            commercial_discount_rate=10, commission_rate=3, manual_fees=20, tva_amount=15, other_manual_fees=5,
        ))

        row = self.repo.liquidation_records()[0]
        # 1000 - 100 - 20 + 15 = 895 ; commission 26.85 ; 895 - 26.85 - 50 + 5
        self.assertEqual((895, 26.85, 50, 823.15), (
            row['gross_sales'], row['commission_amount'], row['customs_amount'], row['net_amount']))

    def test_zero_discount_is_preserved(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(shipment_id, commercial_discount_rate=0))
        self.assertEqual(0, self.repo.liquidation_record_by_id(liquidation_id)['commercial_discount_rate'])
        self.assertEqual(1000, self.repo.liquidation_records()[0]['net_amount'])

    def test_vente_line_is_mandatory(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        for lines in ([], [{'line_type': 'DEDUCTION', 'description': 'Avoir', 'amount': 10}]):
            with self.subTest(lines=lines), self.assertRaisesRegex(ValueError, 'Vente'):
                self.repo.save_liquidation(self.liquidation_payload(shipment_id, sale_lines=lines))
        self.assertEqual([], self.repo.liquidation_records())

    def test_link_to_the_invoice_is_kept_when_the_payload_omits_it(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()

        self.repo.save_liquidation(self.liquidation_payload(shipment_id, 1200), 'edit', liquidation_id)

        self.assertEqual(invoice_id, self.repo.liquidation_record_by_id(liquidation_id)['invoice_id'])
        self.assertEqual(1200, self.invoice_row(invoice_id)['total_ttc'])

    def test_invoice_follows_a_liquidation_moved_to_another_shipment(self) -> None:
        _shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()
        other = self.repo.save_shipment(self.shipment_payload(export_no='002/2026', trailer_no='R-2002'))

        self.repo.save_liquidation(self.liquidation_payload(other), 'edit', liquidation_id)

        invoice = self.repo.invoice_record_by_id(invoice_id)
        self.assertEqual((other, [other]), (invoice['shipment_id'], invoice['linked_shipment_ids']))

    def test_customs_is_never_split_between_liquidations(self) -> None:
        for name in ('Final A', 'Final B'):
            self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES(?,1,0,'client')", (name,))
        shipment_id = self.repo.save_shipment(self.shipment_payload(
            dest_kind='PARTNER', dest_name='Partenaire Sud', sale_mode='Consignation', box_count=100,
            multi_final_clients_enabled=True, final_client_names=['Final A', 'Final B'],
        ))
        self.repo.save_customs(self.customs_payload(client_name='Partenaire Sud', amount=80))
        common = {'sale_mode': 'Consignation', 'partner_name': 'Partenaire Sud'}
        for name, boxes in (('Final A', 60), ('Final B', 40)):
            self.repo.save_liquidation(self.liquidation_payload(
                shipment_id, client_name=name, **common,
                sale_lines=[{'description': 'Vente', 'boxes': boxes, 'amount': 500}],
            ))

        self.assertEqual([80, 80], [row['customs_amount'] for row in self.repo.liquidation_records()])
        with self.assertRaisesRegex(ValueError, "n'est pas autorisé"):
            self.repo.save_liquidation(self.liquidation_payload(
                shipment_id, client_name='Client Nord', **common,
                sale_lines=[{'description': 'Vente', 'boxes': 1, 'amount': 5}],
            ))

    def test_undefined_sale_mode_is_offered_for_consignation(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload(sale_mode='Non défini'))
        offered = self.repo.available_liquidation_trailers(
            company_name='Atlas Export', client_name='Client Nord', partner_name='Partenaire Sud', sale_mode='Consignation')
        self.assertEqual([shipment_id], [item['shipment_id'] for item in offered])


class ShipmentTests(DatabaseTestCase):
    def destination(self, shipment_id: int) -> tuple:
        return tuple(self.db.one("SELECT client_id, partner_id FROM shipments WHERE id=?", (shipment_id,)))

    def edit(self, shipment_id: int, **changes) -> None:
        self.repo.save_shipment(self.shipment_payload(**changes), mode='edit', shipment_id=shipment_id)

    def test_destination_is_client_or_partner(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        self.assertEqual((self.client_id, None), self.destination(shipment_id))

        self.edit(shipment_id, dest_kind='PARTNER', dest_name='Partenaire Sud')
        self.assertEqual((None, self.partner_id), self.destination(shipment_id))

        record = self.repo.shipment_record_by_id(shipment_id)
        self.assertEqual(('PARTNER', 'Partenaire Sud'), (record['dest_kind'], record['dest_name']))

    def test_unknown_destination_is_refused_instead_of_lost(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        for kind, name in (('CLIENT', 'Partenaire Sud'), ('PARTNER', 'Client Nord'), ('CLIENT', 'Inconnu')):
            with self.subTest(kind=kind, name=name), self.assertRaisesRegex(ValueError, 'Destinataire introuvable'):
                self.edit(shipment_id, dest_kind=kind, dest_name=name)
        self.assertEqual((self.client_id, None), self.destination(shipment_id))

    def test_direct_client_repeated_as_partner_is_left_untouched(self) -> None:
        """Rows written by older versions: partner_id = client_id for a plain client."""
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        self.db.exec("UPDATE shipments SET partner_id=client_id WHERE id=?", (shipment_id,))
        record = self.repo.shipment_record_by_id(shipment_id)
        self.assertEqual(('CLIENT', 'Client Nord'), (record['dest_kind'], record['dest_name']))

        self.edit(shipment_id, dest_kind=record['dest_kind'], dest_name=record['dest_name'], notes='x')

        self.assertEqual((self.client_id, self.client_id), self.destination(shipment_id))

    def test_restart_does_not_turn_a_client_into_a_partner(self) -> None:
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        path = self.db.path
        self.db.close()
        self.db = DB(path)
        self.repo = Repository(self.db)
        self.assertEqual((self.client_id, None), self.destination(shipment_id))

    def test_archived_values_are_kept_when_editing(self) -> None:
        brand_id = self.repo.save_reference_config('brands', 'Marque Démo')
        shipment_id = self.repo.save_shipment(self.shipment_payload(brand_label='Marque Démo', status_label='Chargé'))
        self.repo.deactivate_reference_config('brands', brand_id)
        self.db.exec("UPDATE shipment_statuses SET active=0 WHERE label='Chargé'")
        self.repo.deactivate_company(self.company_id)
        self.repo.deactivate_partner('clients', self.client_id)

        self.edit(shipment_id, brand_label='Marque Démo', status_label='Chargé', notes='x')

        record = self.repo.shipment_record_by_id(shipment_id)
        self.assertEqual(('Atlas Export', 'Client Nord', 'Marque Démo', 'Chargé'), (
            record['company_name'], record['dest_name'], record['brand_label'], record['status_label']))

    def test_duplicates_are_explained(self) -> None:
        self.repo.save_shipment(self.shipment_payload(plomb='P1', partner_ref='REF-1'))
        with self.assertRaisesRegex(ValueError, "numéro d'expédition"):
            self.repo.save_shipment(self.shipment_payload(trailer_no='R-2'))
        with self.assertRaisesRegex(ValueError, 'même plomb'):
            self.repo.save_shipment(self.shipment_payload(export_no='002/2026', plomb='P1'))
        with self.assertRaisesRegex(ValueError, 'référence partenaire'):
            self.repo.save_shipment(self.shipment_payload(export_no='002/2026', trailer_no='R-2', partner_ref='REF-1'))

    def test_reception_updates_weight_status_and_invoice(self) -> None:
        shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        self.repo.receive_shipment(shipment_id, '950,5')
        record = self.repo.shipment_record_by_id(shipment_id)
        self.assertEqual((950.5, 'Reçu par le partenaire'), (record['arrival_weight'], record['status_label']))
        self.assertEqual(950.5, self.repo.invoice_record_by_id(invoice_id)['items'][0]['qty'])


class CustomsTests(DatabaseTestCase):
    def test_correcting_a_note_does_not_move_the_cost(self) -> None:
        first = self.repo.save_shipment(self.shipment_payload(date='2026-01-05'))
        customs_id = self.repo.save_customs(self.customs_payload(invoice_date='2026-01-15'))
        # Entered later, but closer to the customs date.
        self.repo.save_shipment(self.shipment_payload(export_no='002/2026', date='2026-01-12'))

        self.repo.save_customs(self.customs_payload(invoice_date='2026-01-15', notes='corrigée'), 'edit', customs_id)

        self.assertEqual(first, self.repo.customs_record_by_id(customs_id)['shipment_id'])

    def test_changing_the_trailer_moves_the_cost(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        other = self.repo.save_shipment(self.shipment_payload(export_no='002/2026', trailer_no='R-2002'))
        customs_id = self.repo.save_customs(self.customs_payload())

        self.repo.save_customs(self.customs_payload(trailer_no='R-2002'), 'edit', customs_id)

        self.assertEqual(other, self.repo.customs_record_by_id(customs_id)['shipment_id'])


class ReferenceTests(DatabaseTestCase):
    def test_deleted_value_can_be_added_again(self) -> None:
        for kind in ('brands', 'cities', 'merchandise_types', 'currencies', 'units', 'payment_methods'):
            with self.subTest(kind=kind):
                record_id = self.repo.save_reference_config(kind, 'ZZ Démo')
                with self.assertRaisesRegex(ValueError, 'existe déjà'):
                    self.repo.save_reference_config(kind, 'ZZ Démo')
                self.repo.deactivate_reference_config(kind, record_id)

                self.assertEqual(record_id, self.repo.save_reference_config(kind, 'ZZ Démo'))
                self.assertIn('ZZ Démo', [row['value'] for row in self.repo.reference_config_records(kind)])

    def test_renaming_to_a_deleted_value_is_explained(self) -> None:
        deleted = self.repo.save_reference_config('brands', 'Ancienne')
        self.repo.deactivate_reference_config('brands', deleted)
        other = self.repo.save_reference_config('brands', 'Autre')
        with self.assertRaisesRegex(ValueError, 'supprimées'):
            self.repo.save_reference_config('brands', 'Ancienne', other)
        self.repo.save_reference_config('brands', 'Autre 2', other)

    def test_two_records_cannot_share_a_name(self) -> None:
        with self.assertRaisesRegex(ValueError, 'déjà utilisé'):
            self.repo.save_partner('clients', {'name': ' client nord '})
        with self.assertRaisesRegex(ValueError, 'déjà utilisé'):
            self.repo.save_partner('suppliers', {'name': 'Transit Demo'})
        self.repo.save_partner('clients', {'name': 'Client Nord', 'city': 'Lyon'}, 'edit', self.client_id)
        self.assertEqual('Lyon', self.repo.partner_record_by_id('clients', self.client_id)['city'])

    def test_deleted_transporter_can_be_added_again(self) -> None:
        transporter_id = self.repo.save_partner('transporters', {'name': 'Trans Démo'})
        self.repo.deactivate_partner('transporters', transporter_id)
        self.assertEqual(transporter_id, self.repo.save_partner('transporters', {'name': 'Trans Démo', 'phone': '1'}))
        self.assertIn('Trans Démo', self.repo.transporter_names())

    def test_archived_company_and_supplier_are_kept_when_editing(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        customs_id = self.repo.save_customs(self.customs_payload())
        category = self.repo.expense_category_labels()[0]
        expense = {'company_name': 'Atlas Export', 'supplier_name': 'Transit Demo', 'category_label': category,
                   'currency_code': 'EUR', 'amount': 10}
        expense_id = self.repo.save_expense(expense)
        self.repo.deactivate_company(self.company_id)
        self.repo.deactivate_partner('suppliers', self.supplier_id)

        self.repo.save_customs(self.customs_payload(amount=130), 'edit', customs_id)
        self.repo.save_expense({**expense, 'amount': 12}, 'edit', expense_id)

        for record in (self.repo.customs_record_by_id(customs_id), self.repo.expense_record_by_id(expense_id)):
            self.assertEqual((self.company_id, self.supplier_id), (record['company_id'], record['supplier_id']))
        with self.assertRaises(ValueError):
            self.repo.save_expense(expense)


class AtomicityTests(DatabaseTestCase):
    def snapshot(self) -> list[str]:
        return [line for line in self.db.conn.iterdump() if 'sqlite_sequence' not in line]

    def failing_exec(self, marker: str):
        original = self.db.exec

        def run(sql, params=()):
            if marker in sql:
                raise RuntimeError('panne simulée')
            return original(sql, params)

        return patch.object(self.db, 'exec', side_effect=run)

    def test_an_interrupted_save_leaves_nothing_behind(self) -> None:
        shipment_id, liquidation_id, invoice_id = self.make_invoiced_shipment()
        before = self.snapshot()
        other = {'export_no': '002/2026', 'trailer_no': 'R-2002'}
        cases = (
            ('shipment', 'SET unit_price', lambda: self.repo.save_shipment(self.shipment_payload(**other))),
            ('invoice', 'INTO invoice_shipment_links', lambda: self.repo.save_invoice(
                self.invoice_payload(shipment_id, amount=10, invoice_no='F-002'))),
            ('liquidation', 'INTO partner_liquidation_sale_lines', lambda: self.repo.save_liquidation(
                self.liquidation_payload(shipment_id, 1200), 'edit', liquidation_id)),
            ('payment', 'UPDATE invoices SET status_id', lambda: self.repo.save_payment(
                self.payment_payload(100, invoice_id))),
            ('advance', 'INTO client_payment_allocations', lambda: self.repo.save_payment(self.payment_payload(
                100, payment_kind='ADVANCE', invoice_allocations=[{'invoice_id': invoice_id, 'amount': 100}]))),
            ('customs', 'INTO customs_clearances', lambda: self.repo.save_customs(self.customs_payload())),
            ('carrier', 'INTO carrier_payments', lambda: self.repo.save_carrier_debt(
                shipment_id, {'transport_cost': 500, 'currency_code': 'EUR', 'extra_payments': [{'amount': 5}]})),
        )
        for name, marker, action in cases:
            with self.subTest(name), self.failing_exec(marker), self.assertRaisesRegex(RuntimeError, 'panne'):
                action()
            self.assertEqual(before, self.snapshot(), name)

    def test_a_failing_recalculation_does_not_cancel_the_save(self) -> None:
        shipment_id, _liquidation_id, invoice_id = self.make_invoiced_shipment()
        with patch.object(self.repo, 'sync_invoice_from_liquidation', side_effect=RuntimeError('panne')):
            self.repo.save_shipment(self.shipment_payload(notes='gardée'), mode='edit', shipment_id=shipment_id)
        self.assertEqual('gardée', self.repo.shipment_record_by_id(shipment_id)['notes'])
        self.assertEqual(1, self.invoice_row(invoice_id)['active'])


if __name__ == '__main__':
    unittest.main()
