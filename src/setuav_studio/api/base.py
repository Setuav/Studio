"""What every part of :class:`~setuav_studio.api.StudioAPI` stands on."""

from __future__ import annotations

import logging
import weakref
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, TypeAlias

from setuav_studio.utilities.listeners import dispatch_listeners

from .events import StudioEvents
from .problem import Problem

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument
    from setuav_studio.task.manager import TaskManager
    from setuav_studio.ui.api import StudioUI
    from setuav_studio.units import UnitManager

    from .api import StudioAPI


UnsubscribeCallable: TypeAlias = Callable[[], None]

logger = logging.getLogger(__name__)

_STATUS_LOG_LEVELS = {"warning": logging.WARNING, "error": logging.ERROR}


class BaseAPI:
    """The open project, status and progress, events, problems, and whose each registration is."""

    def __init__(self) -> None:
        self._project: ProjectDocument | None = None
        self._ui: StudioUI | None = None
        self._status_handler: Callable[[str, str, int], None] | None = None
        self._pending_status: list[tuple[str, str, int]] = []
        self._progress_handler: Callable[[int, int, str], None] | None = None
        self._plugin_problems: dict[str, list[Problem]] = {}
        self._problems_changed_handler: Callable[[], Any] | None = None
        # The plugin whose activate() is running, and what to undo when each plugin goes.
        self._registering_for: str | None = None
        self._releasing: bool = False
        self._releases: dict[str, list[Callable[[], None]]] = {}
        # The plugin that registered each component type and solver, for project requirements.
        self._owners: dict[tuple[str, str], str] = {}
        self._event_subscribers: dict[str, list[Callable[[Any], None]]] = {}
        from setuav_studio.task.manager import TaskManager

        self._tasks = TaskManager(self)
        api_ref = weakref.ref(self)
        from setuav_studio.units import get_unit_manager

        unit_manager = get_unit_manager()

        def _on_units_changed() -> None:
            api = api_ref()
            if api is None:
                unit_manager.units_changed.disconnect(_on_units_changed)
                return
            api.publish(StudioEvents.UNITS_CHANGED)

        unit_manager.units_changed.connect(_on_units_changed)

    @property
    def units(self) -> UnitManager:
        """Access application-wide unit manager and conversions."""
        from setuav_studio.units import get_unit_manager

        return get_unit_manager()

    @property
    def has_ui(self) -> bool:
        """Whether Studio runs with its Qt user interface, :attr:`ui`."""
        return self._ui is not None

    @property
    def ui(self) -> StudioUI:
        """Studio's user interface; check :attr:`has_ui` first, as plugins run without one too.

        @throws RuntimeError Studio runs without a user interface.
        """
        if self._ui is None:
            raise RuntimeError("Studio runs without a user interface.")
        return self._ui

    @property
    def tasks(self) -> TaskManager:
        """Central background task manager for asynchronous jobs."""
        return self._tasks

    @property
    def project(self) -> ProjectDocument | None:
        """Return the currently open project, or `None` when no project is open."""
        return self._project

    def _require_project(self) -> ProjectDocument:
        if self._project is None:
            raise RuntimeError("No project is open.")
        return self._project

    def _components_by_id(self) -> dict[str, dict[str, Any]]:
        if self._project is None:
            return {}
        return {str(c.get("id")): c for c in self._project.data.get("components", [])}

    def show_status(
        self,
        message: str,
        level: str = "info",
        timeout_ms: int = 5000,
    ) -> None:
        """Show a message in the shell status bar, or log it without a user interface.

        Levels: "info", "success", "warning", "error". A timeout_ms of 0
        keeps the message until replaced or cleared.
        """
        if self._status_handler is not None:
            self._status_handler(message, level, timeout_ms)
        elif self._ui is not None:
            self._pending_status.append((message, level, timeout_ms))
        elif message:
            logger.log(_STATUS_LOG_LEVELS.get(level, logging.INFO), message)

    def clear_status(self) -> None:
        """Clear the current status-bar message."""
        if self._status_handler is not None:
            self._status_handler("", "info", 0)

    def report_progress(self, completed: int, total: int, label: str = "") -> None:
        """Report task progress to the shell status bar.

        A total of 0 (or completed >= total) hides the progress bar.
        """
        if self._progress_handler is not None:
            self._progress_handler(completed, total, label)

    def clear_progress(self) -> None:
        """Hide the status-bar progress indicator."""
        self.report_progress(1, 1, "")

    def subscribe(self, event_name: str, handler: Callable[[Any], None]) -> UnsubscribeCallable:
        """Subscribe a callback handler to a named studio event (Event Bus).

        With a user interface, bound methods owned by a QObject are removed
        automatically when that QObject is destroyed. Returns an unsubscribe callable.
        """
        subscribers = self._event_subscribers.setdefault(event_name, [])
        if handler not in subscribers:
            subscribers.append(handler)
            self._bind_destroyed(
                f"event:{event_name}",
                handler,
                lambda api, ev=event_name: api._event_subscribers.get(ev),
            )
        return self._tracked(lambda: self.unsubscribe(event_name, handler))

    def unsubscribe(self, event_name: str, handler: Callable[[Any], None]) -> None:
        """Unsubscribe a callback handler from a named studio event."""
        subscribers = self._event_subscribers.get(event_name, [])
        if handler in subscribers:
            subscribers.remove(handler)
        self._unbind_destroyed(f"event:{event_name}", handler)

    def publish(self, event_name: str, payload: Any = None) -> None:
        """Publish an event to all subscribed listeners; a subscriber's error propagates."""
        self._dispatch(self._event_subscribers.get(event_name, []), payload)

    def set_problems(self, source_id: str, problems: Sequence[Problem]) -> None:
        """Replace the active problems reported by ``source_id`` in the Problems center."""
        items = list(problems)
        if items:
            self._plugin_problems[source_id] = items
        else:
            self._plugin_problems.pop(source_id, None)
        if self._problems_changed_handler is not None:
            self._problems_changed_handler()
        self.publish(StudioEvents.PROBLEMS_CHANGED)

    def clear_problems(self, source_id: str) -> None:
        """Clear any problems previously reported by ``source_id``."""
        self.set_problems(source_id, ())

    def plugin_problems(self) -> list[Problem]:
        """Return all problems currently reported by plugins."""
        result: list[Problem] = []
        for items in self._plugin_problems.values():
            result.extend(items)
        return result

    def _bind_destroyed(
        self,
        channel: str,
        callback: Any,
        get_list: Callable[[StudioAPI], list[Any] | None],
    ) -> None:
        """Let the user interface drop ``callback`` from its list when its Qt owner goes."""
        if self._ui is not None:
            self._ui._bind_destroyed(channel, callback, get_list)

    def _unbind_destroyed(self, channel: str, callback: Any) -> None:
        if self._ui is not None:
            self._ui._unbind_destroyed(channel, callback)

    def _dispatch(self, listeners: list[Callable[..., Any]], *args: Any) -> None:
        """Call ``listeners``, attributing what they register to no activating plugin:
        each belongs to whoever registered it."""
        with self._not_registering():
            dispatch_listeners(listeners, *args)

    def _tracked(self, release: Callable[[], None]) -> Callable[[], None]:
        """Undo ``release`` when the plugin activating now is deactivated; return it."""
        if self._registering_for is not None:
            self._releases.setdefault(self._registering_for, []).append(release)
        return release

    def _track_entry(
        self,
        registry: Mapping[Any, Any],
        key: Any,
        value: Any,
        unregister: Callable[[Any], None],
    ) -> None:
        """Unregister ``key`` when the plugin activating now goes, if it still holds ``value``.

        A later registration that replaced it, by another plugin, is left alone.
        """
        self._tracked(lambda: unregister(key) if registry.get(key) is value else None)

    @contextmanager
    def _not_registering(self) -> Generator[None]:
        previous, self._registering_for = self._registering_for, None
        try:
            yield
        finally:
            self._registering_for = previous

    def _own(self, kind: str, key: str) -> None:
        """Note the plugin activating now as the one that registered ``key``."""
        if self._registering_for is None:
            self._owners.pop((kind, key), None)
        else:
            self._owners[(kind, key)] = self._registering_for

    def _owner(self, kind: str, key: str) -> str | None:
        """The plugin that registered the ``kind`` named ``key``; None for Studio's own."""
        return self._owners.get((kind, key))
