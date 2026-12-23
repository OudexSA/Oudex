from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .common import FormDialog, OptionalDateEdit, check, combo, line, money_spin, date_edit, date_value, select_text
from ..i18n import tr


class ExpenseFormDialog(FormDialog):
    def __init__(self, repository, record_id: int | None = None, parent=None):
        super().__init__(tr('dlg_expense'), parent, (760, 640))
        self.repository = repository
        self.record_id = record_id
        self.mode = 'edit' if record_id else 'add'
        self.company = combo(repository.company_names())
        self.category = combo(repository.expense_category_labels())
        self.supplier = combo(repository.supplier_names())
        self.date = date_edit()
        self.amount = money_spin(2, 0, 0)
        self.paid_amount = money_spin(2, 0, 0)
        self.currency = combo(repository.currency_codes())
        self.method = combo([''] + repository.payment_method_labels())
        self.bank_ref = line()
        self.notes = QPlainTextEdit(); self.notes.setMinimumHeight(120)
        self.form.addRow(tr('lbl_company'), self.company)
        self.form.addRow(tr('filter_kind'), self.category)
        self.form.addRow(tr('filter_supplier'), self.supplier)
        self.form.addRow(tr('lbl_date'), self.date)
        self.form.addRow(tr('col_amount'), self.amount)
        self.form.addRow(tr('ops_amount_paid'), self.paid_amount)
        self.form.addRow(tr('lbl_currency'), self.currency)
        self.form.addRow(tr('col_method'), self.method)
        self.form.addRow(tr('ops_bank_ref'), self.bank_ref)
        self.form.addRow(tr('lbl_notes'), self.notes)
        if record_id:
            rec = repository.expense_record_by_id(record_id)
            if rec:
                select_text(self.company, rec.get('company_name'))
                select_text(self.category, rec.get('category_label'))
                select_text(self.supplier, rec.get('supplier_name'))
                dt = QDate.fromString(rec.get('date', ''), 'yyyy-MM-dd')
                if dt.isValid():
                    self.date.setDate(dt)
                self.amount.setValue(float(rec.get('amount') or 0))
                self.paid_amount.setValue(float(rec.get('paid_amount') or 0))
                select_text(self.currency, rec.get('currency_code'))
                select_text(self.method, rec.get('method_label'))
                self.bank_ref.setText(rec.get('bank_ref', ''))
                self.notes.setPlainText(rec.get('notes', '') or '')

    def accept(self):
        try:
            self.saved_id = self.repository.save_expense({
                'company_name': self.company.currentText(),
                'category_label': self.category.currentText(),
                'supplier_name': self.supplier.currentText(),
                'date': date_value(self.date),
                'amount': self.amount.value(),
                'paid_amount': self.paid_amount.value(),
                'currency_code': self.currency.currentText(),
                'method_label': self.method.currentText(),
                'bank_ref': self.bank_ref.text(),
                'notes': self.notes.toPlainText(),
            }, self.mode, self.record_id)
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        super().accept()


