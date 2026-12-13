from __future__ import annotations

import weakref
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtGui import QUndoStack

from setuav_studio.project import ProjectDocument

from .contributions import (
    ActionContribution,
    PanelContribution,
    SettingsPageContribution,
    ToolbarContribution,
)
from .events import StudioEvents

if TYPE_CHECKING:
    from .api import StudioAPI


class _StudioHost:
    """Internal bridge used by the application shell to drive ``StudioAPI``.

    Plugins receive only ``StudioAPI``. Shell bindings and host-owned state
    transitions live here so they cannot accidentally become part of the
    supported third-party API.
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
    def undo_stack(self) -> QUndoStack:
        return self._api._undo_stack

    def bind_panel_handlers(
        self,
        register_handler: Callable[[PanelContribution], None],
        unregister_handler: Callable[[str], None] | None = None,
        show_handler: Callable[[str], None] | None = None,
    ) -> None:
        self._api._register_panel = register_handler
        self._api._unregister_panel = unregister_handler
        self._api._show_panel = show_handler
        for panel in self._api._pending_panels:
            register_handler(panel)
        self._api._pending_panels.clear()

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

    def bind_toolbar_handlers(
        self,
        register_handler: Callable[[ToolbarContribution], None],
        unregister_handler: Callable[[str], None] | None = None,
        refresh_handler: Callable[[], None] | None = None,
    ) -> None:
        self._api._register_toolbar_item = register_handler
        self._api._unregister_toolbar_item = unregister_handler
        self._api._refresh_toolbar_handler = refresh_handler
        for contribution in self._api._pending_toolbar_items:
            register_handler(contribution)
        self._api._pending_toolbar_items.clear()

    def bind_action_handlers(
        self,
        register_handler: Callable[[ActionContribution], None],
        unregister_handler: Callable[[str, str], None] | None = None,
    ) -> None:
        self._api._register_action = register_handler
        self._api._unregister_action = unregister_handler
        for action in self._api._pending_actions:
            register_handler(action)
        self._api._pending_actions.clear()

    def set_project(self, project: ProjectDocument) -> None:
        api = self._api
        api._project = project
        api._plugin_problems.clear()
        upgraded = api._upgrade_project_data(project.data)
        # Opening evaluated the formulas without the plugins' component models;
        # run the convergent evaluate + derive pipeline with plugins active.
        api.recompute_project_expressions()
        api._dirty_outside_undo = upgraded
        api._undo_stack.clear()
        api._undo_stack.setClean()
        api._sync_modified_state(force_notify=True)
        api.set_selection(None)
        api.set_section_selection(None)
        from setuav_studio.utilities.listeners import dispatch_listeners

        dispatch_listeners(api._project_listeners, project)
        api.publish(StudioEvents.PROJECT_OPENED, project)

    def mark_project_saved(self) -> None:
        self._api._dirty_outside_undo = False
        self._api._undo_stack.setClean()
        self._api._sync_modified_state(force_notify=True)

    def refresh_after_plugin_change(self) -> None:
        """Refresh project requirements, derived state, and editors after plugins change."""
        api = self._api
        project = api._project
        if project is None:
            return
        project.plugin_issues = self.check_project_requirements(project.data)
        api._notify_project_content_changed()
        api.publish(StudioEvents.PLUGINS_CHANGED, project)

    def show_expression_diagnostics(self) -> None:
        """Show the first expression diagnostic in the shell status bar, if any."""
        self._api._show_expression_diagnostics()

    def bind_viewport(self, viewport: Any) -> None:
        """Bind the application viewport onto the API and notify project listeners."""
        api = self._api
        api._viewport = viewport
        if api._project is not None:
            from setuav_studio.utilities.listeners import dispatch_listeners

            dispatch_listeners(api._project_listeners, api._project)

    def bind_project_requirement_checker(
        self,
        checker: Callable[[dict[str, Any]], list[str]],
    ) -> None:
        self._api._project_requirement_checker = checker

    def check_project_requirements(self, data: dict[str, Any]) -> list[str]:
        checker = self._api._project_requirement_checker
        return [] if checker is None else checker(data)

    def settings_pages(self) -> tuple[SettingsPageContribution, ...]:
        return tuple(
            sorted(
                self._api._settings_pages.values(),
                key=lambda page: (page.order, page.title.casefold(), page.id),
            )
        )


__all__ = ["_StudioHost"]
