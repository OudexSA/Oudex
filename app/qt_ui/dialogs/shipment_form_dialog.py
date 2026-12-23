from __future__ import annotations

from PySide6.QtCore import QDate, QEvent, Qt
from PySide6.QtWidgets import (
    QAbstractSlider,
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..compat import show_error
from ..i18n import manager, set_widget_direction, tr
from .common import NoWheelComboBox, StatusComboBox, date_edit, line, select_text


class ShipmentFormDialog(QDialog):
    def __init__(self, repository, shipment_id: int | None = None, parent=None):
        super().__init__(parent)
        self.repository = repository
        self._i18n = manager()
        self.shipment_id = shipment_id
        self.mode = 'edit' if shipment_id else 'add'
        self.saved_id: int | None = None
        self._options = self.repository.shipment_form_options()

        self.setWindowTitle(tr('dlg_new_shipment') if self.mode == 'add' else tr('dlg_edit_shipment'))
        self.resize(980, 860)
        self.setMinimumSize(720, 520)   # a laptop screen has less than 760 points in height
        self.setWindowFlag(Qt.WindowMaximizeButtonHint, True)
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        try:
            from ..theme import build_stylesheet
            self.setStyleSheet(build_stylesheet())
        except Exception:
            pass

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); root.addWidget(scroll, 1)
        self.scroll_area = scroll
        content = QWidget(); scroll.setWidget(content)
        outer = QVBoxLayout(content); outer.setContentsMargins(18, 18, 18, 18); outer.setSpacing(14)

        self.title_lbl = QLabel(tr('dlg_shipment_title'))
        self.title_lbl.setObjectName('SectionTitle')
        outer.addWidget(self.title_lbl)

        self._build_general_section(outer)
        self._build_transport_section(outer)
        self._build_product_section(outer)
        self._build_finance_section(outer)
        self._build_notes_section(outer)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.Save).setObjectName('PrimaryAction')
        root.addWidget(self.buttons)

        self.dest_kind.currentIndexChanged.connect(self._reload_destination_options)
        self.dest_kind.currentIndexChanged.connect(self._apply_multi_clients_ui)
        self.sale_mode.currentTextChanged.connect(self._apply_multi_clients_ui)
        self.driver2_enabled.stateChanged.connect(self._toggle_driver2)
        self.multi_final_clients_enabled.stateChanged.connect(self._apply_multi_clients_ui)
        self._reload_destination_options()
        self._populate_final_clients()
        self._apply_multi_clients_ui()
        self._toggle_driver2()
        if self.mode == 'edit' and self.shipment_id:
            self._load_record()

        self._i18n.langChanged.connect(self._on_lang_changed)
        self.retranslate_ui()

    def _on_lang_changed(self, _code: str) -> None:
        self.retranslate_ui()

    def showEvent(self, event):
        super().showEvent(event)
        self._install_wheel_guards()

    def _install_wheel_guards(self) -> None:
        for combo in self.findChildren(QComboBox):
            try:
                combo.installEventFilter(self)
            except Exception:
                pass
        for spin in self.findChildren(QAbstractSpinBox):
            try:
                spin.installEventFilter(self)
            except Exception:
                pass

    def _forward_wheel_to_scroll(self, event) -> bool:
        try:
            bar = self.scroll_area.verticalScrollBar()
            if not isinstance(bar, QAbstractSlider):
                return False
            delta = 0
            try:
                delta = int(event.angleDelta().y())
            except Exception:
                delta = 0
            if delta == 0:
                try:
                    delta = int(event.pixelDelta().y())
                except Exception:
                    delta = 0
            if delta == 0:
                return False
            step = max(int(bar.singleStep() or 0), 24)
            offset = int(round((delta / 120.0) * step * 3))
            if offset == 0:
                offset = step if delta > 0 else -step
            bar.setValue(bar.value() - offset)
            event.accept()
            return True
        except Exception:
            return False

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            if isinstance(obj, QComboBox):
                try:
                    if obj.view().isVisible():
                        return super().eventFilter(obj, event)
                except Exception:
                    pass
                if self._forward_wheel_to_scroll(event):
                    return True
            if isinstance(obj, QAbstractSpinBox):
                if self._forward_wheel_to_scroll(event):
                    return True
        return super().eventFilter(obj, event)

    def _section(self, title_key: str) -> tuple[QWidget, QFormLayout]:
        card = QFrame(); card.setObjectName('PanelCard')
        lay = QVBoxLayout(card); lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(12)
        ttl = QLabel(tr(title_key)); ttl.setObjectName('SectionTitle'); ttl.setProperty('section_key', title_key)
        lay.addWidget(ttl)
        form = QFormLayout(); form.setLabelAlignment(Qt.AlignLeft); form.setHorizontalSpacing(20); form.setVerticalSpacing(10)
        lay.addLayout(form)
        return card, form

    def _build_general_section(self, outer: QVBoxLayout) -> None:
        card, form = self._section('shipment_sec_general')
        self.export_no = line()
        self.date_edit = date_edit()
        self.company = NoWheelComboBox(); self.company.addItems(self._options['companies'])
        self.dest_kind = NoWheelComboBox()
        self.dest_kind.addItem(tr('shipment_dest_client'), 'CLIENT')
        self.dest_kind.addItem(tr('shipment_dest_partner'), 'PARTNER')
        self.dest_name = NoWheelComboBox(); self.dest_name.setEditable(False)
        self.sale_mode = NoWheelComboBox(); self.sale_mode.addItems(self._options['sale_modes'])
        self.multi_final_clients_enabled = QCheckBox(tr('lbl_multi_final_clients_toggle'))
        self.final_clients_label = QLabel(tr('lbl_final_clients'))
        self.final_clients_list = QListWidget()
        self.final_clients_list.setMinimumHeight(110)
        form.addRow(tr('lbl_shipment_num'), self.export_no)
        form.addRow(tr('lbl_date'), self.date_edit)
        form.addRow(tr('lbl_company'), self.company)
        form.addRow(tr('lbl_dest_type'), self.dest_kind)
        form.addRow(tr('lbl_dest'), self.dest_name)
        form.addRow(tr('lbl_sale_mode'), self.sale_mode)
        form.addRow('', self.multi_final_clients_enabled)
        form.addRow(self.final_clients_label, self.final_clients_list)
        outer.addWidget(card)

    def _build_transport_section(self, outer: QVBoxLayout) -> None:
        card, form = self._section('shipment_sec_transport')
        self.truck_no = line(); self.trailer_no = line(); self.plomb = line(); self.driver_name = line(); self.driver_phone = line()
        self.driver2_enabled = QCheckBox(tr('lbl_driver2_toggle')); self.driver2_name = line(); self.driver2_phone = line()
        self.destination_text = NoWheelComboBox(); self.destination_text.setEditable(False); self.destination_text.addItems([''] + self._options.get('cities', []))
        form.addRow(tr('lbl_truck'), self.truck_no)
        form.addRow(tr('lbl_trailer'), self.trailer_no)
        form.addRow(tr('lbl_seal'), self.plomb)
        form.addRow(tr('lbl_driver1'), self.driver_name)
        form.addRow(tr('lbl_driver1_tel'), self.driver_phone)
        form.addRow('', self.driver2_enabled)
        row = QWidget(); row_l = QHBoxLayout(row); row_l.setContentsMargins(0, 0, 0, 0); row_l.setSpacing(8); row_l.addWidget(self.driver2_name, 1); row_l.addWidget(self.driver2_phone, 1)
        form.addRow(tr('lbl_driver2'), row)
        form.addRow(tr('lbl_delivery'), self.destination_text)
        outer.addWidget(card)

    def _build_product_section(self, outer: QVBoxLayout) -> None:
        card, form = self._section('shipment_sec_product')
        self.commodity = NoWheelComboBox(); self.commodity.addItems([''] + self._options.get('merchandise_types', []))
        self.brand = NoWheelComboBox(); self.brand.addItems([''] + self._options['brands'])
        self.package_type = NoWheelComboBox(); self.package_type.addItems([''] + self._options.get('package_types', []))
        self.box_count = line(); self.gross_weight = line(); self.arrival_weight = line()
        self.status = StatusComboBox([''] + self._options['statuses'])
        form.addRow(tr('lbl_merch_type'), self.commodity)
        form.addRow(tr('lbl_brand'), self.brand)
        form.addRow(tr('lbl_packaging'), self.package_type)
        form.addRow(tr('lbl_packages'), self.box_count)
        form.addRow(tr('lbl_gross_weight'), self.gross_weight)
        form.addRow(tr('lbl_net_weight'), self.arrival_weight)
        form.addRow(tr('lbl_status'), self.status)
        outer.addWidget(card)

    def _build_finance_section(self, outer: QVBoxLayout) -> None:
        # Keep hidden fields for compatibility with existing records and repository payloads,
        # without exposing them in the "new shipment" form.
        self.unit_price = line()
        self.unit_price.hide()
        self.currency = NoWheelComboBox()
        self.currency.addItems([''] + self._options['currencies'])
        self.currency.hide()

    def _build_notes_section(self, outer: QVBoxLayout) -> None:
        card, form = self._section('shipment_sec_notes')
        self.notes = QPlainTextEdit(); self.notes.setMinimumHeight(120)
        form.addRow(tr('lbl_notes'), self.notes)
        outer.addWidget(card)
        outer.addStretch(1)

    def _reload_destination_options(self) -> None:
        current = self.dest_name.currentText().strip()
        self.dest_name.clear()
        items = self._options['partners'] if self._is_partner_destination() else self._options['clients']
        self.dest_name.addItems(items)
        if current:
            idx = self.dest_name.findText(current)
            if idx >= 0:
                self.dest_name.setCurrentIndex(idx)

    def _is_partner_destination(self) -> bool:
        return self.dest_kind.currentData() == 'PARTNER'

    def _populate_final_clients(self, selected_names: list[str] | None = None) -> None:
        selected = {str(name or '').strip() for name in (selected_names or []) if str(name or '').strip()}
        self.final_clients_list.clear()
        # An archived client already chosen for this shipment stays in the list.
        names = [str(name or '').strip() for name in self._options.get('final_clients', [])]
        for clean in [*names, *sorted(selected.difference(names))]:
            if not clean:
                continue
            item = QListWidgetItem(clean)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            item.setCheckState(Qt.Checked if clean in selected else Qt.Unchecked)
            self.final_clients_list.addItem(item)

    def _selected_final_clients(self) -> list[str]:
        out: list[str] = []
        for row in range(self.final_clients_list.count()):
            item = self.final_clients_list.item(row)
            if item and item.checkState() == Qt.Checked:
                name = (item.text() or '').strip()
                if name:
                    out.append(name)
        return out

    def _apply_multi_clients_ui(self, *_args) -> None:
        enabled = self._is_partner_destination() and (self.sale_mode.currentText() or '').strip() == 'Consignation'
        if not enabled and self.multi_final_clients_enabled.isChecked():
            self.multi_final_clients_enabled.blockSignals(True)
            self.multi_final_clients_enabled.setChecked(False)
            self.multi_final_clients_enabled.blockSignals(False)
        self.multi_final_clients_enabled.setEnabled(enabled)
        list_enabled = enabled and self.multi_final_clients_enabled.isChecked()
        self.final_clients_label.setVisible(enabled)
        self.final_clients_list.setVisible(enabled)
        self.final_clients_list.setEnabled(list_enabled)

    def _toggle_driver2(self) -> None:
        enabled = self.driver2_enabled.isChecked()
        self.driver2_name.setEnabled(enabled)
        self.driver2_phone.setEnabled(enabled)

    def _load_record(self) -> None:
        record = self.repository.shipment_record_by_id(int(self.shipment_id))
        if not record:
            return
        self.export_no.setText(record.get('export_no') or '')
        dt = QDate.fromString(record.get('date') or '', 'yyyy-MM-dd')
        if dt.isValid():
            self.date_edit.setDate(dt)
        select_text(self.company, record.get('company_name'))
        self.dest_kind.setCurrentIndex(max(0, self.dest_kind.findData(record.get('dest_kind'))))
        self._reload_destination_options()
        select_text(self.dest_name, record.get('dest_name'))
        select_text(self.sale_mode, record.get('sale_mode') or 'Non défini')
        self.truck_no.setText(record.get('truck_no') or '')
        self.trailer_no.setText(record.get('trailer_no') or '')
        self.plomb.setText(record.get('plomb') or '')
        self.driver_name.setText(record.get('driver_name') or '')
        self.driver_phone.setText(record.get('driver_phone') or '')
        self.driver2_enabled.setChecked(bool(record.get('driver2_enabled')))
        self.driver2_name.setText(record.get('driver2_name') or '')
        self.driver2_phone.setText(record.get('driver2_phone') or '')
        select_text(self.destination_text, record.get('destination_text'))
        select_text(self.commodity, record.get('commodity'))
        select_text(self.package_type, record.get('package_type'))
        select_text(self.brand, record.get('brand_label'))
        self.box_count.setText('' if record.get('box_count') is None else str(record.get('box_count')))
        self.gross_weight.setText('' if record.get('gross_weight') is None else str(record.get('gross_weight')))
        self.arrival_weight.setText('' if record.get('arrival_weight') is None else str(record.get('arrival_weight')))
        select_text(self.status, record.get('status_label'))
        self.unit_price.setText('' if record.get('unit_price') is None else str(record.get('unit_price')))
        select_text(self.currency, record.get('currency_code'))
        self.notes.setPlainText(record.get('notes') or '')
        self._populate_final_clients(record.get('final_client_names') or [])
        self.multi_final_clients_enabled.setChecked(bool(record.get('multi_final_clients_enabled')))
        self._apply_multi_clients_ui()
        self._toggle_driver2()

    def retranslate_ui(self) -> None:
        set_widget_direction(self)
        self.setWindowTitle(tr('dlg_new_shipment') if self.mode == 'add' else tr('dlg_edit_shipment'))
        self.title_lbl.setText(tr('dlg_shipment_title'))
        for lbl in self.findChildren(QLabel):
            key = lbl.property('section_key')
            if key:
                lbl.setText(tr(str(key)))
        try:
            self.buttons.button(QDialogButtonBox.Save).setText(tr('btn_save'))
            self.buttons.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))
        except Exception:
            pass
        self.dest_kind.setItemText(0, tr('shipment_dest_client'))
        self.dest_kind.setItemText(1, tr('shipment_dest_partner'))
        self.driver2_enabled.setText(tr('lbl_driver2_toggle'))
        self.multi_final_clients_enabled.setText(tr('lbl_multi_final_clients_toggle'))
        self.final_clients_label.setText(tr('lbl_final_clients'))

    def payload(self) -> dict:
        return {
            'export_no': self.export_no.text(), 'date': self.date_edit.date().toString('yyyy-MM-dd'), 'company_name': self.company.currentText(),
            'dest_kind': self.dest_kind.currentData(), 'dest_name': self.dest_name.currentText(), 'sale_mode': self.sale_mode.currentText(),
            'truck_no': self.truck_no.text(), 'trailer_no': self.trailer_no.text(), 'plomb': self.plomb.text(), 'driver_name': self.driver_name.text(),
            'driver_phone': self.driver_phone.text(), 'driver2_enabled': self.driver2_enabled.isChecked(), 'driver2_name': self.driver2_name.text(),
            'driver2_phone': self.driver2_phone.text(), 'destination_text': self.destination_text.currentText(), 'commodity': self.commodity.currentText(),
            'package_type': self.package_type.currentText(), 'brand_label': self.brand.currentText(), 'box_count': self.box_count.text(),
            'gross_weight': self.gross_weight.text(), 'arrival_weight': self.arrival_weight.text(),
            'status_label': self.status.currentText(), 'unit_price': self.unit_price.text(), 'currency_code': self.currency.currentText(),
            'multi_final_clients_enabled': self.multi_final_clients_enabled.isChecked(), 'final_client_names': self._selected_final_clients(),
            'notes': self.notes.toPlainText(),
        }

    def save(self) -> None:
        try:
            sid = self.repository.save_shipment(self.payload(), mode=self.mode, shipment_id=self.shipment_id)
        except ValueError as e:
            show_error(self, tr('msg_validation'), str(e))
            return
        except Exception as e:
            show_error(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        self.saved_id = sid
        self.accept()


class ReceiveShipmentDialog(QDialog):
    def __init__(self, repository, shipment_id: int, parent=None):
        super().__init__(parent)
        self.repository = repository
        self._i18n = manager()
        self.shipment_id = int(shipment_id)
        self.resize(420, 220)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        self.hint_lbl = QLabel()
        root.addWidget(self.hint_lbl)
        self.weight = line()
        root.addWidget(self.weight)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.Save).setObjectName('PrimaryAction')
        root.addWidget(self.buttons)

        self._i18n.langChanged.connect(self._on_lang_changed)
        self.retranslate_ui()

    def _on_lang_changed(self, _code: str) -> None:
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        set_widget_direction(self)
        self.setWindowTitle(tr('dlg_receive_shipment'))
        self.hint_lbl.setText(tr('lbl_receive_weight_hint'))
        self.weight.setPlaceholderText(tr('lbl_example_weight'))
        try:
            self.buttons.button(QDialogButtonBox.Save).setText(tr('btn_validate'))
            self.buttons.button(QDialogButtonBox.Cancel).setText(tr('btn_cancel'))
        except Exception:
            pass

    def save(self) -> None:
        try:
            self.repository.receive_shipment(self.shipment_id, self.weight.text())
        except ValueError as e:
            QMessageBox.warning(self, tr('msg_validation'), str(e))
            return
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        self.accept()