class CustomsFormDialog(FormDialog):
    def __init__(self, repository, record_id: int | None = None, parent=None):
        super().__init__(tr('dlg_customs'), parent, (760, 680))
        self.repository = repository
        self.record_id = record_id
        self.mode = 'edit' if record_id else 'add'
        self.company = combo(repository.company_names())
        self.client = combo(repository.client_names() + repository.partner_names())
        self.trailer = combo([''])
        self.supplier = combo(repository.supplier_names())
        self.invoice_no = line()
        self.invoice_date = date_edit()
        self.amount = money_spin(2, 0, 0)
        self._tva_auto_amount = 0.0
        self.currency = combo(repository.currency_codes())
        self.notes = QPlainTextEdit(); self.notes.setMinimumHeight(120)
        self._loading_trailer_value = ''
        self._syncing_trailers = False
        for lbl, w in [
            (tr('lbl_company'), self.company), (tr('lbl_client'), self.client), (tr('lbl_trailer'), self.trailer), (tr('filter_supplier'), self.supplier),
            (tr('ops_invoice_no'), self.invoice_no), (tr('ops_invoice_date'), self.invoice_date), (tr('col_amount'), self.amount), (tr('lbl_currency'), self.currency),
        ]:
            self.form.addRow(lbl, w)
        self.form.addRow(tr('lbl_notes'), self.notes)

        self.company.currentTextChanged.connect(self._populate_trailers)
        self.client.currentTextChanged.connect(self._populate_trailers)

        if record_id:
            rec = repository.customs_record_by_id(record_id)
            if rec:
                self._loading_trailer_value = (rec.get('trailer_no', '') or '').strip()
                select_text(self.company, rec.get('company_name'))
                select_text(self.client, rec.get('client_name'))
                select_text(self.supplier, rec.get('supplier_name'))
                self.invoice_no.setText(rec.get('invoice_no', ''))
                dt = QDate.fromString(rec.get('invoice_date', ''), 'yyyy-MM-dd')
                if dt.isValid():
                    self.invoice_date.setDate(dt)
                self.amount.setValue(float(rec.get('amount') or 0))
                self._tva_auto_amount = float(rec.get('tva_auto_amount') or 0)
                select_text(self.currency, rec.get('currency_code'))
                self.notes.setPlainText(rec.get('notes', '') or '')
        self._populate_trailers()
        if self._loading_trailer_value:
            self.trailer.setCurrentText(self._loading_trailer_value)

    def _populate_trailers(self, *_args):
        if self._syncing_trailers:
            return
        current = (self.trailer.currentText() or self._loading_trailer_value or '').strip()
        items = self.repository.available_customs_trailers(
            self.company.currentText(),
            self.client.currentText(),
            current,
        )
        self._syncing_trailers = True
        self.trailer.blockSignals(True)
        self.trailer.clear()
        self.trailer.addItem('')
        for value in items:
            self.trailer.addItem(value)
        target = current if current else ''
        idx = self.trailer.findText(target)
        self.trailer.setCurrentIndex(max(0, idx))
        self.trailer.blockSignals(False)
        self._syncing_trailers = False

    def accept(self):
        try:
            self.saved_id = self.repository.save_customs({
                'company_name': self.company.currentText(),
                'client_name': self.client.currentText(),
                'trailer_no': self.trailer.currentText(),
                'supplier_name': self.supplier.currentText(),
                'invoice_no': self.invoice_no.text(),
                'invoice_date': date_value(self.invoice_date),
                'amount': self.amount.value(),
                'tva_auto_amount': self._tva_auto_amount,
                'currency_code': self.currency.currentText(),
                'notes': self.notes.toPlainText(),
            }, self.mode, self.record_id)
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        super().accept()


