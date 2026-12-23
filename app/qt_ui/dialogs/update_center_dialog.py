from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout,
    QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from app.logger import log_exception

from ..compat import show_error, show_info, show_warning
from ..services import telemetry, updater
from ..services.background import BackgroundTask
from ..i18n import manager, set_widget_direction, tr

CHECK_TIMEOUT_SEC = 45   # the update server, twice, then GitHub
# A download may take any time, as long as data keeps arriving.
DOWNLOAD_STALL_SEC = 150


def failed_attachments_text(rel_paths: list[str]) -> str:
    """Attachments of a pack that could not replace the local file, for the user."""
    names = [Path(rel).name for rel in rel_paths[:10]]
    if len(rel_paths) > len(names):
        names.append('…')
    return tr('msg_restore_attachments_failed', count=len(rel_paths), names='\n'.join(names))


class UpdateCenterDialog(QDialog):
    def __init__(self, db, parent=None, *, initial_result: dict[str, Any] | None = None, startup_prompt: bool = False):
        super().__init__(parent)
        try:
            from ..theme import build_stylesheet
            self.setStyleSheet(build_stylesheet())
        except Exception:
            pass
        self._i18n = manager()
        self.db = db
        self._startup_prompt = bool(startup_prompt)
        self.remote_manifest: dict[str, Any] | None = None
        self.remote_app_info: dict[str, Any] = {}
        self.remote_data_info: dict[str, Any] = {}
        self.remote_data_db_only_info: dict[str, Any] = {}
        self.remote_data_recent_info: dict[str, Any] = {}
        self._task: BackgroundTask | None = None
        self._importing = False
        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_timeout)

        self.setModal(True)
        self.resize(1120, 720)   # every line of the texts is visible, in the four languages

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        root.addWidget(self.intro)

        self.btn_check = QPushButton()
        self.btn_check.setObjectName('PrimaryAction')
        self.btn_cancel_check = QPushButton()
        self.btn_cancel_check.setEnabled(False)
        top_actions = QHBoxLayout()
        top_actions.setSpacing(10)
        top_actions.addWidget(self.btn_check)
        top_actions.addWidget(self.btn_cancel_check)
        top_actions.addStretch(1)
        root.addLayout(top_actions)

        packages_card = QWidget()
        packages_card.setObjectName('PanelCard')
        packages_layout = QVBoxLayout(packages_card)
        packages_layout.setContentsMargins(16, 16, 16, 16)
        packages_layout.setSpacing(12)

        self.packages_title = QLabel()
        self.packages_title.setObjectName('SectionTitle')
        packages_layout.addWidget(self.packages_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)

        self._hdr_package = QLabel()
        self._hdr_local = QLabel()
        self._hdr_remote = QLabel()
        self._hdr_details = QLabel()
        self._hdr_action = QLabel()
        for header in (self._hdr_package, self._hdr_local, self._hdr_remote, self._hdr_details, self._hdr_action):
            header.setStyleSheet('font-weight:700; color:#A7B4C8;')

        grid.addWidget(self._hdr_package, 0, 0)
        grid.addWidget(self._hdr_local, 0, 1)
        grid.addWidget(self._hdr_remote, 0, 2)
        grid.addWidget(self._hdr_details, 0, 3)
        grid.addWidget(self._hdr_action, 0, 4)

        self.lbl_program_name, self.lbl_program_sub = self._build_package_kind_cell()
        self.lbl_data_name, self.lbl_data_sub = self._build_package_kind_cell()
        self.lbl_data_db_only_name, self.lbl_data_db_only_sub = self._build_package_kind_cell()
        self.lbl_data_recent_name, self.lbl_data_recent_sub = self._build_package_kind_cell()

        self.lbl_local_app = QLabel('-')
        self.lbl_local_data = QLabel('-')
        self.lbl_local_data_db_only = QLabel('-')
        self.lbl_local_data_recent = QLabel('-')
        self.lbl_remote_app = QLabel('-')
        self.lbl_remote_data = QLabel('-')
        self.lbl_remote_data_db_only = QLabel('-')
        self.lbl_remote_data_recent = QLabel('-')

        self.lbl_program_details = self._build_details_label()
        self.lbl_data_details = self._build_details_label()
        self.lbl_data_db_only_details = self._build_details_label()
        self.lbl_data_recent_details = self._build_details_label()

        self.btn_app = QPushButton()
        self.btn_data = QPushButton()
        self.btn_data_db_only = QPushButton()
        self.btn_data_recent = QPushButton()
        self.btn_app.setEnabled(False)
        self.btn_data.setEnabled(False)
        self.btn_data_db_only.setEnabled(False)
        self.btn_data_recent.setEnabled(False)
        for btn in (self.btn_app, self.btn_data, self.btn_data_db_only, self.btn_data_recent):
            btn.setMinimumWidth(200)
            btn.setFixedHeight(34)

        grid.addWidget(self._wrap_package_kind(self.lbl_program_name, self.lbl_program_sub), 1, 0)
        grid.addWidget(self.lbl_local_app, 1, 1)
        grid.addWidget(self.lbl_remote_app, 1, 2)
        grid.addWidget(self.lbl_program_details, 1, 3)
        grid.addWidget(self.btn_app, 1, 4)

        grid.addWidget(self._wrap_package_kind(self.lbl_data_name, self.lbl_data_sub), 2, 0)
        grid.addWidget(self.lbl_local_data, 2, 1)
        grid.addWidget(self.lbl_remote_data, 2, 2)
        grid.addWidget(self.lbl_data_details, 2, 3)
        grid.addWidget(self.btn_data, 2, 4)

        grid.addWidget(self._wrap_package_kind(self.lbl_data_db_only_name, self.lbl_data_db_only_sub), 3, 0)
        grid.addWidget(self.lbl_local_data_db_only, 3, 1)
        grid.addWidget(self.lbl_remote_data_db_only, 3, 2)
        grid.addWidget(self.lbl_data_db_only_details, 3, 3)
        grid.addWidget(self.btn_data_db_only, 3, 4)

        grid.addWidget(self._wrap_package_kind(self.lbl_data_recent_name, self.lbl_data_recent_sub), 4, 0)
        grid.addWidget(self.lbl_local_data_recent, 4, 1)
        grid.addWidget(self.lbl_remote_data_recent, 4, 2)
        grid.addWidget(self.lbl_data_recent_details, 4, 3)
        grid.addWidget(self.btn_data_recent, 4, 4)

        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 3)
        packages_layout.addLayout(grid)
        root.addWidget(packages_card)

        status_card = QWidget()
        status_card.setObjectName('PanelCard')
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(16, 16, 16, 16)
        status_layout.setSpacing(10)

        self.status_title = QLabel()
        self.status_title.setObjectName('SectionTitle')
        status_layout.addWidget(self.status_title)

        status_grid = QGridLayout()
        status_grid.setHorizontalSpacing(16)
        status_grid.setVerticalSpacing(10)

        self._hdr_status = QLabel()
        self._hdr_notes = QLabel()
        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        self.lbl_notes = QLabel('')
        self.lbl_notes.setWordWrap(True)
        status_grid.addWidget(self._hdr_status, 0, 0)
        status_grid.addWidget(self.lbl_status, 0, 1)
        status_grid.addWidget(self._hdr_notes, 1, 0)
        status_grid.addWidget(self.lbl_notes, 1, 1)
        status_grid.setColumnStretch(1, 1)
        status_layout.addLayout(status_grid)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.hide()
        status_layout.addWidget(self.progress_bar)
        root.addWidget(status_card)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.close_btn = buttons.button(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.btn_check.clicked.connect(self.check_updates)
        self.btn_cancel_check.clicked.connect(self._cancel_check)
        self.btn_app.clicked.connect(self.update_program)
        self.btn_data.clicked.connect(self.update_data)
        self.btn_data_db_only.clicked.connect(self.update_data_db_only)
        self.btn_data_recent.clicked.connect(self.update_data_recent)
        self._i18n.langChanged.connect(self._on_lang_changed)

        self.retranslate_ui()
        self._refresh_local_labels()
        if initial_result:
            self.apply_update_result(initial_result, notify=False)

    def _build_package_kind_cell(self) -> tuple[QLabel, QLabel]:
        title = QLabel()
        title.setStyleSheet('font-weight:700;')
        subtitle = QLabel()
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet('font-size:9pt; color:#A7B4C8;')
        return title, subtitle

    def _wrap_package_kind(self, title: QLabel, subtitle: QLabel) -> QWidget:
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        return host

    def _build_details_label(self) -> QLabel:
        label = QLabel('-')
        label.setWordWrap(True)
        label.setStyleSheet('font-size:9pt; color:#A7B4C8;')
        return label

    def _set_available_button_style(self, button: QPushButton, available: bool) -> None:
        button.setObjectName('SuccessBtn' if available else '')
        try:
            style = button.style()
            if style is not None:
                style.unpolish(button)
                style.polish(button)
            button.update()
        except Exception:
            pass

    def _set_remote_version_style(self, label: QLabel, available: bool) -> None:
        color = '#FFD84D' if available else ''
        weight = '700' if available else '500'
        label.setStyleSheet(f'color: {color or "#F5F7FB"}; font-weight: {weight};')

    def _refresh_update_visuals(self) -> None:
        self._set_available_button_style(self.btn_app, bool(self.remote_app_info))
        self._set_available_button_style(self.btn_data, bool(self.remote_data_info))
        self._set_available_button_style(self.btn_data_db_only, bool(self.remote_data_db_only_info))
        self._set_available_button_style(self.btn_data_recent, bool(self.remote_data_recent_info))

        self._set_remote_version_style(self.lbl_remote_app, bool(self.remote_app_info))
        self._set_remote_version_style(self.lbl_remote_data, bool(self.remote_data_info))
        self._set_remote_version_style(self.lbl_remote_data_db_only, bool(self.remote_data_db_only_info))
        self._set_remote_version_style(self.lbl_remote_data_recent, bool(self.remote_data_recent_info))

    def _restart_command(self) -> tuple[list[str], str]:
        if getattr(sys, 'frozen', False):
            executable = os.path.abspath(sys.executable)
            workdir = os.path.dirname(executable) or self.db.base_dir or os.getcwd()
            return [executable, *sys.argv[1:]], workdir

        argv0 = os.path.abspath(sys.argv[0] or os.path.join(self.db.base_dir, 'main_qt.py'))
        workdir = os.path.dirname(argv0) or self.db.base_dir or os.getcwd()
        if argv0.lower().endswith('.py'):
            return [sys.executable, argv0, *sys.argv[1:]], workdir
        return [sys.executable, *sys.argv], workdir

    def _restart_application(self) -> None:
        command, workdir = self._restart_command()
        # The new process must unpack its own environment, not reuse this one.
        env = {**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'}
        subprocess.Popen(command, cwd=workdir or None, close_fds=True, env=env)
        self.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _archive_rel_paths_from_pack(self, pack_path: str) -> list[str]:
        try:
            with zipfile.ZipFile(pack_path, 'r') as archive:
                rel_paths = []
                for name in archive.namelist():
                    if not name.startswith('archives/') or name.endswith('/'):
                        continue
                    rel = name[len('archives/'):].strip('/\\')
                    if rel:
                        rel_paths.append(rel)
                return rel_paths
        except Exception:
            return []

    def reject(self) -> None:
        if self._importing:
            return
        if self._task is not None:
            self._cancel_check()
        super().reject()

    def _on_lang_changed(self, _code: str) -> None:
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        try:
            from ..theme import build_stylesheet
            self.setStyleSheet(build_stylesheet())
        except Exception:
            pass
        set_widget_direction(self)
        self.setWindowTitle(tr('dlg_update_center'))
        self.intro.setText(tr('update_intro'))
        self.packages_title.setText(tr('upd_packages_title'))
        self.status_title.setText(tr('upd_status_title'))
        self._hdr_package.setText(tr('upd_col_package'))
        self._hdr_local.setText(tr('upd_col_local'))
        self._hdr_remote.setText(tr('upd_col_remote'))
        self._hdr_details.setText(tr('upd_col_details'))
        self._hdr_action.setText(tr('upd_col_action'))
        self._hdr_status.setText(tr('upd_state'))
        self._hdr_notes.setText(tr('upd_notes'))
        self.lbl_program_name.setText(tr('upd_item_program'))
        self.lbl_program_sub.setText(tr('upd_item_program_sub'))
        self.lbl_data_name.setText(tr('upd_item_data_full'))
        self.lbl_data_sub.setText(tr('upd_item_data_full_sub'))
        self.lbl_data_db_only_name.setText(tr('upd_item_data_db_only'))
        self.lbl_data_db_only_sub.setText(tr('upd_item_data_db_only_sub'))
        self.lbl_data_recent_name.setText(tr('upd_item_data_recent'))
        self.lbl_data_recent_sub.setText(tr('upd_item_data_recent_sub'))
        self.btn_check.setText(tr('btn_verify_updates'))
        self.btn_cancel_check.setText(tr('btn_cancel'))
        self.btn_app.setText(tr('btn_update_prog'))
        self.btn_data.setText(tr('btn_update_data'))
        self.btn_data_db_only.setText(tr('btn_update_data_db_only'))
        self.btn_data_recent.setText(tr('btn_update_data_recent'))
        if self.close_btn is not None:
            self.close_btn.setText(tr('btn_later') if self._startup_prompt else tr('btn_close'))
        if not (self.lbl_status.text() or '').strip() or self.lbl_status.text() == '-':
            self.lbl_status.setText(tr('update_status_click_check'))
        self._refresh_update_visuals()

    def _refresh_local_labels(self):
        local = updater.effective_local_versions(self.db.base_dir)
        self.lbl_local_app.setText(local.get('app_version') or '-')
        self.lbl_local_data.setText(local.get('data_full_version') or '-')
        self.lbl_local_data_db_only.setText(local.get('data_db_only_version') or '-')
        self.lbl_local_data_recent.setText(local.get('data_recent_version') or '-')

    def _update_row_details(self, label: QLabel, *, configured: bool, available: bool, note: str = '') -> None:
        if not configured:
            text = tr('upd_row_not_configured')
        elif available:
            text = tr('upd_row_available')
        else:
            text = tr('upd_row_current')
        if note:
            text = f'{text}\n{note}'
        label.setText(text)

    def _reset_progress(self) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat('%p%')
        self.progress_bar.hide()

    def _set_progress(self, percent: int | None, text: str | None = None) -> None:
        if text is not None:
            self.lbl_status.setText(text)
        self.progress_bar.show()
        if percent is None:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setFormat('')
            return
        value = max(0, min(100, int(percent)))
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(value)
        self.progress_bar.setFormat(f'{value}%')

    def _set_busy(self, text: str, *, indeterminate: bool = False):
        self.btn_check.setEnabled(False)
        self.btn_app.setEnabled(False)
        self.btn_data.setEnabled(False)
        self.btn_data_db_only.setEnabled(False)
        self.btn_data_recent.setEnabled(False)
        self.btn_cancel_check.setEnabled(True)
        self.lbl_status.setText(text)
        self.lbl_notes.setText('')
        self._set_progress(None if indeterminate else 0, text)

    def _clear_busy(self, *, reset_progress: bool = True):
        self._timeout_timer.stop()
        self.btn_check.setEnabled(True)
        self.btn_cancel_check.setEnabled(False)
        self.btn_app.setEnabled(bool(self.remote_app_info))
        self.btn_data.setEnabled(bool(self.remote_data_info))
        self.btn_data_db_only.setEnabled(bool(self.remote_data_db_only_info))
        self.btn_data_recent.setEnabled(bool(self.remote_data_recent_info))
        self._refresh_update_visuals()
        if self.close_btn is not None:
            self.close_btn.setEnabled(True)
        if reset_progress:
            self._reset_progress()

    def _drop_task(self) -> None:
        """Let go of the running task. It stops by itself and reports nothing more."""
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._clear_busy()

    def _cancel_check(self):
        if self._task is None:
            return
        self._drop_task()
        self.lbl_status.setText(tr('update_status_cancelled'))
        self.lbl_notes.setText('')

    def _on_timeout(self):
        self._drop_task()
        self.lbl_status.setText(tr('update_status_timeout'))
        self.lbl_notes.setText(tr('update_status_timeout_note'))

    def _on_task_progress(self, percent: int | None, message: str) -> None:
        self._timeout_timer.start()  # data is arriving: wait again
        self._set_progress(percent, message or None)

    def _run_task(
        self,
        text: str,
        fn: Callable[[Callable[[int | None, str], None]], Any],
        on_success: Callable[[Any], None],
        timeout: int,
        *,
        indeterminate: bool = False,
    ):
        self._set_busy(text, indeterminate=indeterminate)
        self._timeout_timer.start(timeout * 1000)
        task = BackgroundTask(fn)
        self._task = task

        def _success(result):
            self._task = None
            self._clear_busy()
            on_success(result)

        def _failure(message: str):
            self._task = None
            self._clear_busy()
            self.lbl_status.setText(tr('update_status_failed'))
            self.lbl_notes.setText(message)
            show_error(self, tr('dlg_update_center'), message)

        task.succeeded.connect(_success)
        task.failed.connect(_failure)
        task.progress.connect(self._on_task_progress)
        task.start()

    def check_updates(self):
        self.lbl_status.setText(tr('update_status_checking'))
        self.lbl_notes.setText('')
        self.remote_app_info = {}
        self.remote_data_info = {}
        self.remote_data_db_only_info = {}
        self.remote_data_recent_info = {}
        self._refresh_update_visuals()
        self._run_task(
            tr('update_status_busy'),
            lambda _progress: updater.check_updates(self.db.base_dir, manual=True),
            self._on_updates_checked,
            timeout=CHECK_TIMEOUT_SEC,
            indeterminate=True,
        )

    def apply_update_result(self, result: dict[str, Any], *, notify: bool = True) -> bool:
        self.remote_manifest = result.get('manifest') or {}
        manifest_app_info = self.remote_manifest.get('app') or {}
        manifest_data_info = self.remote_manifest.get('data') or {}
        manifest_data_db_only_info = updater.manifest_data_db_only_info(self.remote_manifest)
        manifest_data_recent_info = updater.manifest_data_recent_info(self.remote_manifest)
        app_configured = updater.is_configured(manifest_app_info)
        data_configured = updater.is_configured(manifest_data_info)
        data_db_only_configured = updater.is_configured(manifest_data_db_only_info)
        data_recent_configured = updater.is_configured(manifest_data_recent_info)
        self.remote_app_info = manifest_app_info if result.get('app_update') else {}
        self.remote_data_info = manifest_data_info if result.get('data_update_full') else {}
        self.remote_data_db_only_info = manifest_data_db_only_info if result.get('data_update_db_only') else {}
        self.remote_data_recent_info = manifest_data_recent_info if result.get('data_update_recent') else {}
        self._refresh_local_labels()
        self.lbl_remote_app.setText((result.get('latest_app_version') or '-') if app_configured else '-')
        self.lbl_remote_data.setText((result.get('latest_data_version_full') or '-') if data_configured else '-')
        self.lbl_remote_data_db_only.setText((result.get('latest_data_version_db_only') or '-') if data_db_only_configured else '-')
        self.lbl_remote_data_recent.setText((result.get('latest_data_version_recent') or '-') if data_recent_configured else '-')
        self._refresh_update_visuals()

        status = result.get('status')
        app_note = str((manifest_app_info.get('notes') or '')).strip()
        data_note = str((manifest_data_info.get('notes') or '')).strip()
        data_db_only_note = str((manifest_data_db_only_info.get('notes') or '')).strip()
        data_recent_note = str((manifest_data_recent_info.get('notes') or '')).strip()

        def _refresh_rows() -> None:
            self._update_row_details(self.lbl_program_details, configured=app_configured, available=bool(result.get('app_update')), note=app_note)
            self._update_row_details(self.lbl_data_details, configured=data_configured, available=bool(result.get('data_update_full')), note=data_note)
            self._update_row_details(self.lbl_data_db_only_details, configured=data_db_only_configured, available=bool(result.get('data_update_db_only')), note=data_db_only_note)
            self._update_row_details(self.lbl_data_recent_details, configured=data_recent_configured, available=bool(result.get('data_update_recent')), note=data_recent_note)

        if status == 'too_soon':
            self.lbl_status.setText(tr('update_status_click_check'))
            self.lbl_notes.setText('')
            _refresh_rows()
            self.btn_app.setEnabled(False)
            self.btn_data.setEnabled(False)
            self.btn_data_db_only.setEnabled(False)
            self.btn_data_recent.setEnabled(False)
            self._refresh_update_visuals()
            return False
        if status == 'not_configured':
            self.lbl_status.setText(tr('update_status_not_configured'))
            self.lbl_notes.setText(tr('update_status_not_configured_note'))
            _refresh_rows()
            self.btn_app.setEnabled(False)
            self.btn_data.setEnabled(False)
            self.btn_data_db_only.setEnabled(False)
            self.btn_data_recent.setEnabled(False)
            self._refresh_update_visuals()
            return False
        if status == 'up_to_date':
            self.lbl_status.setText(tr('update_status_none'))
            self.lbl_notes.setText(tr('update_status_up_to_date_note'))
            _refresh_rows()
            self.btn_app.setEnabled(False)
            self.btn_data.setEnabled(False)
            self.btn_data_db_only.setEnabled(False)
            self.btn_data_recent.setEnabled(False)
            self._refresh_update_visuals()
            if notify:
                show_info(self, tr('dlg_update_center'), tr('msg_update_none'))
            return False

        notes = []
        if result.get('app_update'):
            notes.append(tr('update_program_available', version=result.get('latest_app_version')))
            if app_note:
                notes.append(app_note)
        if result.get('data_update_full'):
            notes.append(tr('update_data_available', version=result.get('latest_data_version_full') or result.get('latest_data_version')))
            if data_note:
                notes.append(data_note)
        if result.get('data_update_db_only'):
            notes.append(tr('update_data_db_only_available', version=result.get('latest_data_version_db_only') or result.get('latest_data_version')))
            if data_db_only_note:
                notes.append(data_db_only_note)
        if result.get('data_update_recent'):
            notes.append(tr('update_data_recent_available', version=result.get('latest_data_version_recent') or result.get('latest_data_version')))
            if data_recent_note:
                notes.append(data_recent_note)
        _refresh_rows()
        self.lbl_status.setText(tr('update_status_available'))
        self.lbl_notes.setText('\n'.join(notes) if notes else '-')
        self.btn_app.setEnabled(bool(result.get('app_update')))
        self.btn_data.setEnabled(bool(result.get('data_update_full')))
        self.btn_data_db_only.setEnabled(bool(result.get('data_update_db_only')))
        self.btn_data_recent.setEnabled(bool(result.get('data_update_recent')))
        self._refresh_update_visuals()
        if notify:
            show_info(self, tr('dlg_update_center'), tr('msg_update_available'))
        return True

    def _on_updates_checked(self, result: dict[str, Any]):
        self.apply_update_result(result, notify=True)

    def update_program(self):
        if not self.remote_app_info:
            show_warning(self, tr('msg_program'), tr('msg_no_program_update'))
            return
        ans = QMessageBox.question(
            self,
            tr('msg_confirm'),
            tr('update_run_installer'),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self._run_task(
            tr('update_downloading_installer'),
            lambda progress: updater.prepare_program_update(
                self.remote_app_info,
                progress=progress,
                progress_message=tr('update_downloading_installer'),
                verify_message=tr('update_verifying_file'),
            ),
            self._on_program_ready,
            timeout=DOWNLOAD_STALL_SEC,
        )

    def _on_program_ready(self, setup_path: str):
        try:
            subprocess.Popen([setup_path], close_fds=True)
        except Exception as exc:
            show_error(self, tr('msg_program'), tr('update_installer_failed', error=exc))
            return
        try:
            telemetry.queue_update_event(
                self.db,
                'program_installer_started',
                target_version=(self.remote_app_info.get('version') or '').strip(),
            )
        except Exception:
            pass
        show_info(self, tr('msg_program'), tr('update_installer_started'))
        parent = self.parentWidget()
        self.accept()
        if parent is not None:
            parent.close()

    def update_data(self):
        self._start_data_update(
            self.remote_data_info,
            confirm_text=tr('update_run_data'),
            progress_text=tr('update_downloading_datapack'),
            done_text=tr('update_data_done'),
            missing_text=tr('msg_no_data_update'),
            preserve_attachments=False,
            pack_kind='full',
        )

    def update_data_db_only(self):
        self._start_data_update(
            self.remote_data_db_only_info,
            confirm_text=tr('update_run_data_db_only'),
            progress_text=tr('update_downloading_db_only_pack'),
            done_text=tr('update_data_db_only_done'),
            missing_text=tr('msg_no_db_only_update'),
            preserve_attachments=True,
            pack_kind='db_only',
        )

    def update_data_recent(self):
        self._start_data_update(
            self.remote_data_recent_info,
            confirm_text=tr('update_run_data_recent'),
            progress_text=tr('update_downloading_data_recent_pack'),
            done_text=tr('update_data_recent_done'),
            missing_text=tr('msg_no_data_recent_update'),
            preserve_attachments=False,
            pack_kind='recent',
        )

    def _start_data_update(
        self,
        data_info: dict[str, Any],
        *,
        confirm_text: str,
        progress_text: str,
        done_text: str,
        missing_text: str,
        preserve_attachments: bool,
        pack_kind: str,
    ) -> None:
        if not data_info:
            show_warning(self, tr('msg_data'), missing_text)
            return
        ans = QMessageBox.question(
            self,
            tr('msg_confirm'),
            confirm_text,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self._run_task(
            progress_text,
            lambda progress, info=data_info, message=progress_text: updater.download_data_package(
                info,
                progress=progress,
                progress_message=message,
                verify_message=tr('update_verifying_file'),
            ),
            lambda pack_path, info=data_info, keep_attachments=preserve_attachments, message=done_text, kind=pack_kind: self._on_datapack_ready(
                pack_path,
                info,
                preserve_attachments=keep_attachments,
                done_text=message,
                pack_kind=kind,
            ),
            timeout=DOWNLOAD_STALL_SEC,
        )

    def _on_datapack_ready(
        self,
        pack_path: str,
        data_info: dict[str, Any],
        *,
        preserve_attachments: bool = False,
        done_text: str | None = None,
        pack_kind: str = 'full',
    ):
        # From here the database is replaced: nothing can be cancelled or closed.
        self._set_busy(tr('update_backup_creating'))
        self._importing = True
        self.btn_cancel_check.setEnabled(False)
        self.close_btn.setEnabled(False)
        try:
            archive_rel_paths: list[str] | None = None
            if pack_kind == 'recent' and not preserve_attachments:
                archive_rel_paths = self._archive_rel_paths_from_pack(pack_path)
            self._set_progress(88, tr('update_backup_creating'))
            QApplication.processEvents()
            self.db.backup_db(
                dest_dir=self._backup_dir(),
                archive_dir=self._archive_dir(),
                include_archives=not preserve_attachments,
                archive_rel_paths=archive_rel_paths,
            )
            self._set_progress(95, tr('update_importing_data'))
            QApplication.processEvents()
            def _import_progress(percent: int | None, message: str = '') -> None:
                self._set_progress(percent if percent is not None else 95, message or tr('update_importing_data'))
                QApplication.processEvents()
            restored = self.db.import_datapack(
                pack_path,
                archive_dir=self._archive_dir(),
                preserve_attachments=preserve_attachments,
                progress=_import_progress,
            )
            applied_version = updater.record_data_version_applied(
                self.db,
                (data_info.get('version') or '').strip(),
                preserve_attachments=preserve_attachments,
                pack_kind=pack_kind,
                filename=str((data_info.get('filename') or '')).strip() or os.path.basename(pack_path),
            ) or updater.detect_imported_data_version(
                self.db,
                pack_path,
                preserve_attachments=preserve_attachments,
                pack_kind=pack_kind,
            )
            try:
                telemetry.queue_update_event(
                    self.db,
                    'data_update_applied',
                    update_scope='data_db_only' if pack_kind == 'db_only' else ('data_recent_attachments' if pack_kind == 'recent' else 'data_full'),
                    target_version=applied_version,
                )
            except Exception:
                pass
            self._refresh_local_labels()
            remote_full_version = updater.normalize_data_version((self.remote_data_info.get('version') or '').strip())
            remote_db_only_version = updater.normalize_data_version((self.remote_data_db_only_info.get('version') or '').strip())
            remote_recent_version = updater.normalize_data_version((self.remote_data_recent_info.get('version') or '').strip())
            if not preserve_attachments and remote_full_version and remote_full_version == applied_version:
                self.remote_data_info = {}
                self.lbl_remote_data.setText('-')
                self._update_row_details(
                    self.lbl_data_details,
                    configured=True,
                    available=False,
                    note=str(((self.remote_manifest or {}).get('data') or {}).get('notes') or '').strip(),
                )
            if remote_db_only_version and remote_db_only_version == applied_version:
                self.remote_data_db_only_info = {}
                self.lbl_remote_data_db_only.setText('-')
                self._update_row_details(
                    self.lbl_data_db_only_details,
                    configured=True,
                    available=False,
                    note=str(updater.manifest_data_db_only_info(self.remote_manifest).get('notes') or '').strip(),
                )
            if remote_recent_version and remote_recent_version == applied_version:
                self.remote_data_recent_info = {}
                self.lbl_remote_data_recent.setText('-')
                self._update_row_details(
                    self.lbl_data_recent_details,
                    configured=True,
                    available=False,
                    note=str(updater.manifest_data_recent_info(self.remote_manifest).get('notes') or '').strip(),
                )
            host = self.parentWidget()
            if host is not None and hasattr(host, 'refresh_all_pages'):
                host.refresh_all_pages()
            self._importing = False
            self._clear_busy(reset_progress=False)
            self._refresh_update_visuals()
            final_text = done_text or tr('update_data_done')
            self._set_progress(100, tr('update_restarting_after_data'))
            if restored['failed_attachments']:
                QMessageBox.warning(self, tr('msg_data'), failed_attachments_text(restored['failed_attachments']))
            show_info(self, tr('msg_data'), f"{final_text}\n\n{tr('update_restarting_after_data')}")
            self._restart_application()
        except Exception as exc:
            log_exception('Data update failed', exc)
            self._importing = False
            self._clear_busy(reset_progress=False)
            self.lbl_status.setText(tr('update_status_failed'))
            self.lbl_notes.setText(str(exc))
            show_error(self, tr('msg_data'), tr('msg_failure') + f'\n{exc}')
        finally:
            updater.discard_download(pack_path)

    def _archive_dir(self) -> str:
        return self.db.storage_root('archive_root')

    def _backup_dir(self) -> str:
        return self.db.storage_root('backup_root')
