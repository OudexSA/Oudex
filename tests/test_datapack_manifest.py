import json
import os
import tempfile
import unittest
import zipfile

import support  # noqa: F401  (isolates the run from the real user data)

from app.db import DB


class DataPackManifestTests(unittest.TestCase):
    def test_full_pack_reports_actual_archive_file_count(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = DB(os.path.join(temp_dir, "trade_manager.db"))
            archive_dir = os.path.join(temp_dir, "archives")
            os.makedirs(os.path.join(archive_dir, "shipments", "1"))
            with open(os.path.join(archive_dir, "first.pdf"), "wb") as handle:
                handle.write(b"first")
            with open(os.path.join(archive_dir, "shipments", "1", "second.pdf"), "wb") as handle:
                handle.write(b"second")

            try:
                pack_path = db.export_datapack(
                    dest_dir=temp_dir,
                    archive_dir=archive_dir,
                    include_archives=True,
                )
            finally:
                db.close()

            with zipfile.ZipFile(pack_path) as pack:
                manifest = json.loads(pack.read("manifest.json").decode("utf-8"))
                archive_files = [name for name in pack.namelist() if name.startswith("archives/")]

            self.assertEqual(2, len(archive_files))
            self.assertEqual(2, manifest["counts"]["archived_attachments_in_pack"])


if __name__ == "__main__":
    unittest.main()