class CarrierDebtFormDialog(FormDialog):
    def __init__(self, repository, shipment_id: int, parent=None):
        super().__init__(tr('ops_carrier_debt'), parent, (920, 820))
        self.repository = repository
        self.shipment_id = shipment_id
        self.rec = repository.carrier_debt_record_by_shipment(shipment_id) or {}
        self.transport_cost = money_spin(2, float(self.rec.get('transport_cost') or 0), 0)
        self.currency = combo(repository.currency_codes())
        select_text(self.currency, self.rec.get('currency'))
        self.transfer_fee = money_spin(2, float(self.rec.get('transfer_fee') or 0), 0)
        self.advance1 = money_spin(2, float(self.rec.get('advance_amount') or 0), 0)
        self.advance2 = money_spin(2, float(self.rec.get('advance_amount2') or 0), 0)
        self.advance_fee1 = money_spin(2, float(self.rec.get('advance_fee1') or 0), 0)
        self.advance_date1 = OptionalDateEdit(self.rec.get('advance_date1'))
        self.advance_note1 = line(self.rec.get('advance_note1', ''))
        self.advance_fee2 = money_spin(2, float(self.rec.get('advance_fee2') or 0), 0)
        self.advance_date2 = OptionalDateEdit(self.rec.get('advance_date2'))
        self.advance_note2 = line(self.rec.get('advance_note2', ''))
        # A new advance is dated today by default. An older one saved without a
        # date stays without one until the user gives it.
        for amount, date in ((self.advance1, self.advance_date1), (self.advance2, self.advance_date2)):
            if not amount.value():
                amount.valueChanged.connect(lambda value, date=date: self._propose_today(value, date))
        self.closed_flag = check(tr('ops_close_debt'), bool(self.rec.get('closed_flag')))
        for lbl, w in [
            (tr('ops_transport_cost'), self.transport_cost), (tr('lbl_currency'), self.currency), (tr('ops_transfer_fee_base'), self.transfer_fee),
            (tr('ops_advance1'), self.advance1), (tr('ops_advance_fee1'), self.advance_fee1), (tr('ops_advance_date1'), self.advance_date1), (tr('ops_advance_note1'), self.advance_note1),
            (tr('ops_advance2'), self.advance2), (tr('ops_advance_fee2'), self.advance_fee2), (tr('ops_advance_date2'), self.advance_date2), (tr('ops_advance_note2'), self.advance_note2),
        ]:
            self.form.addRow(lbl, w)
        self.form.addRow('', self.closed_flag)

        host = QWidget(); lay = QVBoxLayout(host); lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel(tr('ops_extra_payments')))
        self.extra = QTableWidget(0, 4)
        self.extra.setHorizontalHeaderLabels([tr('col_amount'), tr('col_transfer_fees'), tr('lbl_date'), tr('lbl_notes')])
        self.extra.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.extra)
        self.btn_add_payment = QPushButton(tr('btn_add_line'))
        self.btn_add_payment.clicked.connect(lambda: self._add_extra_row({}))
        self.btn_delete_payment = QPushButton(tr('btn_delete_line'))
        self.btn_delete_payment.clicked.connect(self._delete_extra_row)
        buttons = QHBoxLayout()
        buttons.addWidget(self.btn_add_payment)
        buttons.addWidget(self.btn_delete_payment)
        buttons.addStretch(1)
        lay.addLayout(buttons)
        self.form.addRow(host)
        for r in self.rec.get('extra_payment_rows') or [{}]:
            self._add_extra_row(r)

    @staticmethod
    def _propose_today(value: float, date: OptionalDateEdit) -> None:
        if value and date.is_empty():
            date.setDate(QDate.currentDate())

    def _add_extra_row(self, data: dict):
        row = self.extra.rowCount()
        self.extra.insertRow(row)
        vals = [
            str(data.get('amount', '0') or '0'),
            str(data.get('transfer_fee', '0') or '0'),
            data.get('pay_date', '') or '',
            data.get('note', '') or '',
        ]
        for col, val in enumerate(vals):
            self.extra.setItem(row, col, QTableWidgetItem(val))

    def _delete_extra_row(self):
        row = self.extra.currentRow()
        if row >= 0:
            self.extra.removeRow(row)

    @staticmethod
    def _advance_date(amount, fee, note, date) -> str:
        """A date alone is not an advance."""
        return date_value(date) if amount.value() or fee.value() or note.text().strip() else ''

    def accept(self):
        extra = []
        for row in range(self.extra.rowCount()):
            extra.append({
                'amount': self.extra.item(row, 0).text() if self.extra.item(row, 0) else '0',
                'transfer_fee': self.extra.item(row, 1).text() if self.extra.item(row, 1) else '0',
                'pay_date': self.extra.item(row, 2).text() if self.extra.item(row, 2) else '',
                'note': self.extra.item(row, 3).text() if self.extra.item(row, 3) else '',
            })
        try:
            self.repository.save_carrier_debt(self.shipment_id, {
                'transport_cost': self.transport_cost.value(),
                'currency_code': self.currency.currentText(),
                'transfer_fee': self.transfer_fee.value(),
                'advance_amount': self.advance1.value(),
                'advance_amount2': self.advance2.value(),
                'advance_fee1': self.advance_fee1.value(),
                'advance_date1': self._advance_date(self.advance1, self.advance_fee1, self.advance_note1, self.advance_date1),
                'advance_note1': self.advance_note1.text(),
                'advance_fee2': self.advance_fee2.value(),
                'advance_date2': self._advance_date(self.advance2, self.advance_fee2, self.advance_note2, self.advance_date2),
                'advance_note2': self.advance_note2.text(),
                'closed_flag': self.closed_flag.isChecked(),
                'extra_payments': extra,
            })
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        super().accept()
