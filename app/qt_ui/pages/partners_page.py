from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QTabWidget, QInputDialog

from ..compat import show_info, show_warning
from ..dialogs.company_form_dialog import CompanyFormDialog
from ..dialogs.partner_form_dialog import PartnerFormDialog
from .base_page import BasePage
from .data_page import DataPage
from ..i18n import tr


class PartnerTablePage(DataPage):
    columns = [
        {'key': 'name', 'title': 'Nom', 'title_key': 'col_name', 'width': 290},
        {'key': 'type', 'title': 'Type', 'title_key': 'col_type'},
        {'key': 'company', 'title': 'Société', 'title_key': 'col_company', 'width': 200},
        {'key': 'phone', 'title': 'Téléphone', 'title_key': 'col_phone'},
        {'key': 'email', 'title': 'E-mail', 'title_key': 'col_email', 'width': 220},
        {'key': 'country', 'title': 'Pays', 'title_key': 'col_country'},
    ]

    def __init__(self, repository, kind: str, title: str, parent=None):
        self.kind = kind
        self.page_title = title
        self.page_title_key = {'clients': 'partners_tab_clients', 'suppliers': 'partners_tab_suppliers', 'transporters': 'partners_tab_transporters'}.get(kind, '')
        self.page_description = 'Référentiel métier modernisé.'
        self.page_description_key = 'partners_desc_modern'
        super().__init__(repository, parent)
        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        danger = self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        danger.setObjectName('DangerBtn')
        self.finalize_action_bar()
        self.refresh()

    def reload_records(self) -> None:
        records = self.repository.partner_records(self.kind)
        self.apply_records(records)

    def _selected_id(self):
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def create_record(self):
        dlg = PartnerFormDialog(self.repository, self.kind, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, self.translated_page_title(), tr('msg_record_added'))

    def edit_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        dlg = PartnerFormDialog(self.repository, self.kind, rid, self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, self.translated_page_title(), tr('msg_record_updated'))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_delete_record_confirm')) != QMessageBox.Yes:
            return
        if not self._try_delete(lambda record_id: self.repository.deactivate_partner(self.kind, record_id), rid):
            return
        self.refresh(); show_info(self, self.translated_page_title(), tr('msg_record_disabled'))


class CompaniesPage(DataPage):
    page_title = 'Nos sociétés'
    page_title_key = 'partners_tab_companies'
    page_description = 'Gestion des sociétés exportatrices et de leurs paramètres de facturation.'
    page_description_key = 'partners_desc_companies'
    columns = [
        {'key': 'name', 'title': 'Société', 'title_key': 'col_company', 'width': 210},
        {'key': 'invoice_template', 'title': 'Template', 'title_key': 'col_template', 'width': 160},
        {'key': 'nif', 'title': 'NIF', 'title_key': 'col_nif', 'width': 110},
        {'key': 'rc', 'title': 'RC', 'title_key': 'col_rc', 'width': 190},
        {'key': 'bank_name', 'title': 'Banque', 'title_key': 'col_bank', 'width': 150},
        {'key': 'swift', 'title': 'SWIFT', 'title_key': 'col_swift'},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        danger = self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        danger.setObjectName('DangerBtn')
        self.finalize_action_bar()
        self.refresh()

    def reload_records(self) -> None:
        self.apply_records(self.repository.company_records())

    def _selected_id(self):
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def create_record(self):
        dlg = CompanyFormDialog(self.repository, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, self.translated_page_title(), tr('msg_company_added'))

    def edit_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_company'))
            return
        dlg = CompanyFormDialog(self.repository, rid, self)
        if self._exec_form_dialog(dlg):
            self.refresh(); show_info(self, self.translated_page_title(), tr('msg_company_updated'))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_company'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_delete_company_confirm')) != QMessageBox.Yes:
            return
        if not self._try_delete(self.repository.deactivate_company, rid):
            return
        self.refresh(); show_info(self, self.translated_page_title(), tr('msg_company_disabled'))


