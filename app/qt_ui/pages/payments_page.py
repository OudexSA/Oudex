from __future__ import annotations

from datetime import date
from functools import partial

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..compat import show_info, show_warning
from ..dialogs.common import combo, date_edit, date_value
from ..dialogs.payment_form_dialog import PaymentFormDialog
from ..i18n import tr
from ..services.repositories import money, money_totals
from .data_page import DataPage


class PaymentAccountingReportDialog(QDialog):
    def __init__(self, repository, defaults: dict | None = None, parent=None):
        super().__init__(parent)
        defaults = defaults or {}
        self.repository = repository
        self.setWindowTitle(tr('rep_title'))
        self.resize(560, 260)
        try:
            from ..theme import build_stylesheet
            self.setStyleSheet(build_stylesheet())
        except Exception:
            pass

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        intro = QLabel(tr('rep_intro'))
        intro.setWordWrap(True)
        root.addWidget(intro)

        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        root.addLayout(form)

        self.company_combo = combo([tr('all_feminine'), *self.repository.company_names()])
        self.client_combo = combo(list(dict.fromkeys([tr('all_plural'), *self.repository.client_names(), *self.repository.partner_names()])))
        self.company_combo.setMinimumWidth(220)
        self.client_combo.setMinimumWidth(220)

        default_company = str(defaults.get('company') or '').strip()
        default_client = str(defaults.get('client') or '').strip()
        if default_company:
            idx = self.company_combo.findText(default_company)
            if idx >= 0:
                self.company_combo.setCurrentIndex(idx)
        if default_client:
            idx = self.client_combo.findText(default_client)
            if idx >= 0:
                self.client_combo.setCurrentIndex(idx)

        form.addRow(tr('lbl_company'), self.company_combo)
        form.addRow(tr('lbl_client'), self.client_combo)

        period_host = QWidget()
        period_row = QHBoxLayout(period_host)
        period_row.setContentsMargins(0, 0, 0, 0)
        period_row.setSpacing(8)
        self.all_periods = QCheckBox(tr('rep_all_periods'))
        self.all_periods.setChecked(bool(defaults.get('all_periods', True)))
        period_row.addWidget(self.all_periods)
        period_row.addStretch(1)
        form.addRow(tr('rep_period'), period_host)

        dates_host = QWidget()
        dates_row = QHBoxLayout(dates_host)
        dates_row.setContentsMargins(0, 0, 0, 0)
        dates_row.setSpacing(8)
        self.start_date = date_edit(str(defaults.get('date_from') or ''))
        self.end_date = date_edit(str(defaults.get('date_to') or ''))
        dates_row.addWidget(QLabel(tr('rep_from')))
        dates_row.addWidget(self.start_date)
        dates_row.addWidget(QLabel(tr('rep_to')))
        dates_row.addWidget(self.end_date)
        form.addRow(tr('rep_dates'), dates_host)

        note = QLabel(tr('rep_note'))
        note.setWordWrap(True)
        note.setObjectName('Muted')
        root.addWidget(note)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText(tr('btn_export'))
        self.buttons.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self.all_periods.toggled.connect(self._toggle_dates)
        self._toggle_dates(self.all_periods.isChecked())

    def _toggle_dates(self, checked: bool) -> None:
        self.start_date.setEnabled(not checked)
        self.end_date.setEnabled(not checked)

    def params(self) -> dict:
        all_periods = self.all_periods.isChecked()
        date_from = '' if all_periods else date_value(self.start_date)
        date_to = '' if all_periods else date_value(self.end_date)
        return {
            'company': self.company_combo.currentText().strip(),
            'client': self.client_combo.currentText().strip(),
            'date_from': date_from,
            'date_to': date_to,
            'all_periods': all_periods,
        }


