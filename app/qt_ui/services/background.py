# -*- coding: utf-8 -*-
"""Run a slow job (network request, download) without blocking the window."""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal

Report = Callable[[int | None, str], None]


class TaskCancelled(Exception):
    """Raised inside a job once its task has been cancelled."""


class BackgroundTask(QObject):
    """One job on its own thread. Its signals arrive on the thread that created the task.

    The job receives a `report(percent, message)` function. Cancelling never kills the
    thread: the job stops at its next report, and the task is silent from the moment
    `cancel()` returns, so the window that started it can be closed at once. The thread is
    a daemon, so a server that does not answer cannot keep the program open.
    """

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(object, str)

    _from_thread = Signal(str, object, str)
    _running: set[BackgroundTask] = set()

    def __init__(self, job: Callable[[Report], Any]):
        super().__init__()
        self._job = job
        self._cancelled = threading.Event()
        self._from_thread.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def start(self) -> None:
        # Referenced until its last message is delivered, whatever its window does.
        self._running.add(self)
        threading.Thread(target=self._run, name='oudex-task', daemon=True).start()

    def cancel(self) -> None:
        self._cancelled.set()

    def _report(self, percent: int | None, message: str = '') -> None:
        if self._cancelled.is_set():
            raise TaskCancelled
        self._from_thread.emit('progress', percent, str(message or ''))

    def _run(self) -> None:
        try:
            outcome = ('succeeded', self._job(self._report), '')
        except TaskCancelled:
            outcome = ('cancelled', None, '')
        except Exception as exc:
            outcome = ('failed', None, str(exc) or type(exc).__name__)
        try:
            self._from_thread.emit(*outcome)
        except RuntimeError:
            pass  # the program is closing

    def _deliver(self, kind: str, value: Any, message: str) -> None:
        if kind != 'progress':
            self._running.discard(self)
        if self._cancelled.is_set():
            return
        if kind == 'progress':
            self.progress.emit(value, message)
        elif kind == 'succeeded':
            self.succeeded.emit(value)
        elif kind == 'failed':
            self.failed.emit(message)
