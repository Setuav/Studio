from __future__ import annotations

import logging
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from setuav_studio.project import ProjectDocument

from .events import StudioEvents
from .undo import UndoStack

if TYPE_CHECKING:
    from .api import StudioAPI


class _StudioHost:
    """Internal bridge used by the application shell to drive ``StudioAPI``.

    Plugins receive only ``StudioAPI``. Bindings of whatever drives the API,
    the Qt shell or a script, and host-owned state transitions live here so
    they cannot accidentally become part of the supported third-party API.
    """

    def __init__(self, api: StudioAPI) -> None:
        self._api_ref = weakref.ref(api)

    @property
    def _api(self) -> StudioAPI:
        api = self._api_ref()
        if api is None:
            raise RuntimeError("StudioAPI is no longer alive.")
        return api

    @property
    def undo_stack(self) -> UndoStack:
        return self._api._undo_stack

    @contextmanager
    def registering_for(self, plugin_id: str) -> Iterator[None]:
        """Remember what ``plugin_id`` registers inside the block, to undo it later."""
        api = self._api
        previous, api._registering_for = api._registering_for, plugin_id
        try:
            yield
        finally:
            api._registering_for = previous

    def release_registrations(self, plugin_id: str) -> None:
        """Undo what ``plugin_id`` registered while it activated, the last first,
        and remove the problems reported, the icons and the translations under its id.

        Every release callback runs even if one raises; the first error is re-raised
        after all cleanup finishes.
        """
        api = self._api
        first_error: Exception | None = None
        previous_releasing, api._releasing = api._releasing, True
        try:
            for release in reversed(api._releases.pop(plugin_id, [])):
                try:
                    release()
                except Exception as exc:
                    if first_error is None:
                        first_error = exc
                    else:
                        logging.getLogger(__name__).exception(
                            "Error releasing registration for plugin %s", plugin_id
                        )
            try:
                api.clear_problems(plugin_id)
            except Exception as exc:
                if first_error is None:
                    first_error = exc
            if api._ui is not None:
                try:
                    api._ui._release_plugin_assets(plugin_id)
                except Exception as exc:
                    if first_error is None:
                        first_error = exc
        finally:
            api._releasing = previous_releasing
        if first_error is not None:
            raise first_error

    def bind_status_handler(self, handler: Callable[[str, str, int], None]) -> None:
        self._api._status_handler = handler
        for message, level, timeout_ms in self._api._pending_status:
            handler(message, level, timeout_ms)
        self._api._pending_status.clear()

    def bind_progress_handler(self, handler: Callable[[int, int, str], None]) -> None:
        self._api._progress_handler = handler

    def bind_problems_handler(self, handler: Callable[[], Any]) -> None:
        self._api._problems_changed_handler = handler
        if self._api._plugin_problems:
            handler()

    def set_project(self, project: ProjectDocument) -> None:
        api = self._api
        if api._project is not None and api._project is not project:
            api._project.close_output_files()
            api.stop_script()
            api._locked_by = None
        api._project = project
        api._plugin_problems.clear()
        upgraded = api._upgrade_project(project, tuple(api._project_upgrades))
        upgraded = api._drop_output_solver_analyses() or upgraded
        dropped = project.drop_results_without_analysis()
        api._report_broken_record_references()
        # Opening evaluated the formulas without the plugins' component models;
        # run the convergent evaluate + derive pipeline with plugins active.
        api.recompute_project_expressions()
        api._report_result_problems()
        api._dirty_outside_undo = upgraded or bool(dropped)
        api._undo_stack.clear()
        api._undo_stack.set_clean()
        from setuav_studio.utilities.listeners import dispatch_listeners, run_all

        run_all(
            (
                lambda: api._sync_modified_state(force_notify=True),
                lambda: api.set_selection(None),
                lambda: api.set_section_selection(None),
                lambda: dispatch_listeners(api._project_listeners, project),
                lambda: api._ui._sync_scene() if api._ui is not None else None,
                lambda: api.publish(StudioEvents.PROJECT_OPENED, project),
            )
        )

    def mark_project_saved(self) -> None:
        self._api._dirty_outside_undo = False
        self._api._undo_stack.set_clean()
        self._api._sync_modified_state(force_notify=True)

    def mark_project_changed(self) -> None:
        """Count the open project as unsaved, whatever can be undone."""
        self._api._dirty_outside_undo = True
        self._api._sync_modified_state(force_notify=True)

    def refresh_after_plugin_change(self) -> None:
        """Refresh project requirements, derived state, and editors after plugins change."""
        api = self._api
        project = api._project
        if project is None:
            return
        project.plugin_issues = self.check_project_requirements(project.data)
        if api._drop_output_solver_analyses():
            api._dirty_outside_undo = True
        api._formula_scope = None
        # First the panels replace the editors of types gone, which then stop listening.
        api.publish(StudioEvents.PLUGINS_CHANGED, project)
        api._notify_project_content_changed()

    def show_expression_diagnostics(self) -> None:
        """Show the first expression diagnostic in the shell status bar, if any."""
        self._api._show_expression_diagnostics()

    def bind_project_requirement_checker(
        self,
        checker: Callable[[dict[str, Any]], list[str]],
    ) -> None:
        self._api._project_requirement_checker = checker

    def check_project_requirements(self, data: dict[str, Any]) -> list[str]:
        checker = self._api._project_requirement_checker
        return [] if checker is None else checker(data)

    def bind_project_plugin_recorder(
        self,
        recorder: Callable[[dict[str, Any]], list[dict[str, str]]],
    ) -> None:
        self._api._project_plugin_recorder = recorder

    def record_project_plugins(self, data: dict[str, Any]) -> None:
        """Write the plugins the project needs to its ``plugins`` list."""
        recorder = self._api._project_plugin_recorder
        if recorder is not None:
            data["plugins"] = recorder(data)


__all__ = ["_StudioHost"]
