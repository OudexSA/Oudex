# -*- coding: utf-8 -*-
# Oudex - Copyright (C) 2026 Soheyb Aouadi
# Free software under the GNU General Public License, version 3: see LICENSE.txt. Without any warranty.
from __future__ import annotations

import os
import sys
import time
import traceback

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

try:
    from PySide6.QtCore import QThread
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox
except ModuleNotFoundError:
    print('PySide6 est manquant. Lancez Lancer_Oudex_Qt.bat pour installer les dépendances.')
    raise

from app.branding import APP_NAME, ICON_FILENAMES, user_data_dir
from app.db import DB
from app.logger import get_logger, log_exception
from app.qt_ui import OudexMainWindow
from app.qt_ui.compat import show_error
from app.qt_ui.i18n import manager, tr


class ErrorReporter:
    """Receives the errors that no page handled: writes them to the log and tells the user."""

    REPEAT_AFTER_SEC = 10   # an error while painting comes back many times a second

    def __init__(self) -> None:
        self.window: OudexMainWindow | None = None
        self._last_text = ''
        self._last_time = 0.0

    def __call__(self, exc_type, exc, tb) -> None:
        get_logger().error('Uncaught exception: %s', ''.join(traceback.format_exception(exc_type, exc, tb)))
        sys.__excepthook__(exc_type, exc, tb)
        app = QApplication.instance()
        if app is None or app.thread() != QThread.currentThread() or issubclass(exc_type, KeyboardInterrupt):
            return
        text = tr('msg_unexpected_error', error=f'{exc_type.__name__}: {exc}')
        if text == self._last_text and time.monotonic() - self._last_time < self.REPEAT_AFTER_SEC:
            return
        self._last_text, self._last_time = text, time.monotonic()
        show_error(QApplication.activeModalWidget() or self.window, APP_NAME, text)


def main() -> int:
    report_error = ErrorReporter()
    sys.excepthook = report_error
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    manager().apply_to_application()
    icon_path = next((path for name in ICON_FILENAMES if os.path.exists(path := os.path.join(BASE_DIR, name))), None)
    if icon_path:
        app.setWindowIcon(QIcon(icon_path))

    try:
        db = DB()
    except Exception as exc:
        log_exception('DB initialization failed (Qt launcher)', exc)
        QMessageBox.critical(None, APP_NAME, tr('msg_db_open_failed', path=user_data_dir(), error=exc))
        return 1

    try:
        report_error.window = window = OudexMainWindow(db)
        window.showMaximized()
        return app.exec()
    finally:
        try:
            db.close()
        except Exception as exc:
            log_exception('DB close failed (Qt launcher)', exc)


if __name__ == '__main__':
    raise SystemExit(main())
