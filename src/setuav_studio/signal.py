"""A plain-Python signal for core objects that must not depend on Qt."""

from __future__ import annotations

import inspect
import weakref
from collections.abc import Callable
from typing import Any


def is_deleted_qobject_error(exc: RuntimeError) -> bool:
    """Whether ``exc`` is shiboken refusing a call on a destroyed Qt object."""
    return "already deleted" in str(exc)


class Signal:
    """Callbacks connected to one notification, called in order by :meth:`emit`.

    Callbacks run synchronously on the thread that emits. A bound method is
    held weakly, so connecting it does not keep its object alive; a callback
    whose Qt object was destroyed is dropped when it is next called.
    """

    def __init__(self) -> None:
        self._slots: list[Callable[[], Callable[..., Any] | None]] = []

    @staticmethod
    def _ref(slot: Callable[..., Any]) -> Callable[[], Callable[..., Any] | None]:
        if inspect.ismethod(slot):
            return weakref.WeakMethod(slot)
        return _StrongRef(slot)

    def connect(self, slot: Callable[..., Any]) -> None:
        """Call ``slot`` with the emitted arguments on every :meth:`emit`."""
        ref = self._ref(slot)
        if ref not in self._slots:
            self._slots.append(ref)

    def disconnect(self, slot: Callable[..., Any]) -> None:
        """Stop calling ``slot``; a slot that is not connected is ignored."""
        ref = self._ref(slot)
        self._slots = [existing for existing in self._slots if existing != ref]

    def emit(self, *args: Any) -> None:
        """Call every connected slot with ``args``; a slot's error propagates."""
        for ref in list(self._slots):
            slot = ref()
            if slot is None:
                self._drop(ref)
                continue
            try:
                slot(*args)
            except RuntimeError as exc:
                if not is_deleted_qobject_error(exc):
                    raise
                self._drop(ref)

    def _drop(self, ref: Callable[[], Callable[..., Any] | None]) -> None:
        if ref in self._slots:
            self._slots.remove(ref)


class _StrongRef:
    """A reference to a plain function with the interface of ``weakref.WeakMethod``."""

    __slots__ = ("_slot",)

    def __init__(self, slot: Callable[..., Any]) -> None:
        self._slot = slot

    def __call__(self) -> Callable[..., Any]:
        return self._slot

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _StrongRef) and other._slot == self._slot

    def __hash__(self) -> int:
        return hash(self._slot)


__all__ = ["Signal", "is_deleted_qobject_error"]
