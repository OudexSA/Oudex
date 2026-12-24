"""Updates and device tracking: configuration, downloads, checks, what is recorded, background tasks."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import DatabaseTestCase, discard, qt_app

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QMessageBox, QWidget

from app.qt_ui.dialogs import update_center_dialog
from app.qt_ui.i18n import tr
from app.qt_ui.services import telemetry, updater
from app.qt_ui.services.background import BackgroundTask, TaskCancelled
from app.version import APP_VERSION

FILE_ID = 'F' * 24
ADDRESS = 'https://updates.invalid/manifest.json'
REPOSITORY = 'someone/Oudex'


class UpdateTestCase(DatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.db.base_dir = str(self.folder)   # where manifest.json is read
        self.patch(tempfile, 'tempdir', str(self.folder))
        telemetry._REMOTE_CONFIG_CACHE.update(loaded_at=0.0, config=None)

    def patch(self, target, name: str, *args, **kwargs):
        patcher = mock.patch.object(target, name, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def configure(self, **manifest) -> None:
        (self.folder / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8-sig')

    def wait_until(self, condition, seconds: float = 5) -> None:
        end = time.monotonic() + seconds
        while not condition() and time.monotonic() < end:
            qt_app().processEvents(QEventLoop.AllEvents, 20)
        self.assertTrue(condition(), 'nothing happened in time')


class Answer(io.BytesIO):
    """What the server sends back."""

    def __init__(self, content: bytes, content_type: str = 'application/octet-stream', length: int | None = None):
        super().__init__(content)
        self.headers = {'Content-Type': content_type, 'Content-Length': str(len(content) if length is None else length)}


class DownloadTests(UpdateTestCase):
    def serve(self, *answers: Answer) -> list[str]:
        """The next answers of the server. Returns the list of the addresses asked for."""
        asked: list[str] = []
        waiting = list(answers)

        def open_address(request, timeout=None):
            asked.append(request.full_url)
            return waiting.pop(0)

        self.patch(urllib.request, 'build_opener', return_value=SimpleNamespace(open=open_address))
        return asked

    def left_behind(self) -> list[Path]:
        return list(self.folder.glob(f'{updater.DOWNLOAD_FOLDER_PREFIX}*'))

    def test_a_pack_is_downloaded_and_checked(self) -> None:
        content = b'data' * 200_000
        self.serve(Answer(content))
        steps: list[int | None] = []
        path = updater.download_data_package(
            {'drive_file_id': FILE_ID, 'filename': '..\\..\\pack 7.tmpack', 'sha256': hashlib.sha256(content).hexdigest().upper()},
            progress=lambda percent, _message: steps.append(percent),
        )
        self.assertEqual('pack 7.tmpack', Path(path).name)
        self.assertEqual([Path(path).parent], self.left_behind(), 'the name of the file cannot choose another folder')
        self.assertEqual(content, Path(path).read_bytes())
        known = [step for step in steps if step is not None]
        self.assertEqual(sorted(known), known)
        updater.discard_download(path)
        self.assertEqual([], self.left_behind())

    def test_an_incomplete_or_altered_file_is_refused_and_removed(self) -> None:
        for answer, info, reason in (
            (Answer(b'half', length=8), {}, 'incomplet'),
            (Answer(b'altered'), {'sha256': '0' * 64}, 'corrompu'),
        ):
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                self.serve(answer)
                updater.download_data_package({'drive_file_id': FILE_ID, **info})
            self.assertEqual([], self.left_behind())

    def test_the_confirmation_page_of_drive_is_followed(self) -> None:
        page = (
            '<html><form id="download-form" action="https://drive.usercontent.google.com/download" method="get">'
            f'<input type="hidden" name="id" value="{FILE_ID}"><input type="hidden" name="export" value="download">'
            '<input type="hidden" name="confirm" value="t"></form></html>'
        )
        asked = self.serve(Answer(page.encode(), 'text/html; charset=utf-8'), Answer(b'the pack'))
        path = updater.download_data_package({'drive_file_id': FILE_ID, 'filename': 'x.tmpack'})
        self.assertEqual(b'the pack', Path(path).read_bytes())
        self.assertEqual(2, len(asked))
        self.assertIn('confirm=t', asked[1])

    def test_a_web_page_instead_of_the_file_is_explained(self) -> None:
        for page, reason in (('<html>Sign in</html>', 'page HTML'), ('<html>Quota exceeded</html>', 'quota')):
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                self.serve(Answer(page.encode(), 'text/html'))
                updater.download_data_package({'drive_file_id': FILE_ID})
            self.assertEqual([], self.left_behind())

    def test_a_cancelled_download_leaves_nothing(self) -> None:
        self.serve(Answer(b'data' * 1_000_000))

        def cancel_at_the_first_data(percent, _message) -> None:
            if percent is not None:
                raise TaskCancelled

        with self.assertRaises(TaskCancelled):
            updater.download_data_package({'drive_file_id': FILE_ID}, progress=cancel_at_the_first_data)
        self.assertEqual([], self.left_behind())

    def test_an_installer_must_be_a_program(self) -> None:
        self.serve(Answer(b'PK not a program'))
        with self.assertRaisesRegex(ValueError, r'\.exe valide'):
            updater.prepare_program_update({'drive_file_id': FILE_ID, 'version': '9.0.0'})
        self.assertEqual([], self.left_behind())
        self.serve(Answer(b'MZ a program'))
        self.assertEqual('Oudex_Setup_9.0.0.exe', Path(updater.prepare_program_update({'drive_file_id': FILE_ID, 'version': '9.0.0'})).name)

    def test_an_installer_can_come_from_an_https_address(self) -> None:
        content = b'MZ a program'
        info = {'url': 'https://files.invalid/setup.exe', 'version': '9.0.0', 'sha256': hashlib.sha256(content).hexdigest()}
        answers = [Answer(content), Answer(b'MZ altered'), Answer(b'<html>', 'text/html')]
        opened = self.patch(urllib.request, 'urlopen', side_effect=answers)
        self.assertEqual(content, Path(updater.prepare_program_update(info)).read_bytes())
        self.assertEqual(info['url'], opened.call_args.args[0].full_url)
        kept = self.left_behind()
        for reason in ('corrompu', 'page HTML'):
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                updater.prepare_program_update(info)
            self.assertEqual(kept, self.left_behind())

    def test_only_https_addresses_are_opened(self) -> None:
        opened = self.patch(urllib.request, 'urlopen')
        for address in ('http://files.invalid/setup.exe', 'file:///C:/setup.exe', 'ftp://files.invalid/setup.exe'):
            with self.subTest(address), self.assertRaisesRegex(ValueError, 'https'):
                updater.prepare_program_update({'url': address})
            with self.subTest(address), self.assertRaisesRegex(ValueError, 'https'):
                updater.fetch_json(address)
            self.assertFalse(telemetry._telemetry_config_from_manifest({'telemetry': {'webhook_url': address}})['enabled'])
        opened.assert_not_called()

    def test_the_signature_must_be_valid_and_the_expected_one(self) -> None:
        signature = {'Status': 'Valid', 'StatusMessage': '', 'Subject': 'CN=Oudex, C=FR', 'Thumbprint': 'AB12'}
        run = self.patch(updater.subprocess, 'run')
        for change, wanted, reason in (
            ({}, {'require_signature': True}, ''),
            ({}, {'signer_subject_contains': 'oudex', 'signer_thumbprint': 'ab:12'}, ''),
            ({'Status': 'NotSigned', 'StatusMessage': 'not signed'}, {'require_signature': True}, 'not signed'),
            ({}, {'signer_subject_contains': 'Another'}, 'sujet'),
            ({}, {'signer_thumbprint': 'FF'}, 'empreinte'),
        ):
            run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps({**signature, **change}), stderr='')
            with self.subTest(change=change, wanted=wanted):
                if reason:
                    with self.assertRaisesRegex(ValueError, reason):
                        updater.verify_executable_signature("C:\\it's here.exe", wanted)
                else:
                    updater.verify_executable_signature("C:\\it's here.exe", wanted)
            self.assertNotIn("it's here", ' '.join(run.call_args.args[0]), 'a path is never part of the command')
        run.reset_mock()
        updater.verify_executable_signature('setup.exe', {})
        run.assert_not_called()


class CheckTests(UpdateTestCase):
    def answer(self, **manifest) -> dict:
        self.configure(update_manifest_url=ADDRESS)
        self.patch(updater, 'fetch_json', return_value=manifest)
        return updater.check_updates(self.db.base_dir)

    def test_without_an_address_nothing_is_asked(self) -> None:
        fetch = self.patch(updater, 'fetch_json')
        self.assertEqual('not_configured', updater.check_updates(self.db.base_dir)['status'])
        self.configure(app={'version': '1.0.0'})
        self.assertEqual('not_configured', updater.check_updates(self.db.base_dir)['status'])
        fetch.assert_not_called()

    def test_the_private_manifest_comes_first(self) -> None:
        self.configure(update_manifest_url='')
        self.assertEqual('', updater.update_manifest_url(self.db.base_dir))
        (self.folder / 'manifest.private.json').write_text(json.dumps({'update_manifest_url': ADDRESS}), encoding='utf-8')
        self.assertEqual(ADDRESS, updater.update_manifest_url(self.db.base_dir))

    def test_only_a_newer_program_is_offered(self) -> None:
        major = int(APP_VERSION.split('.')[0])
        for version, expected in ((f'{major + 1}.0.0', True), (APP_VERSION, False), (f'{major - 1}.99.99', False)):
            result = self.answer(app={'version': version, 'drive_file_id': FILE_ID})
            self.assertEqual(expected, result['app_update'], version)
            self.assertEqual('updates' if expected else 'up_to_date', result['status'])

    def test_an_entry_without_a_file_is_not_an_update(self) -> None:
        result = self.answer(app={'version': '99.0.0', 'drive_file_id': 'PUT_THE_FILE_ID_HERE'})
        self.assertEqual('not_configured', result['status'])

    def test_a_data_pack_is_offered_until_it_is_applied(self) -> None:
        self.make_invoiced_shipment()
        data = {'version': '2026-05-01-10h00', 'drive_file_id': FILE_ID}
        self.assertTrue(self.answer(data=data)['data_update_full'])
        updater.record_data_version_applied(self.db, data['version'], pack_kind='full', filename='pack.tmpack')
        self.assertFalse(self.answer(data=data)['data_update_full'])
        self.assertEqual('pack.tmpack', updater.effective_local_versions(self.db.base_dir)['data_full_filename'])

    def test_a_database_emptied_for_a_new_season_is_not_offered_the_old_packs(self) -> None:
        old, new = ({'version': version, 'drive_file_id': FILE_ID} for version in ('2026-05-01-10h00', '2027-01-15-10h00'))
        kinds = ('data', 'data_db_only', 'data_recent_attachments')
        self.assertTrue(self.answer(**dict.fromkeys(kinds, old))['data_update'], 'a new installation')
        updater.record_data_version_applied(self.db, old['version'], pack_kind='full', filename='pack.tmpack')
        self.assertTrue(updater._local_database_is_empty())
        self.assertEqual('up_to_date', self.answer(**dict.fromkeys(kinds, old))['status'])
        self.assertTrue(self.answer(data=new)['data_update_full'], 'a pack of the new season')
        self.db.factory_reset()
        self.assertTrue(self.answer(data=old)['data_update_full'], 'a factory reset forgets the packs')

    def test_a_server_that_cannot_be_reached_is_told_from_a_bad_answer(self) -> None:
        self.configure(update_manifest_url=ADDRESS)
        with self.assertRaises(TimeoutError):
            updater.check_updates(self.db.base_dir)
        self.patch(urllib.request, 'urlopen', side_effect=lambda *_args, **_kwargs: Answer(b'<html>Sign in</html>', 'text/html'))
        with self.assertRaises(ValueError):
            updater.check_updates(self.db.base_dir)

    def test_a_manifest_saved_with_a_byte_order_mark_is_read(self) -> None:
        self.configure(update_manifest_url=ADDRESS)
        raw = b'\xef\xbb\xbf' + json.dumps({'app': {'version': '99.0.0', 'drive_file_id': FILE_ID}}).encode()
        self.patch(urllib.request, 'urlopen', side_effect=lambda *_args, **_kwargs: Answer(raw))
        self.assertTrue(updater.check_updates(self.db.base_dir)['app_update'])

    def test_a_damaged_state_file_is_only_forgotten(self) -> None:
        updater.update_state_path().write_text('{"last_check": 12', encoding='utf-8')
        self.assertEqual(0, updater.load_update_state()['last_check'])
        updater.save_update_state({**updater.load_update_state(), 'last_check': 7})
        self.assertEqual(7, updater.load_update_state()['last_check'])


class GitHubTests(UpdateTestCase):
    """The program can be published in the releases of a public repository, beside or instead of the update server."""

    def release(self, version: str = '99.0.0', **changes) -> dict:
        name = f'Oudex_Setup_{version}.exe'
        installer = {'name': name, 'digest': 'sha256:' + 'ab' * 32, 'browser_download_url': 'https://elsewhere.invalid/x.exe'}
        return {'tag_name': f'v{version}', 'name': f'Oudex {version}', 'assets': [{'name': 'SHA256SUMS.txt'}, installer], **changes}

    def publish(self, release: dict | Exception, **manifest) -> dict:
        """What the check finds when GitHub gives this answer."""
        self.configure(github_repository=REPOSITORY, **manifest)
        answer = {'side_effect': release} if isinstance(release, Exception) else {'return_value': Answer(json.dumps(release).encode())}
        self.opened = self.patch(urllib.request, 'urlopen', **answer)
        return updater.check_updates(self.db.base_dir)

    def error(self, code: int) -> urllib.error.HTTPError:
        return urllib.error.HTTPError('https://api.github.com', code, 'refused', None, None)

    def test_the_installer_of_the_last_release_is_offered(self) -> None:
        result = self.publish(self.release())
        self.assertTrue(result['app_update'])
        self.assertFalse(result['data_update'])
        self.assertEqual({
            'version': '99.0.0', 'filename': 'Oudex_Setup_99.0.0.exe', 'sha256': 'ab' * 32, 'notes': 'Oudex 99.0.0',
            'url': f'https://github.com/{REPOSITORY}/releases/download/v99.0.0/Oudex_Setup_99.0.0.exe',
        }, result['manifest']['app'])
        request = self.opened.call_args.args[0]
        self.assertEqual(f'https://api.github.com/repos/{REPOSITORY}/releases/latest', request.full_url)
        self.assertEqual({'User-agent': 'Oudex-Updater/1.0', 'Accept': 'application/vnd.github+json'}, request.headers, 'nothing about the user')

    def test_a_release_that_cannot_be_installed_is_not_an_update(self) -> None:
        unchecked = [{'name': 'Oudex_Setup_99.0.0.exe'}]
        for release in (self.release(APP_VERSION), self.release(assets=[]), self.release(assets=unchecked), self.release('nightly'), self.error(404)):
            with self.subTest(release=release):
                self.assertEqual('up_to_date', self.publish(release)['status'])

    def test_the_newest_program_is_offered_and_the_data_stay_on_the_update_server(self) -> None:
        self.make_invoiced_shipment()
        server = {'data': {'version': '2026-05-01-10h00', 'drive_file_id': FILE_ID}}
        for on_the_server, expected in (('98.0.0', 'url'), ('99.0.0', 'drive_file_id'), ('99.1.0', 'drive_file_id')):
            app = {'version': on_the_server, 'drive_file_id': FILE_ID}
            self.patch(updater, 'fetch_json', return_value={**server, 'app': app})
            with self.subTest(on_the_server):
                result = self.publish(self.release(), update_manifest_url=ADDRESS)
                self.assertIn(expected, result['manifest']['app'])
                self.assertTrue(result['app_update'] and result['data_update_full'])

    def test_a_source_that_does_not_answer_is_told_unless_the_other_has_an_update(self) -> None:
        for code in (403, 500):
            with self.subTest(code), self.assertRaisesRegex(TimeoutError, str(code)):
                self.publish(self.error(code))
        fetch = self.patch(updater, 'fetch_json', side_effect=TimeoutError('no server'))
        self.assertTrue(self.publish(self.release(), update_manifest_url=ADDRESS)['app_update'])
        with self.assertRaisesRegex(TimeoutError, 'no server'):
            self.publish(self.release(APP_VERSION), update_manifest_url=ADDRESS)
        self.assertEqual(0, updater.load_update_state()['last_check'])
        fetch.side_effect, fetch.return_value = None, {'app': {'version': '99.1.0', 'drive_file_id': FILE_ID}}
        self.assertTrue(self.publish(self.error(403), update_manifest_url=ADDRESS)['app_update'])

    def test_only_a_name_of_repository_is_used(self) -> None:
        for value in ('', 'Oudex', 'https://github.com/someone/Oudex', '../x/y', 'someone/Oudex/releases', 'some one/Oudex'):
            self.configure(github_repository=value)
            self.assertEqual('', updater.github_repository(self.db.base_dir), value)

    def test_the_update_centre_downloads_it(self) -> None:
        content = b'MZ the new version'
        release = self.release()
        release['assets'][1]['digest'] = 'sha256:' + hashlib.sha256(content).hexdigest()
        self.configure(github_repository=REPOSITORY)
        self.patch(urllib.request, 'urlopen', side_effect=[Answer(json.dumps(release).encode()), Answer(content)])
        self.patch(update_center_dialog, 'show_info')
        self.patch(update_center_dialog.QMessageBox, 'question', return_value=QMessageBox.Yes)
        started = self.patch(update_center_dialog.subprocess, 'Popen')
        qt_app()
        dialog = update_center_dialog.UpdateCenterDialog(self.db)
        self.addCleanup(discard, dialog)
        dialog.check_updates()
        self.wait_until(dialog.btn_app.isEnabled)
        self.assertEqual('99.0.0', dialog.lbl_remote_app.text())
        self.assertFalse(dialog.btn_data.isEnabled())
        dialog.update_program()
        self.wait_until(lambda: started.called)
        self.assertEqual(content, Path(started.call_args.args[0][0]).read_bytes())


class BackgroundTaskTests(UpdateTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        qt_app()

    def run_task(self, job) -> tuple[BackgroundTask, list]:
        events: list = []
        task = BackgroundTask(job)
        task.succeeded.connect(lambda value: events.append(('done', value, threading.current_thread())))
        task.failed.connect(lambda message: events.append(('failed', message, threading.current_thread())))
        task.progress.connect(lambda percent, message: events.append(('progress', percent, message)))
        task.start()
        return task, events

    def test_the_result_arrives_in_the_thread_of_the_window(self) -> None:
        def job(report):
            report(10, 'started')
            report(None, 'waiting')
            return {'answer': threading.current_thread()}

        _task, events = self.run_task(job)
        self.wait_until(lambda: len(events) == 3)
        self.assertEqual([('progress', 10, 'started'), ('progress', None, 'waiting')], events[:2])
        kind, value, thread = events[2]
        self.assertEqual('done', kind)
        self.assertIs(threading.main_thread(), thread)
        self.assertIsNot(threading.main_thread(), value['answer'])

    def test_a_failure_gives_its_message(self) -> None:
        def job(_report):
            raise ValueError('no such file')

        _task, events = self.run_task(job)
        self.wait_until(lambda: bool(events))
        self.assertEqual(('failed', 'no such file'), events[0][:2])

    def test_nothing_is_heard_from_a_cancelled_task(self) -> None:
        waiting, go_on, stopped = threading.Event(), threading.Event(), threading.Event()

        def job(report):
            waiting.set()
            go_on.wait(5)
            try:
                report(50, 'half')
            except TaskCancelled:
                stopped.set()
                raise

        task, events = self.run_task(job)
        self.assertTrue(waiting.wait(5))
        task.cancel()
        go_on.set()
        self.wait_until(lambda: task not in BackgroundTask._running)
        self.assertTrue(stopped.is_set())
        self.assertEqual([], events)


class UpdateCentreTests(UpdateTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        qt_app()

    def setUp(self) -> None:
        super().setUp()
        self.shown: list[tuple[str, str]] = []
        for name in ('show_info', 'show_warning', 'show_error'):
            self.patch(update_center_dialog, name, lambda _parent, _title, text, kind=name: self.shown.append((kind, text)))
        self.patch(QMessageBox, 'question', return_value=QMessageBox.Yes)
        self.sent = self.patch(telemetry, 'queue_update_event')

    def open(self, parent=None) -> update_center_dialog.UpdateCenterDialog:
        dialog = update_center_dialog.UpdateCenterDialog(self.db, parent)
        self.addCleanup(discard, dialog)
        return dialog

    def restarts(self) -> list:
        """The restarts asked for. Never put a Mock on a class of Qt: PySide takes it for a slot and the process ends."""
        asked: list = []
        self.patch(update_center_dialog.UpdateCenterDialog, '_restart_application', lambda dialog: asked.append(dialog))
        return asked

    def test_the_answer_of_the_server_enables_the_right_buttons(self) -> None:
        self.configure(update_manifest_url=ADDRESS)
        self.patch(updater, 'fetch_json', return_value={
            'app': {'version': '99.0.0', 'drive_file_id': FILE_ID, 'notes': 'Nouveau programme'},
            'data': {'version': '2020-01-01-10H00', 'drive_file_id': FILE_ID},
        })
        self.make_invoiced_shipment()
        updater.record_data_version_applied(self.db, '2026-01-01-10H00', pack_kind='full')
        dialog = self.open()
        dialog.check_updates()
        self.assertFalse(dialog.btn_check.isEnabled())
        self.wait_until(dialog.btn_check.isEnabled)
        self.assertEqual('99.0.0', dialog.lbl_remote_app.text())
        self.assertTrue(dialog.btn_app.isEnabled())
        self.assertFalse(dialog.btn_data.isEnabled(), 'an older pack is not an update')
        self.assertIn('Nouveau programme', dialog.lbl_notes.text())
        self.assertEqual('show_info', self.shown[-1][0])

    def test_without_an_address_the_window_says_so(self) -> None:
        dialog = self.open()
        dialog.check_updates()
        self.wait_until(dialog.btn_check.isEnabled)
        self.assertEqual(tr('update_status_not_configured'), dialog.lbl_status.text())
        self.assertFalse(any(button.isEnabled() for button in (dialog.btn_app, dialog.btn_data, dialog.btn_data_db_only, dialog.btn_data_recent)))

    def test_a_server_that_does_not_answer_is_explained(self) -> None:
        self.configure(update_manifest_url=ADDRESS)
        dialog = self.open()
        dialog.check_updates()
        self.wait_until(dialog.btn_check.isEnabled)
        self.assertEqual(tr('update_status_failed'), dialog.lbl_status.text())
        self.assertEqual('show_error', self.shown[-1][0])

    def test_closing_the_window_cancels_the_download(self) -> None:
        started, cancelled = threading.Event(), threading.Event()

        def endless(_info, progress, **_kwargs):
            started.set()
            try:
                while True:
                    progress(10, 'downloading')
                    time.sleep(0.01)
            except TaskCancelled:
                cancelled.set()
                raise

        self.patch(updater, 'download_data_package', side_effect=endless)
        dialog = self.open()
        dialog.remote_data_info = {'drive_file_id': FILE_ID}
        dialog.update_data()
        self.assertTrue(started.wait(5))
        dialog.reject()
        self.assertTrue(cancelled.wait(5))
        self.assertIsNone(dialog._task)
        self.assertEqual([], self.shown)

    def test_a_data_pack_replaces_the_data_and_is_then_recorded(self) -> None:
        shipment_id, _liquidation_id, _invoice_id = self.make_invoiced_shipment()
        pack = Path(self.db.export_datapack_db_only(dest_dir=str(self.folder)))
        self.repo.save_shipment(self.shipment_payload(trailer_no='R-9999'), mode='edit', shipment_id=shipment_id)
        downloaded = Path(updater._download_path('pack.tmpack', 'x'))
        shutil.copyfile(pack, downloaded)
        self.patch(updater, 'download_data_package', return_value=str(downloaded))
        restarts = self.restarts()
        window = QWidget()
        self.addCleanup(discard, window)
        window.refresh_all_pages = mock.Mock()

        dialog = self.open(window)
        dialog.remote_data_db_only_info = {'drive_file_id': FILE_ID, 'version': '2026-05-01-10h00', 'filename': 'pack.tmpack'}
        dialog.update_data_db_only()
        self.assertEqual('', updater.load_update_state()['data_db_only_version_applied'], 'nothing is applied yet')
        self.wait_until(lambda: bool(restarts) or any(kind == 'show_error' for kind, _text in self.shown))
        self.assertEqual([dialog], restarts)
        self.assertEqual('R-1001', self.repo.shipment_record_by_id(shipment_id)['trailer_no'])
        self.assertEqual('2026-05-01-10h00', updater.load_update_state()['data_db_only_version_applied'])
        window.refresh_all_pages.assert_called_once()
        self.assertFalse(downloaded.exists())
        self.assertTrue(list(Path(self.db.storage_root('backup_root')).glob('*.zip')), 'a backup is made first')
        self.sent.assert_called_once()

    def test_a_damaged_pack_changes_nothing(self) -> None:
        shipment_id, _liquidation_id, _invoice_id = self.make_invoiced_shipment()
        downloaded = Path(updater._download_path('pack.tmpack', 'x'))
        downloaded.write_bytes(b'PK damaged')
        self.patch(updater, 'download_data_package', return_value=str(downloaded))
        restarts = self.restarts()
        dialog = self.open()
        dialog.remote_data_info = {'drive_file_id': FILE_ID, 'version': '2026-05-01-10h00'}
        dialog.update_data()
        self.wait_until(lambda: bool(self.shown))
        self.assertEqual('show_error', self.shown[-1][0])
        self.assertEqual([], restarts)
        self.assertEqual('R-1001', self.repo.shipment_record_by_id(shipment_id)['trailer_no'])
        self.assertEqual('', updater.load_update_state()['data_full_version_applied'])
        self.assertTrue(dialog.btn_check.isEnabled() and dialog.close_btn.isEnabled())
        self.assertFalse(downloaded.exists())

    def test_the_installer_is_started_and_the_program_closes(self) -> None:
        self.patch(updater, 'prepare_program_update', return_value='C:\\temp\\Oudex_Setup_99.exe')
        start = self.patch(update_center_dialog.subprocess, 'Popen')
        window = QWidget()
        self.addCleanup(discard, window)
        window.show()
        dialog = self.open(window)
        dialog.remote_app_info = {'drive_file_id': FILE_ID, 'version': '99.0.0'}
        dialog.update_program()
        self.wait_until(lambda: start.called)
        self.assertEqual(['C:\\temp\\Oudex_Setup_99.exe'], start.call_args.args[0])
        self.assertFalse(window.isVisible())
        self.assertNotIn('99.0.0', json.dumps(updater.load_update_state()), 'only the new program can say that it is installed')


class DeviceTrackingTests(UpdateTestCase):
    WEBHOOK = {'telemetry': {'enabled': True, 'webhook_url': 'https://tracking.invalid/hook', 'token': 'x'}}

    def send_now(self) -> mock.Mock:
        """Make the threads run at once, and return what stands for the server."""
        class AtOnce:
            def __init__(self, target, **_kwargs):
                self.start = target

        self.patch(telemetry.threading, 'Thread', AtOnce)
        return self.patch(urllib.request, 'urlopen', side_effect=lambda *_args, **_kwargs: Answer(b'{"ok": true}'))

    def test_a_copy_without_address_sends_nothing(self) -> None:
        server = self.send_now()
        self.assertFalse(telemetry.is_configurable(self.db.base_dir))
        telemetry.queue_startup_heartbeat(self.db)
        telemetry.queue_update_event(self.db, 'data_update_applied')
        self.assertFalse(telemetry.send_shutdown_event(self.db))
        server.assert_not_called()
        self.assertEqual([], telemetry.load_telemetry_state()['pending_events'])

    def test_an_opening_is_reported_when_an_address_is_configured(self) -> None:
        self.configure(**self.WEBHOOK)
        server = self.send_now()
        telemetry.queue_startup_heartbeat(self.db)
        sent = json.loads(server.call_args.args[0].data)
        self.assertEqual(('app_opened', APP_VERSION), (sent['event'], sent['app_version']))
        self.assertEqual([], telemetry.load_telemetry_state()['pending_events'])

    def test_a_refusal_of_the_user_is_respected(self) -> None:
        self.configure(**self.WEBHOOK)
        server = self.send_now()
        telemetry.send_shutdown_event(self.db, started_at=time.time() - 65)
        self.assertEqual('1m05s', telemetry.load_telemetry_state()['pending_events'][0]['session_duration_text'].replace(' ', ''))
        telemetry.set_local_telemetry_enabled(self.db.base_dir, False)
        self.assertEqual([], telemetry.load_telemetry_state()['pending_events'])
        telemetry.queue_startup_heartbeat(self.db)
        self.assertFalse(telemetry.send_shutdown_event(self.db))
        server.assert_not_called()

    def test_an_event_that_could_not_be_sent_is_sent_later(self) -> None:
        self.configure(**self.WEBHOOK)
        server = self.send_now()
        server.side_effect = OSError('no connection')
        telemetry.queue_startup_heartbeat(self.db)
        self.assertEqual(1, len(telemetry.load_telemetry_state()['pending_events']))
        self.assertIn('no connection', telemetry.load_telemetry_state()['last_error'])
        server.side_effect = lambda *_args, **_kwargs: Answer(b'{"ok": true}')
        telemetry.queue_startup_heartbeat(self.db)
        self.assertEqual([], telemetry.load_telemetry_state()['pending_events'])
        self.assertEqual('', telemetry.load_telemetry_state()['last_error'])


if __name__ == '__main__':
    unittest.main()
