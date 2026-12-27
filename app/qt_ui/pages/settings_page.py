from __future__ import annotations

import shutil
from functools import partial
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.invoice_templates import program_folder, user_folder

from .. import palettes
from ..compat import show_error, show_info, wait_cursor
from ..dialogs.update_center_dialog import UpdateCenterDialog, failed_attachments_text
from ..i18n import set_widget_direction, tr
from ..services import telemetry, updater
from .base_page import BasePage

DATA_FILES = 'DataPack (*.tmpack *.mpack);;Backup ZIP (*.zip);;SQLite DB (*.db);;All files (*.*)'
BACKUP_FILES = 'Backups (*.zip *.tmpack *.mpack *.db);;All files (*.*)'


def _palette_picture(palette: palettes.Palette) -> QIcon:
    """The sidebar, a card with an amount and a main button, in the colours of a palette."""
    width, height, scale = 46, 24, 3
    picture = QPixmap(width * scale, height * scale)
    picture.setDevicePixelRatio(scale)
    picture.fill(Qt.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QColor(palette.muted))
    painter.setBrush(QColor(palette.window))
    painter.drawRoundedRect(QRectF(0.5, 0.5, width - 1, height - 1), 4, 4)
    painter.setPen(Qt.NoPen)
    for colour, x, y, w, h in (
        (palette.sidebar, 1, 1, 11, 22), (palette.card, 15, 4, 27, 8), (palette.value, 18, 7, 14, 2),
        (palette.accent, 15, 15, 14, 5), (palette.highlight, 32, 16.5, 10, 2),
    ):
        painter.setBrush(QColor(colour))
        painter.drawRoundedRect(QRectF(x, y, w, h), 1.5, 1.5)
    painter.end()
    return QIcon(picture)


