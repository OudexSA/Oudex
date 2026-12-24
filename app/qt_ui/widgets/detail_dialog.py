from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QScrollArea, QVBoxLayout, QWidget

from ..i18n import mixed_text, tr, tr_text
from ..services.repositories import money
from .cards import DetailCard


# Internal values, or repetitions of another line.
SKIP_FIELDS = {'created_at', 'updated_at', 'active', 'alloc_invoice_nos', 'closed_flag', 'manual_review_count', 'tva_add_amount'}
TRANSLATED_FIELDS = {'status', 'status_label', 'statut', 'invoice_status', 'payment_status', 'type', 'payment_kind', 'client_status'}
FIELD_LABELS = {
    'date': 'col_date',
    'shipment_date': 'col_date',
    'invoice_date': 'col_invoice_date',
    'name': 'col_name',
    'value': 'col_value',
    'type': 'col_type',
    'phone': 'col_phone',
    'driver_phone': 'col_phone',
    'email': 'col_email',
    'address': 'lbl_address',
    'city': 'lbl_city',
    'country': 'col_country',
    'nif': 'col_nif',
    'rc': 'col_rc',
    'bank_name': 'col_bank',
    'rib': 'lbl_rib',
    'swift': 'col_swift',
    'invoice_template': 'col_template',
    'remorque': 'lbl_trailer',
    'total_ht': 'col_total_ht',
    'total_ttc': 'col_total_ttc',
    'tva_auto_amount': 'col_tva_auto',
    'category': 'lbl_category',
    'paid_amount': 'lbl_amount_paid',
    'payer': 'col_payer',
    'shipment_client': 'detail_shipment_client',
    'transfer_fee': 'col_transfer_fee_send',
    'received_bank': 'col_received_bank',
    'allocated_amount': 'detail_allocated',
    'unallocated_amount': 'detail_unallocated',
    'allocation_summary': 'detail_allocations',
    'liquidation_covered_amount': 'metric_liquidation_covered_transfers',
    'non_liquidation_amount': 'metric_non_liquidation_transfers',
    'payment_covered': 'metric_liquidation_covered_transfers',
    'customs_amount': 'col_customs_short',
    'customs_note': 'detail_customs_note',
    'collection_target_amount': 'detail_collection_target',
    'liquidation_invoice_gap': 'detail_invoice_gap',
    'advance_allocated': 'detail_advance_allocated',
    'advance_detail': 'detail_advance_detail',
    'payment_detail': 'detail_payment_detail',
    'invoice_status': 'col_invoice_status',
    'payment_status': 'col_payment_status',
    'manual_review_reasons': 'detail_review_reasons',
    'advance_amount': 'ops_advance1',
    'advance_amount2': 'ops_advance2',
    'extra_payments': 'ops_extra_payments',
    'paid_total': 'col_total_paid',
    'id': 'detail_identifiant',
    'export_no': 'detail_export',
    'invoice_no': 'detail_invoice',
    'partner_ref': 'detail_partner_ref',
    'doc_date': 'detail_doc_date',
    'company': 'col_company',
    'company_name': 'col_company',
    'client': 'lbl_client',
    'client_name': 'lbl_client',
    'partner': 'lbl_partner',
    'partner_name': 'lbl_partner',
    'sale_mode': 'lbl_sale_mode',
    'truck_no': 'lbl_truck',
    'trailer_no': 'lbl_trailer',
    'trailer': 'lbl_trailer',
    'plomb': 'lbl_seal',
    'commodity': 'lbl_merch_type',
    'package_type': 'lbl_packaging',
    'box_count': 'lbl_packages',
    'gross_weight': 'lbl_gross_weight',
    'arrival_weight': 'col_net_weight',
    'unit_price': 'lbl_unit_price',
    'currency': 'lbl_currency',
    'currency_code': 'lbl_currency',
    'status': 'lbl_status',
    'status_label': 'lbl_status',
    'notes': 'lbl_notes',
    'payment_kind': 'detail_payment_type',
    'method': 'detail_method',
    'bank_ref': 'lbl_bank_ref',
    'amount': 'col_amount',
    'gross_sales': 'lbl_base_sale',
    'commission_amount': 'col_commission',
    'other_manual_fees': 'lbl_other_manual_fees',
    'other_fees': 'detail_other_fees_total',
    'tva_amount': 'lbl_tva_info',
    'net_amount': 'col_net_invoice',
    'transfers_total': 'col_transfers',
    'transfer_due': 'col_transfer_due',
    'net_liquidation': 'col_net_invoice',
    'invoice_total': 'col_invoice_total',
    'paid': 'col_paid',
    'due': 'col_remaining',
    'driver_name': 'detail_driver',
    'transporter': 'detail_transporter',
    'supplier': 'detail_supplier',
    'transport_cost': 'col_transport_cost',
    'advances_total': 'col_advances',
    'route_fee_total': 'col_route_fees',
    'transfer_fee_total': 'col_transfer_fees',
    'reste': 'col_remaining',
    'statut': 'lbl_status',
    'items': 'detail_items',
    'allocations': 'detail_allocations',
    'linked_from_shipment': 'detail_linked_from_shipment',
    'days': 'pv_days',
    'client_paid': 'pv_client_paid',
    'client_due': 'pv_client_due',
    'client_back': 'pv_client_back',
    'gap': 'pv_gap',
    'customs_client': 'pv_customs_client',
    'customs_partner': 'pv_customs_partner',
    'client_status': 'pv_client_status',
    'money_in': 'pv_money_in',
    'money_out': 'pv_money_out',
    'movement': 'pv_operation',
    'trailers': 'pv_trailers',
    'to_liquidate': 'pv_to_liquidate',
    'net_weight': 'col_net_weight',
    'avg_price': 'pv_avg_price',
    'deductions': 'pv_deductions',
    'advance_left': 'pv_advance_left',
    'balance': 'pv_balance',
}


class RecordDetailDialog(QDialog):
    def __init__(self, title: str, record: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 640)

        root = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        root.addWidget(scroll, 1)

        content = QWidget()
        scroll.setWidget(content)
        lay = QVBoxLayout(content)
        lay.setContentsMargins(12, 12, 12, 12)

        card = DetailCard(tr('dlg_record_details'))
        rows = []
        for key, value in record.items():
            k = str(key)
            if k in SKIP_FIELDS or k.startswith('_') or k.endswith('_id'):
                continue
            label = tr(FIELD_LABELS[k]) if k in FIELD_LABELS else k.replace('_', ' ').capitalize()
            text = '' if value is None else money(value) if isinstance(value, float) else str(value)
            if k == 'linked_from_shipment':
                text = tr('value_yes') if value else tr('value_no')
            elif k in TRANSLATED_FIELDS:
                text = tr_text(text)
            rows.append((label, mixed_text(text)))
        card.set_rows(rows)
        lay.addWidget(card)
        lay.addStretch(1)

        btns = QDialogButtonBox(QDialogButtonBox.Close)
        close_btn = btns.button(QDialogButtonBox.Close)
        if close_btn is not None:
            close_btn.setText(tr('btn_close'))
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        root.addWidget(btns)
