from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QGridLayout, QLabel, QSizePolicy, QWidget

from ..models.table_model import RecordTableModel
from ..services.repositories import money, money_totals
from ..widgets.cards import MetricCard
from ..widgets.table import DataTable
from .base_page import BasePage
from ..i18n import tr


class DashboardPage(BasePage):
    page_title = 'Tableau de bord'
    page_title_key = 'page_dashboard_title'
    page_description = 'Vue synthétique du cycle export : expéditions, liquidations, factures, paiements et dettes.'
    page_description_key = 'page_dashboard_desc'

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self._company_cards: list[MetricCard] = []
        self._metric_cards: list[MetricCard] = []

        self.company_host = QWidget()
        self.company_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.company_layout = QGridLayout(self.company_host)
        self.company_layout.setContentsMargins(16, 0, 16, 0)
        self.company_layout.setSpacing(12)
        self.root_layout.addWidget(self.company_host)

        self.metric_host = QWidget()
        self.metric_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.metric_layout = QGridLayout(self.metric_host)
        self.metric_layout.setContentsMargins(16, 0, 16, 0)
        self.metric_layout.setSpacing(12)
        self.root_layout.addWidget(self.metric_host)

        self.shipments_label = QLabel(tr('page_dashboard_section_shipments'))
        self.shipments_label.setObjectName('SectionTitle')
        self.root_layout.addWidget(self.shipments_label)

        self.shipment_table = DataTable()
        self.shipment_model = RecordTableModel([
            {'key': 'export_no', 'title': 'Expédition', 'title_key': 'col_export_no_short', 'width': 130},
            {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 110},
            {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 185},
            {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'least': 180, 'stretch': True},
            {'key': 'trailer', 'title': 'Remorque', 'title_key': 'col_trailer', 'width': 130},
            {'key': 'status', 'title': 'Statut', 'title_key': 'col_status', 'stretch': True},
            {'key': 'gross_weight', 'title': 'Poids brut', 'title_key': 'col_gross_weight', 'align': 'right', 'width': 110},
        ])
        self.shipment_table.setModel(self.shipment_model)
        self.shipment_table.apply_columns(self.shipment_model.columns)
        self.root_layout.addWidget(self.shipment_table, 1)

        self.invoices_label = QLabel(tr('page_dashboard_section_invoices'))
        self.invoices_label.setObjectName('SectionTitle')
        self.root_layout.addWidget(self.invoices_label)

        self.invoice_table = DataTable()
        self.invoice_model = RecordTableModel([
            {'key': 'invoice_no', 'title': 'Facture', 'title_key': 'col_invoice_short', 'width': 190},
            {'key': 'date', 'title': 'Date', 'title_key': 'col_date', 'width': 110},
            {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 185},
            {'key': 'client', 'title': 'Client', 'title_key': 'col_client', 'least': 180, 'stretch': True},
            {'key': 'status', 'title': 'Statut', 'title_key': 'col_status', 'width': 120},
            {'key': 'total_ttc', 'title': 'Total TTC', 'title_key': 'lbl_total_ttc', 'align': 'right', 'format': money, 'width': 120},
        ])
        self.invoice_table.setModel(self.invoice_model)
        self.invoice_table.apply_columns(self.invoice_model.columns)
        self.root_layout.addWidget(self.invoice_table, 1)

        self.refresh()

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _configure_grid_columns(self, layout: QGridLayout, column_count: int, max_columns: int = 5) -> None:
        for idx in range(max_columns):
            layout.setColumnStretch(idx, 1 if idx < column_count else 0)

    def _card_columns(self, item_count: int, max_columns: int = 5) -> int:
        if item_count <= 0:
            return 1
        if item_count <= max_columns:
            return item_count
        return 3

    def _populate_grid(self, layout: QGridLayout, cards: list[MetricCard], max_columns: int = 5) -> None:
        columns = self._card_columns(len(cards), max_columns=max_columns)
        self._configure_grid_columns(layout, columns, max_columns=max(max_columns, columns))
        for idx, card in enumerate(cards):
            layout.addWidget(card, idx // columns, idx % columns)
        self._lock_card_grid_height(layout, cards, columns)

    def _stable_card_height(self, cards: list[MetricCard]) -> int:
        if not cards:
            return 82
        # Never use the current rendered height here. During page switches or
        # global search refreshes Qt can temporarily stretch hidden widgets and
        # that polluted value was being saved as a fixed card height.
        hinted = max(card.sizeHint().height() for card in cards)
        return max(78, min(104, hinted))

    def _lock_card_grid_height(self, layout: QGridLayout, cards: list[MetricCard], columns: int) -> None:
        if not cards:
            return
        columns = max(1, columns)
        row_count = (len(cards) + columns - 1) // columns
        card_height = self._stable_card_height(cards)
        for card in cards:
            card.setFixedHeight(card_height)
        margins = layout.contentsMargins()
        spacing = max(0, layout.verticalSpacing())
        host_height = (
            margins.top()
            + margins.bottom()
            + (row_count * card_height)
            + (max(0, row_count - 1) * spacing)
        )
        parent = layout.parentWidget()
        if parent is not None:
            parent.setFixedHeight(host_height)

    def _table_height_for_rows(self, table: DataTable, visible_rows: int) -> int:
        visible_rows = max(1, visible_rows)
        header_height = max(34, table.horizontalHeader().height())
        row_height = max(30, table.verticalHeader().defaultSectionSize())
        frame_height = table.frameWidth() * 2
        return header_height + (visible_rows * row_height) + frame_height + 8

    def _sync_metric_card_heights(self) -> None:
        if self._company_cards:
            self._lock_card_grid_height(
                self.company_layout,
                self._company_cards,
                self._card_columns(len(self._company_cards), max_columns=5),
            )
        if self._metric_cards:
            self._lock_card_grid_height(
                self.metric_layout,
                self._metric_cards,
                self._card_columns(len(self._metric_cards), max_columns=5),
            )

    def _amount(self, rows: list[dict], key: str) -> str:
        text = money_totals(rows, key)
        return text if text[-1].isalpha() else f'{text} \u20ac'

    def refresh(self) -> None:
        db = self.repository.db
        self._clear_layout(self.company_layout)
        self._clear_layout(self.metric_layout)

        company_rows = db.q(
            """
            SELECT IFNULL(co.name,?) AS name, COUNT(*) AS cnt
              FROM shipments s
              LEFT JOIN companies co ON co.id=s.company_id
             WHERE IFNULL(s.active,1)=1
             GROUP BY IFNULL(co.name,?)
             ORDER BY name
            """,
            [tr('none_company'), tr('none_company')],
        )
        company_cards: list[MetricCard] = []
        for row in company_rows:
            company_cards.append(
                MetricCard(
                    f"{tr('metric_expeditions')} - {str(row['name'] or tr('none_company'))}",
                    str(int(row['cnt'] or 0)),
                    tr('metric_shipments_count'),
                )
            )
        if not company_rows:
            company_cards.append(MetricCard(tr('metric_expeditions'), '0', tr('metric_no_data')))
        self._populate_grid(self.company_layout, company_cards, max_columns=5)
        self._company_cards = company_cards

        # One row per currency: amounts in different currencies are not added together.
        liquidations = [dict(row) for row in db.q(
            """
            SELECT IFNULL(cu.code,'') AS currency,
                   SUM(
                       IFNULL(pl.gross_sales,0)
                       - (IFNULL(pl.gross_sales,0) * IFNULL(pl.commercial_discount_rate,0) / 100.0)
                       - IFNULL(pl.manual_fees,0)
                       + IFNULL(pl.tva_amount,0)
                   ) AS total,
                   SUM(IFNULL(pl.net_amount,0)) AS net,
                   SUM(IFNULL(pl.commission_amount,0)) AS commission
              FROM partner_liquidations pl
              LEFT JOIN currencies cu ON cu.id=pl.currency_id
             WHERE IFNULL(pl.active,1)=1
             GROUP BY IFNULL(cu.code,'')
            """
        )]
        payments = [dict(row) for row in db.q(
            """
            SELECT IFNULL(cu.code,'') AS currency, SUM(IFNULL(p.amount,0)) AS paid
              FROM payments p
              LEFT JOIN currencies cu ON cu.id=p.currency_id
             WHERE IFNULL(p.active,1)=1
             GROUP BY IFNULL(cu.code,'')
            """
        )]
        remaining = [{'currency': row['currency'], 'due': row['net']} for row in liquidations]
        remaining += [{'currency': row['currency'], 'due': -row['paid']} for row in payments]
        metrics = [
            (tr('metric_liq_total'), self._amount(liquidations, 'total'), tr('metric_liq_total_sub')),
            (tr('metric_liq_net'), self._amount(liquidations, 'net'), tr('metric_liq_net_sub')),
            (tr('metric_liq_comm'), self._amount(liquidations, 'commission'), tr('metric_liq_comm_sub')),
            (tr('metric_received_payments'), self._amount(payments, 'paid'), tr('metric_payments_total_sub')),
            (tr('metric_remaining_to_collect'), self._amount(remaining, 'due'), tr('metric_remaining_to_collect_sub')),
        ]
        metric_cards = [MetricCard(title, value, subtitle) for title, value, subtitle in metrics]
        self._populate_grid(self.metric_layout, metric_cards, max_columns=5)
        self._metric_cards = metric_cards
        QTimer.singleShot(0, self, self._sync_metric_card_heights)

        visible_rows = 4 if len(company_cards) > 5 else 5
        recent_limit = 10
        shipment_rows = self.repository.recent_shipments(recent_limit)
        invoice_rows = self.repository.recent_invoices(recent_limit)
        self.shipment_model.set_records(shipment_rows)
        self.invoice_model.set_records(invoice_rows)
        self.shipment_table.setFixedHeight(self._table_height_for_rows(self.shipment_table, visible_rows))
        self.invoice_table.setFixedHeight(self._table_height_for_rows(self.invoice_table, visible_rows))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self._sync_metric_card_heights)

    def retranslate_ui(self) -> None:
        self.shipments_label.setText(tr('page_dashboard_section_shipments'))
        self.invoices_label.setText(tr('page_dashboard_section_invoices'))
        self.shipment_table.apply_columns(self.shipment_model.columns)
        self.invoice_table.apply_columns(self.invoice_model.columns)
        self.refresh()
