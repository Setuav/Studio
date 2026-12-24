"""Calling listeners that may raise or belong to destroyed Qt objects."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from functools import partial
from typing import Any

from setuav_studio.signal import is_deleted_qobject_error

logger = logging.getLogger(__name__)


def run_all(calls: Iterable[Callable[[], Any]]) -> None:
    """Make every one of ``calls``, those after one that raises too.

    The first error is raised once all are made; the errors after it are logged.
    """
    first_error: Exception | None = None
    for call in calls:
        try:
            call()
        except Exception as exc:
            if first_error is None:
                first_error = exc
            else:
                logger.exception("Another error after: %s", first_error)
    if first_error is not None:
        raise first_error


def dispatch_listeners(listeners: list[Callable[..., Any]], *args: Any) -> None:
    """Call every listener with ``args``.

    A listener whose Qt object was destroyed (a lambda capturing a deleted
    widget) is dropped; any other error propagates to the caller once the
    listeners after it were called.
    """

    def notify(listener: Callable[..., Any]) -> None:
        try:
            listener(*args)
        except RuntimeError as exc:
            if not is_deleted_qobject_error(exc):
                raise
            if listener in listeners:
                listeners.remove(listener)

    run_all([partial(notify, listener) for listener in listeners])
