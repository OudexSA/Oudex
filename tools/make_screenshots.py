"""Take the pictures of README.md again, with invented data: docs/screenshots, in English, French and Arabic.

usage: python tools/make_screenshots.py

No window appears on the screen. Microsoft Excel is needed for the picture of a report. The data and the private manifest of the person who runs this are not read.
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE_SIZE = (1600, 852)
SHOWN_DATA_FOLDER, SHOWN_PROGRAM_FOLDER = r'C:\Users\Demo\AppData\Roaming', r'C:\Program Files (x86)\Oudex'

os.environ['QT_QPA_PLATFORM'] = 'windows'   # the real fonts of Windows
os.environ['QT_QPA_FONTDIR'] = ''
os.environ.setdefault('QT_SCALE_FACTOR', '1')
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT / 'tools')]
import support  # noqa: E402  (temporary data folder, no network, settings kept in memory)

from make_demo_database import Demo  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from PySide6.QtCore import QBuffer, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QLabel, QLineEdit  # noqa: E402

from app.client_account import client_accounts, write_client_statement  # noqa: E402
from app.exporters import export_client_balances_report  # noqa: E402
from app.invoice_template_export import ExcelSession  # noqa: E402
from app.qt_ui import main_window  # noqa: E402
from app.qt_ui.compat import apply_theme  # noqa: E402
from app.qt_ui.dialogs.update_center_dialog import UpdateCenterDialog  # noqa: E402
from app.qt_ui.i18n import set_lang  # noqa: E402
from app.qt_ui.services import updater  # noqa: E402
from app.version import APP_VERSION  # noqa: E402


def picture_of(widget, size: tuple[int, int]) -> Image.Image:
    widget.setAttribute(Qt.WA_DontShowOnScreen, True)
    widget.resize(*size)
    widget.show()
    QTest.qWait(400)
    for field in (*widget.findChildren(QLabel), *widget.findChildren(QLineEdit)):
        text = field.text()
        for folder, shown in ((str(support.TEST_HOME), SHOWN_DATA_FOLDER), (str(ROOT), SHOWN_PROGRAM_FOLDER)):
            text = text.replace(folder.rstrip('\\'), shown)
        if text != field.text():
            field.setText(text)
    QTest.qWait(50)
    buffer = QBuffer()
    buffer.open(QBuffer.WriteOnly)
    widget.grab().save(buffer, 'PNG')
    return Image.open(io.BytesIO(buffer.data().data())).convert('RGB')


class Pictures:
    def __init__(self, language: str) -> None:
        set_lang(language)
        self.db = support.DB(str(support.TEST_HOME / 'Oudex' / 'trade_manager.db'))
        self.repo = support.Repository(self.db)
        if not self.repo.company_names():
            Demo(self.repo, support.TEST_HOME).build()
        self.window = main_window.OudexMainWindow(self.db)
        picture_of(self.window, PAGE_SIZE)

    def close(self) -> None:
        support.discard(self.window)
        self.db.close()

    def page(self, key: str) -> Image.Image:
        self.window.switchTo(self.window._page_map[key])
        return picture_of(self.window, PAGE_SIZE)

    def update_window(self) -> UpdateCenterDialog:
        """The update centre, as if a private server offered newer data."""
        updater.record_data_version_applied(self.db, '2026-04-20-18H00', pack_kind='full')
        entry = {'version': '2026-04-24-18H00', 'drive_file_id': 'demo-file-identifier'}
        dialog = UpdateCenterDialog(self.db, self.window)
        updater.update_manifest_url = lambda _folder: 'https://updates.invalid/manifest.json'
        updater.fetch_json = lambda *_args, **_kwargs: {
            'app': {'version': APP_VERSION, 'drive_file_id': 'demo-file-identifier'},
            'data': entry, 'data_db_only': entry, 'data_recent_attachments': entry,
        }
        dialog.apply_update_result(updater.check_updates(self.db.base_dir), notify=False)
        return dialog

    def aged_balance(self) -> Image.Image:
        workbook, printed = support.TEST_HOME / 'balance.xlsx', support.TEST_HOME / 'balance.pdf'
        export_client_balances_report(client_accounts(self.repo, '', ''), str(workbook), metadata={'company': '', 'client': ''})
        with support.real_home(), ExcelSession() as session:   # Excel does not start with an invented one
            opened = session.app.Workbooks.Open(str(workbook), 0, True)
            opened.ExportAsFixedFormat(0, str(printed))
            opened.Close(False)
        return first_page(printed, footer=False)   # the sheet is half empty

    def client_statement(self) -> Image.Image:
        highest = client_accounts(self.repo, '', '')[0]
        return first_page(Path(write_client_statement(self.repo, highest, str(support.TEST_HOME / 'statement.pdf'))))


def first_page(document: Path, footer: bool = True) -> Image.Image:
    """What is printed on the first page, with a small margin."""
    import pypdfium2

    opened = pypdfium2.PdfDocument(document)
    picture = opened[0].render(scale=2).to_pil().convert('RGB')
    opened.close()
    if not footer:
        picture = picture.crop((0, 0, picture.width, int(picture.height * 0.92)))
    left, top, right, bottom = ImageChops.difference(picture, Image.new('RGB', picture.size, 'white')).getbbox()
    return picture.crop((max(left - 30, 0), max(top - 25, 0), min(right + 30, picture.width), min(bottom + 40, picture.height)))


def main() -> int:
    updater.LOCAL_MANIFESTS = ('manifest.json',)   # never the private one: the pictures are published
    apply_theme(support.qt_app(), dark=True)
    folder = ROOT / 'docs' / 'screenshots'
    english = Pictures('en')
    for key, name in (('dashboard', 'dashboard-overview'), ('shipments', 'shipments-workspace'), ('settings', 'update-backup-center')):
        english.page(key).save(folder / f'{name}.png', optimize=True)
    english.close()
    french = Pictures('fr')   # the language of the reports
    french.aged_balance().save(folder / 'aged-balance.png', optimize=True)
    french.client_statement().save(folder / 'client-statement.png', optimize=True)
    french.close()
    arabic = Pictures('ar')
    arabic.page('invoices').save(folder / 'arabic-interface.png', optimize=True)
    arabic.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
