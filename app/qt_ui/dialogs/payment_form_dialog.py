from __future__ import annotations

from app.db import EPS_PAYMENT
from app.numbers import parse_number
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .common import FormDialog, combo, date_edit, date_value, line, money_spin, select_text
from ..i18n import tr
from ..services.repositories import _natural_sort_key, money


def _proportional_split(amount: float, weights: list[tuple[int, float]]) -> dict[int, float]:
    cleaned: list[tuple[int, float, int]] = []
    for row, raw_weight in weights or []:
        weight = max(float(raw_weight or 0.0), 0.0)
        if weight <= EPS_PAYMENT:
            continue
        cleaned.append((int(row), weight, max(int(round(weight * 100)), 0)))
    if amount <= EPS_PAYMENT or not cleaned:
        return {}

    total_weight = sum(weight for _, weight, _ in cleaned)
    if total_weight <= EPS_PAYMENT:
        return {}

    target_cents = max(int(round(float(amount or 0.0) * 100)), 0)
    due_cents_total = sum(due_cents for _, _, due_cents in cleaned)
    if target_cents >= due_cents_total:
        return {row: due_cents / 100.0 for row, _, due_cents in cleaned}

    entries: list[list[float | int]] = []
    used_cents = 0
    for row, weight, due_cents in cleaned:
        raw = (target_cents * weight) / total_weight
        base_cents = min(int(raw), due_cents)
        entries.append([row, due_cents, base_cents, raw - int(raw)])
        used_cents += base_cents

    remaining = max(target_cents - used_cents, 0)
    for row_entry in sorted(entries, key=lambda item: (-float(item[3]), -int(item[1]), int(item[0]))):
        if remaining <= 0:
            break
        capacity = max(int(row_entry[1]) - int(row_entry[2]), 0)
        if capacity <= 0:
            continue
        row_entry[2] = int(row_entry[2]) + 1
        remaining -= 1

    return {int(row): int(base_cents) / 100.0 for row, _due_cents, base_cents, _fraction in entries if int(base_cents) > 0}


