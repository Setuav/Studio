"""The plain-Python Signal core objects notify with."""

from __future__ import annotations

import gc

import pytest
import shiboken6
from PySide6.QtCore import QObject

from setuav_studio.signal import Signal


class _Listener:
    def __init__(self, heard: list[object]) -> None:
        self.heard = heard

    def on_emit(self, value: object) -> None:
        self.heard.append(value)


def test_slots_run_in_order_once_each_until_disconnected() -> None:
    heard: list[object] = []
    signal = Signal()

    def first(value: object) -> None:
        heard.append(("first", value))

    listener = _Listener(heard)
    signal.connect(first)
    signal.connect(listener.on_emit)
    signal.connect(first)
    signal.emit(1)
    assert heard == [("first", 1), 1]

    signal.disconnect(first)
    signal.disconnect(first)
    signal.emit(2)
    assert heard == [("first", 1), 1, 2]


def test_a_bound_method_does_not_keep_its_object_alive() -> None:
    heard: list[object] = []
    signal = Signal()
    listener = _Listener(heard)
    signal.connect(listener.on_emit)
    del listener
    gc.collect()
    signal.emit(1)
    assert heard == []
    assert signal._slots == []


def test_a_slot_may_disconnect_itself_while_the_signal_emits() -> None:
    heard: list[object] = []
    signal = Signal()

    def once(value: object) -> None:
        heard.append(value)
        signal.disconnect(once)

    signal.connect(once)
    signal.connect(heard.append)
    signal.emit(1)
    signal.emit(2)
    assert heard == [1, 1, 2]


def test_a_destroyed_qt_object_is_dropped_and_other_errors_propagate() -> None:
    class Receiver(QObject):
        def on_emit(self, _value: object) -> None:
            self.objectName()

    signal = Signal()
    receiver = Receiver()
    signal.connect(receiver.on_emit)
    shiboken6.delete(receiver)
    signal.emit(1)
    assert signal._slots == []

    def broken(_value: object) -> None:
        raise RuntimeError("a real error")

    signal.connect(broken)
    with pytest.raises(RuntimeError, match="a real error"):
        signal.emit(1)
    assert len(signal._slots) == 1
