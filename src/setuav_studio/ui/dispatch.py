"""Run calls from worker threads on the Qt UI thread."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal, Slot


class UiThreadDispatcher(QObject):
    """Queues each call to run on the thread this object lives in, the UI thread.

    Pass it to ``TaskManager.set_dispatcher`` so task callbacks may touch widgets.
    """

    _queued = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._queued.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def __call__(self, call: Callable[[], None]) -> None:
        self._queued.emit(call)

    @Slot(object)
    def _run(self, call: Callable[[], None]) -> None:
        call()


__all__ = ["UiThreadDispatcher"]
