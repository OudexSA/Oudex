from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .common import FormDialog, combo, line, money_spin, money_edit, date_edit, date_value, select_text, stretch_column
from ..services.repositories import money
from ..i18n import tr


def _line_type_label(line_type: str | None) -> str:
    is_deduction = (line_type or '').strip().upper() in {'DEDUCTION', 'CREDIT', 'AVOIR'}
    return tr('liq_line_deduction') if is_deduction else tr('liq_line_sale')


class LiquidationSaleLineDialog(QDialog):
    def __init__(self, repository, data: dict | None = None, parent=None):
        super().__init__(parent)

        # ── Apply stylesheet directly so qfluentwidgets cannot override ──
        try:
            from ..theme import build_stylesheet
            self.setStyleSheet(build_stylesheet())
        except Exception:
            pass
        self.repository = repository
        self.setWindowTitle(tr('dlg_sale_line'))
        self.resize(680, 520)
        data = data or {}
        root = QVBoxLayout(self)
        form = QFormLayout()
        root.addLayout(form)
        self.line_type = combo([])
        for line_type in ('SALE', 'DEDUCTION'):
            self.line_type.addItem(_line_type_label(line_type), line_type)
        self._final_client_name = (data.get('final_client_name') or '').strip()
        self.description = line(data.get('description', ''))
        self.boxes = money_spin(0, float(data.get('boxes') or 0), 0, blank_when_zero=True)
        self.net_weight = money_spin(2, float(data.get('net_weight') or 0), 0, blank_when_zero=True)
        self.gross_weight = money_spin(2, float(data.get('gross_weight') or 0), 0, blank_when_zero=True)
        self.unit_price = money_spin(4, float(data.get('unit_price') or 0), 0, blank_when_zero=True)
        self.amount = money_spin(2, float(data.get('amount') or 0), -10**12, blank_when_zero=True)
        self._set_line_type_value(data.get('line_type'), data.get('amount'))
        self._apply_line_type_ui()
        form.addRow(tr('lbl_kind'), self.line_type)
        form.addRow(tr('col_description'), self.description)
        form.addRow(tr('th_packages'), self.boxes)
        form.addRow(tr('lbl_gross_weight'), self.gross_weight)
        form.addRow(tr('lbl_net_weight'), self.net_weight)
        form.addRow(tr('lbl_unit_price'), self.unit_price)
        form.addRow(tr('col_amount'), self.amount)
        self.line_type.currentTextChanged.connect(self._on_line_type_changed)
        self.net_weight.valueChanged.connect(self._recalc)
        self.unit_price.valueChanged.connect(self._recalc)
        self.boxes.valueChanged.connect(self._recalc)
        self.amount.valueChanged.connect(self._normalize_amount_sign)
        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Save).setText(tr('btn_save'))
        btns.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _line_type_value(self) -> str:
        return self.line_type.currentData()

    def _set_line_type_value(self, value: str | None, amount: float | int | None = None):
        raw = (value or '').strip().upper()
        is_deduction = raw in {'DEDUCTION', 'CREDIT', 'AVOIR'} or (raw not in {'SALE', 'VENTE'} and float(amount or 0) < 0)
        self.line_type.setCurrentIndex(1 if is_deduction else 0)

    def _apply_line_type_ui(self):
        is_deduction = self._line_type_value() == 'DEDUCTION'
        current_text = self.description.text().strip()
        if is_deduction and not current_text:
            self.description.setText('Déduction avant commission')
        elif not is_deduction and not current_text:
            self.description.setText('Vente pasteque')
        self.amount.setToolTip(tr('liq_deduction_tip') if is_deduction else '')

    def _on_line_type_changed(self, _text: str | None = None):
        self._apply_line_type_ui()
        self._normalize_amount_sign()
        self._recalc()

    def _normalize_amount_sign(self, _value: float | None = None):
        current_amount = float(self.amount.value() or 0)
        if abs(current_amount) <= 1e-9:
            return
        target_amount = -abs(current_amount) if self._line_type_value() == 'DEDUCTION' else abs(current_amount)
        if abs(target_amount - current_amount) <= 1e-9:
            return
        self.amount.blockSignals(True)
        self.amount.setValue(target_amount)
        self.amount.blockSignals(False)

    def _recalc(self):
        qty = self.net_weight.value() if self.net_weight.value() > 0 else self.boxes.value()
        if qty > 0 and self.unit_price.value() > 0:
            amount = round(qty * self.unit_price.value(), 2)
            if self._line_type_value() == 'DEDUCTION':
                amount = -abs(amount)
            self.amount.blockSignals(True)
            self.amount.setValue(amount)
            self.amount.blockSignals(False)

    def payload(self) -> dict:
        return {
            'line_type': self._line_type_value(),
            'final_client_name': self._final_client_name,
            'description': self.description.text(),
            'boxes': int(self.boxes.value()),
            'net_weight': self.net_weight.value(),
            'gross_weight': self.gross_weight.value(),
            'unit_price': self.unit_price.value(),
            'amount': self.amount.value(),
        }