class ReferenceConfigPage(DataPage):
    columns = [
        {'key': 'id', 'title': 'N°', 'title_key': 'col_id_num', 'width': 90},
        {'key': 'value', 'title': 'Valeur', 'title_key': 'col_value'},
    ]

    def __init__(self, repository, kind: str, title: str, readonly: bool = False, parent=None):
        self.kind = kind
        self.page_title = title
        self.page_description = 'Liste de configuration.'
        self.page_description_key = 'partners_desc_config'
        self.readonly = readonly
        super().__init__(repository, parent)
        if not readonly:
            self.add_action_button('Ajouter', self.create_record, primary=True, text_key='btn_add')
            self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
            danger = self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
            danger.setObjectName('DangerBtn')
        self.finalize_action_bar()
        self.refresh()

    def reload_records(self) -> None:
        self.apply_records(self.repository.reference_config_records(self.kind))

    def _selected_id(self):
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def _ask_value(self, title: str, current: str = '') -> str | None:
        value, ok = QInputDialog.getText(self, self.translated_page_title(), title, text=current)
        if not ok:
            return None
        value = (value or '').strip()
        return value or None

    def create_record(self):
        value = self._ask_value(tr('msg_new_value'))
        if not value:
            return
        try:
            saved_id = self.repository.save_reference_config(self.kind, value)
            self.refresh(select_id=saved_id); show_info(self, self.translated_page_title(), tr('msg_value_added'))
        except Exception as exc:
            show_warning(self, self.translated_page_title(), str(exc))

    def edit_record(self):
        rid = self._selected_id()
        rec = self.selected_record()
        if not rid or not rec:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        value = self._ask_value(tr('msg_edit_value'), rec.get('value', ''))
        if not value:
            return
        try:
            saved_id = self.repository.save_reference_config(self.kind, value, rid)
            self.refresh(select_id=saved_id); show_info(self, self.translated_page_title(), tr('msg_value_updated'))
        except Exception as exc:
            show_warning(self, self.translated_page_title(), str(exc))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_delete_value_confirm')) != QMessageBox.Yes:
            return
        if not self._try_delete(lambda record_id: self.repository.deactivate_reference_config(self.kind, record_id), rid):
            return
        self.refresh(); show_info(self, self.translated_page_title(), tr('msg_value_deleted'))


# The lists of the configuration tab, in their order, with the translation key of their title.
REFERENCE_LISTS = {
    'cities': 'ref_cities',
    'currencies': 'ref_currencies',
    'payment_methods': 'ref_payment_methods',
    'units': 'ref_units',
    'expense_categories': 'ref_expense_categories',
    'shipment_statuses': 'ref_shipment_statuses',
    'supplier_categories': 'ref_supplier_categories',
    'brands': 'ref_brands',
    'clients_quick': 'ref_clients_quick',
    'merchandise_types': 'ref_merchandise_types',
}


class _TabbedPage(BasePage):
    """A page made of other pages, one per tab. Tabs that do not fit are reached with the arrows."""

    tabs_name = ''

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.pages = self._create_pages()
        self.tabs = QTabWidget()
        self.tabs.setObjectName(self.tabs_name)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        for page in self.pages:
            self.tabs.addTab(page, '')
        self.root_layout.addWidget(self.tabs, 1)
        self.retranslate_ui()

    def _create_pages(self) -> list[BasePage]:
        raise NotImplementedError

    def _tab_titles(self) -> list[str]:
        raise NotImplementedError

    def search_pages(self) -> list[BasePage]:
        return [found for page in self.pages for found in page.search_pages()]

    def refresh(self) -> None:
        for page in self.pages:
            page.refresh()
        if any(page.search_edit.text() for page in self.search_pages()):
            self._show_a_tab_with_results()

    def _show_a_tab_with_results(self) -> None:
        """The search covers every tab: do not leave the user in front of an empty one."""
        found = [any(page.proxy.rowCount() for page in tab.search_pages()) for tab in self.pages]
        if any(found) and not found[self.tabs.currentIndex()]:
            self.tabs.setCurrentIndex(found.index(True))

    def retranslate_ui(self) -> None:
        for index, title in enumerate(self._tab_titles()):
            self.tabs.setTabText(index, title.replace('&', '&&'))   # a single & underlines the next letter
            self.tabs.setTabToolTip(index, title)


class ReferenceListsPage(_TabbedPage):
    page_title = 'Listes / Configurations'
    page_title_key = 'partners_lists_title'
    page_description = 'Tables de référence utilisées dans les formulaires et listes.'
    page_description_key = 'partners_lists_desc'
    tabs_name = 'ReferenceInnerTabs'

    def _create_pages(self) -> list[BasePage]:
        specs = self.repository.reference_config_specs()
        pages = []
        for kind, title_key in REFERENCE_LISTS.items():
            page = ReferenceConfigPage(self.repository, kind, tr(title_key, specs[kind]['label']), readonly=bool(specs[kind].get('derived')))
            page.page_title_key = title_key
            pages.append(page)
        return pages

    def _tab_titles(self) -> list[str]:
        return [page.translated_page_title() for page in self.pages]


class PartnersPage(_TabbedPage):
    page_title = 'Référentiels commerciaux'
    page_title_key = 'partners_page_title'
    page_description = 'Sociétés, partenaires, fournisseurs, transporteurs et listes de configuration.'
    page_description_key = 'partners_page_desc'
    tabs_name = 'ReferenceOuterTabs'

    def _create_pages(self) -> list[BasePage]:
        self.companies_page = CompaniesPage(self.repository)
        self.clients_page = PartnerTablePage(self.repository, 'clients', tr('partners_tab_clients'))
        self.suppliers_page = PartnerTablePage(self.repository, 'suppliers', tr('partners_tab_suppliers'))
        self.transporters_page = PartnerTablePage(self.repository, 'transporters', tr('partners_tab_transporters'))
        self.reference_page = ReferenceListsPage(self.repository)
        return [self.companies_page, self.clients_page, self.suppliers_page, self.transporters_page, self.reference_page]

    def _tab_titles(self) -> list[str]:
        return [tr(f'partners_tab_{name}') for name in ('companies', 'clients', 'suppliers', 'transporters', 'lists')]
