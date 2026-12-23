"""What git and the release tool would publish."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath

from support import ROOT

sys.path.insert(0, str(ROOT / 'tools'))
import make_release  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from app.pdf_generator import write_pdf  # noqa: E402
from support import qt_app  # noqa: E402

SECRET = 'AKfy-invented-identifier-000'


class PublishedFilesTests(unittest.TestCase):
    def test_the_rules_are_read_like_git_reads_them(self) -> None:
        rules = make_release.ignore_rules(ROOT)
        expected = {
            'main_qt.py': False,
            'docs/tracking.private.gs': True,
            'manifest.private.json': True,
            'manifest.json': False,
            'templates/Template_Atlas.xlsx': True,
            'templates/Template_Standard.xlsx': False,
            'templates/README.md': False,
            'storage/note.txt': True,
            'app/storage/note.txt': False,
            'app/__pycache__/db.cpython-314.pyc': True,
            'copy/trade_manager.db': True,
            'copy/trade_manager.db-wal': True,
            'telemetry_settings.json': True,
        }
        self.assertEqual(expected, {path: make_release.is_ignored(PurePosixPath(path), rules) for path in expected})

    def test_the_public_sources_are_complete_and_hold_no_private_file(self) -> None:
        files = make_release.sources(ROOT, private=False)
        rules = make_release.ignore_rules(ROOT)
        self.assertEqual([], [path for path in files if make_release.is_ignored(path, rules)])
        needed = ('main_qt.py', 'manifest.json', 'LICENSE.txt', 'README.md', 'app/db.py', 'templates/Template_Standard.xlsx', 'tests/support.py')
        self.assertEqual([], [path for path in needed if PurePosixPath(path) not in files])

    def test_no_file_visible_to_git_holds_a_private_value(self) -> None:
        values = make_release.private_values(ROOT)
        if not values:
            self.skipTest('no private file in this folder')
        self.assertEqual([], make_release.leaks(ROOT, make_release.visible_to_git(ROOT), values))

    def test_a_private_value_is_found_in_a_text_a_workbook_and_a_pdf(self) -> None:
        qt_app()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'manifest.json').write_text('{}', encoding='utf-8')
            (root / 'manifest.private.json').write_text(
                json.dumps({'app': {'drive_file_id': SECRET, 'filename': 'Oudex.exe'}, 'telemetry': {'token': 'short'}}), encoding='utf-8')
            values = make_release.private_values(root)
            self.assertEqual({SECRET, 'short'}, set(values))

            (root / 'note.md').write_text(f'see {SECRET.upper()}', encoding='utf-8')
            (root / 'clean.md').write_text('nothing here', encoding='utf-8')
            workbook = Workbook()
            workbook.active['A1'] = SECRET
            workbook.save(root / 'book.xlsx')
            write_pdf(f'<p>{SECRET}</p>', str(root / 'paper.pdf'))
            files = [PurePosixPath(name) for name in ('note.md', 'clean.md', 'book.xlsx', 'paper.pdf')]
            found = make_release.leaks(root, files, {SECRET: 'manifest.private.json'})
            self.assertEqual(['note.md', 'book.xlsx', 'paper.pdf'], [line.split(':')[0] for line in found])


class UpdateServerTests(unittest.TestCase):
    def test_only_the_program_changes_in_the_manifest_of_the_server(self) -> None:
        others = {'data': {'version': '2026-08-05-13H42'}, 'oudex_flow': {'version': '4.4.5'}}
        published = {'app': {'version': '4.4.1', 'drive_file_id': 'the same file', 'filename': 'old.exe'}, **others}
        with tempfile.TemporaryDirectory() as folder:
            installer = Path(folder) / 'Oudex_Setup_4.5.0_interne.exe'
            installer.write_bytes(b'MZ')
            result = make_release.updated_manifest(published, installer, '4.5.0', 'notes')
        self.assertEqual({
            'version': '4.5.0', 'drive_file_id': 'the same file', 'filename': installer.name,
            'sha256': hashlib.sha256(b'MZ').hexdigest(), 'notes': 'notes',
        }, result.pop('app'))
        self.assertEqual(others, result)


if __name__ == '__main__':
    unittest.main()
