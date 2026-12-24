"""The Google Apps Script that keeps the device tracking workbook, run by Node.js with an imitation of Google Sheets."""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which('node')


class TrackingScriptTests(unittest.TestCase):
    @unittest.skipUnless(NODE, 'Node.js is not installed')
    def test_the_tracking_workbook(self) -> None:
        script = Path(__file__).with_name('tracking_script.js')
        result = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=60, check=False)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
