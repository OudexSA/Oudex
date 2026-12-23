from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ..i18n import tr
from .common import FormDialog, check, combo, line, select_text


class PartnerFormDialog(FormDialog):
    def __init__(self, repository, kind: str, record_id: int | None = None, parent=None):
        title_map = {
            'clients': tr('dlg_partner_client'),
            'suppliers': tr('dlg_partner_supplier'),
            'transporters': tr('dlg_partner_transporter'),
        }
        self._kind_title_key = {'clients': 'partners_tab_clients', 'suppliers': 'partners_tab_suppliers', 'transporters': 'partners_tab_transporters'}.get(kind)
        super().__init__(title_map.get(kind, tr('dlg_reference')), parent, (760, 640), title_key=self._kind_title_key)
        self.repository = repository
        self.kind = kind
        self.record_id = record_id
        self.mode = 'edit' if record_id else 'add'
        opts = repository.partner_form_options(kind)

        self.name = line()
        self.company = combo([''] + opts.get('companies', []))
        self.phone = line()
        self.email = line()
        self.address = line()
        self.city = line()
        self.country = line()
        self.legal_form = line()
        self.nif = line()
        self.nis = line()
        self.rc = line()
        self.art_impo = line()
        self.rib = line()

        self.form.addRow(tr('lbl_name'), self.name)
        self.form.addRow(tr('lbl_company'), self.company)
        self.form.addRow(tr('lbl_phone'), self.phone)
        if kind != 'transporters':
            self.form.addRow(tr('lbl_email'), self.email)
            self.form.addRow(tr('lbl_address'), self.address)
            self.form.addRow(tr('lbl_city'), self.city)
            self.form.addRow(tr('lbl_country'), self.country)
            self.form.addRow(tr('lbl_legal_form'), self.legal_form)
            self.form.addRow(tr('lbl_nif'), self.nif)
            self.form.addRow(tr('lbl_nis'), self.nis)
            self.form.addRow(tr('lbl_rc'), self.rc)
            self.form.addRow(tr('lbl_art_impo'), self.art_impo)
            self.form.addRow(tr('lbl_rib'), self.rib)

        self.is_partner = None
        self.category = None
        if kind == 'clients':
            self.is_partner = check(tr('lbl_is_partner'))
            self.form.addRow('', self.is_partner)
        elif kind == 'suppliers':
            self.category = combo([''] + opts.get('categories', []), editable=True)
            self.form.insertRow(2, tr('lbl_category'), self.category)

        if record_id:
            self._load()


    def retranslate_ui(self):
        super().retranslate_ui()
        self.set_form_label(self.name, 'lbl_name')
        self.set_form_label(self.company, 'lbl_company')
        self.set_form_label(self.phone, 'lbl_phone')
        if self.kind != 'transporters':
            self.set_form_label(self.email, 'lbl_email')
            self.set_form_label(self.address, 'lbl_address')
            self.set_form_label(self.city, 'lbl_city')
            self.set_form_label(self.country, 'lbl_country')
            self.set_form_label(self.legal_form, 'lbl_legal_form')
            self.set_form_label(self.nif, 'lbl_nif')
            self.set_form_label(self.nis, 'lbl_nis')
            self.set_form_label(self.rc, 'lbl_rc')
            self.set_form_label(self.art_impo, 'lbl_art_impo')
            self.set_form_label(self.rib, 'lbl_rib')
        if self.kind == 'clients' and self.is_partner is not None:
            self.is_partner.setText(tr('lbl_is_partner'))
        elif self.kind == 'suppliers' and self.category is not None:
            self.set_form_label(self.category, 'lbl_category')

    def _load(self):
        rec = self.repository.partner_record_by_id(self.kind, self.record_id)
        if not rec:
            return
        self.name.setText(rec.get('name', ''))
        select_text(self.company, rec.get('company_name'))
        self.phone.setText(rec.get('phone', ''))
        self.email.setText(rec.get('email', ''))
        self.address.setText(rec.get('address', ''))
        self.city.setText(rec.get('city', ''))
        self.country.setText(rec.get('country', ''))
        self.legal_form.setText(rec.get('legal_form', ''))
        self.nif.setText(rec.get('nif', ''))
        self.nis.setText(rec.get('nis', ''))
        self.rc.setText(rec.get('rc', ''))
        self.art_impo.setText(rec.get('art_impo', ''))
        self.rib.setText(rec.get('rib', ''))
        if self.kind == 'clients' and self.is_partner is not None:
            self.is_partner.setChecked(bool(rec.get('is_partner')))
        if self.kind == 'suppliers' and self.category is not None:
            self.category.setCurrentText(rec.get('category_label', ''))

    def payload(self) -> dict:
        return {
            'name': self.name.text(),
            'company_name': self.company.currentText(),
            'phone': self.phone.text(),
            'email': self.email.text(),
            'address': self.address.text(),
            'city': self.city.text(),
            'country': self.country.text(),
            'legal_form': self.legal_form.text(),
            'nif': self.nif.text(),
            'nis': self.nis.text(),
            'rc': self.rc.text(),
            'art_impo': self.art_impo.text(),
            'rib': self.rib.text(),
            'is_partner': self.is_partner.isChecked() if self.is_partner else False,
            'category_label': self.category.currentText() if self.category else '',
        }

    def accept(self):
        try:
            self.saved_id = self.repository.save_partner(self.kind, self.payload(), self.mode, self.record_id)
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        super().accept()