class LiquidationFormDialog(FormDialog):
    def __init__(self, repository, record_id: int | None = None, parent=None):
        super().__init__(tr('dlg_new_liquidation'), parent, (1180, 900), title_key='dlg_new_liquidation')
        self.repository = repository
        self.record_id = record_id
        self.mode = 'edit' if record_id else 'add'
        self.opts = repository.liquidation_form_options(record_id)
        self.saved_id = None
        self._loading_record = False

        top = QWidget()
        grid = QGridLayout(top)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        self.company = combo(self.opts['companies'])
        self.sale_mode = combo(['Consignation', 'Directe'])
        self.partner = combo([''] + self.opts['partners'])
        self.client = combo([''] + self.opts['clients'])
        self._all_client_choices = [''] + list(self.opts['clients'])
        self.doc_date = date_edit()
        self.trailer = combo([])
        self.invoice = combo([''])
        for item in self.opts['invoices']:
            self.invoice.addItem(item['label'], int(item['id']))
        self.currency = combo(self.opts['currencies'])

        # Deductions can exceed the sales: these results may be negative, and
        # showing them as 0 would move the difference to the rapprochement.
        self.gross_sales = money_edit(2, 0, -10**12, blank_when_zero=True)
        self.discount_rate = money_edit(2, 10.0, 0, 100)
        self.commission_rate = money_edit(2, 3.0, 0, 100)
        self.discount_amount = money_edit(2, 0, -10**12, blank_when_zero=True)
        self.base_sale = money_edit(2, 0, -10**12, blank_when_zero=True)
        self.commission_amount = money_edit(2, 0, -10**12, blank_when_zero=True)
        self.manual_fees = money_edit(2, 0, 0, blank_when_zero=True)
        self.other_manual_fees = money_edit(2, 0, -10**12, blank_when_zero=False)
        self.customs_amount = money_edit(2, 0, 0, blank_when_zero=True)
        self.tva_amount = money_edit(2, 0, 0, blank_when_zero=True)
        self.net_amount = money_edit(2, 0, -10**12, blank_when_zero=True)
        self.net_amount.setToolTip(tr('liq_net_tip'))
        for w in (self.discount_amount, self.base_sale, self.commission_amount, self.customs_amount):
            w.setReadOnly(True)

        self.ship_qty_info = line('')
        self.ship_qty_info.setReadOnly(True)
        self.ship_qty_info.setPlaceholderText('')

        rows = [
            (tr('lbl_company'), self.company), (tr('lbl_sale_mode'), self.sale_mode),
            (tr('lbl_partner'), self.partner), (tr('lbl_client'), self.client),
            (tr('lbl_doc_date'), self.doc_date), (tr('lbl_trailer'), self.trailer),
            (tr('lbl_qty_invoiced'), self.ship_qty_info), (tr('lbl_linked_invoice'), self.invoice),
            (tr('lbl_currency'), self.currency), (tr('lbl_gross_sales'), self.gross_sales),
            (tr('lbl_discount_rate'), self.discount_rate), (tr('lbl_discount_amount'), self.discount_amount),
            (tr('lbl_tva_info'), self.tva_amount), (tr('lbl_manual_fees'), self.manual_fees),
            (tr('lbl_other_manual_fees'), self.other_manual_fees),
            (tr('lbl_base_sale'), self.base_sale), (tr('lbl_commission_rate'), self.commission_rate),
            (tr('lbl_commission_amount'), self.commission_amount), (tr('lbl_customs'), self.customs_amount),
            (tr('lbl_net_amount'), self.net_amount),
        ]
        r = c = 0
        for label_text, widget in rows:
            grid.addWidget(QLabel(label_text), r, c)
            grid.addWidget(widget, r, c + 1)
            c += 2
            if c >= 4:
                r += 1
                c = 0
        self.root.insertWidget(0, top)
        self.root.setSpacing(8)
        self.form.setVerticalSpacing(4)

        sales_host = QWidget()
        sales_l = QVBoxLayout(sales_host)
        sales_l.setContentsMargins(0, 0, 0, 0)
        sales_l.setSpacing(8)
        sales_hdr = QHBoxLayout()
        sales_hdr.addWidget(QLabel(tr('lbl_sales_lines')))
        sales_hdr.addStretch(1)
        btn_add_sale = QPushButton(tr('btn_add_line'))
        btn_edit_sale = QPushButton(tr('btn_edit_line'))
        btn_del_sale = QPushButton(tr('btn_delete_line'))
        btn_add_sale.clicked.connect(self.add_sale_line)
        btn_edit_sale.clicked.connect(self.edit_sale_line)
        btn_del_sale.clicked.connect(self.delete_sale_line)
        sales_hdr.addWidget(btn_add_sale)
        sales_hdr.addWidget(btn_edit_sale)
        sales_hdr.addWidget(btn_del_sale)
        sales_l.addLayout(sales_hdr)
        self.sales_table = QTableWidget(0, 8)
        self.sales_table.setHorizontalHeaderLabels([tr('lbl_kind'), tr('th_final_client'), tr('col_description'), tr('th_packages'), tr('th_gross_weight_short'), tr('th_net_weight_short'), tr('col_unit_price'), tr('col_amount')])
        stretch_column(self.sales_table, 2, {1: 200, 7: 140})
        self.sales_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.sales_table.setSelectionMode(QTableWidget.SingleSelection)
        self.sales_table.verticalHeader().setVisible(False)
        self.sales_table.setCornerButtonEnabled(False)
        # A text typed straight into a cell would be shown but never saved.
        self.sales_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.sales_table.doubleClicked.connect(self.edit_sale_line)
        self.sales_table.setMinimumHeight(300)
        sales_l.addWidget(self.sales_table, 1)
        self.root.insertWidget(1, sales_host, 1)

        self.notes = QPlainTextEdit()
        self.notes.setMinimumHeight(42)
        self.notes.setMaximumHeight(58)
        self.form.addRow(tr('lbl_notes'), self.notes)
        self.root.setStretch(0, 0)
        self.root.setStretch(1, 1)
        self.root.setStretch(2, 0)

        self._syncing_net_adjustment = False

        self.gross_sales.valueChanged.connect(self.recompute_totals)
        self.discount_rate.valueChanged.connect(self.recompute_totals)
        self.commission_rate.valueChanged.connect(self.recompute_totals)
        self.manual_fees.valueChanged.connect(self.recompute_totals)
        self.other_manual_fees.valueChanged.connect(self.recompute_totals)
        self.tva_amount.valueChanged.connect(self.recompute_totals)
        self.net_amount.valueChanged.connect(self._on_net_amount_changed)

        self.sale_mode.currentTextChanged.connect(self._on_sale_mode_changed)
        self.company.currentTextChanged.connect(self._populate_trailers)
        self.partner.currentTextChanged.connect(self._populate_trailers)
        self.client.currentTextChanged.connect(self._populate_trailers)
        self.trailer.currentIndexChanged.connect(self.on_trailer_selected)
        if record_id:
            self._load()
        else:
            self._apply_sale_mode_ui()
            self._populate_trailers()
            self.recompute_totals()

    def _current_shipment_id(self):
        try:
            return int(self.trailer.currentData() or 0) or None
        except Exception:
            return None

    def _set_client_choices(self, names: list[str], preferred: str = '') -> None:
        current = (preferred or self.client.currentText() or '').strip()
        items = [''] + [name for name in names if (name or '').strip()]
        seen: set[str] = set()
        ordered: list[str] = []
        for name in items:
            clean = (name or '').strip()
            if clean in seen:
                continue
            seen.add(clean)
            ordered.append(clean)
        was_blocked = self.client.blockSignals(True)
        self.client.clear()
        self.client.addItems(ordered)
        target = current if current in ordered else ''
        self.client.setCurrentText(target)
        self.client.blockSignals(was_blocked)

    def _restore_all_client_choices(self, preferred: str = '') -> None:
        self._set_client_choices(self._all_client_choices, preferred)

    def _apply_shipment_client_scope(self, shipment_record: dict | None) -> None:
        preferred = (self.client.currentText() or '').strip()
        if not shipment_record:
            self._restore_all_client_choices(preferred)
            return
        if bool(shipment_record.get('multi_final_clients_enabled')):
            allowed = [str(name or '').strip() for name in shipment_record.get('final_client_names') or [] if str(name or '').strip()]
            self._set_client_choices(allowed, preferred)
        else:
            self._restore_all_client_choices(preferred)

    def _current_split_final_client_name(self) -> str:
        shipment_id = self._current_shipment_id()
        if not shipment_id:
            return ''
        split_info = self.repository.shipment_split_remaining(shipment_id, exclude_liquidation_id=self.record_id)
        if split_info.get('multi_final_clients_enabled'):
            return (self.client.currentText() or '').strip()
        return ''

    def _populate_trailers(self):
        shipment_id = self._current_shipment_id()
        sale_mode = self._current_sale_mode()
        trailers = self.repository.available_liquidation_trailers(
            self.record_id,
            company_name=self.company.currentText().strip(),
            client_name=self.client.currentText().strip(),
            partner_name=self.partner.currentText().strip() if sale_mode == 'Consignation' else '',
            sale_mode=sale_mode,
        )
        self.trailer.blockSignals(True)
        self.trailer.clear()
        self.trailer.addItem('', None)
        for item in trailers:
            self.trailer.addItem(item['label'], int(item['shipment_id']))
        self.trailer.blockSignals(False)
        if self._set_trailer_by_shipment_id(shipment_id) or not shipment_id:
            self._update_ship_qty()
        else:
            # The filters no longer offer the remorque: its customs leave the
            # calculation with it, instead of ending up in the rapprochement.
            self.recompute_totals()

    def _set_trailer_by_shipment_id(self, shipment_id: int | None) -> bool:
        index = self.trailer.findData(int(shipment_id)) if shipment_id else -1
        self.trailer.blockSignals(True)
        self.trailer.setCurrentIndex(max(0, index))
        self.trailer.blockSignals(False)
        return index >= 0

    def _current_sale_mode(self) -> str:
        mode = (self.sale_mode.currentText() or '').strip()
        return mode if mode in {'Consignation', 'Directe'} else 'Consignation'

    def _apply_sale_mode_ui(self):
        is_direct = self._current_sale_mode() == 'Directe'
        self.partner.setEnabled(not is_direct)

    def _on_sale_mode_changed(self, _text: str | None = None):
        self._apply_sale_mode_ui()
        self._populate_trailers()
        self.recompute_totals()

    def _set_sale_mode_from_value(self, value: str | None, default: str = 'Consignation'):
        """An undefined sale mode on the shipment leaves the given default."""
        raw = (value or '').strip().lower()
        target = 'Directe' if raw.startswith('dir') else 'Consignation' if raw.startswith('con') else default
        self.sale_mode.blockSignals(True)
        self.sale_mode.setCurrentText(target)
        self.sale_mode.blockSignals(False)
        self._apply_sale_mode_ui()

    def _update_ship_qty(self):
        shipment_id = self._current_shipment_id()
        if not shipment_id:
            self.ship_qty_info.setText('')
            return
        split_info = self.repository.shipment_split_remaining(shipment_id, exclude_liquidation_id=self.record_id)
        if split_info.get('multi_final_clients_enabled'):
            parts: list[str] = []
            remaining_boxes = float(split_info.get('remaining_boxes') or 0.0)
            if remaining_boxes > 0:
                parts.append(tr('liq_remaining_boxes', count=int(round(remaining_boxes))))
            self.ship_qty_info.setText(' | '.join(parts))
            return
        qty = self.repository.db.get_shipment_invoice_qty(shipment_id)
        self.ship_qty_info.setText(f"{money(qty)} Kg" if qty > 0 else '')

    def on_trailer_selected(self):
        shipment_id = self._current_shipment_id()
        shipment = self.repository.shipment_record_by_id(shipment_id) if shipment_id else None
        if shipment:
            self._fill_from_shipment(shipment)
        else:
            self._restore_all_client_choices()
        self.recompute_totals()

    def _fill_from_shipment(self, sh: dict) -> None:
        client_name = (sh.get('client_name') or '').strip()
        self._set_sale_mode_from_value(sh.get('sale_mode'), default=self._current_sale_mode())
        for widget in (self.company, self.partner, self.client):
            widget.blockSignals(True)
        if sh.get('company_name'):
            select_text(self.company, sh['company_name'])
        if sh.get('currency_code'):
            select_text(self.currency, sh['currency_code'])
        if self._current_sale_mode() == 'Directe':
            self.partner.setCurrentIndex(0)
            self._restore_all_client_choices()
            if client_name:
                select_text(self.client, client_name)
        else:
            if sh.get('partner_name'):
                select_text(self.partner, sh['partner_name'])
            self._apply_shipment_client_scope(sh)
            if client_name and not sh.get('multi_final_clients_enabled') and not self.client.currentText().strip():
                select_text(self.client, client_name)
        for widget in (self.company, self.partner, self.client):
            widget.blockSignals(False)
        self._populate_trailers()

    def _set_sale_row(self, row: int, data: dict):
        vals = [
            _line_type_label(data.get('line_type')),
            data.get('final_client_name', ''),
            data.get('description', ''),
            str(data.get('boxes', '')),
            str(data.get('gross_weight', '')),
            str(data.get('net_weight', '')),
            str(data.get('unit_price', '')),
            money(data.get('amount', 0)),
        ]
        for col, value in enumerate(vals):
            item = QTableWidgetItem(value)
            if col == 0:
                item.setData(Qt.UserRole, data)
            self.sales_table.setItem(row, col, item)

    def _sale_data(self, row: int) -> dict:
        it = self.sales_table.item(row, 0)
        return it.data(Qt.UserRole) or {}

    def add_sale_line(self):
        dlg = LiquidationSaleLineDialog(self.repository, parent=self)
        if dlg.exec():
            payload = dlg.payload()
            if self._current_split_final_client_name():
                payload['final_client_name'] = self._current_split_final_client_name()
            row = self.sales_table.rowCount()
            self.sales_table.insertRow(row)
            self._set_sale_row(row, payload)
            self.recompute_totals_from_lines()

    def edit_sale_line(self):
        row = self.sales_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        dlg = LiquidationSaleLineDialog(self.repository, self._sale_data(row), self)
        if dlg.exec():
            payload = dlg.payload()
            if self._current_split_final_client_name():
                payload['final_client_name'] = self._current_split_final_client_name()
            self._set_sale_row(row, payload)
            self.recompute_totals_from_lines()

    def delete_sale_line(self):
        row = self.sales_table.currentRow()
        if row >= 0:
            self.sales_table.removeRow(row)
            self.recompute_totals_from_lines()

    def recompute_totals_from_lines(self):
        gross = 0.0
        for row in range(self.sales_table.rowCount()):
            gross += float(self._sale_data(row).get('amount') or 0)
        if self.sales_table.rowCount() > 0:
            self.gross_sales.blockSignals(True)
            self.gross_sales.setValue(round(gross, 2))
            self.gross_sales.blockSignals(False)
        self.recompute_totals()

    def _current_customs_amount(self) -> float:
        shipment_id = self._current_shipment_id()
        if not shipment_id:
            return 0.0
        shipment_customs = float(self.repository.db.get_customs_total_for_shipment(shipment_id) or 0.0)
        return round(shipment_customs, 2)

    def _computed_amounts(self, other_manual_fees: float | None = None) -> dict:
        customs_amount = self._current_customs_amount()
        return self.repository.db.compute_liquidation_amounts(
            self.gross_sales.value(),
            self.commission_rate.value(),
            self.manual_fees.value(),
            customs_amount,
            self.tva_amount.value(),
            self.discount_rate.value(),
            0.0,
            other_manual_fees=self.other_manual_fees.value() if other_manual_fees is None else other_manual_fees,
        )

    def _on_net_amount_changed(self, _value: float | None = None):
        if self._syncing_net_adjustment or self._loading_record:
            return
        self._apply_net_amount_as_rapprochement()

    def _apply_net_amount_as_rapprochement(self):
        """Manual net edits are stored as the rapprochement adjustment."""
        try:
            self.net_amount.interpretText()
        except Exception:
            pass
        base_amounts = self._computed_amounts(other_manual_fees=0.0)
        target_net = round(float(self.net_amount.value() or 0.0), 2)
        base_net = round(float(base_amounts.get('net_amount') or 0.0), 2)
        target_rapprochement = round(target_net - base_net, 2)
        if abs(float(self.other_manual_fees.value() or 0.0) - target_rapprochement) <= 0.004:
            return
        self._syncing_net_adjustment = True
        try:
            self.other_manual_fees.blockSignals(True)
            self.other_manual_fees.setValue(target_rapprochement)
            self.other_manual_fees.blockSignals(False)
            self.recompute_totals()
        finally:
            self.other_manual_fees.blockSignals(False)
            self._syncing_net_adjustment = False

    def recompute_totals(self):
        self._syncing_net_adjustment = True
        try:
            amounts = self._computed_amounts()
            self.discount_amount.blockSignals(True)
            self.discount_amount.setValue(float(amounts['commercial_discount_amount']))
            self.discount_amount.blockSignals(False)
            self.base_sale.blockSignals(True)
            self.base_sale.setValue(float(amounts.get('montant_liquidation', amounts.get('net_document_amount', amounts['base_sale']))))
            self.base_sale.blockSignals(False)
            self.commission_amount.blockSignals(True)
            self.commission_amount.setValue(float(amounts['commission_amount']))
            self.commission_amount.blockSignals(False)
            self.customs_amount.blockSignals(True)
            self.customs_amount.setValue(float(amounts['customs_amount']))
            self.customs_amount.blockSignals(False)
            self.net_amount.blockSignals(True)
            self.net_amount.setValue(float(amounts['net_amount']))
            self.net_amount.blockSignals(False)
        finally:
            self.discount_amount.blockSignals(False)
            self.base_sale.blockSignals(False)
            self.commission_amount.blockSignals(False)
            self.customs_amount.blockSignals(False)
            self.net_amount.blockSignals(False)
            self._syncing_net_adjustment = False
        self._update_ship_qty()

    def _load(self):
        rec = self.repository.liquidation_record_by_id(self.record_id)
        if not rec:
            return
        shipment_id = rec.get('shipment_id')
        self._loading_record = True
        header = (self.company, self.partner, self.client)
        for widget in header:
            widget.blockSignals(True)
        try:
            self._set_sale_mode_from_value(rec.get('shipment_sale_mode'), default='Consignation' if rec.get('partner_id') else 'Directe')
            select_text(self.company, rec.get('company_name'))
            select_text(self.partner, rec.get('partner_name'))
            self._apply_shipment_client_scope(self.repository.shipment_record_by_id(int(shipment_id)) if shipment_id else None)
            select_text(self.client, rec.get('client_name'))
            select_text(self.currency, rec.get('currency_code'))
            self._populate_trailers()
            self._set_trailer_by_shipment_id(shipment_id)
            parsed_date = QDate.fromString(rec.get('sale_date') or rec.get('doc_date') or '', 'yyyy-MM-dd')
            if parsed_date.isValid():
                self.doc_date.setDate(parsed_date)
            self.invoice.setCurrentIndex(max(0, self.invoice.findData(int(rec['invoice_id']))) if rec.get('invoice_id') else 0)
            self.gross_sales.setValue(float(rec.get('gross_sales') or 0))
            discount_rate = rec.get('commercial_discount_rate')
            self.discount_rate.setValue(float(10.0 if discount_rate is None else discount_rate))
            self.commission_rate.setValue(float(rec.get('commission_rate') or 0))
            self.manual_fees.setValue(float(rec.get('manual_fees') or rec.get('manual_fee_amount') or 0))
            self.other_manual_fees.setValue(float(rec.get('other_manual_fees') or rec.get('other_manual_fee_amount') or 0))
            self.tva_amount.setValue(float(rec.get('tva_amount') or 0))
            self.notes.setPlainText(rec.get('notes', '') or '')
            for line_data in rec.get('sale_lines', []):
                row = self.sales_table.rowCount()
                self.sales_table.insertRow(row)
                self._set_sale_row(row, line_data)
        finally:
            for widget in header:
                widget.blockSignals(False)
            self._loading_record = False
        self.recompute_totals()

    def payload(self) -> dict:
        self._apply_net_amount_as_rapprochement()
        sales = [self._sale_data(r) for r in range(self.sales_table.rowCount())]
        return {
            'company_name': self.company.currentText(),
            'sale_mode': self._current_sale_mode(),
            'partner_name': self.partner.currentText(),
            'client_name': self.client.currentText(),
            'sale_date': date_value(self.doc_date),
            'doc_date': date_value(self.doc_date),
            'shipment_id': self._current_shipment_id(),
            'invoice_id': self.invoice.currentData(),
            'partner_ref': '',
            'currency_code': self.currency.currentText(),
            'gross_sales': self.gross_sales.value(),
            'commercial_discount_rate': self.discount_rate.value(),
            'commission_rate': self.commission_rate.value(),
            'commission_amount': self.commission_amount.value(),
            'manual_fees': self.manual_fees.value(),
            'other_manual_fees': self.other_manual_fees.value(),
            'other_fees': round(self.manual_fees.value() + self.customs_amount.value(), 2),
            'tva_amount': self.tva_amount.value(),
            'tva_add_amount': 0.0,
            'net_amount': self.net_amount.value(),
            'notes': self.notes.toPlainText(),
            'sale_lines': sales,
        }

    def accept(self):
        try:
            self.saved_id = self.repository.save_liquidation(self.payload(), self.mode, self.record_id)
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        super().accept()
