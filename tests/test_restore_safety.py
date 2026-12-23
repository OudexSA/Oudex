"""Importing a file must either succeed completely or leave the current data untouched."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from support import DatabaseTestCase

from app.branding import user_data_dir
from app.db import DB


class RestoreSafetyTests(DatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.archive_dir = Path(self.db.storage_root('archive_root'))
        self.backup_dir = Path(self.db.storage_root('backup_root'))

    def companies(self) -> list[str]:
        return [row['name'] for row in self.db.q("SELECT name FROM companies ORDER BY name")]

    def make_source_db(self, company: str = 'Autre Société') -> Path:
        path = self.folder / 'source' / 'trade_manager.db'
        path.parent.mkdir(exist_ok=True)
        path.unlink(missing_ok=True)
        source = DB(str(path))
        source.exec("INSERT INTO companies(name,active) VALUES(?,1)", (company,))
        source.close()
        return path

    def make_pack(self, *, archives: dict[str, bytes] | None = None, manifest: str | None = None) -> Path:
        pack = self.folder / 'pack.tmpack'
        with zipfile.ZipFile(pack, 'w', zipfile.ZIP_STORED) as z:
            z.write(self.make_source_db(), 'trade_manager.db')
            if manifest is not None:
                z.writestr('manifest.json', manifest)
            for name, content in (archives or {}).items():
                z.writestr(name, content)
        return pack

    def assert_untouched(self, before: bytes) -> None:
        self.assertEqual(before, self.logical_dump())
        # The open connection must still read and write.
        self.assertEqual(['Atlas Export'], self.companies())
        self.db.exec("INSERT INTO settings(key,value) VALUES('probe','1')")
        self.db.exec("DELETE FROM settings WHERE key='probe'")
        leftovers = [p.name for p in Path(self.db.path).parent.iterdir() if '.import' in p.name or '.rollback' in p.name]
        self.assertEqual([], leftovers)
        self.assertEqual([], [p.name for p in self.archive_dir.parent.iterdir() if p.name.startswith('~r')])

    def logical_dump(self) -> bytes:
        return '\n'.join(self.db.conn.iterdump()).encode()

    # -- refused files ------------------------------------------------------
    def test_damaged_pack_keeps_current_database(self) -> None:
        pack = self.make_pack(archives={'archives/shipment/1/cmr.pdf': b'new'})
        data = bytearray(pack.read_bytes())
        data[len(data) // 2] ^= 0xFF
        pack.write_bytes(data)
        before = self.logical_dump()
        with self.assertRaises(ValueError):
            self.db.import_datapack(str(pack))
        self.assert_untouched(before)

    def test_truncated_pack_keeps_current_database(self) -> None:
        pack = self.make_pack()
        pack.write_bytes(pack.read_bytes()[: pack.stat().st_size // 2])
        before = self.logical_dump()
        with self.assertRaises(ValueError):
            self.db.import_datapack(str(pack))
        self.assert_untouched(before)

    def test_other_files_are_refused(self) -> None:
        foreign = self.folder / 'foreign.db'
        with sqlite3.connect(foreign) as conn:
            conn.execute('CREATE TABLE photos(id INTEGER)')
        conn.close()
        text = self.folder / 'notes.db'
        text.write_bytes(b'not a database')
        page = self.folder / 'download.tmpack'
        page.write_bytes(b'<!DOCTYPE html><html>quota exceeded</html>')
        before = self.logical_dump()
        for path in (foreign, text, page):
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                self.db.restore_db(str(path))
            self.assert_untouched(before)

    def test_damaged_attachment_refuses_the_whole_pack(self) -> None:
        pack = self.make_pack(archives={'archives/shipment/1/cmr.pdf': b'A' * 5000})
        data = pack.read_bytes()
        pack.write_bytes(data.replace(b'A' * 100, b'A' * 99 + b'B', 1))
        kept = self.archive_dir / 'shipment' / '1' / 'cmr.pdf'
        kept.parent.mkdir(parents=True)
        kept.write_bytes(b'old')
        before = self.logical_dump()
        with self.assertRaises(ValueError):
            self.db.import_datapack(str(pack))
        self.assert_untouched(before)
        self.assertEqual(b'old', kept.read_bytes())

    def test_paths_outside_the_archive_folder_are_refused(self) -> None:
        before = self.logical_dump()
        for name in ('archives/../../evil.txt', 'archives/a/.. /evil.txt', 'archives/C:/evil.txt', 'archives\\..\\evil.txt'):
            with self.subTest(name=name):
                pack = self.make_pack(archives={name: b'x'})
                with self.assertRaises(ValueError):
                    self.db.import_datapack(str(pack))
                self.assert_untouched(before)
                self.assertEqual([], [str(p) for p in self.folder.rglob('evil.txt')])

    def test_not_enough_disk_space_is_reported_before_any_change(self) -> None:
        pack = self.make_pack()
        before = self.logical_dump()
        usage = type('Usage', (), {'total': 1, 'used': 1, 'free': 0})()
        with patch('app.db.shutil.disk_usage', return_value=usage), self.assertRaisesRegex(ValueError, 'Espace disque'):
            self.db.import_datapack(str(pack))
        self.assert_untouched(before)

    # -- failure after the swap --------------------------------------------
    def test_failure_while_opening_the_new_database_puts_the_old_one_back(self) -> None:
        pack = self.make_pack()
        before = self.logical_dump()
        with patch.object(DB, '_migrate_schema', side_effect=RuntimeError('boom')), self.assertRaisesRegex(RuntimeError, 'boom'):
            self.db.import_datapack(str(pack))
        self.assert_untouched(before)

    def test_locked_database_file_is_left_in_place(self) -> None:
        pack = self.make_pack()
        before = self.logical_dump()
        with patch.object(DB, '_replace_file', side_effect=PermissionError('locked')), self.assertRaises(PermissionError):
            self.db.import_datapack(str(pack))
        self.assert_untouched(before)

    # -- successful imports -------------------------------------------------
    def test_import_replaces_data_and_keeps_a_copy_of_the_previous_database(self) -> None:
        pack = self.make_pack(archives={'archives/shipment/1/cmr.pdf': b'new'})
        result = self.db.import_datapack(str(pack))
        self.assertEqual(['Autre Société'], self.companies())
        self.assertEqual(b'new', (self.archive_dir / 'shipment' / '1' / 'cmr.pdf').read_bytes())
        self.assertEqual([], result['failed_attachments'])

        self.assertEqual(self.backup_dir, Path(result['safety_copy']).parent)
        self.db.restore_db(result['safety_copy'])
        self.assertEqual(['Atlas Export'], self.companies())

    def test_pack_without_extension_and_plain_database_are_accepted(self) -> None:
        pack = self.make_pack()
        bare = self.folder / 'download'
        os.replace(pack, bare)
        self.db.import_datapack(str(bare))
        self.assertEqual(['Autre Société'], self.companies())
        self.db.restore_db(str(self.make_source_db('Troisième')))
        self.assertEqual(['Troisième'], self.companies())

    def test_db_only_pack_keeps_local_attachments(self) -> None:
        document = self.folder / 'cmr.pdf'
        document.write_bytes(b'local')
        self.db.archive_attachment_file('shipment', 7, str(document), 'CMR')
        pack = self.make_pack(
            archives={'archives/shipment/7/cmr.pdf': b'from the pack'},
            manifest='{"pack_kind": "db_only", "includes_archives": false}',
        )
        self.db.import_datapack(str(pack))
        self.assertEqual(['Autre Société'], self.companies())
        rows = self.db.list_attachments('shipment', 7)
        self.assertEqual(1, len(rows))
        self.assertEqual(b'local', Path(rows[0][3]).read_bytes())

    def test_attachment_that_cannot_be_replaced_is_reported(self) -> None:
        pack = self.make_pack(archives={'archives/a.pdf': b'new a', 'archives/b.pdf': b'new b'})
        real_replace = os.replace

        def refuse_a(src, dst):
            if str(dst).endswith('a.pdf'):
                raise PermissionError('open in a viewer')
            return real_replace(src, dst)

        with patch('app.db.os.replace', side_effect=refuse_a):
            result = self.db.import_datapack(str(pack))
        self.assertEqual(['a.pdf'], result['failed_attachments'])
        self.assertEqual(b'new b', (self.archive_dir / 'b.pdf').read_bytes())

    def test_only_the_latest_safety_copies_are_kept(self) -> None:
        source = self.make_source_db()
        other = self.backup_dir / 'backup_20260101_000000.zip'
        other.write_bytes(b'user backup')
        for _ in range(DB._SAFETY_COPIES_KEPT + 2):
            self.db.restore_db(str(source))
        copies = list(self.backup_dir.glob(f'{DB._SAFETY_COPY_PREFIX}*.db'))
        self.assertEqual(DB._SAFETY_COPIES_KEPT, len(copies))
        self.assertTrue(other.exists())

    # -- exports and reset --------------------------------------------------
    def test_interrupted_backup_leaves_no_file_behind(self) -> None:
        destination = self.folder / 'usb'
        with patch('zipfile.ZipFile.write', side_effect=OSError('disk full')), self.assertRaises(OSError):
            self.db.backup_db(dest_dir=str(destination))
        self.assertEqual([], list(destination.iterdir()))

    def test_backup_can_be_restored(self) -> None:
        document = self.folder / 'facture.pdf'
        document.write_bytes(b'pdf')
        self.db.archive_attachment_file('invoice', 3, str(document))
        backup = self.db.backup_db(dest_dir=str(self.folder / 'out'))
        self.db.factory_reset()
        self.assertEqual([], self.companies())
        self.assertFalse((self.archive_dir / 'invoice' / '3' / 'facture.pdf').exists())
        self.db.restore_db(backup)
        self.assertEqual(['Atlas Export'], self.companies())
        self.assertEqual(b'pdf', Path(self.db.list_attachments('invoice', 3)[0][3]).read_bytes())

    def test_factory_reset_on_a_locked_file_keeps_the_application_usable(self) -> None:
        with patch('app.db.os.remove', side_effect=PermissionError('locked')), self.assertRaises(RuntimeError):
            self.db.factory_reset()
        self.assertEqual(['Atlas Export'], self.companies())


class DataFolderTests(unittest.TestCase):
    def test_another_folder_can_be_chosen(self) -> None:
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'OUDEX_DATA': folder}):
            self.assertEqual(Path(folder) / 'Oudex', user_data_dir())
        self.assertNotIn('OUDEX_DATA', os.environ)


class ResetMarkerTests(DatabaseTestCase):
    """The file RESET_DB_ON_FIRST_RUN beside the program asks for a new database, once."""

    def setUp(self) -> None:
        super().setUp()
        program = self.folder / 'program'
        program.mkdir()
        self.marker = program / 'RESET_DB_ON_FIRST_RUN'
        self.marker.touch()
        patcher = patch('app.db.__file__', str(program / 'app' / 'db.py'))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.db.close()

    def companies(self, *path: str) -> list[str]:
        """Those of the database that the program opens, or of the given one."""
        opened = DB(*path)
        try:
            return [row['name'] for row in opened.q("SELECT name FROM companies ORDER BY name")]
        finally:
            opened.close()

    def test_the_previous_database_is_set_aside_not_deleted(self) -> None:
        self.assertEqual([], self.companies())
        self.assertFalse(self.marker.exists())
        (previous,) = Path(self.db.path).parent.glob('trade_manager.db.before_reset_*')
        self.assertEqual(['Atlas Export'], self.companies(str(previous)))

        DB().exec("INSERT INTO companies(name,active) VALUES('Nouvelle',1)")
        self.assertEqual(['Nouvelle'], self.companies(), 'only the first start resets the data')

    def test_a_marker_that_cannot_be_removed_is_ignored(self) -> None:
        real_remove = os.remove

        def refuse_the_marker(path, *args, **kwargs):
            if Path(path) == self.marker:
                raise PermissionError('Program Files')
            return real_remove(path, *args, **kwargs)

        with patch('app.db.os.remove', side_effect=refuse_the_marker):
            self.assertEqual(['Atlas Export'], self.companies())

    def test_a_database_opened_by_its_path_is_not_concerned(self) -> None:
        self.assertEqual(['Atlas Export'], self.companies(self.db.path))
        self.assertTrue(self.marker.exists())


class AttachmentFileTests(DatabaseTestCase):
    def document(self, content: bytes, folder: str = 'scan') -> str:
        path = self.folder / folder / 'scan.pdf'
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
        return str(path)

    def contents(self) -> dict[str, bytes]:
        return {row[1]: Path(row[3]).read_bytes() for row in self.db.list_attachments('shipment', 1)}

    def test_two_documents_with_the_same_file_name_are_both_kept(self) -> None:
        self.db.archive_attachment_file('shipment', 1, self.document(b'cmr'), 'CMR')
        self.db.archive_attachment_file('shipment', 1, self.document(b'phyto'), 'PHYTO')
        self.assertEqual({'CMR': b'cmr', 'PHYTO': b'phyto'}, self.contents())

    def test_replacing_a_document_keeps_one_per_type(self) -> None:
        self.db.archive_attachment_file('shipment', 1, self.document(b'v1'), 'CMR')
        self.db.archive_attachment_file('shipment', 1, self.document(b'v2'), 'CMR')
        self.assertEqual({'CMR': b'v2'}, self.contents())
        self.assertEqual(1, len(self.db.list_attachments('shipment', 1)))

    def test_adding_the_archived_file_again_does_not_destroy_it(self) -> None:
        self.db.archive_attachment_file('shipment', 1, self.document(b'cmr'), 'CMR')
        archived = self.db.list_attachments('shipment', 1)[0][3]
        self.db.archive_attachment_file('shipment', 1, archived, 'CMR')
        self.assertEqual({'CMR': b'cmr'}, self.contents())

    def test_failed_copy_keeps_the_previous_document(self) -> None:
        self.db.archive_attachment_file('shipment', 1, self.document(b'v1'), 'CMR')
        with patch('app.db.shutil.copy2', side_effect=OSError('disk full')), self.assertRaises(OSError):
            self.db.archive_attachment_file('shipment', 1, self.document(b'v2', 'other'), 'CMR')
        self.assertEqual({'CMR': b'v1'}, self.contents())
        folder = Path(self.db.list_attachments('shipment', 1)[0][3]).parent
        self.assertEqual(['scan.pdf'], [p.name for p in folder.iterdir()])


if __name__ == '__main__':
    unittest.main()
