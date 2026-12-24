"""One movement of money of the partner: with a client, or with a company."""
from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel, QMessageBox, QPlainTextEdit

from app.client_account import CENT
from app.partner_view import COMPANY, CUSTOMS, RECEIPT, REFUND, partner_season

from ..i18n import tr
from ..services.repositories import money
from .common import FormDialog, check, combo, date_edit, date_value, line, money_spin, select_text

KINDS = (RECEIPT, REFUND, CUSTOMS, COMPANY)
# kind -> what is expected on a trailer
_EXPECTED = {RECEIPT: 'client_due', REFUND: 'client_back', CUSTOMS: 'customs_partner', COMPANY: 'due'}


class PartnerOperationDialog(FormDialog):
    """``sale`` is a trailer of the partner view: the form starts from what is left on it.

    A transfer to a company is saved as a payment of that company, so it is changed on the page of the payments.
    """

    def __init__(self, repository, kind: str = RECEIPT, record: dict | None = None, sale: dict | None = None, parent=None):
        super().__init__(tr('pv_operation'), parent, (680, 700))
        self.repository, self.record = repository, record
        start = record or sale or {}
        self.sales = [row for row in partner_season(repository).trailers if row['liquidation_id']]
        self.kinds = [item for item in KINDS if not record or item != COMPANY]
        self.kind = combo([tr(f'pv_kind_{item.lower()}') for item in self.kinds])
        self.kind.setCurrentIndex(self.kinds.index(record['kind'] if record else kind))
        self.partner, self.client, self.company = combo(repository.partner_names()), combo(repository.client_names()), combo(repository.company_names())
        self.trailer = combo([])
        self.date = date_edit()
        self.amount = money_spin(2, 0, 0)
        self.currency = combo(repository.currency_codes())
        self.gap = QLabel()
        self.gap.setObjectName('Muted')
        self.gap.setWordWrap(True)
        self.settled = check(tr('pv_settle'))
        self.bank_ref = line()
        self.notes = QPlainTextEdit()
        self.notes.setMinimumHeight(70)
        for key, widget in (('lbl_kind', self.kind), ('lbl_partner', self.partner), ('lbl_client', self.client), ('lbl_company', self.company), ('lbl_trailer', self.trailer),
                            ('lbl_date', self.date), ('col_amount', self.amount), ('lbl_currency', self.currency), ('', self.gap), ('', self.settled),
                            ('ops_bank_ref', self.bank_ref), ('lbl_notes', self.notes)):
            self.form.addRow(tr(key) if key else '', widget)
        for widget, key in ((self.partner, 'partner'), (self.client, 'client'), (self.company, 'company'), (self.currency, 'currency')):
            if start.get(key):
                if widget.findText(start[key]) < 0:     # archived since
                    widget.addItem(start[key])
                select_text(widget, start[key])
        self._fill_trailers(start.get('liquidation_id') or 0)
        if record:
            day = QDate.fromString(record['date'], 'yyyy-MM-dd')
            if day.isValid():
                self.date.setDate(day)
            self.bank_ref.setText(record['bank_ref'])
            self.notes.setPlainText(record['notes'])
            self.amount.setValue(record['amount'])
            self.settled.setChecked(bool(record['settled']))
        else:
            self._propose()
        self._show_gap()
        for widget in (self.kind, self.partner, self.client, self.company):
            widget.currentTextChanged.connect(lambda _text: self._party_changed())
        self.trailer.currentIndexChanged.connect(lambda _index: (self._propose(), self._show_gap()))
        self.amount.valueChanged.connect(lambda _value: self._show_gap())

    def current_kind(self) -> str:
        return self.kinds[self.kind.currentIndex()]

    def _party_changed(self) -> None:
        self._fill_trailers(self.trailer.currentData() or 0)
        self._propose()
        self._show_gap()

    def _fill_trailers(self, wanted: int) -> None:
        kind = self.current_kind()
        with_company = kind == COMPANY
        self.form.setRowVisible(self.client, not with_company)
        self.form.setRowVisible(self.company, with_company)
        side, party = ('company', self.company.currentText()) if with_company else ('client', self.client.currentText())
        self.trailer.blockSignals(True)
        self.trailer.clear()
        if kind != CUSTOMS:
            self.trailer.addItem(tr('pv_no_trailer'), 0)
        for row in self.sales:
            if row['partner'] == self.partner.currentText() and row[side] == party and (row[_EXPECTED[kind]] > CENT or row['liquidation_id'] == wanted):
                self.trailer.addItem(f"{row['trailer_no'] or row['export_no']} — {row['date']} — {money(row[_EXPECTED[kind]])} {row['currency']}", row['liquidation_id'])
        self.trailer.setCurrentIndex(max(0, self.trailer.findData(wanted)))
        self.trailer.blockSignals(False)

    def _sale(self) -> dict | None:
        return next((row for row in self.sales if row['liquidation_id'] == self.trailer.currentData()), None)

    def _propose(self) -> None:
        sale = self._sale()
        if sale and not self.record:
            self.amount.setValue(sale[_EXPECTED[self.current_kind()]])
            select_text(self.currency, sale['currency'])

    def _show_gap(self) -> None:
        """Say what a wrong amount will do, before it is saved."""
        sale, kind = self._sale(), self.current_kind()
        gap = round(self.amount.value() - sale[_EXPECTED[kind]], 2) if sale and not self.record else 0.0
        code = 'pv_gap_less' if gap < 0 else 'pv_gap_advance' if kind == COMPANY else 'pv_gap_more'
        self.gap.setText(tr(code, amount=f"{money(abs(gap))} {sale['currency']}") if sale and gap else '')
        self.form.setRowVisible(self.gap, bool(self.gap.text()))
        self.form.setRowVisible(self.settled, bool(sale) and kind in (RECEIPT, REFUND))

    def accept(self):
        sale, kind = self._sale(), self.current_kind()
        payload = {
            'kind': kind, 'partner_name': self.partner.currentText(), 'client_name': self.client.currentText(), 'company_name': self.company.currentText(),
            'liquidation_id': sale['liquidation_id'] if sale else None, 'date': date_value(self.date), 'amount': self.amount.value(),
            'currency_code': self.currency.currentText(), 'bank_ref': self.bank_ref.text(), 'notes': self.notes.toPlainText(),
            'settled': bool(sale) and kind in (RECEIPT, REFUND) and self.settled.isChecked(),
        }
        try:
            if kind == COMPANY:
                self.saved_id = self.repository.pay_company_as_partner(payload, sale)
            else:
                self.saved_id = self.repository.save_partner_operation(payload, self.record['id'] if self.record else None)
        except Exception as exc:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=exc))
            return
        super().accept()
