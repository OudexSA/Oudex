"""Test isolation and shared fixtures. Import this module before anything from `app`.

Running the tests must never touch the real Oudex data of the person running them:
- the user data folder is a temporary directory, removed when the run ends;
- network connections are refused;
- QSettings are kept in memory instead of the Windows registry;
- Qt runs without a display, with the fonts of Windows so that PDF files contain their text.
"""
from __future__ import annotations

import atexit
import faulthandler
import logging
import os
import shutil
import socket
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_HOME = Path(tempfile.mkdtemp(prefix='oudex_tests_'))
_REAL_HOME = {name: os.environ.get(name) for name in ('APPDATA', 'LOCALAPPDATA', 'USERPROFILE', 'HOME')}
for _name in _REAL_HOME:
    os.environ[_name] = str(TEST_HOME)
os.environ.pop('OUDEX_DATA', None)   # it would lead to a real folder
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
if os.name == 'nt':
    os.environ.setdefault('QT_QPA_FONTDIR', str(Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'))


@contextmanager
def real_home():
    """For starting Microsoft Excel: it opens no file at all when the user's folders are redirected."""
    redirected = {name: os.environ.get(name) for name in _REAL_HOME}
    try:
        _set_home(_REAL_HOME)
        yield
    finally:
        _set_home(redirected)


def _set_home(folders: dict[str, str | None]) -> None:
    for name, value in folders.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def _remove_test_home() -> None:
    logging.shutdown()  # releases errors.log, which Windows would keep locked
    shutil.rmtree(TEST_HOME, ignore_errors=True)


atexit.register(_remove_test_home)


def _refuse_network(*_args, **_kwargs):
    raise OSError('network access is disabled during tests')


socket.socket.connect = _refuse_network  # type: ignore[method-assign]
socket.create_connection = _refuse_network  # type: ignore[assignment]


class MemorySettings:
    """Stand-in for QSettings(organisation, application)."""

    _values: dict[tuple[str, str], object] = {}

    def __init__(self, *args, **_kwargs) -> None:
        self._scope = '/'.join(str(arg) for arg in args if isinstance(arg, str))

    def value(self, key, default=None, *_args, **_kwargs):
        return self._values.get((self._scope, key), default)

    def setValue(self, key, value) -> None:
        self._values[(self._scope, key)] = value

    def remove(self, key) -> None:
        self._values.pop((self._scope, key), None)

    def contains(self, key) -> bool:
        return (self._scope, key) in self._values

    def sync(self) -> None:
        pass


from PySide6 import QtCore  # noqa: E402

QtCore.QSettings = MemorySettings  # type: ignore[misc]

from app.db import DB  # noqa: E402
from app.qt_ui.services.repositories import Repository  # noqa: E402


_open_connection = DB._open_connection


def _open_connection_without_fsync(self) -> None:
    # Throw-away databases do not need to survive a power cut; this makes the suite faster.
    _open_connection(self)
    self.cur.execute('PRAGMA synchronous = OFF;')


DB._open_connection = _open_connection_without_fsync  # type: ignore[method-assign]


def qt_app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication(['oudex-tests'])


def discard(widget) -> None:
    """Delete a window at once. Left to the event loop, it would still receive the signals of the next tests."""
    widget.close()
    widget.deleteLater()
    qt_app().sendPostedEvents(widget, QtCore.QEvent.DeferredDelete)


class DatabaseTestCase(unittest.TestCase):
    """A new database with one company, one client, one partner and one supplier."""

    def setUp(self) -> None:
        # A window that waits for an answer would block the run for ever: say where, and stop.
        faulthandler.dump_traceback_later(120, exit=True)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        self.folder = Path(tempfile.mkdtemp(prefix='t', dir=TEST_HOME))
        previous = os.environ['APPDATA']
        os.environ['APPDATA'] = str(self.folder)
        self.addCleanup(os.environ.__setitem__, 'APPDATA', previous)

        self.db = DB(str(self.folder / 'Oudex' / 'trade_manager.db'))
        self.addCleanup(lambda: self.db.close())
        self.repo = Repository(self.db)
        self.company_id = self.db.exec("INSERT INTO companies(name,active) VALUES('Atlas Export',1)")
        self.client_id = self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES('Client Nord',1,0,'client')")
        self.partner_id = self.db.exec("INSERT INTO clients(name,active,is_partner,role) VALUES('Partenaire Sud',1,1,'partner')")
        self.supplier_id = self.db.exec("INSERT INTO suppliers(name,active) VALUES('Transit Demo',1)")

    def without_excel(self) -> None:
        """As on a computer that does not have Microsoft Excel."""
        from app.invoice_template_export import ExcelSession, ExcelUnavailable

        def unavailable(_session):
            raise ExcelUnavailable('not on this computer')

        patcher = mock.patch.object(ExcelSession, 'app', property(unavailable))
        patcher.start()
        self.addCleanup(patcher.stop)

    # -- builders -----------------------------------------------------------
    def shipment_payload(self, **changes) -> dict:
        payload = {
            'company_name': 'Atlas Export', 'export_no': '001/2026', 'date': '2026-01-05',
            'dest_kind': 'CLIENT', 'dest_name': 'Client Nord', 'sale_mode': 'Directe',
            'trailer_no': 'R-1001', 'arrival_weight': 1000, 'currency_code': 'EUR',
        }
        payload.update(changes)
        return payload

    def liquidation_payload(self, shipment_id: int, amount: float = 1000, **changes) -> dict:
        payload = {
            'company_name': 'Atlas Export', 'client_name': 'Client Nord', 'currency_code': 'EUR',
            'shipment_id': shipment_id, 'sale_mode': 'Directe', 'doc_date': '2026-01-10',
            'commercial_discount_rate': 0, 'commission_rate': 0,
            'sale_lines': [{'description': 'Vente', 'net_weight': 1000, 'unit_price': amount / 1000, 'amount': amount}],
        }
        payload.update(changes)
        return payload

    def invoice_payload(self, shipment_id: int, liquidation_id: int | None = None, amount: float = 1000, **changes) -> dict:
        payload = {
            'company_name': 'Atlas Export', 'client_name': 'Client Nord', 'currency_code': 'EUR',
            'invoice_no': 'F-001', 'date': '2026-01-12', 'shipment_id': shipment_id, 'liquidation_id': liquidation_id,
            'items': [{'description': 'Vente', 'qty': 1000, 'unit_price': amount / 1000, 'total': amount, 'shipment_id': shipment_id}],
        }
        payload.update(changes)
        return payload

    def payment_payload(self, amount: float, invoice_id: int | None = None, **changes) -> dict:
        payload = {
            'company_name': 'Atlas Export', 'client_name': 'Client Nord', 'currency_code': 'EUR',
            'date': '2026-01-20', 'amount': amount, 'invoice_id': invoice_id,
        }
        payload.update(changes)
        return payload

    def customs_payload(self, **changes) -> dict:
        payload = {
            'company_name': 'Atlas Export', 'client_name': 'Client Nord', 'supplier_name': 'Transit Demo',
            'currency_code': 'EUR', 'trailer_no': 'R-1001', 'invoice_no': 'D-001', 'invoice_date': '2026-01-15', 'amount': 100,
        }
        payload.update(changes)
        return payload

    def make_invoiced_shipment(self) -> tuple[int, int, int]:
        """Shipment, its liquidation (1000 EUR) and its invoice, linked together."""
        shipment_id = self.repo.save_shipment(self.shipment_payload())
        liquidation_id = self.repo.save_liquidation(self.liquidation_payload(shipment_id))
        invoice_id = self.repo.save_invoice(self.invoice_payload(shipment_id, liquidation_id))
        return shipment_id, liquidation_id, invoice_id

    # -- readers ------------------------------------------------------------
    def invoice_row(self, invoice_id: int) -> dict:
        return dict(self.db.one(
            """SELECT i.active, i.total_ttc, IFNULL(s.label,'') AS status
                 FROM invoices i LEFT JOIN invoice_statuses s ON s.id=i.status_id
                WHERE i.id=?""",
            (int(invoice_id),),
        ))
