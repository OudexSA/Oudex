from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ..compat import show_info, show_warning
from ..dialogs.ops_dialogs import ExpenseFormDialog
from ..i18n import tr
from ..services.repositories import money
from .data_page import DataPage


class ExpensesPage(DataPage):
    page_title = 'D\u00e9penses'
    page_title_key = 'page_expenses_title'
    page_description = 'Saisie et suivi des d\u00e9penses diverses.'
    search_placeholder = 'Rechercher par fournisseur, cat\u00e9gorie ou note...'
    search_placeholder_key = 'page_expenses_search'
    repository_search = True
    columns = [
        {'key': 'date', 'title': 'Date', 'title_key': 'col_date'},
        {'key': 'company', 'title': 'Soci\u00e9t\u00e9', 'title_key': 'col_company'},
        {'key': 'category', 'title': 'Cat\u00e9gorie', 'title_key': 'lbl_category'},
        {'key': 'supplier', 'title': 'Fournisseur', 'title_key': 'col_supplier'},
        {'key': 'currency', 'title': 'Devise', 'title_key': 'lbl_currency'},
        {'key': 'amount', 'title': 'Montant', 'title_key': 'col_amount', 'align': 'right', 'format': money},
        {'key': 'paid_amount', 'title': 'Pay\u00e9', 'title_key': 'col_paid', 'align': 'right', 'format': money},
        {'key': 'method', 'title': 'M\u00e9thode', 'title_key': 'col_method'},
        {'key': 'bank_ref', 'title': 'R\u00e9f. bancaire', 'title_key': 'lbl_bank_ref'},
        {'key': 'notes', 'title': 'Notes', 'title_key': 'col_notes'},
    ]

    def __init__(self, repository, parent=None):
        super().__init__(repository, parent)
        self.company_combo = self.add_combo_filter('Soci\u00e9t\u00e9', 'company', repository.company_options(), label_key='filter_company')
        self.add_action_button('Nouveau', self.create_record, primary=True, text_key='btn_new')
        self.add_action_button('Modifier', self.edit_record, text_key='btn_edit')
        self.add_action_button('Supprimer', self.deactivate_record, text_key='btn_delete')
        self.finalize_action_bar()
        self.refresh()

    def reload_records(self):
        self.apply_records(
            self.repository.expense_records(
                self.search_edit.text() if hasattr(self.search_edit, 'text') else '',
                self.current_filter_value('company', tr('all_feminine')),
            )
        )

    def _selected_id(self):
        rec = self.selected_record()
        return int(rec.get('id')) if rec and rec.get('id') else None

    def create_record(self):
        dlg = ExpenseFormDialog(self.repository, parent=self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            show_info(self, tr('dlg_expense'), tr('msg_record_added'))

    def edit_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        dlg = ExpenseFormDialog(self.repository, rid, self)
        if self._exec_form_dialog(dlg):
            self.refresh()
            show_info(self, tr('dlg_expense'), tr('msg_record_updated'))

    def deactivate_record(self):
        rid = self._selected_id()
        if not rid:
            show_warning(self, tr('msg_selection'), tr('msg_select_line'))
            return
        if QMessageBox.question(self, tr('msg_confirmation'), tr('msg_delete_record_confirm')) != QMessageBox.Yes:
            return
        if not self._try_delete(self.repository.deactivate_expense, rid):
            return
        self.refresh()
        show_info(self, tr('dlg_expense'), tr('msg_record_disabled'))