class SettingsPage(BasePage):
    page_title = 'Administration'
    page_title_key = 'page_settings_title'
    page_description = 'Sauvegardes, import/export des données, chemins de stockage et accès aux mises à jour.'
    page_description_key = 'page_settings_desc'

    def __init__(self, repository, db, parent=None):
        self.db = db
        super().__init__(repository, parent)
        self._buttons: list[tuple[QPushButton, str]] = []
        self._path_rows: list[tuple[str, QLineEdit]] = []

        top = QWidget(); top.setObjectName('PanelCard')
        top_layout = QGridLayout(top)
        top_layout.setContentsMargins(14, 12, 14, 12)
        top_layout.setHorizontalSpacing(8)
        top_layout.setVerticalSpacing(8)

        self._add_big_button(top_layout, 0, 0, 'btn_export_data', self.export_datapack, primary=True)
        self._add_big_button(top_layout, 0, 1, 'btn_import_data', self.import_datapack)
        self._add_big_button(top_layout, 0, 2, 'btn_export_data_db_only', self.export_datapack_db_only)
        self._add_big_button(top_layout, 0, 3, 'btn_import_data_db_only', self.import_datapack_db_only)
        self._add_big_button(top_layout, 1, 0, 'btn_create_backup_zip', self.backup_db)
        self._add_big_button(top_layout, 1, 1, 'btn_restore_backup', self.restore_backup)
        self._add_big_button(top_layout, 1, 2, 'btn_factory_reset', self.factory_reset)
        self._add_big_button(top_layout, 1, 3, 'btn_verify_updates', self.check_updates_now)
        self._add_big_button(top_layout, 2, 0, 'btn_export_data_recent', self.export_datapack_recent)
        self._add_big_button(top_layout, 2, 1, 'btn_import_data_recent', self.import_datapack_recent)
        self._add_big_button(top_layout, 2, 2, 'btn_copy_db_storage', self.export_portable)
        self.telemetry_toggle_btn = self._add_big_button(top_layout, 2, 3, 'btn_disable_telemetry', self.toggle_telemetry)
        self.root_layout.addWidget(top)

        folders = QWidget(); folders.setObjectName('PanelCard')
        fl = QGridLayout(folders)
        fl.setContentsMargins(16, 16, 16, 16)
        fl.setHorizontalSpacing(12)
        fl.setVerticalSpacing(10)
        self._folder_button(fl, 0, 0, 'settings_folder_db', partial(self._open_path, Path(self.db.path).parent))
        self._folder_button(fl, 0, 1, 'settings_folder_archive', partial(self._open_path, Path(self._archive_dir())))
        self._folder_button(fl, 0, 2, 'settings_folder_exports', partial(self._open_path, Path(self._export_dir())))
        self._folder_button(fl, 0, 3, 'settings_folder_backups', partial(self._open_path, Path(self._backup_dir())))
        self._folder_button(fl, 1, 0, 'settings_folder_templates', self._open_templates_folder)
        self._folder_button(fl, 1, 1, 'settings_folder_project', partial(self._open_path, Path(self.db.base_dir)))
        self.root_layout.addWidget(folders)

        colours = QWidget(); colours.setObjectName('PanelCard')
        colours_layout = QVBoxLayout(colours)
        colours_layout.setContentsMargins(16, 10, 16, 14)
        colours_layout.setSpacing(8)
        self.colours_title = QLabel(); self.colours_title.setObjectName('SectionTitle')
        colours_layout.addWidget(self.colours_title)
        choices = QHBoxLayout(); choices.setSpacing(12)
        self.palette_buttons: dict[str, QPushButton] = {}
        for name, palette in palettes.PALETTES.items():
            btn = QPushButton(); btn.setObjectName('PaletteChoice')
            btn.setCheckable(True)
            btn.setIcon(_palette_picture(palette))
            btn.setIconSize(QSize(46, 24))
            btn.setFixedHeight(42)
            btn.clicked.connect(partial(self._choose_palette, name))
            choices.addWidget(btn)
            self._buttons.append((btn, f'palette_{name}'))
            self.palette_buttons[name] = btn
        colours_layout.addLayout(choices)
        self.root_layout.addWidget(colours)

        paths_card = QWidget(); paths_card.setObjectName('PanelCard')
        path_layout = QVBoxLayout(paths_card)
        path_layout.setContentsMargins(16, 16, 16, 16)
        path_layout.setSpacing(10)
        self.paths_title = QLabel(); self.paths_title.setObjectName('SectionTitle')
        path_layout.addWidget(self.paths_title)
        self.path_form = QFormLayout(); self.path_form.setHorizontalSpacing(12); self.path_form.setVerticalSpacing(12)
        path_layout.addLayout(self.path_form)
        self._add_path_row('settings_path_archive', self._archive_dir())
        self._add_path_row('settings_path_exports', self._export_dir())
        self._add_path_row('settings_path_backups', self._backup_dir())
        self.root_layout.addWidget(paths_card)

        info_card = QWidget(); info_card.setObjectName('PanelCard')
        il = QVBoxLayout(info_card)
        il.setContentsMargins(14, 10, 14, 10)
        il.setSpacing(4)
        self.info_title = QLabel(); self.info_title.setObjectName('SectionTitle')
        il.addWidget(self.info_title)
        self.info_label = QLabel()
        self.info_label.setWordWrap(True)
        palettes.paint(self.info_label, 'font-size:9pt; color:@note@; padding:1px 0;')
        il.addWidget(self.info_label)
        self.root_layout.addWidget(info_card)
        self.retranslate_ui()

    def _add_big_button(self, layout, row: int, col: int, text_key: str, callback, primary: bool = False):
        btn = QPushButton(tr(text_key))
        btn.setProperty('tr_key', text_key)
        if primary:
            btn.setObjectName('PrimaryAction')
        elif text_key == 'btn_factory_reset':
            btn.setObjectName('DangerBtn')
        elif text_key == 'btn_verify_updates':
            btn.setObjectName('AttentionAction')
        btn.clicked.connect(lambda _checked=False: callback())
        btn.setFixedHeight(34)
        layout.addWidget(btn, row, col)
        self._buttons.append((btn, text_key))
        return btn

    def _folder_button(self, layout, row: int, col: int, text_key: str, open_folder) -> None:
        btn = QPushButton(tr(text_key))
        btn.setProperty('tr_key', text_key)
        btn.clicked.connect(lambda _checked=False: open_folder())
        layout.addWidget(btn, row, col)
        self._buttons.append((btn, text_key))

    def _add_path_row(self, label_key: str, path: str) -> None:
        edit = QLineEdit(path)
        edit.setReadOnly(True)
        self.path_form.addRow(tr(label_key), edit)
        self._path_rows.append((label_key, edit))

    def refresh(self) -> None:
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        set_widget_direction(self)
        self.paths_title.setText(tr('settings_storage_paths'))
        self.info_title.setText(tr('settings_info_title'))
        self.colours_title.setText(tr('settings_colours'))
        for name, btn in self.palette_buttons.items():
            btn.setChecked(name == palettes.manager().name)
        for btn, key in self._buttons:
            btn.setText(tr(key))
        self.telemetry_toggle_btn.setText(tr('btn_disable_telemetry' if self._telemetry_allowed() else 'btn_enable_telemetry'))
        self.telemetry_toggle_btn.setVisible(telemetry.is_configurable(self.db.base_dir))
        for label_key, edit in self._path_rows:
            self.path_form.labelForField(edit).setText(tr(label_key))
        self.info_label.setText('\n'.join(self._info_lines()))

    def _choose_palette(self, name: str, _checked: bool = False) -> None:
        palettes.manager().choose(name)
        self.retranslate_ui()   # a second click on the same button would leave it unchecked

    def _archive_dir(self) -> str:
        return self.db.storage_root('archive_root')

    def _export_dir(self) -> str:
        return self.db.storage_root('export_root')

    def _backup_dir(self) -> str:
        return self.db.storage_root('backup_root')

    def _open_path(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _open_templates_folder(self) -> None:
        """The user's own templates, with the instructions: the program's folder is read-only once installed."""
        folder = user_folder(self.db)
        folder.mkdir(parents=True, exist_ok=True)
        instructions = program_folder(self.db) / 'README.md'
        copy = folder / 'LISEZMOI.txt'
        if instructions.is_file() and not copy.exists():
            shutil.copyfile(instructions, copy)
        self._open_path(folder)

    def _telemetry_allowed(self) -> bool:
        return telemetry.local_telemetry_enabled(self.db.base_dir) is not False

    def toggle_telemetry(self):
        enabled_now = self._telemetry_allowed()
        telemetry.set_local_telemetry_enabled(self.db.base_dir, not enabled_now)
        self.retranslate_ui()
        show_info(
            self,
            tr('msg_telemetry'),
            tr('msg_telemetry_disabled' if enabled_now else 'msg_telemetry_enabled'),
        )

    def _info_lines(self) -> list[str]:
        manifest = updater.local_manifest_info(self.db.base_dir)

        def version(section: str) -> str:
            return str((manifest.get(section) or {}).get('version') or '')

        data = version('data') or '-'
        if version('data_db_only'):
            data = f"{data} | DB only: {version('data_db_only')}"
        lines = [tr('msg_update_local_manifest', app=version('app') or '-', data=data), tr('settings_manifest_summary')]
        if telemetry.is_configurable(self.db.base_dir):
            lines += telemetry.telemetry_status_lines(self.db.base_dir)
        return lines

    # ------------------------------------------------------------------
    # Writing a copy of the data
    # ------------------------------------------------------------------
    def _write_copy(self, title_key: str, done_key: str, failed_key: str, write, choose_key: str = '', folder: str = '') -> None:
        """Run ``write(chosen folder)``, which returns the path of the file it made."""
        target = QFileDialog.getExistingDirectory(self, tr(choose_key), folder) if choose_key else ''
        if choose_key and not target:
            return
        try:
            with wait_cursor():
                path = write(target)
        except Exception as exc:
            show_error(self, tr(title_key), tr(failed_key, error=exc))
        else:
            show_info(self, tr(title_key), tr(done_key, path=path))

    def backup_db(self):
        self._write_copy(
            'msg_backup', 'msg_backup_created', 'msg_backup_failed',
            lambda folder: self.db.backup_db(dest_dir=folder, archive_dir=self._archive_dir()),
            'settings_choose_backup_dest', self._backup_dir(),
        )

    def export_datapack(self):
        self._write_copy(
            'msg_datapack', 'msg_datapack_exported', 'msg_datapack_export_failed',
            lambda folder: self.db.export_datapack(dest_dir=folder, archive_dir=self._archive_dir()),
            'settings_choose_datapack_dest', self._export_dir(),
        )

    def export_datapack_db_only(self):
        self._write_copy(
            'msg_db_only_pack', 'msg_db_only_exported', 'msg_db_only_export_failed',
            lambda folder: self.db.export_datapack_db_only(dest_dir=folder),
            'settings_choose_db_only_dest', self._export_dir(),
        )

    def export_datapack_recent(self):
        self._write_copy(
            'msg_data_recent_pack', 'msg_data_recent_exported', 'msg_data_recent_export_failed',
            lambda folder: self.db.export_datapack_recent_attachments(dest_dir=folder, archive_dir=self._archive_dir(), days=7),
            'settings_choose_data_recent_dest', self._export_dir(),
        )

    def export_portable(self):
        self._write_copy(
            'msg_portable_db', 'msg_portable_db_exported', 'msg_portable_db_export_failed',
            lambda _folder: self.db.export_to_portable_storage(),
        )

    # ------------------------------------------------------------------
    # Replacing the data
    # ------------------------------------------------------------------
    def _replace_data(self, title_key: str, choose_key: str, confirm_key: str, done_key: str, load, folder: str, files: str = DATA_FILES) -> None:
        """Put a chosen file in place of the current data, then show the new data on every page."""
        path, _ = QFileDialog.getOpenFileName(self, tr(choose_key), folder, files)
        if not path:
            return
        answer = QMessageBox.question(self, tr('msg_confirm'), tr(confirm_key), QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        try:
            with wait_cursor():
                restored = load(path)
        except Exception as exc:
            show_error(self, tr(title_key), f"{tr('msg_failure')} {exc}")
            return
        self._reload_pages()
        previous = tr('msg_restore_safety_copy', path=restored['safety_copy'])
        QMessageBox.information(self, tr(title_key), f'{tr(done_key)}\n\n{previous}')
        if restored['failed_attachments']:
            QMessageBox.warning(self, tr(title_key), failed_attachments_text(restored['failed_attachments']))

    def _reload_pages(self) -> None:
        window = self.window()
        if hasattr(window, 'refresh_all_pages'):
            window.refresh_all_pages()
        else:
            self.refresh()

    def import_datapack(self):
        def load(path: str) -> dict:
            restored = self.db.import_datapack(path, archive_dir=self._archive_dir())
            updater.sync_imported_data_version(self.db, path)
            return restored

        self._replace_data(
            'msg_import_datapack', 'settings_import_data_file', 'msg_import_replace_confirm', 'msg_import_success',
            load, self._export_dir(),
        )

    def import_datapack_db_only(self):
        def load(path: str) -> dict:
            restored = self.db.import_datapack(path, archive_dir=self._archive_dir(), preserve_attachments=True)
            updater.sync_imported_data_version(self.db, path, preserve_attachments=True)
            return restored

        self._replace_data(
            'msg_db_only_pack', 'settings_import_db_only_file', 'msg_import_db_only_confirm', 'msg_import_db_only_success',
            load, self._export_dir(),
        )

    def import_datapack_recent(self):
        def load(path: str) -> dict:
            restored = self.db.import_datapack(path, archive_dir=self._archive_dir(), preserve_attachments=False)
            updater.sync_imported_data_version(self.db, path, preserve_attachments=False, pack_kind='recent')
            return restored

        self._replace_data(
            'msg_data_recent_pack', 'settings_import_data_recent_file', 'msg_import_data_recent_confirm', 'msg_import_data_recent_success',
            load, self._export_dir(),
        )

    def restore_backup(self):
        self._replace_data(
            'msg_restore_backup', 'settings_restore_backup_file', 'msg_restore_replace_confirm', 'msg_restore_success',
            lambda path: self.db.restore_db(path, archive_dir=self._archive_dir()), self._backup_dir(), BACKUP_FILES,
        )

    def factory_reset(self):
        answer = QMessageBox.warning(self, tr('settings_danger'), tr('settings_factory_reset_confirm'), QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        try:
            with wait_cursor():
                self.db.factory_reset(archive_dir=self._archive_dir())
        except Exception as exc:
            show_error(self, tr('btn_factory_reset'), f"{tr('msg_failure')} {exc}")
            return
        self._reload_pages()
        show_info(self, tr('btn_factory_reset'), tr('settings_restart_reload_pages'))

    def check_updates_now(self):
        dialog = UpdateCenterDialog(self.db, self.window())
        QTimer.singleShot(0, dialog, dialog.check_updates)
        dialog.exec()
        dialog.deleteLater()
        self.refresh()
