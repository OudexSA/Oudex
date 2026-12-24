from __future__ import annotations

from functools import partial

from PySide6.QtWidgets import QMessageBox

from app.liquidation_pdf import generate_liquidation_pdf
from app.logger import log_exception

from ..compat import show_error, show_info, show_warning, wait_cursor
from ..dialogs.liquidation_form_dialog import LiquidationFormDialog
from ..i18n import tr
from ..services.repositories import money, money_totals
from .data_page import DataPage


class LiquidationsPage(DataPage):
    page_title = 'Liquidations partenaire'
    page_title_key = 'page_liquidations_title'
    page_description = 'R\u00e9sultats partenaire, virements re\u00e7us et lien vers la facture client.'
    page_description_key = 'page_liquidations_desc'
    repository_search = True
    attachment_entity_type = 'partner_liquidation'
    search_placeholder = 'Rechercher par partenaire, client, remorque, r\u00e9f\u00e9rence ou facture...'
    search_placeholder_key = 'page_liquidations_search'
    columns = [
        {'key': 'doc_date', 'title': 'Date de r\u00e9ception', 'title_key': 'col_liquidation_receive_date', 'width': 138},
        {'key': 'company', 'title': 'Soci\u00e9t\u00e9', 'title_key': 'col_company', 'width': 165},
        {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'width': 158},
        {'key': 'trailer_no', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 112},
        {'key': 'invoice_no', 'title': 'Facture li\u00e9e', 'title_key': 'col_linked_invoice', 'width': 168},
        {'key': 'invoice_status', 'title': 'Statut facture', 'title_key': 'col_invoice_status', 'width': 125},
        {'key': 'payment_status', 'title': 'Statut paiement', 'title_key': 'col_payment_status', 'width': 116},
        {'key': 'gross_sales', 'title': 'Mnt liquidation', 'title_key': 'col_liq_amount', 'align': 'right', 'format': money, 'width': 116},
        {'key': 'customs_amount', 'title': 'Douane', 'title_key': 'col_customs_short', 'align': 'right', 'format': money, 'width': 104},
        {'key': 'commission_amount', 'title': 'Commission', 'title_key': 'col_commission', 'align': 'right', 'format': money, 'width': 96},
        {'key': 'net_amount', 'title': 'Net \u00e0 facturer', 'title_key': 'col_net_invoice', 'align': 'right', 'format': money, 'width': 104},
        {'key': 'transfers_total', 'title': 'Montant pay\u00e9', 'title_key': 'col_total_paid', 'align': 'right', 'format': money, 'width': 112},
        {'key': 'transfer_due', 'title': 'Reste \u00e0 encaisser', 'title_key': 'col_remaining_to_collect', 'align': 'right', 'format': money, 'width': 116},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.company_combo = self.add_combo_filter('Soci\u00e9t\u00e9', 'company', repository.company_options(), label_key='filter_company')
        self.client_combo = self.add_combo_filter('Client', 'client', self.party_items, label_key='filter_client')
        self.partner_combo = self.add_combo_filter('Partenaire', 'partner', lambda: [tr('all_plural'), *self.repository.partner_names()], label_key='filter_partner')
        payment_items = [('all', 'Tous', 'all_plural'), ('paid', 'Pay\u00e9es', 'liq_payment_paid'), ('unpaid', 'Non pay\u00e9es', 'liq_payment_unpaid')]
        self.payment_status_combo = self.add_combo_filter('Paiement', 'payment_status', payment_items, label_key='filter_payment_status')
        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        self.add_action_button('PDF', self.export_pdf, text_key='btn_pdf')
        self.add_action_button('Situation', self.export_situation_excel, text_key='btn_liquidations_situation_export')
        self.add_action_button('Détail liquidation', self.export_liquidation_detail_excel, text_key='btn_liquidation_detail_excel')
        self.finalize_action_bar()
        self.refresh()

    def summary_metrics(self, records):
        return [
            (tr('metric_liq_total'), money_totals(records, 'gross_sales')),
            (tr('metric_total_customs'), money_totals(records, 'customs_amount')),
            (tr('col_commission'), money_totals(records, 'commission_amount')),
            (tr('col_net_invoice'), money_totals(records, 'net_amount')),
        ]

    def reload_records(self):
        self.apply_records(
            self.repository.liquidation_records(
                search=self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
                company=self.current_filter_value('company', tr('all_feminine')),
                client=self.current_filter_value('client', tr('all_plural')),
                partner=self.current_filter_value('partner', tr('all_plural')),
                payment_status=self.current_filter_value('payment_status', tr('all_plural')),
            )
        )

    def _selected_id(self):
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def create_record(self):
        dlg = LiquidationFormDialog(self.repository, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            show_info(self, tr('dlg_new_liquidation'), tr('msg_saved'))

    def edit_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_liquidation'))
            return
        dlg = LiquidationFormDialog(self.repository, rid, self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            show_info(self, tr('dlg_new_liquidation'), tr('msg_saved'))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_liquidation'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_confirm_delete_liquidation')) != QMessageBox.Yes:
            return
        if not self._try_delete(self.repository.deactivate_liquidation, rid):
            return
        self.refresh()
        show_info(self, tr('dlg_new_liquidation'), tr('msg_record_disabled'))

    def export_pdf(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_liquidation'))
            return
        default_name = self._clean_export_filename_part(self.selected_record().get('partner_ref')) or f'liquidation_{rid}'
        title = tr('msg_export_liquidation')
        path = self._ask_export_file(title, f'{default_name}.pdf', 'PDF (*.pdf)')
        if not path:
            return
        try:
            with wait_cursor():
                path = generate_liquidation_pdf(self.repository, rid, path)
        except Exception as exc:
            log_exception('Liquidation PDF failed', exc)
            show_error(self, title, tr('msg_export_failed', error=exc))
        else:
            show_info(self, title, tr('msg_file_created', path=path))

    def _liquidation_export_rows(self):
        summary_rows = []
        detail_rows = []
        for visible in self.visible_records():
            rid = int(visible.get('id') or 0)
            if rid <= 0:
                continue
            record = self.repository.liquidation_record_by_id(rid)
            if not record:
                continue
            liquidation_amount = float(record.get('montant_liquidation', record.get('base_sale') or 0) or 0)
            commission_amount = float(record.get('commission_amount') or 0)
            customs_amount = float(record.get('customs_amount') or 0)
            net_amount = float(record.get('net_amount') or 0)
            rapprochement_amount = float(record.get('other_manual_fee_amount', record.get('other_manual_fees') or 0) or 0)
            common = {
                'liquidation_id': rid,
                'currency': record.get('currency_code') or '',
                'doc_date': record.get('doc_date') or '',
                'company': record.get('company_name') or '',
                'sale_mode': record.get('shipment_sale_mode') or '',
                'client': record.get('client_name') or '',
                'trailer_no': record.get('trailer_no') or '',
                'export_no': record.get('export_no') or '',
                'liquidation_amount': liquidation_amount,
                'commission_amount': commission_amount,
                'customs_amount': customs_amount,
                'net_amount': net_amount,
                'rapprochement_amount': rapprochement_amount,
            }
            summary_rows.append(common)
            discount_amount = float(record.get('commercial_discount_amount') or 0)
            manual_fees = float(record.get('manual_fee_amount', record.get('manual_fees') or 0) or 0)
            tva_amount = float(record.get('tva_amount') or 0)
            sale_lines = list(record.get('sale_lines') or [])
            if not sale_lines:
                sale_lines = [{}]
            for line in sale_lines:
                raw_type = str(line.get('line_type') or '').strip().upper()
                detail_rows.append({
                    **common,
                    'line_type': 'Déduction avant commission' if raw_type in {'DEDUCTION', 'CREDIT', 'AVOIR'} else 'Vente',
                    'final_client': line.get('final_client_name') or '',
                    'description': line.get('description') or '',
                    'boxes': int(line.get('boxes') or 0) if line.get('boxes') not in (None, '') else 0,
                    'gross_weight': float(line.get('gross_weight') or 0),
                    'net_weight': float(line.get('net_weight') or 0),
                    'unit_price': float(line.get('unit_price') or 0),
                    'line_amount': float(line.get('amount') or 0),
                    'discount_amount': discount_amount,
                    'manual_fees': manual_fees,
                    'tva_amount': tva_amount,
                })
        return summary_rows, detail_rows

    def export_situation_excel(self):
        from app.exporters import export_liquidations_situation_report

        title, rows = tr('btn_liquidations_situation_export'), self.visible_records()
        if not rows:
            show_warning(self, title, tr('summary_rows', count=0))
            return

        def write(path: str) -> str:
            company, client = self.current_filter_value('company', tr('all_feminine')), self.current_filter_value('client', tr('all_plural'))
            payments = self.repository.payment_records(company=company, client=client)
            return export_liquidations_situation_report(rows, path, metadata={
                'title': tr('liq_situation_title'),
                'subtitle': tr('liq_situation_subtitle'),
                'company': company,
                'client': client,
                'partner': self.current_filter_value('partner', tr('all_plural')),
                'payment_status': self.current_filter_label('payment_status', tr('all_plural')),
                'search': self.search_edit.text(),
                'payment_total_amount': sum(float(row['amount'] or 0) for row in payments),
                'payment_liquidation_covered_amount': sum(float(row['liquidation_covered_amount'] or 0) for row in payments),
                'payment_non_liquidation_amount': sum(float(row['non_liquidation_amount'] or 0) for row in payments),
                'payment_rows': payments,
                'non_liquidation_payments': [row for row in payments if float(row['non_liquidation_amount'] or 0) > 0.009],
            })

        self._save_excel(title, self.suggest_export_filename('Situation liquidations'), write)

    def export_liquidation_detail_excel(self):
        from app.exporters import export_liquidation_detail_report

        summary_rows, detail_rows = self._liquidation_export_rows()
        if not summary_rows:
            show_warning(self, tr('msg_export_liquidation_detail'), tr('summary_rows', count=0))
            return
        metadata = {
            'title': 'Détail liquidation',
            'subtitle': 'Synthèse des liquidations visibles après filtre.',
            'detail_title': 'Détail des lignes de liquidation',
            'detail_subtitle': 'Chaque ligne reprend aussi les montants calculés de la liquidation.',
            'summary_sheet': 'Synthèse',
            'detail_sheet': 'Détail',
            'company': self.current_filter_value('company', tr('all_feminine')),
            'client': self.current_filter_value('client', tr('all_plural')),
            'partner': self.current_filter_value('partner', tr('all_plural')),
            'payment_status': self.current_filter_label('payment_status', tr('all_plural')),
            'search': self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
        }
        write = partial(export_liquidation_detail_report, summary_rows, detail_rows, metadata=metadata)
        self._save_excel(tr('msg_export_liquidation_detail'), self.suggest_export_filename('Détail liquidation'), write)
