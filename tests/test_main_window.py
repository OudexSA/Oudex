"""Main window: pages, sidebar search, shortcuts, update check at the start, errors shown to the user."""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import DatabaseTestCase, discard, qt_app, real_home

from PySide6.QtCore import QEvent, QEventLoop, QObject, QPoint, Qt
from PySide6.QtGui import QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget

import main_qt
from app.qt_ui import i18n, main_window
from app.qt_ui.pages.data_page import DataPage
from app.qt_ui.theme import build_stylesheet

TESTS = Path(__file__).resolve().parent


class WindowTestCase(DatabaseTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = qt_app()

    def setUp(self) -> None:
        super().setUp()
        self.patch(main_window, '_schedule_startup_update_check')
        self.patch(main_window, '_schedule_startup_telemetry')
        self.patch(main_window, '_notify_shutdown_telemetry')
        self.addCleanup(i18n.set_lang, 'fr')

    def patch(self, target, name: str, *args, **kwargs):
        patcher = mock.patch.object(target, name, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def open_window(self) -> main_window.OudexMainWindow:
        window = main_window.OudexMainWindow(self.db)
        self.addCleanup(discard, window)
        return window

    def wait_until(self, condition, seconds: float = 5) -> None:
        end = time.monotonic() + seconds
        while not condition() and time.monotonic() < end:
            self.app.processEvents(QEventLoop.AllEvents, 20)
        self.assertTrue(condition(), 'nothing happened in time')

    def show(self, window, key: str):
        """Open a page as a click in the sidebar does, and return it."""
        window.switchTo(window._page_map[key])
        return window._page_map[key]._page

    @staticmethod
    def shown(page) -> int:
        return page.proxy.rowCount()


class PageTests(WindowTestCase):
    def test_a_page_reads_its_data_once_when_it_is_opened(self) -> None:
        loads: list[str] = []
        original = DataPage.apply_records
        self.patch(DataPage, 'apply_records', lambda page, records: (loads.append(type(page).__name__), original(page, records)))
        window = self.open_window()
        self.assertEqual([], loads, 'only the dashboard is needed at the start')
        self.show(window, 'shipments')
        self.assertEqual(['ShipmentsPage'], loads)
        self.show(window, 'customs')
        self.show(window, 'shipments')
        self.assertEqual(['ShipmentsPage', 'TransitPage', 'ShipmentsPage'], loads, 'an open page is brought up to date')

    def test_search_reaches_the_current_page_and_the_pages_opened_later(self) -> None:
        self.repo.save_shipment(self.shipment_payload())
        self.repo.save_shipment(self.shipment_payload(export_no='002/2026', trailer_no='R-2002'))
        self.repo.save_customs(self.customs_payload())
        self.repo.save_customs(self.customs_payload(invoice_no='D-002', trailer_no='R-2002'))
        window = self.open_window()
        shipments = self.show(window, 'shipments')
        self.assertEqual(2, self.shown(shipments))

        window._sidebar_search._edit.setText('R-2002')
        self.assertEqual(1, self.shown(shipments))
        self.assertIsNone(window._page_map['customs']._page, 'the search must not open pages')
        customs = self.show(window, 'customs')
        self.assertEqual(1, self.shown(customs))

        window._sidebar_search._edit.clear()
        self.assertEqual(2, self.shown(customs))
        self.show(window, 'shipments')
        self.assertEqual(2, self.shown(shipments))

    def test_search_covers_every_reference_tab_and_shows_one_with_results(self) -> None:
        window = self.open_window()
        partners = self.show(window, 'partners')
        self.assertIs(partners.companies_page, partners.tabs.currentWidget())

        window._sidebar_search._edit.setText('Transit Demo')
        self.assertEqual(0, self.shown(partners.companies_page))
        self.assertEqual(1, self.shown(partners.suppliers_page))
        self.assertIs(partners.suppliers_page, partners.tabs.currentWidget())

        window._sidebar_search._edit.setText('nothing has this name')
        self.assertIs(partners.suppliers_page, partners.tabs.currentWidget(), 'without any result the tab stays')

    def test_f5_reloads_the_page_and_says_so(self) -> None:
        messages = self.patch(main_window, 'show_info')
        window = self.open_window()
        page = self.show(window, 'shipments')
        self.repo.save_shipment(self.shipment_payload())
        self.assertEqual(0, self.shown(page))
        self.shortcut(window, 'F5').activated.emit()
        self.assertEqual(1, self.shown(page))
        self.assertEqual(i18n.tr('status_reloaded'), messages.call_args.args[2])

    def test_ctrl_q_closes_the_window(self) -> None:
        window = self.open_window()
        window.show()
        self.shortcut(window, 'Ctrl+Q').activated.emit()
        self.assertFalse(window.isVisible())

    def shortcut(self, window, keys: str) -> QShortcut:
        return next(found for found in window.findChildren(QShortcut) if found.key().toString() == keys)

    def test_one_failing_page_does_not_keep_the_others_from_reloading(self) -> None:
        window = self.open_window()
        shipments, customs = self.show(window, 'shipments'), self.show(window, 'customs')
        self.repo.save_customs(self.customs_payload())
        logged = self.patch(main_window, 'log_exception')
        self.patch(shipments, 'refresh', side_effect=RuntimeError('broken page'))
        window.refresh_all_pages()
        self.assertEqual(1, self.shown(customs))
        self.assertEqual(1, logged.call_count)
        self.assertIsNone(window._page_map['payments']._page, 'a page never opened is not created')

    def test_save_button_of_the_sidebar_says_that_nothing_is_open(self) -> None:
        messages = self.patch(main_window, 'show_warning')
        window = self.open_window()
        window._save_nav_btn.clicked.emit(True)
        self.assertEqual(i18n.tr('status_no_active_editor'), messages.call_args.args[2])


class ContactTests(WindowTestCase):
    def test_the_address_and_the_videos_come_from_the_manifest(self) -> None:
        own = {'page': 'https://example.invalid/me', 'email': 'me@example.invalid', 'videos': 'https://example.invalid/videos'}
        cases = (
            ({}, '', False),
            ({'github_repository': 'someone/Oudex'}, 'github.com/someone/Oudex', False),
            ({'github_repository': 'someone/Oudex', 'contact': own}, 'me@example.invalid', True),
        )
        for number, (manifest, address, videos) in enumerate(cases):
            folder = self.folder / f'program{number}'
            folder.mkdir()
            (folder / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            self.db.base_dir = str(folder)
            with self.subTest(manifest):
                window = self.open_window()
                self.assertEqual(address, window._dev_info.address.text())
                self.assertEqual(videos, window._video_nav_btn is not None)


class AppearanceTests(WindowTestCase):
    def test_resizing_does_not_style_the_pages_again(self) -> None:
        window = self.open_window()
        page = self.show(window, 'shipments')
        window.show()
        QTest.qWait(1000)   # the sidebar is adjusted several times during the first second

        class StyleCounter(QObject):
            count = 0

            def eventFilter(self, _watched, event):  # noqa: N802
                self.count += event.type() == QEvent.StyleChange
                return False

        counter = StyleCounter()
        page.table.installEventFilter(counter)
        for step in range(5):
            window.resize(1200 + 10 * step, 800)
            self.app.processEvents()
        self.assertEqual(0, counter.count)

    def test_changing_the_language_reaches_the_window_and_its_open_pages(self) -> None:
        window = self.open_window()
        page = self.show(window, 'shipments')
        window._change_language('ar')
        self.assertEqual(Qt.RightToLeft, window.layoutDirection())
        self.assertEqual(Qt.RightToLeft, page.layoutDirection())
        for styled in (window, page):
            self.assertEqual(build_stylesheet(), styled.styleSheet())
        self.assertEqual(i18n.TRANSLATIONS['ar']['nav_shipments'], window.navigationInterface.widget('shipments').text())
        self.assertEqual(i18n.TRANSLATIONS['ar']['btn_excel'], page.btn_export_excel.text())

    def test_settings_stay_in_reach_on_a_small_laptop_screen(self) -> None:
        window = self.open_window()
        for lang in ('fr', 'ar'):
            with self.subTest(lang=lang):
                window._change_language(lang)
                window.resize(1366, 728)   # a 1366 x 768 screen without its task bar
                window.show()
                QTest.qWait(1000)
                sidebar = window.navigationInterface
                for widget in (sidebar.widget('settings'), window._sidebar_bottom_tools):
                    bottom = widget.mapTo(window, QPoint(0, widget.height())).y()
                    self.assertLessEqual(bottom, window.height())
                    self.assertFalse(widget.visibleRegion().isEmpty())


class StartupUpdateCheckTests(WindowTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.window = QWidget()
        self.window.db = SimpleNamespace(base_dir=str(self.folder))
        self.dialogs: list[dict] = []
        test = self

        class FakeUpdateCenter(QDialog):
            def __init__(self, _db, parent, initial_result, startup_prompt):
                super().__init__(parent)
                test.dialogs.append(initial_result)

            def open(self):
                pass

        self.patch(main_window, 'UpdateCenterDialog', FakeUpdateCenter)

    def check(self, answer) -> main_window._StartupUpdateCheck:
        """Run the check with this answer from the server (an exception is raised)."""
        server = self.patch(main_window.updater, 'check_updates', side_effect=[answer] if isinstance(answer, Exception) else None, return_value=answer)
        check = main_window._StartupUpdateCheck(self.window)
        self.addCleanup(check.stop)
        delivered: list[str] = []
        check._timer.stop()
        check._next_step()
        check._task.succeeded.connect(lambda _result: delivered.append('answer'))
        check._task.failed.connect(lambda _text: delivered.append('failure'))
        self.wait_until(lambda: delivered)
        self.assertEqual(1, server.call_count)
        return check

    def test_available_updates_are_shown(self) -> None:
        result = {'status': 'updates', 'manifest': {}}
        self.check(result)
        self.assertEqual([result], self.dialogs)

    def test_nothing_is_shown_when_the_program_is_up_to_date(self) -> None:
        check = self.check({'status': 'none', 'manifest': {}})
        self.assertEqual([], self.dialogs)
        self.assertFalse(check._timer.isActive())

    def test_without_a_connection_it_tries_again_later(self) -> None:
        check = self.check(TimeoutError('no network'))
        self.assertEqual([], self.dialogs)
        self.assertTrue(check._timer.isActive())
        self.assertEqual(check.RETRY_MS, check._timer.interval())
        check.stop()
        self.assertFalse(check._timer.isActive())

    def test_a_form_being_filled_in_is_not_interrupted(self) -> None:
        form = QDialog(self.window)
        self.patch(main_window.QApplication, 'activeModalWidget', lambda: form)
        check = self.check({'status': 'updates', 'manifest': {}})
        self.assertEqual([], self.dialogs)
        self.assertEqual(check.WINDOW_OPEN_MS, check._timer.interval())
        self.patch(main_window.QApplication, 'activeModalWidget', lambda: None)
        check._next_step()
        self.assertEqual(1, len(self.dialogs))


class ErrorReporterTests(WindowTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.patch(sys, '__excepthook__')
        self.boxes: list[str] = []
        self.patch(QMessageBox, 'critical', lambda _parent, _title, text: self.boxes.append(text))
        self.report = main_qt.ErrorReporter()

    def fail(self, error: BaseException) -> None:  # type: ignore[override]
        self.report(type(error), error, None)

    def test_an_error_is_shown_once_while_it_repeats(self) -> None:
        for _ in range(3):
            self.fail(ValueError('wrong amount'))
        self.assertEqual(1, len(self.boxes))
        self.assertIn('ValueError: wrong amount', self.boxes[0])
        self.fail(ValueError('another one'))
        self.assertEqual(2, len(self.boxes))
        later = time.monotonic() + self.report.REPEAT_AFTER_SEC + 1
        with mock.patch.object(main_qt.time, 'monotonic', return_value=later):
            self.fail(ValueError('another one'))
        self.assertEqual(3, len(self.boxes))

    def test_interrupting_the_program_from_the_console_shows_nothing(self) -> None:
        self.fail(KeyboardInterrupt())
        self.assertEqual([], self.boxes)

    def test_a_page_that_cannot_be_opened_is_reported(self) -> None:
        window = self.open_window()
        self.patch(sys, 'excepthook', self.report)
        self.patch(window._page_map['customs'], '_factory', side_effect=RuntimeError('page broken'))
        window.switchTo(window._page_map['customs'])
        self.assertEqual(1, len(self.boxes))
        self.assertIn('page broken', self.boxes[0])


class SeparateProgramTests(unittest.TestCase):
    """What depends on the start of the program, each in its own process."""

    def run_program(self, code: str) -> dict:
        # A message box would wait for ever for its answer: the process ends itself and says where it stood.
        code = 'import faulthandler; faulthandler.dump_traceback_later(60, exit=True)\n' + textwrap.dedent(code)
        with real_home():   # where Python finds the packages of the user; importing `support` leaves it at once
            done = subprocess.run([sys.executable, '-c', code], cwd=TESTS, capture_output=True, encoding='utf-8', errors='replace', timeout=90)
        self.assertEqual(0, done.returncode, done.stderr[-3000:])
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_the_language_is_applied_as_soon_as_the_program_starts(self) -> None:
        seen = self.run_program("""
            import json, support
            from PySide6.QtCore import QTimer
            from PySide6.QtWidgets import QApplication
            import main_qt
            from app.qt_ui import i18n, main_window
            i18n.set_lang('ar')
            for name in ('_schedule_startup_update_check', '_schedule_startup_telemetry', '_notify_shutdown_telemetry'):
                setattr(main_window, name, lambda *_: None)
            seen = {}
            def shown(window):
                app = QApplication.instance()
                window.show()
                seen.update(right_to_left=app.isRightToLeft(), font=app.font().family(), wanted=i18n.arabic_font()[0],
                            title=window.navigationInterface.widget('shipments').text(), expected=i18n.TRANSLATIONS['ar']['nav_shipments'])
                QTimer.singleShot(0, app.quit)
            main_window.OudexMainWindow.showMaximized = shown
            seen['code'] = main_qt.main()
            print(json.dumps(seen))
        """)
        self.assertEqual(0, seen['code'])
        self.assertTrue(seen['right_to_left'])
        self.assertEqual(seen['wanted'], seen['font'])
        self.assertEqual(seen['expected'], seen['title'])

    def test_a_database_that_cannot_be_opened_is_explained(self) -> None:
        seen = self.run_program("""
            import json, support
            from PySide6.QtWidgets import QMessageBox
            import main_qt
            texts = []
            QMessageBox.critical = lambda _parent, _title, text: texts.append(text)
            def broken():
                raise OSError('file is damaged')
            main_qt.DB = broken
            print(json.dumps({'code': main_qt.main(), 'texts': texts}))
        """)
        self.assertEqual(1, seen['code'])
        self.assertIn('file is damaged', seen['texts'][0])

    def test_the_program_also_works_without_the_fluent_widgets(self) -> None:
        seen = self.run_program("""
            import sys
            sys.modules['qfluentwidgets'] = None
            import json, support
            from app.qt_ui import compat, i18n, main_window
            app = support.qt_app()
            test = support.DatabaseTestCase()
            test.setUp()
            for name in ('_schedule_startup_update_check', '_schedule_startup_telemetry', '_notify_shutdown_telemetry'):
                setattr(main_window, name, lambda *_: None)
            window = main_window.OudexMainWindow(test.db)
            window.show()
            titles = []
            for index in range(len(main_window.PAGES)):
                window.set_page(index)
                titles.append(window.page_title_lbl.text())
            i18n.set_lang('en')
            window.close()
            test.doCleanups()
            print(json.dumps({'fluent': compat.HAS_FLUENT, 'pages': len(main_window.PAGES), 'titles': titles, 'english': window.btn_ref.text(),
                              'wanted': i18n.TRANSLATIONS['en']['btn_refresh_top']}))
        """)
        self.assertFalse(seen['fluent'])
        self.assertEqual(seen['pages'], len(set(seen['titles'])))
        self.assertEqual(seen['wanted'], seen['english'])


class IdentityTests(WindowTestCase):
    def test_the_panda_is_beside_the_name(self) -> None:
        mark = self.open_window()._app_identity.mark
        self.assertFalse(mark._picture.isNull())
        self.assertGreaterEqual(mark._picture.height(), 4 * mark.height())   # sharp on a dense screen


if __name__ == '__main__':
    unittest.main()
