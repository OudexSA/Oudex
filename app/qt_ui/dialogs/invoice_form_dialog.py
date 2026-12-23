from __future__ import annotations

import re

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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

from app.numbers import parse_number

from .common import FormDialog, StatusComboBox, combo, line, money_spin, date_edit, date_value, select_text, stretch_column
from ..services.repositories import money
from ..i18n import isolated, tr


def _natural_sort_key(value: str):
    parts = re.split(r'(\d+)', (value or '').strip().lower())
    return [int(p) if p.isdigit() else p for p in parts]


def _default_invoice_line_description(*, advance: bool = False) -> str:
    return 'Avance sur vente de pasteques' if advance else 'Vente de pasteques'


def _is_forfait_qty(value: str) -> bool:
    raw = str(value or '').strip().lower()
    return raw in {'ff', 'forfait', 'forfaitaire'}


def _parse_qty_text(value: str) -> tuple[float, str]:
    if _is_forfait_qty(value):
        return 1.0, 'ff'
    return parse_number(value) or 0.0, ''


def _format_qty_text(qty: object, qty_display: str = '') -> str:
    display = str(qty_display or '').strip()
    if display:
        return display
    try:
        value = float(qty or 0)
    except Exception:
        return str(qty or '').strip()
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.3f}".rstrip('0').rstrip('.')


class InvoiceLineDialog(QDialog):
    def __init__(self, brands: list[str], data: dict | None = None, parent=None, advance_mode: bool = False):
        super().__init__(parent)

        # ── Apply stylesheet directly so qfluentwidgets cannot override ──
        try:
            from ..theme import build_stylesheet
            self.setStyleSheet(build_stylesheet())
        except Exception:
            pass
        self._advance_mode = bool(advance_mode)
        self.setWindowTitle(tr('dlg_invoice_line'))
        self.resize(620, 440)
        root = QVBoxLayout(self)
        form = QFormLayout()
        root.addLayout(form)

        data = data or {}
        default_description = _default_invoice_line_description(advance=self._advance_mode)
        self.description = line(data.get('description', '') or default_description)
        self.brand = combo([''] + brands)
        select_text(self.brand, data.get('brand_label'))
        self.unit = line(data.get('unit', ''))
        qty_text = _format_qty_text(data.get('qty'), data.get('qty_display', ''))
        if self._advance_mode and not qty_text:
            qty_text = 'ff'
        self.qty = line(qty_text)
        self.qty.setPlaceholderText('1250 ou ff')
        default_pu = float(data.get('unit_price', 0) or 0)
        if self._advance_mode and _is_forfait_qty(self.qty.text()) and not default_pu:
            default_pu = 1.0
        # A line can be negative (deduction of an advance), and older invoices
        # hold unit prices with more than 4 decimals: neither may be altered here.
        pu_decimals = 4 if round(default_pu, 4) == default_pu else 6
        self.pu = money_spin(pu_decimals, default_pu, -10**12)
        self.total = money_spin(2, float(data.get('total', 0) or 0), -10**12)
        self.from_shipment = QCheckBox()
        self.from_shipment.setChecked(bool(data.get('from_shipment')))
        self.shipment_id = line(str(data.get('shipment_id') or ''))
        self.frigo = line(data.get('frigo', ''))
        self.plomb = line(data.get('plomb', ''))
        self.nb_colis = line(str(data.get('nb_colis') or ''))
        self.emb = line(data.get('emb', ''))
        self.poids_brut = money_spin(2, float(data.get('poids_brut', 0) or 0), 0)
        self.poids_net = money_spin(2, float(data.get('poids_net', 0) or 0), 0)
        self.objet = line(data.get('objet', ''))
        self.variety = line(data.get('variety', ''))

        form.addRow(tr('col_description'), self.description)
        form.addRow(tr('lbl_brand'), self.brand)
        form.addRow(tr('col_unit'), self.unit)
        form.addRow(tr('col_qty'), self.qty)
        form.addRow(tr('col_unit_price'), self.pu)
        form.addRow(tr('col_total'), self.total)

        self.qty.textChanged.connect(self._recalc)
        self.pu.valueChanged.connect(self._recalc)
        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Save).setText(tr('btn_save'))
        btns.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)
        # The stored total can differ from quantity x price (rounding, agreed
        # amount): opening the line must not change it.
        if not data.get('total'):
            self._recalc()

    def _qty_payload(self) -> tuple[float, str]:
        return _parse_qty_text(self.qty.text())

    def _recalc(self):
        try:
            qty_value, qty_display = self._qty_payload()
        except Exception:
            return
        if qty_display:
            if not self.pu.value():
                self.pu.blockSignals(True)
                self.pu.setValue(1.0)
                self.pu.blockSignals(False)
            return
        self.total.blockSignals(True)
        self.total.setValue(round(qty_value * self.pu.value(), 2))
        self.total.blockSignals(False)

    def accept(self):
        if not self.description.text().strip():
            self.description.setText(_default_invoice_line_description(advance=self._advance_mode))
        try:
            qty_value, qty_display = self._qty_payload()
        except ValueError:
            qty_value, qty_display = 0.0, ''
        if qty_value <= 0:
            QMessageBox.warning(self, tr('msg_error'), tr('msg_invalid_qty'))
            return
        if qty_display and not self.pu.value():
            self.pu.setValue(1.0)
        super().accept()

    def payload(self) -> dict:
        qty_value, qty_display = self._qty_payload()
        return {
            'description': self.description.text(),
            'brand_label': self.brand.currentText(),
            'unit': self.unit.text(),
            'qty': qty_value,
            'qty_display': qty_display,
            'unit_price': self.pu.value(),
            'total': self.total.value(),
            'from_shipment': self.from_shipment.isChecked(),
            'shipment_id': self.shipment_id.text(),
            'frigo': self.frigo.text(),
            'plomb': self.plomb.text(),
            'nb_colis': self.nb_colis.text(),
            'emb': self.emb.text(),
            'poids_brut': self.poids_brut.value(),
            'poids_net': self.poids_net.value(),
            'objet': self.objet.text(),
            'variety': self.variety.text(),
        }


