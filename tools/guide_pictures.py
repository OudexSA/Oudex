"""The pictures of a user guide, with invented data and numbered marks.

usage: python tools/guide_pictures.py LANGUAGE FOLDER

Writes one PNG per window and ``pictures.json``: the size of each picture and the place of its marks,
in percent. The marks are drawn by the guide itself, so they stay sharp and follow the direction of
the text. Started by tools/make_user_guides.py, once per language.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ['QT_SCALE_FACTOR'] = '1.5'   # sharp on paper
sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_screenshots as shots  # noqa: E402  (first: temporary data, no network)

from PySide6.QtCore import QDate, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtWidgets import QCheckBox, QWidget  # noqa: E402

from app.invoice_template_export import export_invoice_pdf  # noqa: E402
from app.liquidation_pdf import generate_liquidation_pdf  # noqa: E402
from app.qt_ui.compat import apply_theme  # noqa: E402
from app.qt_ui.dialogs.company_form_dialog import CompanyFormDialog  # noqa: E402
from app.qt_ui.dialogs.invoice_form_dialog import InvoiceFormDialog, InvoiceLineDialog  # noqa: E402
from app.qt_ui.dialogs.liquidation_form_dialog import LiquidationFormDialog, LiquidationSaleLineDialog  # noqa: E402
from app.qt_ui.dialogs.ops_dialogs import CarrierDebtFormDialog, CustomsFormDialog  # noqa: E402
from app.qt_ui.dialogs.partner_form_dialog import PartnerFormDialog  # noqa: E402
from app.qt_ui.dialogs.payment_form_dialog import PaymentFormDialog  # noqa: E402
from app.qt_ui.dialogs.shipment_form_dialog import ReceiveShipmentDialog, ShipmentFormDialog  # noqa: E402
from app.qt_ui.i18n import is_rtl  # noqa: E402
from app.qt_ui.pages.payments_page import PaymentAccountingReportDialog  # noqa: E402
from app.qt_ui.widgets.attachments import AttachmentExportDialog, AttachmentManagerDialog  # noqa: E402

WINDOW = (1366, 768)


def _area(root: QWidget, widgets) -> QRect:
    """What the widgets cover together, in the picture of the window."""
    area = QRect()
    for widget in widgets:
        place = QRect(widget.mapTo(root, QPoint(0, 0)), widget.size())
        if isinstance(widget, QCheckBox):   # as wide as its text, not as its row
            width = min(place.width(), widget.sizeHint().width())
            place = QRect(place.right() + 1 - width if is_rtl() else place.x(), place.y(), width, place.height())
        area = area.united(place)
    return area.intersected(root.rect())


class GuidePictures(shots.Pictures):
    def __init__(self, language: str, folder: Path) -> None:
        self.folder, self.found = folder, {}
        shots.PAGE_SIZE = WINDOW
        super().__init__(language)

    # -- one picture --------------------------------------------------------
    def keep(self, name: str, widget: QWidget, size: tuple[int, int], marks=()) -> None:
        picture = shots.picture_of(widget, size)
        picture.save(self.folder / f'{name}.png', optimize=True)
        places = []
        for number, marked in enumerate(marks, 1):
            fields = marked if isinstance(marked, (list, tuple)) else [marked]
            area, width, height = _area(widget, fields), widget.width(), widget.height()
            if area.height() < 12:
                raise SystemExit(f'{name}: field {number} is not in the picture')
            # The number is where the reading starts, but it must not hide a box to tick.
            at_start = not any(isinstance(field, QCheckBox) for field in fields)
            places.append([*(round(value, 2) for value in (
                100 * area.x() / width, 100 * area.y() / height, 100 * area.width() / width, 100 * area.height() / height)),
                ('left' if at_start != is_rtl() else 'right') + ('' if at_start else ' out')])
        self.found[name] = {'width': widget.width(), 'height': widget.height(), 'marks': places}

    def show_page(self, name: str, key: str, marks=lambda _page: (), size: tuple[int, int] = WINDOW) -> None:
        host = self.window._page_map[key]
        self.window.switchTo(host)
        shots.picture_of(self.window, size)   # laid out before the marks are measured
        self.keep(name, self.window, size, marks(host._page))

    def show_form(self, name: str, dialog: QWidget, size: tuple[int, int], marks=lambda _dialog: (), prepare=None) -> None:
        dialog.setWindowState(Qt.WindowNoState)
        dialog.setMinimumSize(0, 0)
        shots.picture_of(dialog, size)   # laid out before it is filled, scrolled and measured
        if prepare:
            prepare(dialog)
            shots.picture_of(dialog, size)
        self.keep(name, dialog, size, marks(dialog))
        shots.support.discard(dialog)

    def show_paper(self, name: str, path: Path) -> None:
        """The first page of a document that the program makes."""
        import pypdfium2

        document = pypdfium2.PdfDocument(path)
        picture = document[0].render(scale=2.2).to_pil().convert('RGB')
        document.close()
        picture.save(self.folder / f'{name}.png', optimize=True)
        self.found[name] = {'width': picture.width, 'height': picture.height, 'marks': []}

    # -- all of them --------------------------------------------------------
    def make(self) -> None:
        repo, window = self.repo, self.window
        side = window._sidebar_search
        lists = lambda page: (  # noqa: E731
            page.action_buttons, list(page.filter_widgets.values()), page.attach_count_label,
            page.summary_label, page.table)
        item = lambda key: window.navigationInterface.widget(window._page_map[key].objectName())  # noqa: E731
        self.show_page('main_window', 'shipments', lambda page: (
            [window._save_nav_btn, item('partners')], side, [item('dashboard'), item('attachment_merge')],
            [window._lang_nav_btn, window._guide_nav_btn], item('settings'),
            page.action_layout.parentWidget(), page.filter_host, page.table))
        self.show_page('dashboard', 'dashboard', lambda page: (page.company_host, page.metric_host, page.shipment_table, page.invoice_table))
        self.references(repo, window)
        self.operations(repo, window, lists)
        self.payments(repo, window)
        self.monitoring(repo, window)
        self.documents(repo, window)
        self.administration()
        (self.folder / 'pictures.json').write_text(json.dumps(self.found, indent=1), encoding='utf-8')

    def references(self, repo, window) -> None:
        self.show_page('companies', 'partners', lambda page: (page.tabs.tabBar(), page.companies_page.action_buttons, page.companies_page.table))
        company = repo.db.val('SELECT MIN(id) FROM companies')
        self.show_form('company_form', CompanyFormDialog(repo, company, window), (1000, 560), lambda form: (
            [form.name, form.rc], [form.bank_name, form.swift], [form.invoice_template, form.template_hint], form.logo))
        tabs = window._page_map['partners']._page.tabs
        tabs.setCurrentIndex(1)
        self.show_page('clients', 'partners')
        partner = repo.db.val('SELECT MIN(id) FROM clients WHERE is_partner=1')
        self.show_form('client_form', PartnerFormDialog(repo, 'clients', partner, window), (1000, 680), lambda form: (form.name, form.is_partner))
        tabs.setCurrentIndex(4)
        window._page_map['partners']._page.reference_page.tabs.setCurrentIndex(5)   # statuses
        self.show_page('lists', 'partners')
        tabs.setCurrentIndex(0)

    def operations(self, repo, window, lists) -> None:
        consigned = next(row for row in repo.shipment_records() if row['trailer_no'] == 'R-1011')
        self.show_page('shipments', 'shipments', lambda page: (
            page.action_buttons[0], page.action_buttons[2], page.action_buttons[4:6], page.docs_filter.parentWidget(), page.attach_count_label))
        self.show_form('shipment_form', ShipmentFormDialog(repo, consigned['id'], parent=window), (1100, 860), lambda form: (
            form.export_no, form.dest_kind, form.dest_name, form.sale_mode, form.multi_final_clients_enabled, form.trailer_no))
        self.show_form('shipment_form_goods', ShipmentFormDialog(repo, consigned['id'], parent=window), (1100, 620), lambda form: (
            [form.commodity, form.package_type], [form.box_count, form.gross_weight], form.arrival_weight, form.status),
            lambda form: form.scroll_area.verticalScrollBar().setValue(10000))
        self.show_form('reception', ReceiveShipmentDialog(repo, consigned['id'], parent=window), (460, 190), prepare=lambda form: form.weight.setText('23180'))
        self.show_page('customs', 'customs', lists)
        customs = next(row for row in repo.customs_records() if row['trailer_no'] == 'R-1011')
        self.show_form('customs_form', CustomsFormDialog(repo, customs['id'], parent=window), (1000, 560), lambda form: (
            [form.company, form.client], form.trailer, form.supplier, [form.invoice_no, form.invoice_date], form.amount))
        self.show_page('liquidations', 'liquidations', lambda page: (
            page.action_buttons[3], page.action_buttons[4], page.action_buttons[5], list(page.filter_widgets.values())))
        liquidation = next(row for row in repo.liquidation_records() if row['trailer_no'] == 'R-1011')
        self.show_form('liquidation_form', LiquidationFormDialog(repo, liquidation['id'], parent=window), (1366, 1010), lambda form: (
            form.trailer, form.discount_rate, form.manual_fees, form.other_manual_fees, form.base_sale,
            form.customs_amount, form.net_amount, form.sales_table))
        line = {'description': 'Pastèque', 'boxes': 48, 'net_weight': 23180, 'gross_weight': 25340, 'unit_price': 0.62, 'amount': 14371.6}
        self.show_form('sale_line', LiquidationSaleLineDialog(repo, line, window), (640, 420))
        self.show_page('invoices', 'invoices', lambda page: (page.action_buttons[3], page.action_buttons[4], list(page.filter_widgets.values())))
        invoice = next(row for row in repo.invoice_records() if row['remorque'] == 'R-1011')
        self.show_form('invoice_form', InvoiceFormDialog(repo, invoice['id'], parent=window), (1366, 990), lambda form: (
            form.invoice_no, form.recipient_mode, form.shipment, form.liquidation, [form.multi_shipments, form.group_liquidations, form.linked_from_shipment, form.is_ht],
            [form.vat, form.discount], form.notes, [form.btn_from_shipment, form.btn_refresh_liq], form.total_lbl))
        self.show_form('advance_invoice', InvoiceFormDialog(repo, parent=window), (1366, 900), lambda form: (
            form.multi_shipments, form.multi_ship_table, form.btn_add), self.fill_advance)
        self.show_form('invoice_line', InvoiceLineDialog(repo.invoice_form_options()['brands'], {
            'description': 'Avance sur vente', 'qty': 1, 'qty_display': 'ff', 'unit_price': 5000, 'total': 5000}, window, advance_mode=True), (640, 380))
        paper = self.folder / 'invoice.pdf'
        with shots.support.real_home():
            export_invoice_pdf(repo.db, invoice['id'], str(paper))
        self.show_paper('printed_invoice', paper)
        paper.unlink()
        paper = self.folder / 'liquidation.pdf'
        generate_liquidation_pdf(repo, liquidation['id'], str(paper))
        self.show_paper('printed_liquidation', paper)
        paper.unlink()

    @staticmethod
    def fill_advance(form) -> None:
        form.company.setCurrentIndex(1)
        form.recipient_mode.setCurrentIndex(1)
        form.multi_shipments.setChecked(True)
        for row in range(min(2, form.multi_ship_table.rowCount())):
            form.multi_ship_table.item(row, 0).setCheckState(Qt.Checked)

    def payments(self, repo, window) -> None:
        self.show_page('payments', 'payments', lambda page: (page.action_buttons[3], page.action_buttons[4], list(page.filter_widgets.values())))
        rows = repo.payment_records()
        single = next(row['id'] for row in rows if row['invoice_no'] and 'multiple' not in row['payment_kind'])
        several = next(row['id'] for row in rows if 'multiple' in row['payment_kind'])
        self.show_form('payment_single', PaymentFormDialog(repo, single, parent=window), (1366, 660), lambda form: (
            form.kind, form.payer_type, form.invoice, form.amount, form.transfer_fee, form.received_bank_input))
        self.show_form('payment_multiple', PaymentFormDialog(repo, several, parent=window), (1366, 1010), lambda form: (
            form.kind, form.auto_fill_btn, form.invoice_allocs, form.shipment_allocs, form.alloc_total_lbl))
        self.show_form('accounting_report', PaymentAccountingReportDialog(repo, {'all_periods': False, 'date_from': '2026-01-01', 'date_to': '2026-03-31'}, window), (640, 330))

    def monitoring(self, repo, window) -> None:
        self.show_page('client_debts', 'client_debts', lambda page: (page.filter_host, page.table))
        self.show_page('carrier_debts', 'carrier_debts', lambda page: (page.action_buttons[0], page.table))
        window.switchTo(window._page_map['partner_view'])     # the page is made when it is first shown
        partner_page = window._page_map['partner_view']._page
        partner_page.tabs.setCurrentWidget(partner_page.windows['to_collect'])
        self.show_page('partner_view', 'partner_view', lambda page: (page.tabs.tabBar(), page.windows['to_collect'].tabs.tabBar(), page.windows['to_collect'].totals.action_buttons[0]))
        carrier = repo.carrier_debt_records()[0]

        def fill(form) -> None:
            for field, value in ((form.transport_cost, 3200), (form.advance1, 1500), (form.advance_fee1, 15), (form.advance2, 700)):
                field.setValue(value)
            form.closed_flag.setChecked(False)
            for date in (form.advance_date1, form.advance_date2):
                date.setDate(QDate(2026, 1, 20))
            for column, text in enumerate(('500', '10', '2026-02-02')):
                form.extra.item(0, column).setText(text)
        self.show_form('carrier_debt_form', CarrierDebtFormDialog(repo, carrier['shipment_id'], window), (1000, 860), lambda form: (
            form.transport_cost, form.advance1, form.closed_flag, form.extra), fill)

    def documents(self, repo, window) -> None:
        shipment = next(row for row in repo.shipment_records() if row['trailer_no'] == 'R-1011')
        self.show_form('attachments', AttachmentManagerDialog(repo, 'shipment', shipment['id'], shipment['export_no'], 'R-1011', window), (1000, 460), lambda form: (
            form.search_edit, form.doc_type_combo, form.btn_add, [form.btn_export, form.btn_export_all], form.list_widget),
            lambda form: form.list_widget.setCurrentRow(0))
        self.show_form('attachment_export', AttachmentExportDialog('shipment', 3, 30, repo.company_names(), repo.client_names(), parent=window), (600, 380))
        page = window._page_map['attachment_merge'].ensure_page()
        page._groups['shipments'][0].setChecked(True)
        page.reload_records()
        for row in (0, 1, 2):
            page.table.item(row, 0).setCheckState(Qt.Checked)
        self.show_page('merged_export', 'attachment_merge', lambda page: (
            [page.search_edit, page.client_combo], [cell for pair in page._groups.values() for cell in pair], page.doc_types_box,
            [page._buttons[1][0], page._buttons[2][0]], [page._buttons[3][0], page._buttons[4][0]], page.table))

    def administration(self) -> None:
        self.show_page('settings', 'settings', lambda page: (
            [button for button, key in page._buttons if not key.startswith(('settings_', 'palette_'))],
            [button for button, key in page._buttons if key.startswith('settings_')], list(page.palette_buttons.values()),
            [edit for _key, edit in page._path_rows], page.info_label), size=(1366, 880))
        dialog = self.update_window()
        self.show_form('updates', dialog, (1120, 720), lambda form: (form.btn_check, form.lbl_local_app, form.lbl_remote_data, form.btn_data, form.lbl_status))


def main(language: str, folder: str) -> int:
    shots.updater.LOCAL_MANIFESTS = ('manifest.json',)   # never the private one: the guides are published
    apply_theme(shots.support.qt_app(), dark=True)
    Path(folder).mkdir(parents=True, exist_ok=True)
    pictures = GuidePictures(language, Path(folder))
    try:
        pictures.make()
        assert is_rtl() == (language == 'ar')
    finally:
        pictures.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main(*sys.argv[1:]))
