"""Changing the project: undoable edits, and what follows each change."""

from __future__ import annotations

import weakref
from collections.abc import Callable, Generator
from contextlib import contextmanager
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from setuav_studio.utilities.listeners import run_all

from .base import UnsubscribeCallable
from .errors import ProjectLockedError
from .events import StudioEvents
from .formulas import FormulasAPI
from .selection import SelectionAPI
from .solvers import SolversAPI
from .types import TypesAPI
from .undo import UndoStack, _ProjectEditCommand, apply_diff, compute_dict_diff, restore

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument


class EditingAPI(FormulasAPI, SelectionAPI, TypesAPI, SolversAPI):
    """Edits with undo and redo, and the notices that follow a change."""

    def __init__(self) -> None:
        super().__init__()
        self._project_listeners: list[Callable[[ProjectDocument], None]] = []
        self._project_content_listeners: list[Callable[[ProjectDocument], None]] = []
        self._modified_listeners: list[Callable[[bool], None]] = []
        self._dirty_outside_undo: bool = False
        self._last_notified_modified: bool | None = None
        # The name of the script that runs on the project, which is not edited meanwhile.
        self._locked_by: str | None = None
        api_ref = weakref.ref(self)
        self._undo_stack = UndoStack()

        def _on_clean(clean: bool) -> None:
            if (api := api_ref()) is not None:
                api._on_clean_changed(clean)

        def _notify_content() -> None:
            if (api := api_ref()) is not None:
                api._notify_project_content_changed()

        # Undo commands and the stack's listeners refer to self weakly, off a cycle.
        self._weak_notify_content: Callable[[], None] = _notify_content
        self._undo_stack.clean_changed.connect(_on_clean)

    def on_project_changed(
        self, listener: Callable[[ProjectDocument], None]
    ) -> UnsubscribeCallable:
        """Subscribe to project replacement and receive the current project immediately.

        Returns an unsubscribe callable.
        """
        if listener not in self._project_listeners:
            self._project_listeners.append(listener)
            self._bind_destroyed("project", listener, lambda api: api._project_listeners)
        release = self._tracked(lambda: self.remove_project_listener(listener))
        if self._project is not None:
            listener(self._project)
        return release

    def remove_project_listener(
        self,
        listener: Callable[[ProjectDocument], None],
    ) -> None:
        """Unsubscribe a project replacement listener."""
        if listener in self._project_listeners:
            self._project_listeners.remove(listener)
        self._unbind_destroyed("project", listener)

    def on_project_content_changed(
        self,
        listener: Callable[[ProjectDocument], None],
    ) -> UnsubscribeCallable:
        """Subscribe to edits made within the current project.

        Returns an unsubscribe callable.
        """
        if listener not in self._project_content_listeners:
            self._project_content_listeners.append(listener)
            self._bind_destroyed(
                "project_content", listener, lambda api: api._project_content_listeners
            )
        return self._tracked(lambda: self.remove_project_content_listener(listener))

    def remove_project_content_listener(
        self,
        listener: Callable[[ProjectDocument], None],
    ) -> None:
        """Unsubscribe a project-content listener."""
        if listener in self._project_content_listeners:
            self._project_content_listeners.remove(listener)
        self._unbind_destroyed("project_content", listener)

    def on_modified_changed(self, listener: Callable[[bool], None]) -> UnsubscribeCallable:
        """Subscribe to project modified-state changes and receive current state.

        Returns an unsubscribe callable.
        """
        if listener not in self._modified_listeners:
            self._modified_listeners.append(listener)
            self._bind_destroyed("modified", listener, lambda api: api._modified_listeners)
        release = self._tracked(lambda: self.remove_modified_listener(listener))
        listener(bool(self._project and self._project.modified))
        return release

    def remove_modified_listener(self, listener: Callable[[bool], None]) -> None:
        """Unsubscribe a project modified-state listener."""
        if listener in self._modified_listeners:
            self._modified_listeners.remove(listener)
        self._unbind_destroyed("modified", listener)

    @property
    def edit_refusal(self) -> str:
        """Why the project takes no edits from the user, "" when it does."""
        if self._project is None:
            return "No project is open"
        if self._project.read_only:
            return "The project is read-only"
        if self._locked_by is not None:
            return f"The project is not edited while {self._locked_by} runs"
        return ""

    @property
    def can_edit_project(self) -> bool:
        """Whether the project takes edits from the user."""
        return not self.edit_refusal

    def _refuse_edits(self) -> None:
        if self._project is not None and self.edit_refusal:
            raise ProjectLockedError(self.edit_refusal)

    def edit_project(
        self,
        description: str,
        change: Callable[[], None],
    ) -> None:
        """Apply one undoable edit to the current project data, with what the
        formulas change as they are evaluated again; a ``change`` that raises leaves
        the data as it was."""
        if self._project is None:
            change()
            return
        self._refuse_edits()
        before = deepcopy(self._project.data)
        try:
            change()
            # What the formulas change with it is part of the edit.
            self._recompute_expressions()
        except BaseException:
            # An edit that fails leaves the project as it was.
            restore(self._project.data, before)
            raise
        diffs = compute_dict_diff(before, self._project.data)
        if not diffs:
            return
        # The formulas were evaluated with the edit; the notice it is made with
        # does not evaluate them again.
        self._expressions_current = True
        self._undo_stack.push(
            _ProjectEditCommand(
                self._project,
                diffs,
                description,
                self._weak_notify_content,
            )
        )

    def edit_component(
        self,
        component: dict[str, Any],
        description: str,
        change: Callable[[], None],
    ) -> None:
        """Apply one undoable edit to a component.

        @param component A component of the current project, or a copy of one: what
            ``change`` changes in a copy is changed in the project's component too;
            undo and redo change the project's.
        @param description Human-readable undo command text.
        @param change Callback that performs the mutation; when it raises, the
            component is left as it was.
        """
        comp_id = str(component.get("id") or "")
        live = (
            self._project.get_component(comp_id) if self._project is not None and comp_id else None
        )
        if live is None or live is component:
            self.edit_project(description, change)
            return
        before = deepcopy(component)

        def change_live() -> None:
            change()
            for path, _, value in compute_dict_diff(before, component):
                apply_diff(live, path, value)

        try:
            self.edit_project(description, change_live)
        except BaseException:
            restore(component, before)
            raise

    def edit_project_extension(
        self,
        namespace: str,
        description: str,
        change: Callable[[dict[str, Any]], None],
    ) -> None:
        """Edit root-level extension data for a given namespace with full Undo/Redo tracking."""
        if self._project is None:
            return

        def wrapper() -> None:
            assert self._project is not None
            if "extensions" not in self._project.data or not isinstance(
                self._project.data["extensions"], dict
            ):
                self._project.data["extensions"] = {}
            ext = self._project.data["extensions"].setdefault(namespace, {})
            change(ext)

        self.edit_project(description, wrapper)

    def edit_component_extension(
        self,
        component_id: str,
        namespace: str,
        description: str,
        change: Callable[[dict[str, Any]], None],
    ) -> None:
        """Edit component-level extension data for a given namespace with full Undo/Redo tracking.

        Raises ValueError when the project has no component ``component_id``.
        """
        if self._project is None:
            return
        comp = self._project.get_component(component_id)
        if comp is None:
            raise ValueError(f"No component {component_id!r} in the project")

        def wrapper() -> None:
            if "extensions" not in comp or not isinstance(comp["extensions"], dict):
                comp["extensions"] = {}
            ext = comp["extensions"].setdefault(namespace, {})
            change(ext)

        self.edit_component(comp, description, wrapper)

    @contextmanager
    def transaction(self, description: str) -> Generator[None, None, None]:
        """Group the edits made inside into one undoable step, all or none: when the
        block raises, the edits it made are undone and the error goes on.

        Changes kept outside undo, such as analysis results, are not rolled back.
        """
        self.begin_macro(description)
        mark = self._undo_stack.checkpoint()
        try:
            yield
        except BaseException:
            self._undo_stack.rollback(mark)
            raise
        finally:
            self.end_macro()

    def begin_macro(self, description: str) -> None:
        """Begin a compound Undo macro."""
        self._undo_stack.begin_macro(description)

    def end_macro(self) -> None:
        """End the current compound Undo macro."""
        self._undo_stack.end_macro()

    def undo(self) -> None:
        """Undo the most recent project or component edit when available."""
        self._refuse_edits()
        if self._undo_stack.can_undo:
            self._undo_stack.undo()
            self.set_selection(self._resolve_live_selection(self.current_selection))

    def redo(self) -> None:
        """Redo the most recently undone edit when available."""
        self._refuse_edits()
        if self._undo_stack.can_redo:
            self._undo_stack.redo()
            self.set_selection(self._resolve_live_selection(self.current_selection))

    @property
    def can_undo(self) -> bool:
        """Return whether an undo step is currently available."""
        return self._undo_stack.can_undo

    @property
    def can_redo(self) -> bool:
        """Return whether a redo step is currently available."""
        return self._undo_stack.can_redo

    @property
    def undo_count(self) -> int:
        """Return the number of commands currently on the undo stack."""
        return self._undo_stack.count

    @property
    def undo_text(self) -> str:
        """Return the description of the next command to undo, if any."""
        return self._undo_stack.undo_text

    @property
    def redo_text(self) -> str:
        """Return the description of the next command to redo, if any."""
        return self._undo_stack.redo_text

    def notify_project_content_changed(self) -> None:
        """Explicitly notify listeners that project content was updated or needs refresh."""
        self._notify_project_content_changed()

    def _notify_project_content_changed(self) -> None:
        if self._project is None:
            return
        if self._project.drop_results_without_analysis():
            self._dirty_outside_undo = True
            self._sync_modified_state()
        # An error in one step, such as in a plugin's listener, does not keep the
        # rest of Studio from following the change.
        run_all(
            (
                self._report_broken_record_references,
                self._settle_expressions,
                self._report_result_problems,
                lambda: self._dispatch(self._project_content_listeners, self._project),
                lambda: self._ui._sync_scene() if self._ui is not None else None,
                lambda: self.publish(StudioEvents.PROJECT_CONTENT_CHANGED, self._project),
                self._drop_deleted_selection,
            )
        )

    def _results_changed_outside_undo(self) -> None:
        self._dirty_outside_undo = True
        self._sync_modified_state()
        self._notify_project_content_changed()

    def _sync_modified_state(
        self,
        *,
        clean: bool | None = None,
        force_notify: bool = False,
    ) -> None:
        if clean is None:
            clean = self._undo_stack.is_clean
        modified = (not clean) or self._dirty_outside_undo
        if self._project is not None:
            self._project.modified = modified
        if force_notify or self._last_notified_modified != modified:
            self._last_notified_modified = modified
            self._dispatch(self._modified_listeners, modified)
            self.publish(StudioEvents.PROJECT_MODIFIED, modified)

    def _on_clean_changed(self, clean: bool) -> None:
        self._sync_modified_state(clean=clean)