class PaymentFormDialog(FormDialog):
    def __init__(self, repository, payment_id: int | None = None, parent=None):
        super().__init__(tr('dlg_new_payment'), parent, (1320, 790), title_key='dlg_new_payment')
        self.repository = repository
        self.payment_id = payment_id
        self.mode = 'edit' if payment_id else 'add'
        self.opts = repository.payment_form_options()
        self._editing_invoice_id: int | None = None
        self._editing_invoice_amount: float = 0.0
        self._editing_invoice_alloc_amounts: dict[int, float] = {}
        self._editing_shipment_alloc_amounts: dict[int, float] = {}
        self._allocations_sync_locked = False
        self._syncing_transfer_math = False
        self._last_auto_received_bank = 0.0
        self._preserve_received_bank_once = False

        self.kind = combo([tr('payment_kind_single'), tr('payment_kind_multi'), tr('payment_kind_unassigned')])
        self.payer_type = combo([tr('shipment_dest_client'), tr('shipment_dest_partner')])
        self.client = combo([''])
        self.company = combo(self.opts.get('companies', []))
        self.date = date_edit()
        self.invoice = combo([''])
        self.currency = combo(self.opts.get('currencies', []))
        self.method = combo(self.opts.get('methods', []))
        self.amount = money_spin(2, 0, 0)
        self.received_bank_input = money_spin(2, 0, 0)
        self.transfer_fee = money_spin(2, 0, 0)
        self.bank_ref = line()
        self.received_bank_value = line()
        self.received_bank_value.setReadOnly(True)
        self.received_bank_value.setObjectName('ReadOnly')
        self.received_bank_value.setFixedWidth(180)
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText(tr('lbl_notes'))
        self.notes.setMinimumHeight(40)
        self.notes.setMaximumHeight(56)

        self._build_top_section()
        self._build_allocations_section()
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setVerticalSpacing(6)
        self.form.addRow(tr('lbl_notes'), self.notes)
        self.root.setStretch(0, 0)
        self.root.setStretch(1, 1)
        self.root.setStretch(2, 0)

        self._select_default_method()
        self._bind_signals()

        if payment_id:
            self._load()
        else:
            self._refresh_recipient_choices()
            self._on_party_filter_changed()
            self._sync_kind()
            self._refresh_transfer_math()

    def _label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName('FieldLabel')
        return lbl

    def _build_panel(self, title_text: str, *, compact: bool = False) -> tuple[QFrame, QVBoxLayout]:
        panel = QFrame()
        panel.setObjectName('DetailCard' if compact else 'PanelCard')
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        title = QLabel(title_text)
        title.setObjectName('SectionTitle')
        layout.addWidget(title)
        return panel, layout

    def _build_top_section(self) -> None:
        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(12)

        cards_row = QHBoxLayout()
        cards_row.setContentsMargins(0, 0, 0, 0)
        cards_row.setSpacing(12)

        left_card, left_layout = self._build_panel(tr('pay_section_reference'))
        left_form = QFormLayout()
        left_form.setContentsMargins(0, 0, 0, 0)
        left_form.setHorizontalSpacing(16)
        left_form.setVerticalSpacing(10)
        left_form.setLabelAlignment(Qt.AlignLeft)
        left_form.setFormAlignment(Qt.AlignLeft)
        left_layout.addLayout(left_form)

        left_form.addRow(self._label(tr('lbl_kind')), self.kind)
        left_form.addRow(self._label(tr('lbl_company')), self.company)
        left_form.addRow(self._label(tr('col_payer')), self.payer_type)
        left_form.addRow(self._label(tr('lbl_client')), self.client)
        left_form.addRow(self._label(tr('col_invoice')), self.invoice)
        left_form.addRow(self._label(tr('lbl_payment_method')), self.method)

        right_card, right_layout = self._build_panel(tr('pay_section_bank'))
        right_form = QFormLayout()
        right_form.setContentsMargins(0, 0, 0, 0)
        right_form.setHorizontalSpacing(16)
        right_form.setVerticalSpacing(10)
        right_form.setLabelAlignment(Qt.AlignLeft)
        right_form.setFormAlignment(Qt.AlignLeft)
        right_layout.addLayout(right_form)

        right_form.addRow(self._label(tr('lbl_date')), self.date)
        right_form.addRow(self._label(tr('lbl_currency')), self.currency)
        right_form.addRow(self._label(tr('col_transfer_amount')), self.amount)
        right_form.addRow(self._label(tr('pay_transfer_fee')), self.transfer_fee)
        right_form.addRow(self._label(tr('col_received_bank')), self.received_bank_input)
        right_form.addRow(self._label(tr('lbl_bank_ref')), self.bank_ref)

        cards_row.addWidget(left_card, 1)
        cards_row.addWidget(right_card, 1)
        top_layout.addLayout(cards_row)

        summary_card = QFrame()
        summary_card.setObjectName('PanelCard')
        summary_layout = QHBoxLayout(summary_card)
        summary_layout.setContentsMargins(14, 10, 14, 10)
        summary_layout.setSpacing(14)

        summary_text = QLabel(tr('pay_help'))
        summary_text.setObjectName('Muted')
        summary_text.setWordWrap(True)
        summary_layout.addWidget(summary_text, 1)
        summary_layout.addWidget(self._label(tr('pay_received_kept')))
        summary_layout.addWidget(self.received_bank_value, 0, Qt.AlignRight)
        top_layout.addWidget(summary_card)

        self.root.insertWidget(0, top)

    def _build_allocations_section(self) -> None:
        self.alloc_card = QFrame()
        self.alloc_card.setObjectName('PanelCard')
        self.alloc_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        alloc_layout = QVBoxLayout(self.alloc_card)
        alloc_layout.setContentsMargins(14, 12, 14, 12)
        alloc_layout.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        alloc_title = QLabel(tr('detail_allocations'))
        alloc_title.setObjectName('SectionTitle')
        header.addWidget(alloc_title)
        header.addStretch(1)
        self.auto_fill_btn = QPushButton(tr('btn_prefill'))
        self.auto_fill_btn.setObjectName('WideAction')
        self.auto_fill_btn.setToolTip(tr('pay_prefill_tip'))
        self.auto_fill_btn.clicked.connect(self.auto_fill_allocations)
        header.addWidget(self.auto_fill_btn)
        alloc_layout.addLayout(header)

        tables_row = QHBoxLayout()
        tables_row.setContentsMargins(0, 0, 0, 0)
        tables_row.setSpacing(12)

        invoice_box, invoice_layout = self._build_panel(tr('lbl_alloc_invoice'), compact=True)
        self.invoice_allocs = QTableWidget(0, 4)
        self.invoice_allocs.setHorizontalHeaderLabels([tr('th_choose'), tr('th_invoice'), tr('th_due'), tr('th_allocated')])
        self._configure_invoice_table()
        invoice_layout.addWidget(self.invoice_allocs, 1)

        shipment_box, shipment_layout = self._build_panel(tr('lbl_alloc_shipment'), compact=True)
        self.shipment_allocs = QTableWidget(0, 4)
        self.shipment_allocs.setHorizontalHeaderLabels([tr('th_choose'), tr('th_truck_trailer'), tr('th_info'), tr('th_allocated')])
        self._configure_shipment_table()
        shipment_layout.addWidget(self.shipment_allocs, 1)

        tables_row.addWidget(invoice_box, 1)
        tables_row.addWidget(shipment_box, 1)
        alloc_layout.addLayout(tables_row, 1)

        self.alloc_total_lbl = QLabel()
        self.alloc_total_lbl.setObjectName('Muted')
        alloc_layout.addWidget(self.alloc_total_lbl)

        self.root.insertWidget(1, self.alloc_card, 1)

    def _configure_table(self, table: QTableWidget) -> None:
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setWordWrap(False)
        table.setShowGrid(False)
        table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed | QAbstractItemView.AnyKeyPressed)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(34)
        table.horizontalHeader().setMinimumSectionSize(70)
        table.setMinimumHeight(250)
        table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def _configure_invoice_table(self) -> None:
        self._configure_table(self.invoice_allocs)
        header = self.invoice_allocs.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        self.invoice_allocs.setColumnWidth(0, 74)
        self.invoice_allocs.setColumnWidth(2, 130)
        self.invoice_allocs.setColumnWidth(3, 145)

    def _configure_shipment_table(self) -> None:
        self._configure_table(self.shipment_allocs)
        header = self.shipment_allocs.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        self.shipment_allocs.setColumnWidth(0, 74)
        self.shipment_allocs.setColumnWidth(3, 145)

    def _bind_signals(self) -> None:
        self.kind.currentTextChanged.connect(self._sync_kind)
        self.payer_type.currentTextChanged.connect(self._on_payer_type_changed)
        self.client.currentTextChanged.connect(self._on_party_filter_changed)
        self.company.currentTextChanged.connect(self._on_party_filter_changed)
        self.invoice.currentIndexChanged.connect(self._invoice_changed)
        self.amount.valueChanged.connect(self._recalc_alloc_total)
        self.amount.valueChanged.connect(self._refresh_transfer_math)
        self.received_bank_input.valueChanged.connect(self._refresh_transfer_math)
        self.transfer_fee.valueChanged.connect(self._refresh_transfer_math)
        self.invoice_allocs.itemChanged.connect(self._allocation_item_changed)
        self.shipment_allocs.itemChanged.connect(self._allocation_item_changed)

    def _select_default_method(self) -> None:
        candidates = ('Virement', 'Virment', 'Transfert', 'Transfer')
        for label in candidates:
            idx = self.method.findText(label, Qt.MatchFixedString)
            if idx >= 0:
                self.method.setCurrentIndex(idx)
                return
        for row in range(self.method.count()):
            text = (self.method.itemText(row) or '').strip().lower()
            if 'virement' in text or 'virment' in text or 'transfer' in text or 'transfert' in text:
                self.method.setCurrentIndex(row)
                return

    def _recipient_is_partner(self) -> bool:
        return self.payer_type.currentIndex() == 1

    def _kind_code(self) -> str:
        index = int(self.kind.currentIndex())
        if index == 1:
            return 'ADVANCE'
        if index == 2:
            return 'UNASSIGNED'
        return 'INVOICE'

    def _partner_names(self) -> set[str]:
        return set(self.opts.get('partners', []))

    def _refresh_recipient_choices(self, preserve: str = '') -> None:
        names = self.opts['clients']
        if not self._recipient_is_partner():
            partner_names = self._partner_names()
            names = [name for name in names if name not in partner_names]
        self.client.blockSignals(True)
        self.client.clear()
        self.client.addItems(['', *names])
        select_text(self.client, preserve)
        self.client.blockSignals(False)

    def _set_header(self, *, payer: str, is_partner: bool, company: str, currency: str) -> None:
        """Fill the payer, company and currency, then refresh the dependent lists once."""
        for widget in (self.payer_type, self.company):
            widget.blockSignals(True)
        self.payer_type.setCurrentIndex(1 if is_partner else 0)
        select_text(self.company, company)
        for widget in (self.payer_type, self.company):
            widget.blockSignals(False)
        select_text(self.currency, currency)
        self._refresh_recipient_choices(preserve=payer)
        self._on_party_filter_changed()

    def _on_payer_type_changed(self) -> None:
        self._refresh_recipient_choices()
        self._on_party_filter_changed()

    def _invoice_label(self, inv: dict) -> str:
        due = tr('pay_remaining', amount=money(float(inv.get('due') or 0.0)))
        return f"{inv.get('invoice_no', '')} | {inv.get('party_name', '')} | {due} {inv.get('currency_code', '')}".strip()

    def _effective_invoice_due(self, inv: dict) -> float:
        invoice_id = int(inv.get('id') or 0)
        due = float(inv.get('due') or 0.0)
        if self.mode == 'edit' and self._editing_invoice_id and invoice_id == int(self._editing_invoice_id):
            due += float(self._editing_invoice_amount or 0.0)
        due += float(self._editing_invoice_alloc_amounts.get(invoice_id, 0.0))
        return round(max(due, 0.0), 2)

    def _filtered_invoices(self) -> list[dict]:
        party = (self.client.currentText() or '').strip()
        company = (self.company.currentText() or '').strip()
        # What the edited payment already covers stays listed whatever the filters,
        # otherwise saving it again would silently drop the link.
        own_ids = {self._editing_invoice_id, *self._editing_invoice_alloc_amounts}
        filtered: list[dict] = []
        for original_inv in self.opts['invoices']:
            inv = dict(original_inv)
            inv['due'] = self._effective_invoice_due(inv)
            inv['label'] = self._invoice_label(inv)
            if int(inv['id']) in own_ids or self._invoice_matches(inv, party, company):
                filtered.append(inv)
        filtered.sort(
            key=lambda item: (
                _natural_sort_key(item.get('company_name') or ''),
                _natural_sort_key(item.get('party_name') or ''),
                _natural_sort_key(item.get('invoice_no') or ''),
                _natural_sort_key(item.get('label') or ''),
            )
        )
        return filtered

    def _invoice_matches(self, inv: dict, party: str, company: str) -> bool:
        if company and inv['company_name'].strip() != company:
            return False
        partner_names = self._partner_names()
        names = {inv['party_name'], inv['client_name']}
        is_partner_invoice = inv['party_is_partner'] or bool(names & partner_names)
        if not self._recipient_is_partner():
            return not party or (inv['client_name'] == party and not is_partner_invoice)
        if not party:
            return is_partner_invoice
        return party in names if party in partner_names else inv['client_name'] == party

    def _filtered_shipments(self) -> list[dict]:
        party = (self.client.currentText() or '').strip()
        company = (self.company.currentText() or '').strip()
        filtered: list[dict] = []
        for original_sh in self.opts['shipments']:
            sh = dict(original_sh)
            already_allocated = self._editing_shipment_alloc_amounts.get(int(sh['id']))
            sh['due'] = round(float(sh['due'] or 0.0) + float(already_allocated or 0.0), 2)
            if already_allocated is not None or self._shipment_matches(sh, party, company):
                filtered.append(sh)
        return filtered

    def _shipment_matches(self, sh: dict, party: str, company: str) -> bool:
        # A remorque without any debt yet can already receive a transfer.
        if sh['due'] <= EPS_PAYMENT and not sh['no_debt_yet']:
            return False
        if company and sh['company_name'] != company:
            return False
        sale_mode = sh['sale_mode'].lower()
        is_consignment = sale_mode.startswith('con')
        if not self._recipient_is_partner():
            return not party or (sh['client_name'] == party and not is_consignment)
        if sale_mode and not is_consignment:
            return False
        if party in self._partner_names():
            return sh['partner_name'] in ('', party)
        return not party or sh['client_name'] == party

    def _refresh_invoice_choices(self, invoice_id: int | None = None) -> None:
        selected_id = invoice_id or self.invoice.currentData()
        self.invoice.blockSignals(True)
        self.invoice.clear()
        self.invoice.addItem('')
        for inv in self._filtered_invoices():
            self.invoice.addItem(inv['label'], int(inv['id']))
        self.invoice.setCurrentIndex(max(0, self.invoice.findData(selected_id)) if selected_id else 0)
        self.invoice.blockSignals(False)

    def _on_party_filter_changed(self) -> None:
        self._refresh_invoice_choices()
        self._rebuild_allocations()

    def _read_only_item(self, text: str, *, user_role=None, align: Qt.AlignmentFlag | None = None) -> QTableWidgetItem:
        item = QTableWidgetItem(str(text or ''))
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        if user_role is not None:
            item.setData(Qt.UserRole, user_role)
        if align is not None:
            item.setTextAlignment(int(align))
        if text:
            item.setToolTip(str(text))
        return item

    def _editable_amount_item(self, value: float = 0.0) -> QTableWidgetItem:
        text = f'{float(value or 0.0):.2f}' if value else '0'
        item = QTableWidgetItem(text)
        item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
        return item

    def _check_item(self, user_role: int, checked: bool = False) -> QTableWidgetItem:
        item = QTableWidgetItem('')
        item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        item.setData(Qt.UserRole, int(user_role))
        return item

    def _checked_rows(self, table: QTableWidget) -> list[int]:
        rows: list[int] = []
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item and item.checkState() == Qt.Checked:
                rows.append(row)
        return rows

    def _table_amount(self, table: QTableWidget, row: int, column: int = 3) -> float:
        item = table.item(row, column)
        try:
            return parse_number(item.text()) or 0.0 if item else 0.0
        except ValueError:
            return 0.0

    def _set_table_amount(self, table: QTableWidget, row: int, value: float, column: int = 3) -> None:
        item = table.item(row, column)
        if item is not None:
            item.setText(f'{float(value or 0.0):.2f}' if value else '0')

    def _invoice_due_amount(self, row: int) -> float:
        item = self.invoice_allocs.item(row, 2)
        if item is None:
            return 0.0
        raw = item.data(Qt.UserRole)
        try:
            return float(raw or 0.0)
        except Exception:
            return self._table_amount(self.invoice_allocs, row, 2)

    def _shipment_due_amount(self, row: int) -> float:
        item = self.shipment_allocs.item(row, 2)
        if item is None:
            return 0.0
        raw = item.data(Qt.UserRole)
        try:
            return float(raw or 0.0)
        except Exception:
            return 0.0

    def _default_allocation_amount(self, table: QTableWidget, row: int) -> float:
        if table is self.invoice_allocs:
            return max(self._invoice_due_amount(row), 0.0)
        if table is self.shipment_allocs:
            return max(self._shipment_due_amount(row), 0.0)
        return 0.0

    def _checked_alloc_total(self) -> float:
        total = 0.0
        for row in self._checked_rows(self.invoice_allocs):
            total += self._table_amount(self.invoice_allocs, row)
        for row in self._checked_rows(self.shipment_allocs):
            total += self._table_amount(self.shipment_allocs, row)
        return round(total, 2)

    def _set_amount_silently(self, value: float) -> None:
        try:
            self.amount.blockSignals(True)
            self.amount.setValue(float(value or 0.0))
        finally:
            self.amount.blockSignals(False)

    def _sync_amount_from_allocations(self) -> None:
        if self._kind_code() != 'ADVANCE':
            return
        total = self._checked_alloc_total()
        if total <= EPS_PAYMENT and float(self.amount.value() or 0.0) > EPS_PAYMENT and self._checked_rows(self.shipment_allocs):
            # A remorque can receive a transfer before any invoice/customs debt
            # exists. In that case the shipment due is 0, so checking the row
            # must not erase the manually entered bank transfer amount.
            self._refresh_transfer_math()
            return
        self._set_amount_silently(total)
        self._refresh_transfer_math()

    def _set_table_amount_silently(self, table: QTableWidget, row: int, value: float, column: int = 3) -> None:
        try:
            table.blockSignals(True)
            self._set_table_amount(table, row, value, column)
        finally:
            table.blockSignals(False)

    def _seed_checked_allocation_amount(self, table: QTableWidget, row: int) -> None:
        check_item = table.item(row, 0)
        if not check_item or check_item.checkState() != Qt.Checked:
            return
        current = self._table_amount(table, row)
        if current > EPS_PAYMENT:
            return
        default_amount = self._default_allocation_amount(table, row)
        if default_amount <= EPS_PAYMENT:
            return
        self._set_table_amount_silently(table, row, default_amount)

    def _zero_unchecked_allocation_amount(self, table: QTableWidget, row: int) -> None:
        if self._table_amount(table, row) <= EPS_PAYMENT:
            return
        self._set_table_amount_silently(table, row, 0.0)

    def _seed_checked_allocations(self) -> None:
        for row in self._checked_rows(self.invoice_allocs):
            self._seed_checked_allocation_amount(self.invoice_allocs, row)
        for row in self._checked_rows(self.shipment_allocs):
            self._seed_checked_allocation_amount(self.shipment_allocs, row)

    def _seed_zero_due_shipments_from_payment_amount(self) -> None:
        if self._kind_code() != 'ADVANCE':
            return
        checked_shipments = self._checked_rows(self.shipment_allocs)
        if not checked_shipments:
            return
        if self._checked_alloc_total() > EPS_PAYMENT:
            return
        amount = float(self.amount.value() or 0.0)
        if amount <= EPS_PAYMENT:
            return
        cents_total = int(round(amount * 100))
        base = cents_total // len(checked_shipments)
        remainder = cents_total - (base * len(checked_shipments))
        self.shipment_allocs.blockSignals(True)
        try:
            for index, row in enumerate(checked_shipments):
                cents = base + (1 if index < remainder else 0)
                self._set_table_amount(self.shipment_allocs, row, cents / 100.0)
        finally:
            self.shipment_allocs.blockSignals(False)

    def _cap_checked_allocations_to_payment_amount(self) -> None:
        if self._kind_code() != 'ADVANCE':
            return
        amount = round(float(self.amount.value() or 0.0), 2)
        if amount <= EPS_PAYMENT:
            return
        rows: list[tuple[QTableWidget, int, float]] = []
        for row in self._checked_rows(self.invoice_allocs):
            current = self._table_amount(self.invoice_allocs, row)
            if current > EPS_PAYMENT:
                rows.append((self.invoice_allocs, row, current))
        for row in self._checked_rows(self.shipment_allocs):
            current = self._table_amount(self.shipment_allocs, row)
            if current > EPS_PAYMENT:
                rows.append((self.shipment_allocs, row, current))
        current_total = round(sum(value for _table, _row, value in rows), 2)
        if current_total <= amount + EPS_PAYMENT or not rows:
            return

        # If the user manually lowers Montant transfert after checking a due
        # remorque/invoice, the allocation must follow the real transfer amount.
        # Otherwise a partial payment is saved as if the full liquidation were paid.
        split = _proportional_split(amount, [(idx, value) for idx, (_table, _row, value) in enumerate(rows)])
        for idx, (table, row, _value) in enumerate(rows):
            self._set_table_amount_silently(table, row, float(split.get(idx, 0.0)))
        self._recalc_alloc_total()

    def _allocation_item_changed(self, item: QTableWidgetItem | None) -> None:
        if item is None or self._allocations_sync_locked:
            return
        table = self.sender()
        if table not in {self.invoice_allocs, self.shipment_allocs}:
            return
        row = item.row()
        if self._kind_code() == 'ADVANCE' and item.column() == 0:
            check_item = table.item(row, 0)
            if check_item and check_item.checkState() == Qt.Checked:
                self._seed_checked_allocation_amount(table, row)
            else:
                self._zero_unchecked_allocation_amount(table, row)
        self._recalc_alloc_total()
        if self._kind_code() == 'ADVANCE':
            self._sync_amount_from_allocations()

    def _sync_kind(self) -> None:
        kind = self._kind_code()
        is_invoice = kind == 'INVOICE'
        is_advance = kind == 'ADVANCE'
        self.invoice.setEnabled(is_invoice)
        self.alloc_card.setVisible(is_advance)
        self.invoice_allocs.setEnabled(is_advance)
        self.shipment_allocs.setEnabled(is_advance)
        self.auto_fill_btn.setEnabled(is_advance)

    def _invoice_changed(self) -> None:
        invoice_id = self.invoice.currentData()
        inv = next((item for item in self._filtered_invoices() if int(item['id']) == invoice_id), None)
        if not inv:
            return
        payer = inv['party_name'] or inv['client_name']
        self._set_header(
            payer=payer,
            is_partner=inv['party_is_partner'] or payer in self._partner_names(),
            company=inv['company_name'] or self.company.currentText(),
            currency=inv['currency_code'] or self.currency.currentText(),
        )
        self.amount.setValue(float(inv['due']))

    def _rebuild_allocations(self) -> None:
        # Changing a filter keeps the rows already ticked, as long as they are still listed.
        ticked_invoices = self._ticked_amounts(self.invoice_allocs)
        ticked_shipments = self._ticked_amounts(self.shipment_allocs)
        self.invoice_allocs.blockSignals(True)
        self.shipment_allocs.blockSignals(True)
        self.invoice_allocs.setRowCount(0)
        self.shipment_allocs.setRowCount(0)

        for inv in self._filtered_invoices():
            row = self.invoice_allocs.rowCount()
            self.invoice_allocs.insertRow(row)
            due_value = float(inv.get('due') or 0.0)
            self.invoice_allocs.setItem(row, 0, self._check_item(int(inv['id']), False))
            self.invoice_allocs.setItem(row, 1, self._read_only_item(inv['label'], user_role=inv['id']))
            self.invoice_allocs.setItem(row, 2, self._read_only_item(money(due_value), user_role=due_value, align=Qt.AlignRight | Qt.AlignVCenter))
            self.invoice_allocs.setItem(row, 3, self._editable_amount_item())

        for sh in self._filtered_shipments():
            row = self.shipment_allocs.rowCount()
            self.shipment_allocs.insertRow(row)
            due_value = float(sh.get('due') or 0.0)
            label_text = sh.get('label') or sh.get('trailer_no') or sh.get('export_no') or ''
            due_text = tr('pay_remaining', amount=money(due_value)) if due_value > EPS_PAYMENT else ''
            info_text = ' | '.join(x for x in (sh.get('export_no'), due_text) if x)
            self.shipment_allocs.setItem(row, 0, self._check_item(int(sh['id']), False))
            self.shipment_allocs.setItem(row, 1, self._read_only_item(label_text))
            self.shipment_allocs.setItem(row, 2, self._read_only_item(info_text, user_role=due_value))
            self.shipment_allocs.setItem(row, 3, self._editable_amount_item())

        self.invoice_allocs.blockSignals(False)
        self.shipment_allocs.blockSignals(False)
        self._tick_amounts(self.invoice_allocs, ticked_invoices)
        self._tick_amounts(self.shipment_allocs, ticked_shipments)
        self._recalc_alloc_total()

    def _ticked_amounts(self, table: QTableWidget) -> dict[int, str]:
        return {int(table.item(row, 0).data(Qt.UserRole)): table.item(row, 3).text() for row in self._checked_rows(table)}

    def _tick_amounts(self, table: QTableWidget, amounts: dict[int, str]) -> None:
        table.blockSignals(True)
        for row in range(table.rowCount()):
            text = amounts.get(int(table.item(row, 0).data(Qt.UserRole)))
            if text is not None:
                table.item(row, 0).setCheckState(Qt.Checked)
                table.item(row, 3).setText(text)
        table.blockSignals(False)

    def auto_fill_allocations(self) -> None:
        amount = float(self.amount.value() or 0.0)
        selected_rows = self._checked_rows(self.invoice_allocs)
        target_rows = selected_rows or list(range(self.invoice_allocs.rowCount()))
        allocations: dict[int, float] = {}
        if len(target_rows) > 1:
            allocations = _proportional_split(
                amount,
                [(row, self._invoice_due_amount(row)) for row in target_rows],
            )
        else:
            remain = amount
            for row in target_rows:
                due = self._invoice_due_amount(row)
                alloc = min(max(remain, 0.0), due)
                if alloc > EPS_PAYMENT:
                    allocations[row] = alloc
                remain -= alloc

        self.invoice_allocs.blockSignals(True)
        try:
            for row in range(self.invoice_allocs.rowCount()):
                value = float(allocations.get(row, 0.0))
                self._set_table_amount(self.invoice_allocs, row, value)
                check_item = self.invoice_allocs.item(row, 0)
                if check_item is None or selected_rows:
                    continue
                check_item.setCheckState(Qt.Checked if value > EPS_PAYMENT else Qt.Unchecked)
        finally:
            self.invoice_allocs.blockSignals(False)
        self._recalc_alloc_total()
        self._sync_amount_from_allocations()

    def _load(self) -> None:
        rec = self.repository.payment_record_by_id(self.payment_id)
        if not rec:
            return
        kind = str(rec.get('payment_kind') or 'INVOICE').upper()
        amount = float(rec.get('amount') or 0.0)
        fee = float(rec.get('transfer_fee') or 0.0)
        self._editing_invoice_id = int(rec.get('invoice_id') or 0) or None
        for alloc in rec.get('allocations', []):
            key, amounts = (
                ('invoice_id', self._editing_invoice_alloc_amounts) if alloc.get('invoice_id')
                else ('shipment_id', self._editing_shipment_alloc_amounts)
            )
            if alloc.get(key):
                amounts[int(alloc[key])] = amounts.get(int(alloc[key]), 0.0) + float(alloc.get('amount') or 0.0)
        if self._editing_invoice_id and not self._editing_invoice_alloc_amounts:
            self._editing_invoice_amount = amount
        self.kind.setCurrentIndex({'ADVANCE': 1, 'UNASSIGNED': 2}.get(kind, 0))
        payer = rec.get('client_name') or ''
        self._set_header(
            payer=payer,
            is_partner=payer in self._partner_names(),
            company=rec.get('company_name') or '',
            currency=rec.get('currency_code') or '',
        )
        self._refresh_invoice_choices(self._editing_invoice_id)
        parsed_date = QDate.fromString(rec.get('date') or '', 'yyyy-MM-dd')
        if parsed_date.isValid():
            self.date.setDate(parsed_date)
        select_text(self.method, rec.get('method_label'))
        self.amount.setValue(amount)
        self.transfer_fee.setValue(fee)
        received = rec.get('received_bank')
        self._last_auto_received_bank = max(amount - fee, 0.0)
        self._set_spin_value_silently(self.received_bank_input, self._last_auto_received_bank if received is None else float(received))
        self._preserve_received_bank_once = True
        self.bank_ref.setText(rec.get('bank_ref') or '')
        self.notes.setPlainText(rec.get('notes') or '')
        self._tick_amounts(self.invoice_allocs, {key: f'{value:.2f}' for key, value in self._editing_invoice_alloc_amounts.items()})
        self._tick_amounts(self.shipment_allocs, {key: f'{value:.2f}' for key, value in self._editing_shipment_alloc_amounts.items()})
        self._sync_kind()
        self._recalc_alloc_total()
        self._refresh_transfer_math()

    def _set_spin_value_silently(self, spin, value: float) -> None:
        try:
            spin.blockSignals(True)
            spin.setValue(float(value or 0.0))
        finally:
            spin.blockSignals(False)

    def _refresh_transfer_math(self, *args) -> None:
        if self._syncing_transfer_math:
            return
        self._syncing_transfer_math = True
        try:
            amount = float(self.amount.value() or 0)
            fee = max(float(self.transfer_fee.value() or 0), 0.0)
            if fee - amount > 1e-9:
                fee = amount
                self._set_spin_value_silently(self.transfer_fee, fee)
            auto_received = max(amount - fee, 0.0)
            received = max(float(self.received_bank_input.value() or 0), 0.0)
            sender = self.sender()
            if self._preserve_received_bank_once and sender is None:
                self._preserve_received_bank_once = False
                if received - amount > 1e-9:
                    received = amount
                    self._set_spin_value_silently(self.received_bank_input, received)
            elif sender is self.received_bank_input:
                if received - amount > 1e-9:
                    received = amount
                    self._set_spin_value_silently(self.received_bank_input, received)
            elif received <= EPS_PAYMENT or abs(received - float(self._last_auto_received_bank or 0.0)) <= 0.005:
                received = auto_received
                self._set_spin_value_silently(self.received_bank_input, received)
            elif received - amount > 1e-9:
                received = amount
                self._set_spin_value_silently(self.received_bank_input, received)
            self._last_auto_received_bank = auto_received
            self.received_bank_value.setText(money(max(received, 0.0)))
        finally:
            self._syncing_transfer_math = False

    def _checked_allocations(self, table: QTableWidget, key: str) -> list[dict]:
        allocations = []
        for row in self._checked_rows(table):
            amount = self._table_amount(table, row)
            # A remorque can be linked to the payment before it receives an amount.
            if amount > 0 or table is self.shipment_allocs:
                allocations.append({key: int(table.item(row, 0).data(Qt.UserRole)), 'amount': amount})
        return allocations

    def _check_typed_allocations(self) -> None:
        """Refuse an unreadable amount instead of replacing it with another one."""
        for table in (self.invoice_allocs, self.shipment_allocs):
            for row in self._checked_rows(table):
                text = table.item(row, 3).text()
                try:
                    valid = (parse_number(text) or 0.0) >= 0
                except ValueError:
                    valid = False
                if not valid:
                    raise ValueError(tr('msg_invalid_allocation', value=text, record=table.item(row, 1).text()))

    def _recalc_alloc_total(self, *args) -> None:
        total = self._checked_alloc_total()
        self.alloc_total_lbl.setText(tr('lbl_alloc_total', allocated=money(total), payment=money(self.amount.value())))

    def _prepare_auto_allocations_for_save(self) -> None:
        """Share the payment between the ticked rows when none of them has an amount."""
        if self._checked_alloc_total() <= EPS_PAYMENT:
            self._seed_checked_allocations()
            self._seed_zero_due_shipments_from_payment_amount()
        self._cap_checked_allocations_to_payment_amount()

    def payload(self) -> dict:
        kind = self._kind_code()
        return {
            'payment_kind': kind,
            'payer_type': 'PARTNER' if self._recipient_is_partner() else 'CLIENT',
            'client_name': self.client.currentText(),
            'company_name': self.company.currentText(),
            'date': date_value(self.date),
            'invoice_id': self.invoice.currentData() if kind == 'INVOICE' else None,
            'currency_code': self.currency.currentText(),
            'method_label': self.method.currentText(),
            'amount': self.amount.value(),
            'received_bank': self.received_bank_input.value(),
            'transfer_fee': self.transfer_fee.value(),
            'bank_ref': self.bank_ref.text(),
            'notes': self.notes.toPlainText(),
            'invoice_allocations': self._checked_allocations(self.invoice_allocs, 'invoice_id') if kind == 'ADVANCE' else [],
            'shipment_allocations': self._checked_allocations(self.shipment_allocs, 'shipment_id') if kind == 'ADVANCE' else [],
        }

    def accept(self) -> None:
        try:
            if self._kind_code() == 'ADVANCE':
                self._check_typed_allocations()
                self._prepare_auto_allocations_for_save()
            self.saved_id = self.repository.save_payment(self.payload(), self.mode, self.payment_id)
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        super().accept()