class InvoiceFormDialog(FormDialog):
    def __init__(self, repository, invoice_id: int | None = None, parent=None):
        super().__init__(tr('dlg_new_invoice'), parent, (1100, 820), title_key='dlg_new_invoice')
        self.repository = repository
        self.invoice_id = invoice_id
        self.mode = 'edit' if invoice_id else 'add'
        self.opts = repository.invoice_form_options()

        self.company = combo([''] + self.opts['companies'])
        self.invoice_no = line()
        self.date = date_edit()
        # Operational final client, used to filter shipments. Addressing the
        # invoice to the partner only changes the recipient stored at save time.
        self.client = combo([''] + self.opts['recipient_names'])
        self.recipient_mode = combo([tr('shipment_dest_client'), tr('shipment_dest_partner')])
        self.currency = combo(self.opts['currencies'])
        self.status = StatusComboBox(self.opts['statuses'])
        self.shipment = combo([''])
        self.trailer = combo([''])
        self.liquidation = combo([''])
        self.group_liquidations = QCheckBox(tr('lbl_group_trailer_liquidations', 'Regrouper les liquidations de la même remorque'))
        self.vat = money_spin(2, 0, 0, 100)
        self.discount = money_spin(2, 0, 0, 100)
        self.is_ht = QCheckBox(tr('lbl_ht_invoice'))
        self.linked_from_shipment = QCheckBox(tr('lbl_keep_link'))
        self.notes = QPlainTextEdit()
        self.notes.setMinimumHeight(42)
        self.notes.setMaximumHeight(58)
        self.multi_shipments = QCheckBox(tr('lbl_multi_ship_invoice', 'Facture avance / plusieurs remorques'))
        self.multi_shipments.setChecked(False)
        self.root.setSpacing(8)
        self.form.setVerticalSpacing(4)

        top_card = QWidget()
        grid = QGridLayout(top_card)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        grid.addWidget(QLabel(tr('lbl_company')), 0, 0)
        grid.addWidget(self.company, 0, 1)
        grid.addWidget(QLabel(tr('lbl_invoice_num')), 0, 2)
        grid.addWidget(self.invoice_no, 0, 3)

        grid.addWidget(QLabel(tr('lbl_date')), 1, 0)
        grid.addWidget(self.date, 1, 1)
        grid.addWidget(QLabel(tr('lbl_client')), 1, 2)
        grid.addWidget(self.client, 1, 3)

        grid.addWidget(QLabel(tr('lbl_addressed_to')), 2, 0)
        grid.addWidget(self.recipient_mode, 2, 1)
        grid.addWidget(QLabel(tr('lbl_currency')), 2, 2)
        grid.addWidget(self.currency, 2, 3)

        grid.addWidget(QLabel(tr('lbl_status')), 3, 0)
        grid.addWidget(self.status, 3, 1)
        grid.addWidget(QLabel(tr('lbl_linked_shipment')), 3, 2)
        grid.addWidget(self.shipment, 3, 3)

        grid.addWidget(QLabel(tr('lbl_trailer')), 4, 0)
        grid.addWidget(self.trailer, 4, 1)
        grid.addWidget(QLabel(tr('lbl_liquidation')), 4, 2)
        grid.addWidget(self.liquidation, 4, 3)

        checks_host = QWidget()
        checks_layout = QVBoxLayout(checks_host)
        checks_layout.setContentsMargins(0, 0, 0, 0)
        checks_layout.setSpacing(6)
        checks_layout.addWidget(self.multi_shipments, 0, Qt.AlignLeft)
        checks_layout.addWidget(self.group_liquidations, 0, Qt.AlignLeft)
        checks_layout.addWidget(self.linked_from_shipment, 0, Qt.AlignLeft)
        checks_layout.addWidget(self.is_ht, 0, Qt.AlignLeft)
        checks_layout.addStretch(1)
        grid.addWidget(checks_host, 5, 0, 2, 2)

        grid.addWidget(QLabel(tr('lbl_tva_pct')), 5, 2)
        grid.addWidget(self.vat, 5, 3)
        grid.addWidget(QLabel(tr('lbl_discount_pct')), 6, 2)
        grid.addWidget(self.discount, 6, 3)
        self.root.insertWidget(0, top_card)

        self.multi_ship_card = QWidget()
        multi_lay = QVBoxLayout(self.multi_ship_card)
        multi_lay.setContentsMargins(0, 0, 0, 0)
        multi_lay.setSpacing(6)
        self.multi_ship_hint = QLabel(tr('lbl_multi_ship_invoice_hint', 'Cochez une ou plusieurs remorques liées à cette facture.'))
        self.multi_ship_hint.setObjectName('Muted')
        self.multi_ship_hint.setWordWrap(True)
        multi_lay.addWidget(self.multi_ship_hint)
        self.multi_ship_table = QTableWidget(0, 6)
        self.multi_ship_table.setHorizontalHeaderLabels([
            tr('th_choose'),
            tr('lbl_trailer'),
            tr('col_export_no'),
            tr('lbl_date'),
            tr('lbl_addressed_to', 'Destinataire'),
            tr('lbl_advance_invoice', 'Facture avance'),
        ])
        stretch_column(self.multi_ship_table, 4, {1: 130, 2: 130, 5: 190})
        self.multi_ship_table.verticalHeader().setVisible(False)
        self.multi_ship_table.setMinimumHeight(150)
        self.multi_ship_table.setMaximumHeight(190)
        multi_lay.addWidget(self.multi_ship_table, 1)
        self.multi_ship_card.setVisible(False)
        self.root.insertWidget(1, self.multi_ship_card, 0)

        self.group_liq_card = QWidget()
        group_lay = QVBoxLayout(self.group_liq_card)
        group_lay.setContentsMargins(0, 0, 0, 0)
        group_lay.setSpacing(6)
        self.group_liq_hint = QLabel(tr('lbl_group_liq_hint', 'Cochez les liquidations de la même remorque à regrouper dans une seule facture.'))
        self.group_liq_hint.setObjectName('Muted')
        self.group_liq_hint.setWordWrap(True)
        group_lay.addWidget(self.group_liq_hint)
        self.group_liq_table = QTableWidget(0, 4)
        self.group_liq_table.setHorizontalHeaderLabels([
            tr('th_choose'),
            tr('lbl_liquidation'),
            tr('lbl_client'),
            tr('lbl_net_invoice', 'Net à facturer'),
        ])
        stretch_column(self.group_liq_table, 1, {2: 280, 3: 140})
        self.group_liq_table.verticalHeader().setVisible(False)
        self.group_liq_table.setMinimumHeight(120)
        self.group_liq_table.setMaximumHeight(170)
        group_lay.addWidget(self.group_liq_table, 1)
        self.group_liq_card.setVisible(False)
        self.root.insertWidget(2, self.group_liq_card, 0)

        self.form.addRow(tr('lbl_invoice_subject'), self.notes)

        lines_host = QWidget()
        lines_lay = QVBoxLayout(lines_host)
        lines_lay.setContentsMargins(0, 0, 0, 0)
        lines_lay.setSpacing(8)
        hdr = QHBoxLayout()
        hdr.addWidget(QLabel(tr('detail_items')))
        hdr.addStretch(1)
        self.btn_from_shipment = QPushButton(tr('btn_prefill_shipment'))
        self.btn_from_shipment.clicked.connect(self.prefill_from_shipment)
        hdr.addWidget(self.btn_from_shipment)
        self.btn_recalc_liq = QPushButton(tr('btn_recalc_liq'))
        self.btn_recalc_liq.clicked.connect(self.recalc_from_liquidation)
        hdr.addWidget(self.btn_recalc_liq)
        self.btn_refresh_liq = QPushButton(tr('btn_update_from_liq'))
        self.btn_refresh_liq.clicked.connect(self.refresh_from_liquidation)
        hdr.addWidget(self.btn_refresh_liq)
        self.btn_add = QPushButton(tr('btn_add_line'))
        self.btn_edit = QPushButton(tr('btn_edit_line'))
        self.btn_del = QPushButton(tr('btn_delete_line'))
        self.btn_add.clicked.connect(self.add_line)
        self.btn_edit.clicked.connect(self.edit_line)
        self.btn_del.clicked.connect(self.delete_line)
        hdr.addWidget(self.btn_add)
        hdr.addWidget(self.btn_edit)
        hdr.addWidget(self.btn_del)
        lines_lay.addLayout(hdr)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([tr('col_description'), tr('lbl_brand'), tr('col_unit'), tr('col_qty'), tr('col_unit_price'), tr('col_total')])
        stretch_column(self.table, 0, {1: 130, 5: 140})
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setMinimumHeight(300)
        lines_lay.addWidget(self.table, 1)
        self.total_lbl = QLabel(f"{tr('lbl_total_ttc')}: 0.00")
        self.total_lbl.setObjectName('SectionTitle')
        lines_lay.addWidget(self.total_lbl)
        self.root.insertWidget(3, lines_host, 1)
        self.root.setStretch(0, 0)
        self.root.setStretch(1, 0)
        self.root.setStretch(2, 0)
        self.root.setStretch(3, 1)
        self.root.setStretch(4, 0)

        # Shipments of the edited invoice: they stay selectable even when its
        # client is not the one of the shipment, otherwise saving loses the link.
        self._own_shipment_ids: set[int] = set()
        self._loading_invoice = False

        self.vat.valueChanged.connect(self.recalc)
        self.discount.valueChanged.connect(self.recalc)
        self.is_ht.toggled.connect(self.recalc)
        self.company.currentTextChanged.connect(self._on_company_changed)
        self.client.currentTextChanged.connect(self._on_client_changed)
        self.recipient_mode.currentTextChanged.connect(self._on_recipient_mode_changed)
        self.shipment.currentIndexChanged.connect(self.on_shipment_selected)
        self.trailer.currentIndexChanged.connect(self.on_trailer_selected)
        self.liquidation.currentIndexChanged.connect(self.on_liquidation_selected)
        self.group_liquidations.toggled.connect(self._toggle_group_liquidations)
        self.multi_shipments.toggled.connect(self._toggle_multi_shipments)
        self.multi_ship_table.itemChanged.connect(self._on_multi_shipment_item_changed)
        self.group_liq_table.itemChanged.connect(self._on_group_liquidation_item_changed)

        for table in (self.table, self.multi_ship_table, self.group_liq_table):
            # A text typed straight into a cell would be shown but never saved.
            table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(self.edit_line)

        if invoice_id:
            self._load()
        else:
            self.refresh_shipment_choices()

    def retranslate_ui(self) -> None:
        super().retranslate_ui()
        self.recipient_mode.blockSignals(True)
        current_mode = self.recipient_mode.currentIndex()
        self.recipient_mode.clear()
        self.recipient_mode.addItems([tr('shipment_dest_client'), tr('shipment_dest_partner')])
        self.recipient_mode.setCurrentIndex(max(0, current_mode))
        self.recipient_mode.blockSignals(False)
        self.is_ht.setText(tr('lbl_ht_invoice'))
        self.linked_from_shipment.setText(tr('lbl_keep_link'))
        self.group_liquidations.setText(tr('lbl_group_trailer_liquidations', 'Regrouper les liquidations de la même remorque'))
        self.multi_shipments.setText(tr('lbl_multi_ship_invoice', 'Facture avance / plusieurs remorques'))
        self.multi_ship_hint.setText(tr('lbl_multi_ship_invoice_hint', 'Cochez une ou plusieurs remorques liées à cette facture.'))
        self.group_liq_hint.setText(tr('lbl_group_liq_hint', 'Cochez les liquidations de la même remorque à regrouper dans une seule facture.'))
        self.btn_from_shipment.setText(tr('btn_prefill_shipment'))
        self.btn_recalc_liq.setText(tr('btn_recalc_liq'))
        self.btn_refresh_liq.setText(tr('btn_update_from_liq'))
        self.btn_add.setText(tr('btn_add_line'))
        self.btn_edit.setText(tr('btn_edit_line'))
        self.btn_del.setText(tr('btn_delete_line'))
        self.table.setHorizontalHeaderLabels([tr('col_description'), tr('lbl_brand'), tr('col_unit'), tr('col_qty'), tr('col_unit_price'), tr('col_total')])
        self.multi_ship_table.setHorizontalHeaderLabels([
            tr('th_choose'),
            tr('lbl_trailer'),
            tr('col_export_no'),
            tr('lbl_date'),
            tr('lbl_addressed_to', 'Destinataire'),
            tr('lbl_advance_invoice', 'Facture avance'),
        ])
        self.group_liq_table.setHorizontalHeaderLabels([
            tr('th_choose'),
            tr('lbl_liquidation'),
            tr('lbl_client'),
            tr('lbl_net_invoice', 'Net à facturer'),
        ])
        self.recalc()

    def _recipient_is_partner(self) -> bool:
        return self.recipient_mode.currentIndex() == 1

    def _selected_multi_shipment_ids(self) -> list[int]:
        selected: list[int] = []
        for row in range(self.multi_ship_table.rowCount()):
            item = self.multi_ship_table.item(row, 0)
            if not item or item.checkState() != Qt.Checked:
                continue
            shipment_id = int(item.data(Qt.UserRole) or 0)
            if shipment_id:
                selected.append(shipment_id)
        return selected

    def _selected_group_liquidation_ids(self) -> list[int]:
        selected: list[int] = []
        for row in range(self.group_liq_table.rowCount()):
            item = self.group_liq_table.item(row, 0)
            if not item or item.checkState() != Qt.Checked:
                continue
            liquidation_id = int(item.data(Qt.UserRole) or 0)
            if liquidation_id:
                selected.append(liquidation_id)
        return selected

    def _selected_liquidation_ids(self) -> list[int]:
        if self.group_liquidations.isChecked():
            return self._selected_group_liquidation_ids()
        liquidation_id = self.liquidation.currentData()
        return [int(liquidation_id)] if liquidation_id else []

    def _set_group_liquidation_ids(self, liquidation_ids: list[int]) -> None:
        wanted = {int(x) for x in liquidation_ids or [] if int(x or 0)}
        self.group_liq_table.blockSignals(True)
        for row in range(self.group_liq_table.rowCount()):
            item = self.group_liq_table.item(row, 0)
            if not item:
                continue
            liquidation_id = int(item.data(Qt.UserRole) or 0)
            item.setCheckState(Qt.Checked if liquidation_id in wanted else Qt.Unchecked)
        self.group_liq_table.blockSignals(False)

    def _rebuild_group_liquidation_choices(self, rows: list[dict], *, auto_select: bool = False) -> None:
        selected_ids = set(self._selected_group_liquidation_ids())
        if auto_select and not selected_ids:
            selected_ids = {int(item.get('id') or 0) for item in rows if int(item.get('id') or 0)}
        self.group_liq_table.blockSignals(True)
        self.group_liq_table.setRowCount(0)
        for item in rows:
            row = self.group_liq_table.rowCount()
            self.group_liq_table.insertRow(row)
            lid = int(item.get('id') or 0)
            net_label = item.get('net_label') or ''
            if not net_label:
                parts = [part.strip() for part in str(item.get('label') or '').split('|') if part.strip()]
                if parts:
                    net_label = parts[-1]
            chk = QTableWidgetItem('')
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if lid in selected_ids else Qt.Unchecked)
            chk.setData(Qt.UserRole, lid)
            self.group_liq_table.setItem(row, 0, chk)
            self.group_liq_table.setItem(row, 1, QTableWidgetItem(item.get('label') or ''))
            self.group_liq_table.setItem(row, 2, QTableWidgetItem(item.get('client_name') or item.get('partner_name') or ''))
            self.group_liq_table.setItem(row, 3, QTableWidgetItem(net_label))
        self.group_liq_table.blockSignals(False)

    def _set_multi_shipment_ids(self, shipment_ids: list[int]) -> None:
        wanted = {int(x) for x in shipment_ids or [] if int(x or 0)}
        self.multi_ship_table.blockSignals(True)
        for row in range(self.multi_ship_table.rowCount()):
            item = self.multi_ship_table.item(row, 0)
            if not item:
                continue
            shipment_id = int(item.data(Qt.UserRole) or 0)
            item.setCheckState(Qt.Checked if shipment_id in wanted else Qt.Unchecked)
        self.multi_ship_table.blockSignals(False)

    def _rebuild_multi_shipment_choices(self, filtered: list[dict]) -> None:
        selected_ids = set(self._selected_multi_shipment_ids())
        ordered = sorted(
            filtered,
            key=lambda item: (
                _natural_sort_key(item.get('trailer_no') or item.get('trailer_label') or item.get('export_no') or ''),
                _natural_sort_key(item.get('export_no') or ''),
            ),
        )
        self.multi_ship_table.blockSignals(True)
        self.multi_ship_table.setRowCount(0)
        for item in ordered:
            row = self.multi_ship_table.rowCount()
            self.multi_ship_table.insertRow(row)
            sid = int(item.get('id') or 0)
            chk = QTableWidgetItem('')
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if sid in selected_ids else Qt.Unchecked)
            chk.setData(Qt.UserRole, sid)
            self.multi_ship_table.setItem(row, 0, chk)
            self.multi_ship_table.setItem(row, 1, QTableWidgetItem(item.get('trailer_no') or item.get('trailer_label') or ''))
            self.multi_ship_table.setItem(row, 2, QTableWidgetItem(item.get('export_no') or ''))
            self.multi_ship_table.setItem(row, 3, QTableWidgetItem(item.get('date') or ''))
            self.multi_ship_table.setItem(row, 4, QTableWidgetItem(item.get('party_name') or ''))
            self.multi_ship_table.setItem(row, 5, QTableWidgetItem(item.get('invoice_numbers') or ''))
        self.multi_ship_table.blockSignals(False)

    def _toggle_multi_shipments(self, checked: bool) -> None:
        self.multi_ship_card.setVisible(bool(checked))
        self.shipment.setEnabled(not checked)
        self.trailer.setEnabled(not checked)
        self.group_liquidations.setEnabled(not checked and self._recipient_is_partner())
        if checked and self.group_liquidations.isChecked():
            self.group_liquidations.blockSignals(True)
            self.group_liquidations.setChecked(False)
            self.group_liquidations.blockSignals(False)
            self.group_liq_card.setVisible(False)
        if not self._loading_invoice:
            self.refresh_liquidation_choices(auto_pick=False)

    def _on_multi_shipment_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading_invoice or item.column() != 0 or not self.multi_shipments.isChecked():
            return
        self.refresh_liquidation_choices(auto_pick=False)

    def _toggle_group_liquidations(self, checked: bool) -> None:
        enabled = bool(checked) and self._recipient_is_partner() and not self.multi_shipments.isChecked()
        self.group_liq_card.setVisible(enabled)
        self.liquidation.setEnabled(not enabled)
        self.multi_shipments.setEnabled(not enabled)
        if enabled and self.multi_shipments.isChecked():
            self.multi_shipments.blockSignals(True)
            self.multi_shipments.setChecked(False)
            self.multi_shipments.blockSignals(False)
            self.multi_ship_card.setVisible(False)
        if not self._loading_invoice:
            self.refresh_liquidation_choices(auto_pick=False)

    def _on_group_liquidation_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading_invoice or item.column() != 0 or not self.group_liquidations.isChecked():
            return
        self._apply_liquidation(toast=False)

    def _shipment_row_payload(self, sh: dict, sid: int) -> dict:
        desc = _default_invoice_line_description(advance=False)
        qty = float(sh.get('arrival_weight') or 0)
        pu = float(sh.get('unit_price') or 0)
        return {
            'description': desc,
            'brand_label': sh.get('brand_label', ''),
            'unit': sh.get('package_type', ''),
            'qty': qty,
            'qty_display': '',
            'unit_price': pu,
            'total': round(qty * pu, 2),
            'from_shipment': True,
            'shipment_id': sid,
            'frigo': sh.get('trailer_no', ''),
            'plomb': sh.get('plomb', ''),
            'nb_colis': sh.get('box_count', ''),
            'emb': sh.get('package_type', ''),
            'poids_brut': sh.get('gross_weight', 0),
            'poids_net': sh.get('arrival_weight', 0),
            'objet': sh.get('objet', ''),
            'variety': sh.get('variety', ''),
        }

    def _on_company_changed(self):
        self.refresh_shipment_choices()

    def _on_client_changed(self):
        self.refresh_shipment_choices()

    def _on_recipient_mode_changed(self):
        if not self._recipient_is_partner() and self.group_liquidations.isChecked():
            self.group_liquidations.blockSignals(True)
            self.group_liquidations.setChecked(False)
            self.group_liquidations.blockSignals(False)
            self.group_liq_card.setVisible(False)
        self.refresh_shipment_choices()

    @staticmethod
    def _select_id(widget: QComboBox, record_id: int | None) -> None:
        """Select a record by id, or the empty entry, without triggering the handlers."""
        widget.blockSignals(True)
        widget.setCurrentIndex(max(0, widget.findData(int(record_id))) if record_id else 0)
        widget.blockSignals(False)

    def _set_header(self, *, company: str = '', client: str = '', currency: str = '', shipment_id: int | None = None) -> None:
        """Fill the given header fields, then refresh the dependent lists once."""
        for widget, value in ((self.company, company), (self.client, client), (self.currency, currency)):
            if value:
                widget.blockSignals(True)
                select_text(widget, value)
                widget.blockSignals(False)
        self.refresh_shipment_choices(shipment_id)

    def _set_date(self, value: str | None) -> None:
        parsed = QDate.fromString(str(value or ''), 'yyyy-MM-dd')
        if parsed.isValid():
            self.date.setDate(parsed)

    def refresh_shipment_choices(self, shipment_id: int | None = None):
        selected_id = shipment_id or self.shipment.currentData()
        company_name = (self.company.currentText() or '').strip()
        client_name = (self.client.currentText() or '').strip()
        filtered = []
        for item in self.opts['shipments']:
            if company_name and item['company_name'] != company_name:
                continue
            if int(item['id']) not in self._own_shipment_ids:
                sale_mode = item['sale_mode'].lower()
                if self._recipient_is_partner() and sale_mode and not sale_mode.startswith('con'):
                    continue
                if client_name and client_name not in item['party_names']:
                    continue
            filtered.append(item)
        filtered.sort(
            key=lambda item: (
                _natural_sort_key(item.get('trailer_no') or item.get('trailer_label') or item.get('export_no') or ''),
                _natural_sort_key(item.get('export_no') or ''),
            ),
        )
        for widget, key in ((self.shipment, 'label'), (self.trailer, 'trailer_label')):
            widget.blockSignals(True)
            widget.clear()
            widget.addItem('')
            for item in sorted(filtered, key=lambda item: _natural_sort_key(item[key])) if widget is self.trailer else filtered:
                widget.addItem(item[key], int(item['id']))
            widget.blockSignals(False)
        if selected_id not in {int(item['id']) for item in filtered}:
            # Only a new invoice takes the single candidate by itself: an existing
            # one without shipment stays without shipment.
            selected_id = filtered[0]['id'] if len(filtered) == 1 and self.mode == 'add' else None
        self._select_id(self.shipment, selected_id)
        self._select_id(self.trailer, selected_id)
        self._rebuild_multi_shipment_choices(filtered)
        self.group_liquidations.setEnabled(self._recipient_is_partner() and not self.multi_shipments.isChecked())
        self.refresh_liquidation_choices(auto_pick=False)

    def _autofill_from_shipment(self, sh: dict):
        self._set_header(
            company=sh.get('company_name') or '',
            client=sh.get('client_name') or sh.get('partner_name') or '',
            currency=sh.get('currency_code') or '',
            shipment_id=int(sh['id']),
        )
        self._set_date(sh.get('date'))

    def on_shipment_selected(self):
        self._shipment_picked(self.shipment.currentData())

    def on_trailer_selected(self):
        self._shipment_picked(self.trailer.currentData())

    def _shipment_picked(self, shipment_id: int | None) -> None:
        """The shipment and trailer lists are two views of the same choice."""
        if self._loading_invoice:
            return
        self._select_id(self.shipment, shipment_id)
        self._select_id(self.trailer, shipment_id)
        record = self.repository.shipment_record_by_id(int(shipment_id)) if shipment_id else None
        if record:
            self._autofill_from_shipment(record)
        self.refresh_liquidation_choices(auto_pick=bool(record))

    def refresh_liquidation_choices(self, auto_pick: bool = False):
        selected_id = self.liquidation.currentData()
        grouped_before = self._selected_group_liquidation_ids()
        ship_id = self.shipment.currentData()
        if self.multi_shipments.isChecked():
            ship_id = next(iter(self._selected_multi_shipment_ids()), ship_id)
        rows = self.repository.available_liquidations_for_invoice(
            company_name=(self.company.currentText() or '').strip(),
            client_name=(self.client.currentText() or '').strip(),
            shipment_id=ship_id,
            include_invoice_id=self.invoice_id,
        )
        group_available = self._recipient_is_partner() and not self.multi_shipments.isChecked() and len(rows) > 1
        if not group_available and self.group_liquidations.isChecked() and not self._loading_invoice:
            self.group_liquidations.blockSignals(True)
            self.group_liquidations.setChecked(False)
            self.group_liquidations.blockSignals(False)
        self.liquidation.blockSignals(True)
        self.liquidation.clear()
        self.liquidation.addItem('')
        for item in rows:
            self.liquidation.addItem(item['label'], int(item['id']))
        self.liquidation.blockSignals(False)
        single = auto_pick and len(rows) == 1
        self._select_id(self.liquidation, rows[0]['id'] if single else selected_id)
        grouped = self.group_liquidations.isChecked() and group_available
        self._rebuild_group_liquidation_choices(rows, auto_select=grouped and not self._loading_invoice)
        self.group_liq_card.setVisible(grouped)
        self.liquidation.setEnabled(not grouped)
        if self._loading_invoice:
            return
        # The lines are recomputed only when the choice changed: refreshing the
        # lists of an existing invoice must not overwrite them.
        if single or (grouped and self._selected_group_liquidation_ids() != grouped_before):
            self._apply_liquidation()

    def on_liquidation_selected(self):
        if self._loading_invoice or self.group_liquidations.isChecked() or not self.liquidation.currentData():
            return
        self._apply_liquidation()
        ship_id = self.shipment.currentData()
        if ship_id:
            self._set_date((self.repository.shipment_record_by_id(int(ship_id)) or {}).get('date'))

    def _selected_row(self) -> int:
        idx = self.table.currentRow()
        return idx if idx >= 0 else -1

    def _line_data(self, row: int) -> dict:
        return self.table.item(row, 0).data(Qt.UserRole) or {}

    def _set_row(self, row: int, data: dict):
        display = [
            data.get('description', ''),
            data.get('brand_label', ''),
            data.get('unit', ''),
            _format_qty_text(data.get('qty', ''), data.get('qty_display', '')),
            str(data.get('unit_price', '')),
            money(data.get('total', 0)),
        ]
        for col, value in enumerate(display):
            item = QTableWidgetItem(value)
            if col == 0:
                item.setData(Qt.UserRole, data)
            self.table.setItem(row, col, item)

    def add_line(self):
        advance_mode = self.multi_shipments.isChecked()
        seed = {'description': _default_invoice_line_description(advance=advance_mode)}
        if advance_mode:
            seed.update({'qty': 1, 'qty_display': 'ff', 'unit_price': 1, 'total': 0})
        dlg = InvoiceLineDialog(self.opts['brands'], seed, self, advance_mode=advance_mode)
        if dlg.exec():
            row = self.table.rowCount()
            self.table.insertRow(row)
            self._set_row(row, dlg.payload())
            self.recalc()

    def edit_line(self):
        row = self._selected_row()
        if row < 0:
            QMessageBox.warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        line_data = self._line_data(row)
        advance_mode = self.multi_shipments.isChecked() or _is_forfait_qty(str(line_data.get('qty_display') or ''))
        dlg = InvoiceLineDialog(self.opts['brands'], line_data, self, advance_mode=advance_mode)
        if dlg.exec():
            self._set_row(row, dlg.payload())
            self.recalc()

    def delete_line(self):
        row = self._selected_row()
        if row >= 0:
            self.table.removeRow(row)
            self.recalc()

    def prefill_from_shipment(self):
        if self.multi_shipments.isChecked():
            shipment_ids = self._selected_multi_shipment_ids()
        else:
            sid = self.shipment.currentData()
            shipment_ids = [int(sid)] if sid else []
        if not shipment_ids:
            QMessageBox.warning(self, tr('msg_selection'), tr('msg_select_linked_shipment'))
            return
        existing_shipments = {int(self._line_data(row).get('shipment_id') or 0) for row in range(self.table.rowCount())}
        first_record = None
        for shipment_id in shipment_ids:
            sh = self.repository.shipment_record_by_id(int(shipment_id))
            if not sh:
                continue
            if first_record is None:
                first_record = sh
                self._autofill_from_shipment(sh)
            if int(shipment_id) in existing_shipments:
                continue
            row = self.table.rowCount()
            self.table.insertRow(row)
            self._set_row(row, self._shipment_row_payload(sh, int(shipment_id)))
        if not first_record:
            return
        if not self.invoice_no.text().strip() and first_record.get('export_no'):
            self.invoice_no.setText(first_record.get('export_no'))
        self.recalc()

    def recalc_from_liquidation(self):
        self._apply_liquidation(toast=True, keep_text=True)

    def refresh_from_liquidation(self):
        self._apply_liquidation(toast=False, keep_text=True)

    def _apply_liquidation(self, toast: bool = False, keep_text: bool = False):
        """Compute the first line from the selected liquidation(s).

        The other lines were added by the user (deduction of an advance, extra
        costs) and stay, as when a saved liquidation updates its invoice.
        """
        liquidation_ids = self._selected_liquidation_ids()
        if not liquidation_ids:
            if toast:
                QMessageBox.information(self, tr('lbl_liquidation'), tr('msg_no_liquidation_selected'))
            return
        seed = self._line_data(0) if keep_text and self.table.rowCount() else None
        try:
            payload = self.repository.grouped_liquidation_invoice_payload(liquidation_ids) or {}
            line_data = self.repository.liquidation_invoice_line(payload, seed)
            if not line_data:
                raise ValueError(tr('msg_qty_missing_for_liq'))
        except ValueError as exc:
            QMessageBox.warning(self, tr('lbl_liquidation'), str(exc))
            return
        if self.table.rowCount() == 0:
            self.table.insertRow(0)
        self._set_row(0, line_data)
        self._set_header(
            company=payload.get('company_name') or '',
            client=payload.get('client_name') or payload.get('partner_name') or '',
            currency=payload.get('currency_code') or '',
            shipment_id=payload.get('shipment_id'),
        )
        if payload.get('shipment_id') and self.multi_shipments.isChecked():
            self._set_multi_shipment_ids([int(payload['shipment_id']), *self._selected_multi_shipment_ids()])
        self.recalc()
        if toast:
            QMessageBox.information(self, tr('lbl_liquidation'), tr('msg_liq_recalc_done'))

    def _load(self):
        rec = self.repository.invoice_record_by_id(self.invoice_id)
        if not rec:
            return
        shipment_ids = [int(x) for x in rec.get('linked_shipment_ids') or []]
        liquidation_ids = [int(x) for x in rec.get('linked_liquidation_ids') or []]
        self._own_shipment_ids = set(shipment_ids)
        self._loading_invoice = True
        try:
            self.invoice_no.setText(rec.get('invoice_no', ''))
            self._set_date(rec.get('date'))
            self.recipient_mode.setCurrentIndex(1 if str(rec.get('invoice_recipient_mode') or '').lower() == 'partner' else 0)
            select_text(self.currency, rec.get('currency_code'))
            select_text(self.status, rec.get('status_label'))
            self.multi_shipments.setChecked(
                len(shipment_ids) > 1
                or any(_is_forfait_qty(str(item.get('qty_display') or '')) for item in rec.get('items', []))
            )
            self.group_liquidations.setChecked(len(liquidation_ids) > 1)
            self._set_header(
                company=rec.get('company_name') or '',
                client=rec.get('client_name') or '',
                shipment_id=rec.get('shipment_id'),
            )
            self._set_multi_shipment_ids(shipment_ids)
            self.refresh_liquidation_choices()
            self._set_group_liquidation_ids(liquidation_ids)
            self._select_id(self.liquidation, liquidation_ids[0] if len(liquidation_ids) == 1 else None)
            self.vat.setValue(float(rec.get('vat_rate') or 0))
            self.discount.setValue(float(rec.get('discount_rate') or 0))
            self.is_ht.setChecked(bool(rec.get('is_ht')))
            self.linked_from_shipment.setChecked(bool(rec.get('linked_from_shipment')))
            self.notes.setPlainText(rec.get('notes', '') or '')
            self.table.setRowCount(0)
            for item in rec.get('items', []):
                row = self.table.rowCount()
                self.table.insertRow(row)
                self._set_row(row, item)
        finally:
            self._loading_invoice = False
        self.recalc()

    def payload(self) -> dict:
        if self.multi_shipments.isChecked():
            shipment_ids = self._selected_multi_shipment_ids()
            ship_id = shipment_ids[0] if shipment_ids else None
        else:
            ship_id = self.shipment.currentData()
            shipment_ids = [int(ship_id)] if ship_id else []
        items = []
        for row in range(self.table.rowCount()):
            items.append(self._line_data(row))
        liquidation_ids = self._selected_liquidation_ids()
        return {
            'company_name': self.company.currentText(),
            'invoice_no': self.invoice_no.text(),
            'date': date_value(self.date),
            'client_name': self.client.currentText(),
            'invoice_recipient_mode': 'partner' if self._recipient_is_partner() else 'client',
            'currency_code': self.currency.currentText(),
            'status_label': self.status.currentText(),
            'shipment_id': ship_id,
            'shipment_ids': shipment_ids,
            'advance_invoice': self.multi_shipments.isChecked(),
            'liquidation_id': liquidation_ids[0] if liquidation_ids else None,
            'liquidation_ids': liquidation_ids,
            'linked_from_shipment': self.linked_from_shipment.isChecked() or bool(shipment_ids),
            'vat_rate': self.vat.value(),
            'discount_rate': self.discount.value(),
            'is_ht': self.is_ht.isChecked(),
            'notes': self.notes.toPlainText(),
            'items': items,
        }

    def recalc(self):
        ht = 0.0
        for row in range(self.table.rowCount()):
            ht += float(self._line_data(row).get('total') or 0)
        ttc = (ht * (1 - self.discount.value() / 100.0)) * (1 + (0 if self.is_ht.isChecked() else self.vat.value() / 100.0))
        self.total_lbl.setText(f"{tr('lbl_total_ttc')}: {isolated(money(ttc))}")

    def accept(self):
        try:
            self.saved_id = self.repository.save_invoice(self.payload(), self.mode, self.invoice_id)
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        super().accept()