class PaymentsPage(DataPage):
    page_title = 'Paiements clients'
    page_title_key = 'page_payments_title'
    page_description = 'Paiements facture, acomptes et justificatifs de virement.'
    page_description_key = 'page_payments_desc'
    repository_search = True
    attachment_entity_type = 'payment'
    search_placeholder = 'Rechercher par facture, client ou note...'
    search_placeholder_key = 'page_payments_search'
    columns = [
        {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 110},
        {'key': 'payment_kind', 'title': 'Type', 'title_key': 'lbl_kind', 'width': 205},
        {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 185},
        {'key': 'payer', 'title': 'Payeur', 'title_key': 'col_payer', 'width': 250},
        {'key': 'shipment_client', 'title': 'Client', 'title_key': 'col_client', 'width': 190},
        {'key': 'invoice_no', 'title': 'Facture', 'title_key': 'col_invoice', 'width': 170},
        {'key': 'trailer_no', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 150},
        {'key': 'amount', 'title': 'Montant transfert', 'title_key': 'col_transfer_amount', 'align': 'right', 'format': money, 'width': 130},
        {'key': 'transfer_fee', 'title': 'Frais envoi', 'title_key': 'col_transfer_fee_send', 'align': 'right', 'format': money, 'width': 110},
        {'key': 'received_bank', 'title': 'Reçu banque', 'title_key': 'col_received_bank', 'align': 'right', 'format': money, 'width': 130},
        {'key': 'bank_ref', 'title': 'Réf. bancaire', 'title_key': 'lbl_bank_ref', 'width': 150},
        {'key': 'notes', 'title': 'Note', 'title_key': 'lbl_notes', 'least': 140, 'stretch': True},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        bank_ref_index = next((idx for idx, col in enumerate(self.columns) if col.get('key') == 'bank_ref'), -1)
        if bank_ref_index >= 0:
            self.table.setColumnHidden(bank_ref_index, True)
        self.company_combo = self.add_combo_filter('Société', 'company', self.repository.company_options(), label_key='filter_company')
        self.payer_combo = self.add_combo_filter('Payeur', 'payer', self.party_items, label_key='filter_payer')
        self.client_combo = self.add_combo_filter('Client', 'shipment_client', self.repository.client_options, label_key='filter_client')
        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        self.add_action_button('Réparer acompte groupé', self.repair_grouped_advance, text_key='btn_repair_advance')
        self.add_action_button('Rapport compta', self.export_accounting_report, text_key='btn_accounting_report')
        self.finalize_action_bar()
        self.refresh()

    def summary_metrics(self, records):
        return [
            (tr('metric_total_transfers', 'Total virements'), money_totals(records, 'amount')),
            (tr('metric_liquidation_covered_transfers', 'Affecté liquidations'), money_totals(records, 'liquidation_covered_amount')),
            (tr('metric_non_liquidation_transfers', 'Hors liquidations'), money_totals(records, 'non_liquidation_amount')),
            (tr('metric_bank_fees', 'Frais bancaires'), money_totals(records, 'transfer_fee')),
            (tr('metric_received_bank', 'Reçu banque'), money_totals(records, 'received_bank')),
        ]

    def excel_records(self) -> list[dict]:
        return sorted(
            self.visible_records(),
            key=lambda row: (
                str(row.get('company') or '').casefold(),
                str(row.get('payer') or row.get('client') or '').casefold(),
                str(row.get('date') or ''),
                int(row.get('id') or 0),
            ),
        )

    def export_accounting_report(self):
        from app.exporters import export_payments_accounting_report

        defaults = {
            'company': self.current_filter_value('company', tr('all_feminine')),
            'client': self.current_filter_value('payer', tr('all_plural')),
            'all_periods': True,
        }
        dlg = PaymentAccountingReportDialog(self.repository, defaults=defaults, parent=self)
        accepted = dlg.exec() == QDialog.Accepted
        params = dlg.params()
        dlg.deleteLater()
        if not accepted:
            return
        search = self.search_edit.text().strip() if hasattr(self.search_edit, 'text') else ''
        rows = self.repository.payment_records(
            search=search,
            company=params['company'],
            payer=params['client'],
            date_from=params['date_from'],
            date_to=params['date_to'],
        )
        if not rows:
            show_warning(self, tr('btn_accounting_report'), tr('rep_no_rows'))
            return

        scope_bits = []
        company = params['company']
        client = params['client']
        if company and company != tr('all_feminine'):
            scope_bits.append(f'Société: {company}')
        if client and client != tr('all_plural'):
            scope_bits.append(f'Client: {client}')
        if params['date_from'] and params['date_to']:
            scope_bits.append(f"Période: {params['date_from']} → {params['date_to']}")
        elif params['date_from']:
            scope_bits.append(f"À partir du {params['date_from']}")
        elif params['date_to']:
            scope_bits.append(f"Jusqu'au {params['date_to']}")
        else:
            scope_bits.append('Période générale')
        if search:
            scope_bits.append(f'Recherche: {search}')
        scope = ' | '.join(scope_bits)

        date_bits = []
        if params['date_from']:
            date_bits.append(params['date_from'])
        if params['date_to']:
            date_bits.append(params['date_to'])
        if not date_bits:
            date_bits.append(date.today().isoformat())
        suggested = self.suggest_export_filename(
            'Rapport comptable paiements',
            extra_parts=[
                '' if company == tr('all_feminine') else company,
                '' if client == tr('all_plural') else client,
                ' '.join(date_bits),
            ],
        )
        self._save_excel(tr('btn_accounting_report'), suggested, partial(export_payments_accounting_report, rows, metadata={
            'title': 'Rapport comptable des virements clients',
            'subtitle': "Montant reçu banque = montant transfert - frais d'envoi. Le transfert brut reste la base de lettrage client.",
            'scope': scope,
            'date_from': params['date_from'],
            'date_to': params['date_to'],
        }))

    def reload_records(self) -> None:
        self.apply_records(self.repository.payment_records(
            search=self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
            company=self.current_filter_value('company', tr('all_feminine')),
            payer=self.current_filter_value('payer', tr('all_plural')),
            shipment_client=self.current_filter_value('shipment_client', tr('all_plural')),
        ))

    def _selected_id(self) -> int | None:
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def create_record(self):
        dlg = PaymentFormDialog(self.repository, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, tr('nav_payments'), tr('msg_saved'))

    def edit_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_payment'))
            return
        dlg = PaymentFormDialog(self.repository, rid, self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, tr('nav_payments'), tr('msg_saved'))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_payment'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_confirm_delete_payment')) != QMessageBox.Yes:
            return
        if not self._try_delete(self.repository.deactivate_payment, rid):
            return
        self.refresh(); show_info(self, tr('nav_payments'), tr('msg_record_disabled'))

    def repair_grouped_advance(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_payment'))
            return
        try:
            preview = self.repository.preview_grouped_invoice_payment_repair(rid)
        except Exception as exc:
            show_warning(self, tr('btn_repair_advance'), str(exc))
            return

        target_lines = '\n'.join(
            f"- {item['invoice_no']} : {money(item['total_ttc'])}"
            for item in preview.get('targets', [])
        )
        message = tr(
            'repair_confirm',
            source=preview.get('source_invoice_no'),
            count=preview.get('payment_count'),
            total=money(preview.get('source_total')),
            targets=target_lines,
        )
        if QMessageBox.question(self, tr('btn_repair_advance'), message) != QMessageBox.Yes:
            return
        try:
            result = self.repository.repair_grouped_invoice_payment(rid)
        except Exception as exc:
            show_warning(self, tr('btn_repair_advance'), str(exc))
            return
        self.refresh()
        show_info(self, tr('btn_repair_advance'), tr(
            'repair_done',
            count=result.get('payment_count'),
            source=result.get('source_invoice_no'),
            targets=', '.join(result.get('targets', [])),
        ))
