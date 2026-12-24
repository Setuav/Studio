"""What is selected: an item of the project, a geometry section, an analysis."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .base import BaseAPI, UnsubscribeCallable
from .events import StudioEvents

if TYPE_CHECKING:
    from setuav_studio.solver.base import SolverConfig


class SelectionAPI(BaseAPI):
    """The current selections and those who follow them."""

    def __init__(self) -> None:
        super().__init__()
        self.current_selection: Any | None = None
        self.current_section_selection: tuple[str, int, int] | None = None
        self.current_solver_config_id: str | None = None
        self._selection_listeners: list[Callable[[Any | None], None]] = []
        self._section_selection_listeners: list[Callable[[tuple[str, int, int] | None], None]] = []
        self._solver_config_selection_listeners: list[Callable[[SolverConfig | None], None]] = []

    def on_selection_changed(self, listener: Callable[[Any | None], None]) -> UnsubscribeCallable:
        """Subscribe to selection changes and receive the current selection.

        Returns an unsubscribe callable.
        """
        if listener not in self._selection_listeners:
            self._selection_listeners.append(listener)
            self._bind_destroyed("selection", listener, lambda api: api._selection_listeners)
        release = self._tracked(lambda: self.remove_selection_listener(listener))
        listener(self.current_selection)
        return release

    def remove_selection_listener(
        self,
        listener: Callable[[Any | None], None],
    ) -> None:
        """Unsubscribe a selection listener."""
        if listener in self._selection_listeners:
            self._selection_listeners.remove(listener)
        self._unbind_destroyed("selection", listener)

    def set_selection(self, selection: Any | None) -> None:
        """Set the application selection and notify listeners."""
        self.current_selection = selection
        if self.current_section_selection is not None:
            selected_id = (
                str(selection.get("id") or "")
                if isinstance(selection, dict) and selection.get("kind", "") in ("", "component")
                else ""
            )
            if selected_id != self.current_section_selection[0]:
                self.set_section_selection(None)
        self._dispatch(self._selection_listeners, selection)
        self.publish(StudioEvents.SELECTION_CHANGED, selection)

    def on_section_selection_changed(
        self,
        listener: Callable[[tuple[str, int, int] | None], None],
    ) -> UnsubscribeCallable:
        """Subscribe to geometry-section selection changes.

        Returns an unsubscribe callable.
        """
        if listener not in self._section_selection_listeners:
            self._section_selection_listeners.append(listener)
            self._bind_destroyed(
                "section_selection", listener, lambda api: api._section_selection_listeners
            )
        release = self._tracked(lambda: self.remove_section_selection_listener(listener))
        listener(self.current_section_selection)
        return release

    def remove_section_selection_listener(
        self,
        listener: Callable[[tuple[str, int, int] | None], None],
    ) -> None:
        """Unsubscribe a geometry-section selection listener."""
        if listener in self._section_selection_listeners:
            self._section_selection_listeners.remove(listener)
        self._unbind_destroyed("section_selection", listener)

    def set_section_selection(
        self,
        selection: tuple[str, int, int] | None,
    ) -> None:
        """Set the selected component, section, and side tuple."""
        self.current_section_selection = selection
        self._dispatch(self._section_selection_listeners, selection)
        self.publish(StudioEvents.SECTION_SELECTION_CHANGED, selection)

    def on_solver_config_selection_changed(
        self, listener: Callable[[SolverConfig | None], None]
    ) -> UnsubscribeCallable:
        """Subscribe to active solver configuration selection changes.

        Returns an unsubscribe callable.
        """
        if listener not in self._solver_config_selection_listeners:
            self._solver_config_selection_listeners.append(listener)
            self._bind_destroyed(
                "solver_config_selection",
                listener,
                lambda api: api._solver_config_selection_listeners,
            )
        return self._tracked(lambda: self.remove_solver_config_selection_listener(listener))

    def remove_solver_config_selection_listener(
        self,
        listener: Callable[[SolverConfig | None], None],
    ) -> None:
        """Unsubscribe a solver configuration selection listener."""
        if listener in self._solver_config_selection_listeners:
            self._solver_config_selection_listeners.remove(listener)
        self._unbind_destroyed("solver_config_selection", listener)

    def set_current_solver_config(self, config_id: str | None) -> None:
        """Set the active solver config selection by ID and notify listeners."""
        self.current_solver_config_id = config_id
        active_config = self.get_current_solver_config()
        self._dispatch(self._solver_config_selection_listeners, active_config)

    def get_current_solver_config(self) -> SolverConfig | None:
        """Return the currently selected SolverConfig, or None."""
        if self._project is None or self.current_solver_config_id is None:
            return None
        return self._project.get_solver_config(self.current_solver_config_id)

    def _resolve_live_selection(self, selection: Any | None) -> Any | None:
        """Return the live project object for ``selection``, or None if it was deleted."""
        if selection is None or self._project is None or not isinstance(selection, dict):
            return selection
        kind = str(selection.get("kind") or "")
        if kind in ("", "component"):
            comp_id = str(selection.get("id") or "")
            if comp_id:
                return self._project.get_component(comp_id)
            return selection
        if kind == "parameter":
            key = selection.get("key")
            params = self._project.data.get("parameters")
            if isinstance(key, str) and (not isinstance(params, dict) or key not in params):
                return None
            return selection
        if kind == "constraint":
            cid = str(selection.get("id") or "")
            if cid and self._project.get_record(cid) is None:
                return None
            return selection
        if kind == "analysis_config":
            cid = str(selection.get("id") or "")
            if cid and self._project.get_solver_config(cid) is None:
                return None
            return selection
        if kind in ("output", "output_result"):
            from setuav_studio.project.outputs import outputs_of

            output = outputs_of(self._project.data).get(str(selection.get("output_id") or ""))
            if output is None:
                return None
            if kind == "output_result" and not any(
                r.get("id") == selection.get("result_id") for r in output.get("results") or ()
            ):
                return None
            return selection
        return selection

    def _drop_deleted_selection(self) -> None:
        if (
            self.current_selection is not None
            and self._resolve_live_selection(self.current_selection) is None
        ):
            self.set_selection(None)
