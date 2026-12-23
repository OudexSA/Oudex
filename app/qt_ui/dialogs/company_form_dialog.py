from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from app.invoice_templates import STANDARD_CODE, load_templates, template_for_company

from ..i18n import tr
from .common import FormDialog, combo, line, select_text


class _LogoField(QWidget):
    """The company's logo, printed on the invoices that use the standard template."""

    def __init__(self, path: str = ''):
        super().__init__()
        self.changed = False
        self.picture = QLabel()
        self.choose_button = QPushButton(tr('btn_choose_logo'))
        self.remove_button = QPushButton(tr('btn_remove_logo'))
        self.choose_button.clicked.connect(self._choose)
        self.remove_button.clicked.connect(self._remove)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        for widget in (self.picture, self.choose_button, self.remove_button):
            layout.addWidget(widget)
        layout.addStretch(1)
        self._show(path)

    def _show(self, path: str) -> None:
        self.path = path
        picture = QPixmap(path) if path else QPixmap()
        if picture.isNull():
            self.picture.setText(path or tr('logo_none'))
        else:
            self.picture.setPixmap(picture.scaled(200, 80, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.remove_button.setEnabled(bool(path))

    def _choose(self) -> None:
        kinds = '*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff'
        path, _ = QFileDialog.getOpenFileName(self, tr('lbl_logo'), '', f"{tr('logo_files')} ({kinds})")
        if path:
            self.changed = True
            self._show(path)

    def _remove(self) -> None:
        self.changed = True
        self._show('')

    def retranslate_ui(self) -> None:
        self.choose_button.setText(tr('btn_choose_logo'))
        self.remove_button.setText(tr('btn_remove_logo'))
        self._show(self.path)


class CompanyFormDialog(FormDialog):
    def __init__(self, repository, record_id: int | None = None, parent=None):
        super().__init__(tr('dlg_company'), parent, (760, 520), title_key='dlg_company')
        self.repository = repository
        self.record_id = record_id
        self.mode = 'edit' if record_id else 'add'
        self.templates, self._template_problems = load_templates(repository.db)

        self.name = line()
        self.address = line()
        self.nif = line()
        self.rc = line()
        self.bank_name = line()
        self.rib = line()
        self.swift = line()
        self.invoice_template = combo(['', *(template.code for template in self.templates)])
        self.template_hint = QLabel()
        self.template_hint.setWordWrap(True)
        self.logo = _LogoField(repository.db.company_logo_abs(record_id) if record_id else '')

        self.form.addRow(tr('lbl_company_name'), self.name)
        self.form.addRow(tr('lbl_address'), self.address)
        self.form.addRow(tr('lbl_nif'), self.nif)
        self.form.addRow(tr('lbl_rc'), self.rc)
        self.form.addRow(tr('lbl_bank'), self.bank_name)
        self.form.addRow(tr('lbl_rib'), self.rib)
        self.form.addRow(tr('lbl_swift'), self.swift)
        self.form.addRow(tr('lbl_invoice_template'), self.invoice_template)
        self.form.addRow('', self.template_hint)
        self.form.addRow(tr('lbl_logo'), self.logo)

        if record_id:
            self._load()
        self._show_template()
        for changed in (self.name.textChanged, self.nif.textChanged, self.invoice_template.currentTextChanged):
            changed.connect(self._show_template)

    def retranslate_ui(self):
        super().retranslate_ui()
        self.set_form_label(self.name, 'lbl_company_name')
        self.set_form_label(self.address, 'lbl_address')
        self.set_form_label(self.nif, 'lbl_nif')
        self.set_form_label(self.rc, 'lbl_rc')
        self.set_form_label(self.bank_name, 'lbl_bank')
        self.set_form_label(self.rib, 'lbl_rib')
        self.set_form_label(self.swift, 'lbl_swift')
        self.set_form_label(self.invoice_template, 'lbl_invoice_template')
        self.set_form_label(self.logo, 'lbl_logo')
        self.logo.retranslate_ui()
        self._show_template()

    def _show_template(self, *_changed) -> None:
        """Say which template the invoices will really use: a letterhead only serves its own company."""
        company = self.payload()
        lines = []
        try:
            used = template_for_company(company, self.templates)
        except FileNotFoundError as exc:
            lines.append(str(exc))
        else:
            if company['invoice_template'] and not used.answers_to(company['invoice_template']):
                lines.append(tr('hint_template_not_own', code=company['invoice_template']))
            lines.append(tr('hint_template_standard') if used.code == STANDARD_CODE else tr('hint_template_used', template=used.label))
        if self._template_problems:
            lines.append(tr('hint_template_problems', problems=' ; '.join(self._template_problems)))
        self.template_hint.setText('\n'.join(lines))

    def _load(self):
        rec = self.repository.company_record_by_id(self.record_id)
        if not rec:
            return
        self.name.setText(rec.get('name', ''))
        self.address.setText(rec.get('address', ''))
        self.nif.setText(rec.get('nif', ''))
        self.rc.setText(rec.get('rc', ''))
        self.bank_name.setText(rec.get('bank_name', ''))
        self.rib.setText(rec.get('rib', ''))
        self.swift.setText(rec.get('swift', ''))
        select_text(self.invoice_template, rec.get('invoice_template'))

    def payload(self) -> dict:
        return {
            'name': self.name.text(),
            'address': self.address.text(),
            'nif': self.nif.text(),
            'rc': self.rc.text(),
            'bank_name': self.bank_name.text(),
            'rib': self.rib.text(),
            'swift': self.swift.text(),
            'invoice_template': self.invoice_template.currentText(),
        }

    def accept(self):
        try:
            self.saved_id = self.repository.save_company(self.payload(), self.mode, self.record_id)
        except Exception as e:
            QMessageBox.critical(self, tr('msg_error'), tr('msg_save_impossible', error=e))
            return
        if self.logo.changed:
            try:
                if self.logo.path:
                    self.repository.db.set_company_logo(self.saved_id, self.logo.path)
                else:
                    self.repository.db.clear_company_logo(self.saved_id)
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, tr('dlg_company'), tr('msg_logo_not_saved', error=e))
        super().accept()
