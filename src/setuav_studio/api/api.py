from __future__ import annotations

import dataclasses
import logging
import re
import weakref
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from copy import deepcopy
from typing import TYPE_CHECKING, Any, TypeAlias, cast

from setuav_studio.project import ProjectDocument
from setuav_studio.utilities.listeners import dispatch_listeners, run_all

from .contributions import (
    AttachmentAnchorContribution,
    ComponentDeriver,
    ComponentMenuItemContribution,
    ComponentMenuProvider,
    ComponentTreeNodeContribution,
    ComponentTreeProvider,
    ComponentTypeContribution,
    OperationContribution,
    ParameterField,
    ProjectDeriver,
    ProjectTreeNodeContribution,
    ProjectTreeProvider,
    ProjectUpgradeStep,
    RecordTypeContribution,
    SceneContribution,
    TableParameterField,
)
from .events import StudioEvents
from .problem import Problem

if TYPE_CHECKING:
    from pathlib import Path

    from setuav_studio.solver.base import AbstractSolver, SolverConfig
    from setuav_studio.solver.results import PlotDefinition, SolverResult, TableDefinition
    from setuav_studio.task.manager import TaskManager
    from setuav_studio.ui.api import StudioUI
    from setuav_studio.units import UnitManager

from .host import _StudioHost
from .undo import (
    UndoStack,
    _ProjectEditCommand,
    apply_diff,
    compute_dict_diff,
    restore,
)

UnsubscribeCallable: TypeAlias = Callable[[], None]

logger = logging.getLogger(__name__)

# An operation id: a group and a verb, lowercase words joined by underscores.
_OPERATION_ID = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*")
#: The operation groups that are Studio's own.
STUDIO_OPERATION_GROUPS = frozenset(
    {"project", "types", "component", "field", "record", "analysis", "parameter"}
)

# The problems source for records whose component references are broken.
_RECORD_PROBLEMS = "org.setuav.studio.records"
_DERIVE_PROBLEMS = "org.setuav.studio.derive"
_RESULT_PROBLEMS = "org.setuav.studio.results"

# How far from its frame's origin a component is placed at most, along each axis: far
# beyond any aircraft, and near enough that a slip of the keys does not have plugins
# cut a wing root of kilometres into parts.
_MAX_POSITION_MM = 100_000.0

_STATUS_LOG_LEVELS = {"warning": logging.WARNING, "error": logging.ERROR}


class NameTakenError(ValueError):
    """A name another item of the project already has."""


@dataclasses.dataclass
class _Rows:
    """The rows of a table to edit, in a copy of the rows of the field holding them:
    ``top`` with ``top_rows``, the table itself when it is no table in a row."""

    top: TableParameterField
    top_rows: list[dict[str, Any]]
    field: TableParameterField
    rows: list[dict[str, Any]]


class StudioAPI:
    """Public service surface passed to a plugin during activation.

    Plugins use this object to observe application state, edit project data
    with undo/redo support, publish events, and register component types,
    derivers, solvers and other domain providers. It needs no Qt: the user
    interface, when Studio runs with one, is :attr:`ui`, where plugins
    contribute editors, panels, toolbar items and menu commands when
    :attr:`has_ui`.

    Registration identifiers must be globally unique and should use the
    plugin's reverse-domain namespace. Studio automatically removes what a
    plugin registered while ``activate`` ran when it is deactivated.
    """

    def __init__(self) -> None:
        self._project: ProjectDocument | None = None
        self.current_selection: Any | None = None
        self.current_section_selection: tuple[str, int, int] | None = None
        self.current_solver_config_id: str | None = None
        self._ui: StudioUI | None = None
        self._status_handler: Callable[[str, str, int], None] | None = None
        self._pending_status: list[tuple[str, str, int]] = []
        self._progress_handler: Callable[[int, int, str], None] | None = None
        self._plugin_problems: dict[str, list[Problem]] = {}
        self._problems_changed_handler: Callable[[], Any] | None = None
        self._project_listeners: list[Callable[[ProjectDocument], None]] = []
        self._solver_icons: dict[str, str] = {}
        self._project_content_listeners: list[Callable[[ProjectDocument], None]] = []
        self._modified_listeners: list[Callable[[bool], None]] = []
        self._selection_listeners: list[Callable[[Any | None], None]] = []
        self._section_selection_listeners: list[Callable[[tuple[str, int, int] | None], None]] = []
        self._solver_config_selection_listeners: list[Callable[[SolverConfig | None], None]] = []
        self._is_recomputing_expressions: bool = False
        # Whether the formulas were evaluated with the edit whose notice comes next.
        self._expressions_current: bool = False
        # The names formulas use, with their values, as the project is now; None until
        # they are asked for after a change.
        self._formula_scope: dict[str, Any] | None = None
        self._dirty_outside_undo: bool = False
        self._last_notified_modified: bool | None = None
        self._component_types: dict[str, ComponentTypeContribution] = {}
        self._component_models: dict[str, Any] = {}
        self._component_tree_providers: dict[str, ComponentTreeProvider] = {}
        self._scene_providers: dict[str, SceneContribution] = {}
        self._record_types: dict[str, RecordTypeContribution] = {}
        self._operations: dict[str, OperationContribution] = {}
        self._component_menu_providers: dict[str, ComponentMenuProvider] = {}
        self._component_derivers: dict[str, ComponentDeriver] = {}
        self._project_derivers: dict[str, ProjectDeriver] = {}
        self._project_upgrades: dict[str, tuple[ProjectUpgradeStep, ...]] = {}
        self._attachment_anchors: dict[str, AttachmentAnchorContribution] = {}
        self._project_tree_providers: dict[str, ProjectTreeProvider] = {}
        self._project_requirement_checker: Callable[[dict[str, Any]], list[str]] | None = None
        self._project_plugin_recorder: Callable[[dict[str, Any]], list[dict[str, str]]] | None = (
            None
        )
        # The plugin whose activate() is running, and what to undo when each plugin goes.
        self._registering_for: str | None = None
        self._releasing: bool = False
        self._releases: dict[str, list[Callable[[], None]]] = {}
        # The plugin that registered each component type and solver, for project requirements.
        self._owners: dict[tuple[str, str], str] = {}
        self._event_subscribers: dict[str, list[Callable[[Any], None]]] = {}
        from setuav_studio.task.manager import TaskManager

        self._tasks = TaskManager(self)
        from setuav_studio.solver import SolverRunner

        self._solver_runner = SolverRunner(self)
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
        self._host = _StudioHost(self)
        from setuav_studio.units import get_unit_manager

        unit_manager = get_unit_manager()

        def _on_units_changed() -> None:
            api = api_ref()
            if api is None:
                unit_manager.units_changed.disconnect(_on_units_changed)
                return
            api.publish(StudioEvents.UNITS_CHANGED)

        unit_manager.units_changed.connect(_on_units_changed)
        from setuav_studio.operations.builtin import register_builtin_operations

        from .native import register_native

        register_native(self)
        register_builtin_operations(self)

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

    def _tracked(self, release: Callable[[], None]) -> Callable[[], None]:
        """Undo ``release`` when the plugin activating now is deactivated; return it."""
        if self._registering_for is not None:
            self._releases.setdefault(self._registering_for, []).append(release)
        return release

    def _dispatch(self, listeners: list[Callable[..., Any]], *args: Any) -> None:
        """Call ``listeners``, attributing what they register to no activating plugin:
        each belongs to whoever registered it."""
        with self._not_registering():
            dispatch_listeners(listeners, *args)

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

    def component_color(self, component_id: str) -> str:
        """The ``#RRGGBB`` color component ``component_id`` is drawn in.

        Without a color of its own, a subpart is drawn in the color of the
        component it is part of, and any other component in the default gray.
        """
        from setuav_studio.model.appearance import component_color

        if self._project is None:
            raise LookupError("No project is open.")
        components = {
            str(c["id"]): c for c in self._project.data["components"] if isinstance(c, dict)
        }
        if component_id not in components:
            raise LookupError(f"Component {component_id!r} is not in the project.")
        return component_color(components[component_id], components, self.subpart_types)

    def rename_component(self, component_id: str, name: str) -> None:
        """Name the component ``component_id`` ``name``, stripped, as one undoable edit.

        @throws KeyError The project has no such component.
        @throws ValueError The name is empty.
        @throws NameTakenError Another component has the name.
        """
        project = self._require_project()
        component = project.get_component(component_id)
        if component is None:
            raise KeyError(f"No component {component_id!r} in the project")
        clean = name.strip()
        if not clean:
            raise ValueError("A component's name cannot be empty")
        old = str(component.get("name") or "")
        if clean == old:
            return
        if any(
            isinstance(other, dict) and other is not component and other.get("name") == clean
            for other in project.data.get("components") or ()
        ):
            raise NameTakenError(f"Another component is named {clean!r}")
        self.edit_component(
            component,
            f"Rename {old or component_id} to {clean}",
            lambda: component.update(name=clean),
        )

    def set_component_color(self, component_id: str, color: str | None) -> None:
        """Set a component's ``#RRGGBB`` color as one undoable edit; None restores the default."""
        from setuav_studio.model.appearance import is_hex_color

        if color is not None and not is_hex_color(color):
            raise ValueError(f"Expected a #RRGGBB color, got {color!r}")
        component = self._project.get_component(component_id) if self._project else None
        if component is None:
            raise LookupError(f"Component {component_id!r} is not in the project.")

        def change() -> None:
            if color is None:
                component.pop("color", None)
            else:
                component["color"] = color.upper()

        name = component.get("name") or component_id
        self.edit_component(component, f"Set color of {name}", change)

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

    def attach_component(
        self,
        component: dict[str, Any],
        target_id: str | None,
        *,
        preserve_world_transform: bool,
        description: str | None = None,
    ) -> None:
        """Attach a component to another component, or to the vehicle, with undo support.

        @param component The component to attach.
        @param target_id The component to attach to, or None for the vehicle.
        @param preserve_world_transform When True, recomputes the component's position
            and rotation relative to the new target so it stays where it is; when False,
            keeps them, so the component moves with the target's frame.
        @param description Custom undo description, or None for automatic description.
        """
        from setuav_studio.utilities.transform import attach_component

        if self._project is None:
            raise RuntimeError("No project is open.")
        if target_id != (component.get("attach_to") or None):
            contribution = self._component_types.get(str(component.get("type", "")))
            if contribution is not None and contribution.subpart:
                raise ValueError(f"A {contribution.name} stays on the component it is part of")
            if target_id is not None:
                target = self._project.get_component(target_id)
                if contribution is not None and target is not None:
                    self._check_attachment(contribution, target)

        comp_name = str(component.get("name") or component.get("id") or "component")
        cmd_desc = description or f"Attach {comp_name} to {target_id or 'Vehicle'}"

        def change() -> None:
            attach_component(
                component,
                target_id,
                self._project,
                preserve_world_transform=preserve_world_transform,
            )

        self.edit_component(component, cmd_desc, change)

    @property
    def subpart_types(self) -> frozenset[str]:
        """Component types registered as parts of the component they attach to."""
        return frozenset(
            type_id for type_id, contrib in self._component_types.items() if contrib.subpart
        )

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
            output = self.outputs().get(str(selection.get("output_id") or ""))
            if output is None:
                return None
            if kind == "output_result" and not any(
                r.get("id") == selection.get("result_id") for r in output.get("results") or ()
            ):
                return None
            return selection
        return selection

    def undo(self) -> None:
        """Undo the most recent project or component edit when available."""
        if self._undo_stack.can_undo:
            self._undo_stack.undo()
            self.set_selection(self._resolve_live_selection(self.current_selection))

    def redo(self) -> None:
        """Redo the most recently undone edit when available."""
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

    @property
    def expression_diagnostics(self) -> list[dict[str, str]]:
        """Diagnostics collected from the most recent project expression evaluation."""
        return list(self._project.expression_diagnostics) if self._project is not None else []

    def _show_expression_diagnostics(self) -> None:
        diagnostics = self.expression_diagnostics
        if not diagnostics:
            return
        first = diagnostics[0]
        loc = (
            f"{first['component_id']}.{first['path']}"
            if first.get("component_id")
            else first.get("path", "")
        )
        extra = f" (+{len(diagnostics) - 1} more)" if len(diagnostics) > 1 else ""
        level = "warning" if all(d.get("severity") == "warning" for d in diagnostics) else "error"
        prefix = "Expression warning" if level == "warning" else "Expression error"
        self.show_status(
            f"{prefix} at {loc}: {first['message']}{extra}",
            level,
            6000,
        )

    def formula_scope(self) -> dict[str, Any]:
        """The names formulas use, with their values, as of the project's last change;
        empty without a project.

        It is built once per change and shared by all who show a formula's value, so
        do not change it. ``ProjectDocument.get_scope`` builds one of its own.
        """
        if self._project is None:
            return {}
        if self._formula_scope is None:
            self._formula_scope = self._project.get_scope(api=self)
        return self._formula_scope

    def recompute_project_expressions(self) -> list[dict[str, str]]:
        """Evaluate all parametric formulas across the project and return any diagnostics."""
        if self._project is None:
            return []
        from setuav_studio.project.evaluator import recompute_project_expressions

        diagnostics = recompute_project_expressions(self._project, api=self)
        self._formula_scope = None
        self._show_expression_diagnostics()
        return diagnostics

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

    def register_solver(self, solver_id: str, solver_cls: Any, icon: str | None = None) -> None:
        """Register a solver class by solver ID.

        @param icon Optional icon name shown for the solver's analyses in the project tree.
        """
        self._solver_runner.register_solver(solver_id, solver_cls)
        if icon is not None:
            self._solver_icons[solver_id] = icon
        self._own("solver", solver_id)
        self._tracked(
            lambda: (
                self._remove_solver(solver_id)
                if self.get_solver_class(solver_id) is solver_cls
                else None
            )
        )

    def _remove_solver(self, solver_id: str) -> None:
        """Unregister a solver class by solver ID."""
        self._solver_runner.unregister_solver(solver_id)
        self._solver_icons.pop(solver_id, None)
        self._owners.pop(("solver", solver_id), None)

    def get_solver_class(self, solver_id: str) -> type[AbstractSolver] | None:
        """Return the registered solver class for ``solver_id``, or ``None``."""
        return self._solver_runner.get_solver_class(solver_id)

    def solver_ids(self) -> tuple[str, ...]:
        """The IDs of the registered solvers, sorted."""
        return self._solver_runner.solver_ids()

    def solver_icon(self, solver_id: str) -> str:
        """The icon name of the solver's analyses; a generic chart unless one was registered."""
        return self._solver_icons.get(solver_id, "chart--line")

    def run_solver(
        self,
        solver: Any,
        on_complete: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
        priority: Any = None,
    ) -> Any:
        """Run a solver asynchronously in the background via TaskManager."""
        from setuav_studio.task import TaskPriority

        task_priority = priority if priority is not None else TaskPriority.NORMAL
        return self._solver_runner.run_solver(
            solver,
            on_complete=on_complete,
            on_error=on_error,
            on_cancelled=on_cancelled,
            priority=task_priority,
        )

    def running_analyses(self) -> frozenset[str]:
        """The config ids of the analyses running or waiting to run in the background."""
        return self._solver_runner.running_configs()

    def run_analysis(
        self,
        config_id: str,
        *,
        on_step: Callable[[SolverConfig, str, Any], None] | None = None,
    ) -> Any:
        """Run the analysis ``config_id`` in the background, after the analyses it
        takes results from whose latest result is missing or stale.

        ``on_step(config, outcome, detail)`` reports each step as it ends, with
        outcome ``"completed"`` (detail: the result), ``"failed"`` (the error),
        ``"cancelled"`` or ``"skipped"``. Returns the task of the last step.

        @throws ValueError Its inputs name no suitable analysis, or loop.
        """
        from setuav_studio.solver.chain import run_chain

        return run_chain(self, config_id, on_step=on_step)

    def get_solver_results(self) -> dict[str, SolverResult]:
        """Return the dictionary of solver results in the current project."""
        if self._project is None:
            return {}
        return self._project.solver_results

    def get_solver_result(self, result_id: str) -> SolverResult | None:
        """Retrieve a solver result by ID: one of the project's analyses, else of
        its outputs, else one a registered result provider gives."""
        if self._project is None:
            return None
        result = self._project.get_solver_result(result_id)
        if result is not None:
            return result
        for output in self.outputs().values():
            for stored in output.get("results") or ():
                if isinstance(stored, dict) and stored.get("id") == result_id:
                    from setuav_studio.solver.results import SolverResult

                    return SolverResult.from_dict(stored)
        return None

    def add_plot(self, result_id: str, table_id: str | None = None) -> str:
        """Add a plot of the table ``table_id`` of the result ``result_id``, its first
        table when None: its first column against the next one no plot of the table
        shows yet; return the plot's id.

        @throws KeyError The project has no such result, or the result no such table.
        @throws ValueError The table has no columns.
        """
        from setuav_studio.solver.results import PlotSeriesDef

        result = self._project_result(result_id)
        table_id = table_id or next(iter(result.tables), "")
        table = result.tables.get(table_id)
        if table is None:
            raise KeyError(f"{result_id} has no table {table_id!r}")
        if not table.columns:
            raise ValueError(f"The table {table_id!r} has no columns to plot")
        x = table.columns[0]
        shown = {
            s.y_column for p in result.plots.values() if p.table_id == table_id for s in p.series
        }
        y = next((c for c in table.columns[1:] if c.key not in shown), table.columns[-1])
        number = len(result.plots) + 1
        while f"{table_id}_plot_{number}" in result.plots:
            number += 1
        plot_id = f"{table_id}_plot_{number}"
        title = f"{y.label} vs {x.label}"
        self._edit_result(
            result_id,
            f"Add plot '{title}'",
            lambda r: r.add_plot(
                plot_id=plot_id,
                table_id=table_id,
                x_column=x.key,
                series=[PlotSeriesDef(y_column=y.key, label=f"{y.label} Curve")],
                title=title,
            ),
        )
        return plot_id

    def set_plot(
        self, result_id: str, plot_id: str, *, title: str | None = None, x_column: str | None = None
    ) -> None:
        """Set the title and the x column of a plot, as one undoable edit.

        @throws KeyError No such result, plot or column.
        @throws ValueError The title is empty.
        """
        plot, table = self._plot(result_id, plot_id)
        if title is not None and not title.strip():
            raise ValueError("A plot's title cannot be empty")
        if x_column is not None and table.get_column_def(x_column) is None:
            raise KeyError(f"{table.id} has no column {x_column!r}")

        def change(result: SolverResult) -> None:
            target = result.plots[plot_id]
            if title is not None:
                target.title = title.strip()
            if x_column is not None:
                target.x_column = x_column

        self._edit_result(result_id, f"Edit plot '{plot.title}'", change)

    def add_plot_series(self, result_id: str, plot_id: str) -> int:
        """Add a series to a plot, of a column it does not show yet, in the next color;
        return its index.

        @throws KeyError No such result or plot.
        """
        from setuav_studio.solver.results import PLOT_PALETTE, PlotSeriesDef

        plot, table = self._plot(result_id, plot_id)
        used = {s.y_column for s in plot.series}
        column = next(
            (c for c in table.columns if c.key not in used and c.key != plot.x_column),
            table.columns[0],
        )
        series = PlotSeriesDef(
            y_column=column.key,
            label=column.label,
            color=PLOT_PALETTE[len(plot.series) % len(PLOT_PALETTE)],
        )
        self._edit_result(result_id, "Add curve", lambda r: r.plots[plot_id].series.append(series))
        return len(plot.series)

    def set_plot_series(
        self,
        result_id: str,
        plot_id: str,
        index: int,
        *,
        y_column: str | None = None,
        label: str | None = None,
        color: str | None = None,
        style: str | None = None,
    ) -> None:
        """Set what series ``index`` of a plot shows and how, as one undoable edit. A
        series labelled as its column takes the new column's label.

        @throws KeyError No such result, plot or column.
        @throws ValueError The plot has no such series, or the color or style is not
            one a series takes.
        """
        from setuav_studio.model.appearance import is_hex_color
        from setuav_studio.solver.results import PLOT_STYLES

        plot, table = self._plot(result_id, plot_id)
        if not 0 <= index < len(plot.series):
            raise ValueError(f"{plot.title} has no curve {index + 1}")
        if y_column is not None and table.get_column_def(y_column) is None:
            raise KeyError(f"{table.id} has no column {y_column!r}")
        if color is not None and not is_hex_color(color):
            raise ValueError(f"Expected a #RRGGBB color, got {color!r}")
        if style is not None and style not in PLOT_STYLES:
            raise ValueError(f"A curve's style is one of {', '.join(PLOT_STYLES)}, not {style!r}")

        def change(result: SolverResult) -> None:
            series = result.plots[plot_id].series[index]
            if y_column is not None and y_column != series.y_column:
                old = table.get_column_def(series.y_column)
                if not series.label or series.label in (series.y_column, old and old.label):
                    new = table.get_column_def(y_column)
                    series.label = new.label if new is not None else y_column
                series.y_column = y_column
            if label is not None:
                series.label = label
            if color is not None:
                series.color = color
            if style is not None:
                series.style = style

        self._edit_result(result_id, "Edit curve", change)

    def remove_plot_series(self, result_id: str, plot_id: str, index: int) -> None:
        """Remove series ``index`` of a plot, as one undoable edit.

        @throws KeyError No such result or plot.
        @throws ValueError The plot has no such series, or it is its last one.
        """
        plot, _ = self._plot(result_id, plot_id)
        if not 0 <= index < len(plot.series):
            raise ValueError(f"{plot.title} has no curve {index + 1}")
        if len(plot.series) == 1:
            raise ValueError(f"{plot.title} keeps its last curve")
        self._edit_result(result_id, "Remove curve", lambda r: r.plots[plot_id].series.pop(index))

    def reset_plot(self, result_id: str, plot_id: str) -> None:
        """Put a plot back as its analysis made it, as one undoable edit.

        @throws KeyError No such result or plot.
        """
        self._plot(result_id, plot_id)
        self._edit_result(result_id, "Reset plot", lambda r: r.reset_plot(plot_id))

    def remove_plot(self, result_id: str, plot_id: str) -> None:
        """Remove a plot of a result, as one undoable edit.

        @throws KeyError No such result or plot.
        """
        plot, _ = self._plot(result_id, plot_id)
        self._edit_result(result_id, f"Delete plot '{plot.title}'", lambda r: r.plots.pop(plot_id))

    def _project_result(self, result_id: str) -> SolverResult:
        result = self._require_project().get_solver_result(result_id)
        if result is None:
            raise KeyError(f"No result {result_id!r} in the project")
        return result

    def _plot(self, result_id: str, plot_id: str) -> tuple[PlotDefinition, TableDefinition]:
        result = self._project_result(result_id)
        plot = result.plots.get(plot_id)
        table = result.tables.get(plot.table_id) if plot is not None else None
        if plot is None or table is None:
            raise KeyError(f"{result_id} has no plot {plot_id!r}")
        return plot, table

    def _edit_result(
        self, result_id: str, description: str, change: Callable[[SolverResult], object]
    ) -> None:
        """Apply ``change`` to a copy of the project's result ``result_id`` and keep the
        copy, as one undoable edit, so no one holds a result changed outside undo."""
        from setuav_studio.solver.results import SolverResult

        project = self._require_project()
        copy = SolverResult.from_dict(self._project_result(result_id).to_dict())
        change(copy)
        self.edit_project(description, lambda: project.add_solver_result(copy))

    def register_scene_provider(self, contribution: SceneContribution) -> None:
        """Register a layer of the 3D Viewer that Studio fills from the project.

        See :class:`SceneContribution`. Without a user interface Studio keeps it
        and draws nothing.
        """
        if contribution.id in self._scene_providers:
            raise ValueError(f"A scene provider is already registered for: {contribution.id}")
        self._scene_providers[contribution.id] = contribution
        self._track_entry(
            self._scene_providers, contribution.id, contribution, self._remove_scene_provider
        )
        if self._ui is not None:
            self._ui._sync_scene(contribution.id)

    def _remove_scene_provider(self, provider_id: str) -> None:
        if self._scene_providers.pop(provider_id, None) is not None and self._ui is not None:
            self._ui._drop_scene_layer(provider_id)

    def add_solver_result(self, result: SolverResult) -> None:
        """Add or update a result of one of the current project's analyses.

        A result of an analysis the project does not have, from a script that
        ran a configuration of its own for example, is not kept.
        """
        if (
            self._project is None
            or self._project.get_solver_config(result.config.config_id) is None
        ):
            return
        self._project.add_solver_result(result)
        self._results_changed_outside_undo()

    def remove_solver_result(self, result_id: str) -> bool:
        """Remove a solver result by ID from the current project."""
        if self._project is None:
            return False
        removed = self._project.remove_solver_result(result_id)
        if removed:
            self._dirty_outside_undo = True
            self._sync_modified_state()
            self._notify_project_content_changed()
        return removed

    def outputs(self) -> dict[str, dict[str, Any]]:
        """The project's outputs by id, in the order they were made, as stored:
        ``{"name", "results"}``, its results' dicts in the order they were made.

        An output is what output solvers made, files included; see
        :meth:`run_output`.
        """
        from setuav_studio.project.outputs import outputs_of

        return outputs_of(self._project.data) if self._project is not None else {}

    def output_results(self, output_id: str) -> list[SolverResult]:
        """The results of the output ``output_id``, in the order they were made.

        @throws KeyError The project has no such output.
        """
        from setuav_studio.project.outputs import result_dicts
        from setuav_studio.solver.results import SolverResult

        output = self.outputs().get(output_id)
        if output is None:
            raise KeyError(f"No output {output_id!r} in the project")
        return [SolverResult.from_dict(r) for r in result_dicts(output)]

    def run_output(
        self,
        steps: Sequence[str],
        *,
        output_id: str | None = None,
        branch: bool = False,
        name: str = "",
        on_step: Callable[[str, str, Any], None] | None = None,
    ) -> str:
        """Run the output solvers ``steps`` in the background, each after the one
        before, and return the id of the output their results go to.

        Without ``output_id`` the results make a new output, named ``name`` or
        the first step's ``LABEL``, numbered when taken. With it they go to that
        output: in place of its results of the steps and of those that take
        theirs; with ``branch`` to a new output that shares with it the results
        the steps take. A step takes its ``INPUTS`` from the steps before it,
        else from the output. The output shows once the first step ends.

        ``on_step(solver_id, outcome, detail)`` reports each step as it ends, as
        :meth:`run_analysis` does.

        @throws ValueError A step is no output solver, or takes a result neither
            the output nor a step before it gives.
        @throws KeyError The project has no output ``output_id``.
        """
        from setuav_studio.solver.outputs import run_output

        if output_id is not None and output_id not in self.outputs():
            raise KeyError(f"No output {output_id!r} in the project")
        return run_output(
            self, steps, output_id=output_id, branch=branch, name=name, on_step=on_step
        )

    def running_outputs(self) -> frozenset[str]:
        """The ids of the outputs a solver runs or waits to run for."""
        return self._solver_runner.running_outputs()

    def rename_output(self, output_id: str, name: str) -> None:
        """Name the output ``output_id`` ``name`` as one undoable edit.

        @throws KeyError The project has no such output.
        @throws ValueError The name is empty.
        @throws NameTakenError Another output has the name.
        """
        project = self._require_project()
        outputs = self.outputs()
        output = outputs.get(output_id)
        if output is None:
            raise KeyError(f"No output {output_id!r} in the project")
        clean = name.strip()
        if not clean:
            raise ValueError("An output's name cannot be empty")
        if clean == output.get("name"):
            return
        if any(o.get("name") == clean for o in outputs.values()):
            raise NameTakenError(f"Another output is named {clean!r}")

        def change() -> None:
            project.data["outputs"][output_id]["name"] = clean

        self.edit_project(f"Rename output to {clean}", change)

    def remove_output(self, output_id: str) -> bool:
        """Remove the output ``output_id``. Like a result it is not undone: its
        files are gone from the project's file when it is saved next."""
        project = self._project
        if project is None or output_id not in self.outputs():
            return False
        del project.data["outputs"][output_id]
        self._results_changed_outside_undo()
        return True

    def output_folder(self, result_id: str) -> Path:
        """The local folder of the files of the output result ``result_id``, at the
        paths its ``artifacts`` give; read them there, change none.

        @throws KeyError No output of the project holds the result.
        """
        from setuav_studio.project.outputs import kept_result_ids

        project = self._require_project()
        if result_id not in kept_result_ids(project.data):
            raise KeyError(f"No output result {result_id!r} in the project")
        return project.output_files.folder(result_id)

    def save_output_file(self, result_id: str, artifact: str, destination: Path) -> Path:
        """Save the file, or folder, ``artifact`` of the output result ``result_id``
        at ``destination`` as its solver's ``save_artifact`` does, replacing what
        is there, and return ``destination``.

        @throws KeyError No output of the project holds the result, or it has no
            such artifact.
        """
        from setuav_studio.solver.base import AbstractSolver

        result = self.get_solver_result(result_id)
        folder = self.output_folder(result_id)
        if result is None or artifact not in result.artifacts:
            raise KeyError(f"The output result has no {artifact!r}")
        solver = self.get_solver_class(result.solver_id) or AbstractSolver
        solver.save_artifact(result, artifact, folder / result.artifacts[artifact], destination)
        return destination

    def _results_changed_outside_undo(self) -> None:
        self._dirty_outside_undo = True
        self._sync_modified_state()
        self._notify_project_content_changed()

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

    def get_solver_configs(self) -> dict[str, SolverConfig]:
        """Return all SolverConfig objects stored in the current project."""
        if self._project is None:
            return {}
        return self._project.solver_configs

    def get_solver_config(self, config_id: str) -> SolverConfig | None:
        """Retrieve a SolverConfig by ID from the current project."""
        if self._project is None:
            return None
        return self._project.get_solver_config(config_id)

    def add_analysis(self, solver_id: str, name: str | None = None) -> SolverConfig:
        """Add an analysis of ``solver_id`` with its solver's default parameters for
        the project, as one undoable edit, make it the active one and return it.

        Its name is ``name`` or the solver's ``LABEL``, numbered when taken.

        @throws ValueError No solver ``solver_id`` is registered.
        """
        from setuav_studio.solver import SolverConfig

        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        solver_cls = self.get_solver_class(solver_id)
        if solver_cls is None:
            raise ValueError(f"Unknown solver: {solver_id}")
        if solver_cls.KIND != "analysis":
            raise ValueError(f"{solver_id} makes outputs, not analyses; see run_output")
        config = SolverConfig(
            solver_id=solver_id,
            name=(name or "").strip() or solver_cls.LABEL or solver_id,
            parameters=solver_cls.default_parameters(project),
        )
        self.add_solver_config(config)
        return project.solver_configs[config.config_id]

    def add_solver_config(self, config: SolverConfig) -> None:
        """Add or update a SolverConfig in the current project, as one undoable
        edit, and make it the active one.

        A new config whose name another analysis already has is numbered, like
        components: "Alpha Sweep Analysis 2"; an update keeps its name.
        """
        project = self._project
        if project is None:
            return
        existing = project.solver_configs
        if config.config_id not in existing:
            taken = {other.name for other in existing.values()}
            base, suffix, name = config.name, 2, config.name
            while name in taken:
                name = f"{base} {suffix}"
                suffix += 1
            config = dataclasses.replace(config, name=name)
        if not isinstance(project.data.get("solver_configs"), dict):
            project.data["solver_configs"] = {}
        self.edit_project(
            f"Set analysis '{config.name}'", lambda: project.add_solver_config(config)
        )
        self.set_current_solver_config(config.config_id)

    def _drop_output_solver_analyses(self) -> bool:
        """Remove the analyses of solvers that make outputs, whose results then
        go: a project keeps those from when the solver was an analysis's."""
        project = self._project
        if project is None:
            return False
        stale = [
            config_id
            for config_id, config in project.solver_configs.items()
            if (cls := self.get_solver_class(config.solver_id)) is not None
            and cls.KIND != "analysis"
        ]
        for config_id in stale:
            project.remove_solver_config(config_id)
        return bool(stale)

    def remove_solver_config(self, config_id: str, description: str = "Remove analysis") -> bool:
        """Remove a SolverConfig by ID, and its results, from the current project
        as one undoable edit."""
        project = self._project
        if project is None or project.get_solver_config(config_id) is None:
            return False

        def change() -> None:
            for result in project.results_of_config(config_id):
                project.remove_solver_result(result.id)
            project.remove_solver_config(config_id)

        self.edit_project(description, change)
        if self.current_solver_config_id == config_id:
            self.set_current_solver_config(None)
        return True

    def get_aircraft_mass_properties(self) -> Any:
        """Calculate and return aggregate aircraft mass, center of gravity, and inertia tensor."""
        if self._project is None:
            from setuav_studio.model.mass import InertiaTensor, MassProperties

            return MassProperties(
                mass_kg=0.0,
                cg_body_m=(0.0, 0.0, 0.0),
                inertia_cg_kg_m2=InertiaTensor(),
            )
        return self._project.mass_properties

    def _recompute_expressions(self) -> None:
        """Evaluate the project's formulas again; not while they are evaluated."""
        if self._project is None or self._is_recomputing_expressions:
            return
        self._is_recomputing_expressions = True
        try:
            from setuav_studio.project.evaluator import recompute_project_expressions

            recompute_project_expressions(self._project, api=self)
        finally:
            self._is_recomputing_expressions = False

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
                self._report_stale_results,
                lambda: self._dispatch(self._project_content_listeners, self._project),
                lambda: self._ui._sync_scene() if self._ui is not None else None,
                lambda: self.publish(StudioEvents.PROJECT_CONTENT_CHANGED, self._project),
                self._drop_deleted_selection,
            )
        )

    def _settle_expressions(self) -> None:
        """Evaluate the formulas after a change, unless they were with it."""
        try:
            if self._expressions_current:
                self._expressions_current = False
            else:
                self._recompute_expressions()
        finally:
            self._formula_scope = None
        self._show_expression_diagnostics()

    def _report_stale_results(self) -> None:
        """Report the analyses whose latest result no longer holds. One whose solver is
        not there, as its plugin is missing, cannot tell."""
        from setuav_studio.solver.chain import result_state

        project = self._project
        if project is None:
            return
        problems = [
            Problem(
                id=f"analysis.{config_id}.stale",
                title=config.name,
                message="Its result is out of date: the design, the analysis or how it "
                "computes changed since. Run it again.",
                severity="warning",
                source="Analysis",
                target=config_id,
            )
            for config_id, config in project.solver_configs.items()
            if self.get_solver_class(config.solver_id) is not None
            and result_state(self, config_id) == "stale"
        ]
        if problems != self._plugin_problems.get(_RESULT_PROBLEMS, []):
            self.set_problems(_RESULT_PROBLEMS, problems)

    def _drop_deleted_selection(self) -> None:
        if (
            self.current_selection is not None
            and self._resolve_live_selection(self.current_selection) is None
        ):
            self.set_selection(None)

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

    def register_component_type(
        self,
        contribution: ComponentTypeContribution,
        *,
        override: bool = True,
    ) -> None:
        """Register a component type descriptor defining its name, icon and model.

        @param contribution Component type descriptor.
        @param override Whether to override or enrich an existing component type registration.
                        Defaults to True to allow plugins to register implementations for native types.
        """
        type_id = contribution.id
        if type_id in self._component_types and not override:
            raise ValueError(f"A component type is already registered for: {type_id}")
        previous = self._component_types.get(type_id)
        previous_owner = self._owner("component_type", type_id)
        previous_model = self._component_models.get(type_id)
        previous_deriver = self._component_derivers.get(type_id)
        self._component_types[type_id] = contribution
        if contribution.model is not None:
            self._component_models[type_id] = contribution.model
        if contribution.derive is not None:
            self._component_derivers[type_id] = contribution.derive
        self._own("component_type", type_id)

        def release() -> None:
            """Unregister it, and bring back the type it overrode if that one's
            owner, Studio or a plugin, is still active."""
            if self._component_types.get(type_id) is not contribution:
                return
            self._remove_component_type(type_id)
            if previous_owner is not None and previous_owner not in self._releases:
                return
            if previous is not None:
                self._component_types[type_id] = previous
                if previous_owner is not None:
                    self._owners[("component_type", type_id)] = previous_owner
            if previous_model is not None and type_id not in self._component_models:
                self._component_models[type_id] = previous_model
            if previous_deriver is not None and type_id not in self._component_derivers:
                self._component_derivers[type_id] = previous_deriver

        self._tracked(release)

    def _remove_component_type(self, type_id: str) -> None:
        """Unregister a component type descriptor and the model and deriver it registered."""
        contrib = self._component_types.pop(type_id, None)
        self._owners.pop(("component_type", type_id), None)
        if contrib is None:
            return
        if contrib.model is not None and self._component_models.get(type_id) == contrib.model:
            self._remove_component_model(type_id)
        if contrib.derive is not None and self._component_derivers.get(type_id) == contrib.derive:
            del self._component_derivers[type_id]

    def component_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The parameter fields of ``component`` as they are now: its type's
        ``fields``, else its model's; none for a type without either."""
        contribution = self._component_types.get(str(component.get("type", "")))
        if contribution is not None and contribution.fields is not None:
            return contribution.fields(component)
        from setuav_studio.model.component import Component

        model = self._component_models.get(str(component.get("type", "")))
        if isinstance(model, type) and issubclass(model, Component):
            return model.get_fields()
        return ()

    def record_fields(self, record: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The parameter fields of ``record`` as they are now; none for a record of a
        type no active plugin registers."""
        contribution = self._record_types.get(str(record.get("type", "")))
        if contribution is None:
            return ()
        fields = contribution.fields
        return fields(record) if callable(fields) else tuple(fields)

    def get_field(self, component: Mapping[str, Any] | SolverConfig, key: str) -> Any:
        """The value of the parameter field ``key`` of ``component``, or of a record or
        an analysis: measured when the field measures it, else as it is kept.

        @throws KeyError The component has no such field.
        """
        field = self._field(component, key)
        if field.measure is not None:
            return field.measure(self._item_data(component), self._components_by_id())
        value = field.read(self._field_base(component, field))
        if field.names_components and isinstance(value, str) and self._project is not None:
            from setuav_studio.model.symbol import build_component_symbol_map

            return build_component_symbol_map(self._project.data).to_display(value)
        return value

    def _components_by_id(self) -> dict[str, dict[str, Any]]:
        if self._project is None:
            return {}
        return {str(c.get("id")): c for c in self._project.data.get("components", [])}

    def set_field(
        self,
        component: dict[str, Any] | SolverConfig,
        key: str,
        value: Any = None,
        *,
        formula: str | None = None,
    ) -> None:
        """Set the parameter field ``key`` of ``component``, or of a record or an
        analysis, to ``value``, or to the ``formula`` it is evaluated from, as one
        undoable edit.

        A formula names components by their formula symbols, as the editors show
        them; it is stored with their ids, as the editors store it, so it holds
        when a component is renamed. Its value is evaluated and stored with it, and
        Studio evaluates it again with the others; a value clears the expression.

        The project's own component or record is set, the one ``component``, it
        or a copy of it, names by its id.

        @throws KeyError The project has no such component or record, or it no such
            field.
        @throws ValueError The field is read-only now, what it is kept in cannot be
            read, the value is not one it takes, or the formula does not evaluate
            to a number.
        """
        if isinstance(component, dict):
            component = self._live_item(component)
        field = self._field(component, key)
        field.read(self._field_base(component, field))
        measured_only = field.measure is not None and field.apply is None
        if field.readonly or (formula is None and measured_only):
            raise ValueError(f"{field.label} is not set directly: it is computed or read-only")
        if formula is None:
            value = field.check(value)
            if field.names_components and isinstance(value, str) and self._project is not None:
                from setuav_studio.model.symbol import build_component_symbol_map

                value = build_component_symbol_map(self._project.data).to_storage(value)
        else:
            # A formula result outside the limits is kept; the expression diagnostics
            # report it, as they do when its inputs change.
            formula, value = self._field_formula_value(field, formula)

        def apply_to(target: dict[str, Any]) -> None:
            base = self._field_base(target, field, create=True)
            field.put(target, base, value, formula, self._components_by_id())

        self._edit_item(component, f"Set {field.label}", apply_to)

    def _live_item(self, item: dict[str, Any]) -> dict[str, Any]:
        """The project's own component or record that ``item``, it or a copy of it,
        names by its id.

        @throws KeyError The project has no such component or record.
        """
        item_id = str(item.get("id") or "")
        record = self._is_record(item)
        live = None
        if self._project is not None:
            live = (
                self._project.get_record(item_id)
                if record
                else self._project.get_component(item_id)
            )
        if live is None:
            raise KeyError(f"No {'record' if record else 'component'} {item_id!r} in the project")
        return live

    def _edit_item(
        self,
        item: dict[str, Any] | SolverConfig,
        description: str,
        apply_to: Callable[[dict[str, Any]], None],
    ) -> None:
        """Apply ``apply_to`` to the project's component, record or analysis ``item``
        names as one undoable edit; a component its type would refuse after it, as
        ``ComponentTypeContribution.refusal`` says, is left as it was."""
        from setuav_studio.solver.base import SolverConfig

        if isinstance(item, SolverConfig):
            stored = self._item_data(item)
            self.edit_project(description, lambda: apply_to(stored))
            return
        live = self._live_item(item)
        contribution = self._component_types.get(str(live.get("type") or ""))
        if contribution is not None and contribution.check is not None:
            trial = deepcopy(live)
            apply_to(trial)
            error = contribution.refusal(trial, live, self._components_by_id())
            if error is not None:
                raise ValueError(error)
        self.edit_project(description, lambda: apply_to(live))

    def add_row(self, item: dict[str, Any], key: str, index: int | None = None) -> int:
        """Add a row to the table field ``key`` of a component or record at ``index``,
        at the end when None, as its field makes it; return the row's index.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, ``index`` is not a place in
            it, or it takes no more rows.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        at = len(rows) if index is None else index
        if not 0 <= at <= len(rows):
            raise ValueError(f"{field.label} has no place {at + 1} for a row")
        rows.insert(at, field.make_row(rows, at))
        self._write_rows(item, table, f"Add {field.label} row")
        return at

    def duplicate_row(self, item: dict[str, Any], key: str, index: int) -> int:
        """Copy row ``index`` of the table field ``key``, with its formulas, to just
        after it, a unique column's value marked as a copy; return the copy's index.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, has no such row, or takes
            no more rows.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        self._check_row(field, rows, index)
        copy = deepcopy(rows[index])
        for column in field.columns_of(copy):
            if column.unique:
                taken = {column.read(row) for row in rows}
                name = base = f"{column.read(copy)}-copy"
                number = 2
                while name in taken:
                    name, number = f"{base}-{number}", number + 1
                column.write(copy, name)
        rows.insert(index + 1, copy)
        self._write_rows(item, table, f"Duplicate {field.label} row")
        return index + 1

    def move_row(self, item: dict[str, Any], key: str, index: int, to: int) -> None:
        """Move row ``index`` of the table field ``key`` to ``to``.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, or has no row ``index`` or ``to``.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        self._check_row(field, rows, index)
        self._check_row(field, rows, to)
        rows.insert(to, rows.pop(index))
        self._write_rows(item, table, f"Move {field.label} row")

    def remove_row(self, item: dict[str, Any], key: str, index: int) -> None:
        """Remove row ``index`` of the table field ``key``.

        @throws KeyError The item has no such field.
        @throws ValueError The field is no editable table, has no such row, or needs
            its rows.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        self._check_row(field, rows, index)
        rows.pop(index)
        self._write_rows(item, table, f"Remove {field.label} row")

    def set_cell(
        self,
        item: dict[str, Any],
        key: str,
        index: int,
        column: str,
        value: Any = None,
        *,
        formula: str | None = None,
    ) -> None:
        """Set ``column`` of row ``index`` of the table field ``key`` to ``value``, or to
        the ``formula`` it is evaluated from, as ``set_field`` sets a field: a column
        that changes other data of the row too puts a value in with its
        ``apply(row, value, components)``.

        @throws KeyError The item has no such field, or the table no such column.
        @throws ValueError The field is no editable table, has no such row, the
            column is read-only or does not take the value, or the formula does not
            evaluate to a number.
        """
        table = self._table_rows(self._live_item(item), key)
        field, rows = table.field, table.rows
        cell = self._column(field, rows, index, column)
        if cell.readonly or (formula is None and cell.measure is not None and cell.apply is None):
            raise ValueError(f"{field.label} {cell.label} is read-only")
        if formula is None:
            value = cell.check(value)
        else:
            formula, value = self._field_formula_value(cell, formula)
        row = rows[index]
        cell.put(row, row, value, formula, self._components_by_id())
        if cell.unique:
            # Only the row set must differ: one kept from before is set right a row
            # at a time.
            name, kept = cell.label or cell.key, cell.read(row)
            if kept in (None, ""):
                raise ValueError(f"{field.label} row {index + 1}: {name} cannot be empty")
            if any(cell.read(other) == kept for other in rows if other is not row):
                raise ValueError(f"{field.label} has another row with the {name} {kept!r}")

        def apply_to(target: dict[str, Any]) -> None:
            table.top.write(self._field_base(target, table.top, create=True), table.top_rows)

        self._edit_item(item, f"Set {field.label} {cell.label}", apply_to)

    def get_cell(self, item: Mapping[str, Any], key: str, index: int, column: str) -> Any:
        """The value of ``column`` of row ``index`` of the table field ``key``: measured
        when the column measures it, else as it is kept.

        @throws KeyError The item has no such field, or the row no such column.
        @throws ValueError The field is no editable table or has no such row.
        """
        table = self._table_rows(item, key)
        cell = self._column(table.field, table.rows, index, column)
        if cell.measure is not None:
            return cell.measure(table.rows[index], self._components_by_id())
        return cell.read(table.rows[index])

    def cell_formula(
        self, item: Mapping[str, Any], key: str, index: int, column: str
    ) -> str | None:
        """The formula of ``column`` of row ``index`` of the table field ``key``, with
        formula symbols; None when it holds a value.

        @throws KeyError The item has no such field, or the row no such column.
        @throws ValueError The field is no editable table or has no such row.
        """
        from setuav_studio.model.expression import get_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        table = self._table_rows(item, key)
        cell = self._column(table.field, table.rows, index, column)
        node = cell.container(table.rows[index])
        formula = get_expression(node, cell.location[-1]) if isinstance(node, dict) else None
        if formula is None or self._project is None:
            return formula
        return build_component_symbol_map(self._project.data).to_display(formula)

    def _column(
        self, field: TableParameterField, rows: list[dict[str, Any]], index: int, column: str
    ) -> ParameterField:
        self._check_row(field, rows, index)
        cell = next((c for c in field.columns_of(rows[index]) if c.key == column), None)
        if cell is None:
            raise KeyError(f"{field.label} row {index + 1} has no column {column!r}")
        return cell

    def _table_rows(self, item: Mapping[str, Any], key: str) -> _Rows:
        """The rows of the table field ``key``, a copy to edit; ``key`` names a table
        in a row of another as ``"segments.2.sections"``: column ``sections`` of row
        2 of ``segments``."""
        name, *steps = key.split(".")
        top = self._field(item, name)
        if not isinstance(top, TableParameterField) or top.readonly:
            raise ValueError(f"{top.label} is no table whose rows can be edited")
        top_rows: list[dict[str, Any]] = deepcopy(list(top.read(self._field_base(item, top)) or ()))
        if len(steps) % 2:
            raise KeyError(f"{key!r} names no table: give a row and a column after {name!r}")
        field: TableParameterField = top
        rows: list[dict[str, Any]] = top_rows
        for at, column in zip(steps[::2], steps[1::2], strict=True):
            if not at.isdigit():
                raise KeyError(f"{key!r} names no table: {at!r} is no row")
            row = rows[int(at)] if int(at) < len(rows) else None
            if row is None:
                raise ValueError(f"{field.label} has no row {int(at) + 1}")
            inner = next((c for c in field.columns_of(row) if c.key == column), None)
            if not isinstance(inner, TableParameterField) or inner.readonly:
                raise ValueError(f"{field.label} {column!r} is no table whose rows can be edited")
            if not isinstance(inner.read(row), list):
                inner.write(row, [deepcopy(r) for r in inner.default or ()])
            field, rows = inner, inner.read(row)
        return _Rows(top, top_rows, field, rows)

    @staticmethod
    def _check_row(field: TableParameterField, rows: list[dict[str, Any]], index: int) -> None:
        if not 0 <= index < len(rows):
            raise ValueError(f"{field.label} has no row {index + 1}")

    def _write_rows(self, item: dict[str, Any], table: _Rows, description: str) -> None:
        table.rows[:] = table.field.check(table.rows)
        checked = table.top.check(table.top_rows)

        def apply_to(target: dict[str, Any]) -> None:
            table.top.write(self._field_base(target, table.top, create=True), deepcopy(checked))

        self._edit_item(item, description, apply_to)

    def _field_formula_value(self, field: ParameterField, formula: str) -> tuple[str, Any]:
        """``formula`` of ``field`` as it is stored, with component ids, and its value."""
        from setuav_studio.model.expression import (
            ExpressionEvaluationError,
            evaluate_numeric_input,
        )
        from setuav_studio.model.symbol import build_component_symbol_map

        if not field.takes_formula:
            raise ValueError(f"{field.label} does not take a formula")
        formula = formula.strip()
        if not formula.removeprefix("=").strip():
            raise ValueError(f"{field.label} formula cannot be empty")
        if not formula.startswith("="):
            formula = f"={formula}"
        scope: dict[str, Any] = {}
        if self._project is not None:
            formula = build_component_symbol_map(self._project.data).to_storage(formula)
            scope = self._project.get_scope(api=self)
        try:
            number, _ = evaluate_numeric_input(formula, scope)
        except (ExpressionEvaluationError, ValueError) as error:
            raise ValueError(f"{field.label} formula {formula!r}: {error}") from error
        value = field.check(round(number) if field.field_type is int else number, limits=False)
        return formula, value

    def field_formula(self, component: Mapping[str, Any] | SolverConfig, key: str) -> str | None:
        """The formula of the field ``key`` of ``component``, or of a record or an
        analysis, as the editors show it, with formula symbols; None when it holds a
        value.

        @throws KeyError The component has no such field.
        """
        from setuav_studio.model.expression import get_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        field = self._field(component, key)
        node = field.container(self._field_base(component, field))
        formula = get_expression(node, field.location[-1]) if isinstance(node, dict) else None
        if formula is None or self._project is None:
            return formula
        return build_component_symbol_map(self._project.data).to_display(formula)

    def _is_record(self, item: Mapping[str, Any]) -> bool:
        return str(item.get("type", "")) in self._record_types

    def fields(self, item: Mapping[str, Any] | SolverConfig) -> tuple[ParameterField, ...]:
        """Every field of a component (its type's, then where it sits), of a record or
        of an analysis, as it is now."""
        from setuav_studio.solver.base import SolverConfig

        if isinstance(item, SolverConfig):
            return self.analysis_fields(item)
        if self._is_record(item):
            return self.record_fields(item)
        return (
            *self.component_fields(item),
            *self.transform_fields(item),
            *self.mirror_fields(item),
            *self.mass_fields(item),
            *self.envelope_fields(item),
        )

    def mirror_plane(self, component: Mapping[str, Any]) -> str | None:
        """The plane of the vehicle ``component`` mirrors across, ``"XZ"``, ``"XY"`` or
        ``"YZ"``, its own or the one of what it attaches to; None when it is single
        (``setuav_studio.model.mirror``)."""
        from setuav_studio.model.mirror import mirror_plane

        return mirror_plane(component, self._components_by_id())

    def mirror_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The Symmetry of a component whose type mirrors, or that mirrors with what it
        attaches to: single or a plane of the vehicle, read-only when inherited."""
        from setuav_studio.model.mirror import (
            PLANE_OPTIONS,
            inherited_owner,
            mirror_plane,
            own_plane,
            plane_conflict,
        )

        components = self._components_by_id()
        owner = inherited_owner(component, components)
        contribution = self._component_types.get(str(component.get("type") or ""))
        if owner is None and (contribution is None or not contribution.mirrors):
            return ()

        def measure(item: Mapping[str, Any], by_id: Mapping[str, Mapping[str, Any]]) -> str:
            return mirror_plane(item, by_id) or ""

        def apply(item: dict[str, Any], value: Any, by_id: Mapping[str, Any]) -> None:
            plane = value or None
            if (error := plane_conflict(item, plane, by_id)) is not None:
                raise ValueError(error)
            if plane is None:
                item.pop("mirror", None)
            else:
                item["mirror"] = plane

        tooltip = (
            f"Mirrors with {owner.get('name') or owner.get('id')} across {own_plane(owner)}"
            if owner is not None
            else "Mirror the component across a plane of the vehicle through its origin"
        )
        return (
            ParameterField(
                key="mirror",
                label="Symmetry",
                tooltip=tooltip,
                field_type=str,
                default="",
                options=PLANE_OPTIONS,
                allow_formula=False,
                path="mirror",
                in_parameters=False,
                readonly=owner is not None,
                measure=measure,
                apply=apply,
            ),
        )

    def unreadable(self, item: Mapping[str, Any]) -> str | None:
        """Why the values of a component or record cannot be read, such as text kept
        where its fields expect a mapping; None when they can be. Its fields cannot
        set such an item right, so it gets no editor and gives no formula values."""
        for field in self.fields(item):
            try:
                field.read(self._field_base(item, field))
            except ValueError as error:
                return str(error)
        return None

    def envelope_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The envelope ``component`` is given by hand: its shape, a cylinder's axis,
        its size and offset in mm, numbers only, as its volume and inertia follow
        from them; read-only when the envelope comes from its geometry."""
        from setuav_studio.utilities.envelope import (
            is_geometry_envelope,
            resolve_component_envelope,
            resolve_envelope_definition,
        )

        stored = component.get("envelope")
        derived = isinstance(stored, dict) and is_geometry_envelope(stored)

        def current(item: Mapping[str, Any]) -> dict[str, Any]:
            return resolve_component_envelope(dict(item))

        def setter(*keys: str) -> Callable[[dict[str, Any], Any, Any], None]:
            def apply(item: dict[str, Any], value: Any, _components: Any) -> None:
                envelope = current(item)
                definition: dict[str, Any] = {
                    "shape": envelope.get("shape", "box"),
                    "size_mm": dict(envelope.get("size_mm") or {}),
                    "offset_mm": dict(envelope.get("offset_mm") or {}),
                    "axis": envelope.get("axis", "x"),
                }
                node = definition
                for key in keys[:-1]:
                    node = node[key]
                node[keys[-1]] = value
                if definition["shape"] != "cylinder":
                    del definition["axis"]
                item["envelope"] = resolve_envelope_definition(definition)

            return apply

        def reader(*keys: str) -> Callable[[Mapping[str, Any], Any], Any]:
            def measure(item: Mapping[str, Any], _components: Any) -> Any:
                node: Any = current(item)
                for key in keys:
                    node = node.get(key) if isinstance(node, Mapping) else None
                return node

            return measure

        choices = (
            ParameterField(
                key="envelope_shape",
                label="Envelope Shape",
                field_type=str,
                default="box",
                options=(("box", "Box"), ("cylinder", "Cylinder"), ("sphere", "Sphere")),
                allow_formula=False,
                readonly=derived,
                measure=reader("shape"),
                apply=setter("shape"),
            ),
            ParameterField(
                key="envelope_axis",
                label="Cylinder Axis",
                field_type=str,
                default="x",
                options=(("x", "X"), ("y", "Y"), ("z", "Z")),
                allow_formula=False,
                readonly=derived,
                measure=lambda item, _components: current(item).get("axis", "x"),
                apply=setter("axis"),
            ),
        )
        vectors = tuple(
            ParameterField(
                key=f"envelope_{name}_{axis}",
                label=f"Envelope {name.title()} {axis.upper()}",
                unit="mm",
                quantity="length",
                min_value=0.0 if name == "size" else None,
                decimals=3,
                allow_formula=False,
                readonly=derived,
                measure=reader(f"{name}_mm", axis),
                apply=setter(f"{name}_mm", axis),
            )
            for name in ("size", "offset")
            for axis in ("x", "y", "z")
        )
        return choices + vectors

    def mass_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """``component``'s mass in g, read-only when it follows from its parameters,
        and its local center of gravity in mm and inertia in kg·m²: those it does not
        declare follow from its envelope."""
        from setuav_studio.utilities.mass_balance import (
            resolve_component_local_cg,
            resolve_component_local_inertia,
        )

        contribution = self._component_types.get(str(component.get("type") or ""))

        def declare(group: str, key: str) -> Callable[[dict[str, Any], Any, Any], None]:
            return lambda item, value, _components: item.setdefault(group, {}).update({key: value})

        mass = ParameterField(
            key="mass",
            label="Mass",
            unit="g",
            quantity="mass",
            min_value=0.0,
            decimals=3,
            readonly=contribution is not None and contribution.derived_mass,
            in_parameters=False,
        )
        cg = tuple(
            ParameterField(
                key=f"cg_{axis}",
                label=f"CG {axis.upper()}",
                unit="mm",
                quantity="length",
                decimals=3,
                path=f"local_cg_mm.{axis}",
                in_parameters=False,
                measure=lambda item, _components, i=index: resolve_component_local_cg(dict(item))[
                    i
                ],
                apply=declare("local_cg_mm", axis),
            )
            for index, axis in enumerate(("x", "y", "z"))
        )
        inertia = tuple(
            ParameterField(
                key=f"inertia_{key}",
                label=key.upper(),
                unit="kg·m²",
                quantity="inertia",
                min_value=0.0 if key in ("ixx", "iyy", "izz") else None,
                decimals=8,
                path=f"inertia_kg_m2.{key}",
                in_parameters=False,
                measure=lambda item, _components, k=key: getattr(
                    resolve_component_local_inertia(
                        dict(item), float(item.get("mass") or 0.0) / 1000.0
                    ),
                    k,
                ),
                apply=declare("inertia_kg_m2", key),
            )
            for key in ("ixx", "iyy", "izz", "ixy", "ixz", "iyz")
        )
        return (mass, *cg, *inertia)

    def transform_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """Where ``component`` sits: its position in mm, or its offset from the anchor
        it is placed at when it has one, and its rotation in degrees."""
        _, anchor = self.component_anchor(component)
        place, name = (
            ("anchor.offset", "Offset")
            if anchor is not None
            else ("transform.position", "Position")
        )
        position = tuple(
            ParameterField(
                key=f"position_{axis}",
                label=f"{name} {axis.upper()}",
                unit="mm",
                quantity="length",
                min_value=-_MAX_POSITION_MM,
                max_value=_MAX_POSITION_MM,
                decimals=3,
                path=f"{place}.{axis}",
                in_parameters=False,
            )
            for axis in ("x", "y", "z")
        )
        rotation = tuple(
            ParameterField(
                key=f"rotation_{axis}",
                label=f"Rotation {axis.title()}",
                unit="°",
                quantity="angle",
                min_value=-360.0,
                max_value=360.0,
                decimals=3,
                path=f"transform.rotation.{axis}",
                in_parameters=False,
            )
            for axis in ("roll", "pitch", "yaw")
        )
        return position + rotation

    def _field(self, item: Mapping[str, Any] | SolverConfig, key: str) -> ParameterField:
        for field in self.fields(item):
            if field.key == key:
                return field
        data = self._item_data(item)
        raise KeyError(f"{data.get('name') or data.get('id')} has no field {key!r}")

    def _field_base(
        self, item: Mapping[str, Any] | SolverConfig, field: ParameterField, *, create: bool = False
    ) -> Any:
        """Where ``field``'s path starts in ``item``: its parameters, created when
        ``create`` asks for them, or the item itself."""
        data = self._item_data(item)
        if not field.in_parameters:
            return data
        if create:
            return cast(dict[str, Any], data).setdefault("parameters", {})
        return data.get("parameters") or {}

    def _item_data(self, item: Mapping[str, Any] | SolverConfig) -> dict[str, Any]:
        """The data of a component or record; of an analysis, what the project keeps
        for it now, whichever copy of its ``SolverConfig`` names it.

        @throws KeyError The project has no such analysis.
        """
        from setuav_studio.solver.base import SolverConfig

        if not isinstance(item, SolverConfig):
            return cast(dict[str, Any], item)
        configs = self._project.data.get("solver_configs") if self._project else None
        stored = configs.get(item.config_id) if isinstance(configs, dict) else None
        if not isinstance(stored, dict):
            raise KeyError(f"No analysis {item.config_id!r} in the project")
        return stored

    def analysis_fields(self, config: SolverConfig) -> tuple[ParameterField, ...]:
        """The parameter fields of the analysis ``config``: its solver's; none when no
        active plugin registers the solver."""
        solver_cls = self.get_solver_class(config.solver_id)
        return tuple(solver_cls.PARAMETER_FIELDS) if solver_cls is not None else ()

    def rename_analysis(self, config_id: str, name: str) -> None:
        """Name the analysis ``config_id`` ``name`` as one undoable edit.

        @throws KeyError The project has no such analysis.
        @throws ValueError The name is empty.
        @throws NameTakenError Another analysis has the name.
        """
        project = self._require_project()
        config = self._analysis(config_id)
        clean = name.strip()
        if not clean:
            raise ValueError("An analysis's name cannot be empty")
        if clean == config.name:
            return
        if any(c.name == clean for c in project.solver_configs.values()):
            raise NameTakenError(f"Another analysis is named {clean!r}")
        renamed = dataclasses.replace(config, name=clean)
        self.edit_project(f"Rename analysis to {clean}", lambda: project.add_solver_config(renamed))

    def set_analysis_inputs(self, config_id: str, inputs: Mapping[str, str | None]) -> None:
        """Make the analyses ``inputs`` names, by input name and config id, give the
        analysis ``config_id`` the results its solver takes, as one undoable edit; None
        takes an input away.

        @throws KeyError The project has no such analysis or input analysis, or the
            solver takes no such input.
        @throws ValueError An input analysis has another solver, or the inputs loop.
        """
        from setuav_studio.solver.chain import Chain

        project = self._require_project()
        config = self._analysis(config_id)
        solver_cls = self.get_solver_class(config.solver_id)
        declared = solver_cls.INPUTS if solver_cls is not None else {}
        taken = dict(config.inputs)
        for key, other in inputs.items():
            if key not in declared:
                takes = ", ".join(sorted(declared)) or "none"
                raise KeyError(f"{config.name} takes no input {key!r}; it takes {takes}")
            if other is None:
                taken.pop(key, None)
            else:
                taken[key] = self._analysis(other).config_id
        updated = dataclasses.replace(config, inputs=taken)
        with self.transaction(f"Set inputs of {config.name}"):
            self.edit_project(
                f"Set inputs of {config.name}", lambda: project.add_solver_config(updated)
            )
            Chain(self, config_id)  # Refuses inputs of the wrong solver, or a loop.

    def _require_project(self) -> ProjectDocument:
        if self._project is None:
            raise RuntimeError("No project is open.")
        return self._project

    def _analysis(self, config_id: str) -> SolverConfig:
        config = self._require_project().get_solver_config(config_id)
        if config is None:
            raise KeyError(f"No analysis {config_id!r} in the project")
        return config

    def get_component_type(self, type_id: str) -> ComponentTypeContribution | None:
        """Retrieve a registered component type contribution by ID."""
        return self._component_types.get(type_id)

    def add_component(
        self, type_id: str, attach_to: str | None = None, *, name: str | None = None
    ) -> dict[str, Any]:
        """Add a new component of ``type_id``, made by its type's ``create``, as one
        undoable edit; return it.

        It attaches to ``attach_to`` when given, else where its type chooses. Its
        name is ``name`` or the type's, numbered when taken; its id follows the name,
        after its owner's id for a subpart (``main-wing-control-surface``).

        @throws KeyError ``attach_to`` names no component of the project.
        @throws ValueError The type is unknown or has no ``create``, or the
            component cannot attach there.
        """
        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        contribution = self._component_types.get(type_id)
        if contribution is None:
            raise ValueError(f"Unknown component type: {type_id}")
        if contribution.create is None:
            raise ValueError(f"A {contribution.name} is not added this way")
        target: dict[str, Any] | None = None
        if attach_to is not None:
            target = project.get_component(attach_to)
            if target is None:
                raise KeyError(f"No component {attach_to!r} in the project")
            self._check_attachment(contribution, target)
        elif contribution.subpart:
            raise ValueError(f"A {contribution.name} needs a component to be part of")
        data = dict(contribution.create(project, target))
        if attach_to is not None:
            data["attach_to"] = attach_to
        elif data.get("attach_to"):
            chosen = project.get_component(str(data["attach_to"]))
            if chosen is None:
                raise ValueError(f"A {contribution.name} chose to attach to a missing component")
            self._check_attachment(contribution, chosen)
        taken = {
            str(c.get("name") or "")
            for c in project.data.get("components") or ()
            if isinstance(c, dict)
        }
        base = (name or contribution.name).strip() or contribution.name
        label, number = base, 2
        while label in taken:
            label, number = f"{base} {number}", number + 1
        component = {
            **{k: v for k, v in data.items() if k not in ("id", "name", "type", "kind")},
            "kind": "component",
            "id": self._new_item_id(
                f"{data['attach_to']} {label}" if contribution.subpart else label
            ),
            "name": label,
            "type": type_id,
        }
        self.edit_project(
            f"Add {label}", lambda: project.data.setdefault("components", []).append(component)
        )
        return project.get_component(component["id"]) or component

    def _check_attachment(
        self, contribution: ComponentTypeContribution, target: Mapping[str, Any]
    ) -> None:
        """Raise ValueError when a component of ``contribution`` cannot attach to ``target``."""
        target_type = str(target.get("type", ""))
        target_contribution = self._component_types.get(target_type)
        label = target_contribution.name if target_contribution else target_type
        if target_contribution is not None and not target_contribution.can_be_attach_target:
            raise ValueError(f"Nothing attaches to a {label}")
        if target_contribution is not None and target_contribution.subpart:
            raise ValueError(f"Nothing attaches to a {label}, a part of another component")
        allowed = contribution.attachable_targets
        if allowed is not None and target_type not in allowed:
            raise ValueError(f"A {contribution.name} does not attach to a {label}")

    def attach_targets(self, component: Mapping[str, Any]) -> tuple[str, ...]:
        """The ids of the components ``component`` can attach to now: not itself or
        what is attached to it, and only what its type and theirs allow; none for a
        subpart, which stays on its owner."""
        from setuav_studio.utilities.transform import attached_component_ids, components_by_id

        project = self._project
        contribution = self._component_types.get(str(component.get("type", "")))
        if project is None or (contribution is not None and contribution.subpart):
            return ()
        components = components_by_id(project)
        component_id = str(component.get("id") or "")
        excluded = {component_id} | attached_component_ids(component_id, components)
        targets: list[str] = []
        for other_id, other in components.items():
            if other_id in excluded:
                continue
            if contribution is not None:
                try:
                    self._check_attachment(contribution, other)
                except ValueError:
                    continue
            elif other.get("type") in self.subpart_types:
                continue
            targets.append(other_id)
        return tuple(targets)

    def component_anchors(
        self, component: Mapping[str, Any]
    ) -> tuple[AttachmentAnchorContribution, ...]:
        """The anchors ``component`` can take on what it is attached to; none for a
        subpart or a component on the vehicle."""
        project = self._project
        if project is None or component.get("type") in self.subpart_types:
            return ()
        target_id = str(component.get("attach_to") or "")
        target = project.get_component(target_id) if target_id else None
        if target is None:
            return ()
        comp_type = str(component.get("type") or "")
        components = self._components_by_id()
        return tuple(
            anchor
            for anchor in self.attachment_anchors_for(str(target.get("type") or ""))
            if (anchor.component_types is None or comp_type in anchor.component_types)
            and (anchor.available_when is None or anchor.available_when(target, components))
        )

    def component_anchor(
        self, component: Mapping[str, Any]
    ) -> tuple[AttachmentAnchorContribution | None, dict[str, Any] | None]:
        """The anchor ``component`` is placed by, and its data; (None, None) when it
        is placed by its position."""
        raw = component.get("anchor")
        if not isinstance(raw, dict):
            return None, None
        anchor_id = str(raw.get("type") or "")
        for contribution in self.component_anchors(component):
            if contribution.id == anchor_id:
                return contribution, raw
        return None, None

    def anchor_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The fields of the anchor ``component`` is placed by, with those its type
        adds; none without an anchor."""
        contribution, anchor = self.component_anchor(component)
        if contribution is None or anchor is None:
            return ()
        fields = contribution.fields
        base = fields(anchor) if callable(fields) else fields
        comp_contribution = self._component_types.get(str(component.get("type") or ""))
        if comp_contribution is not None and comp_contribution.anchor_fields is not None:
            extra = comp_contribution.anchor_fields(anchor, contribution.id)
            if extra:
                return (*base, *extra)
        return tuple(base)

    def set_component_anchor(self, component: dict[str, Any], anchor_id: str | None) -> None:
        """Place ``component`` by the anchor ``anchor_id`` with its defaults, or by its
        position when None, as one undoable edit.

        @throws ValueError ``component`` cannot take that anchor.
        """
        contribution = None
        if anchor_id is not None:
            contribution = next(
                (a for a in self.component_anchors(component) if a.id == anchor_id), None
            )
            if contribution is None:
                raise ValueError(
                    f"{component.get('name') or component.get('id')} cannot take the anchor {anchor_id!r}"
                )
        comp_contribution = self._component_types.get(str(component.get("type") or ""))
        name = str(component.get("name") or component.get("id") or "component")

        def change() -> None:
            if contribution is None:
                component.pop("anchor", None)
            else:
                component["anchor"] = contribution.create_default()
            if comp_contribution is not None and comp_contribution.on_anchor_changed is not None:
                comp_contribution.on_anchor_changed(component, anchor_id)

        label = contribution.name if contribution is not None else "Position"
        self.edit_component(component, f"Set {name} anchor to {label}", change)

    def anchor_field_formula(self, component: Mapping[str, Any], key: str) -> str | None:
        """The formula of the field ``key`` of the anchor ``component`` is placed by,
        as the editors show it, with formula symbols; None when it holds a value.

        @throws KeyError The anchor has no such field, or there is no anchor.
        """
        from setuav_studio.model.expression import get_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        _, anchor, _ = self._anchor_field(component, key)
        formula = get_expression(anchor, key)
        if formula is None or self._project is None:
            return formula
        return build_component_symbol_map(self._project.data).to_display(formula)

    def _anchor_field(
        self, component: Mapping[str, Any], key: str
    ) -> tuple[AttachmentAnchorContribution, dict[str, Any], ParameterField]:
        contribution, anchor = self.component_anchor(component)
        field = next((f for f in self.anchor_fields(component) if f.key == key), None)
        if contribution is None or anchor is None or field is None:
            raise KeyError(
                f"{component.get('name') or component.get('id')} has no anchor field {key!r}"
            )
        return contribution, anchor, field

    def set_anchor_field(
        self, component: dict[str, Any], key: str, value: Any, *, formula: str | None = None
    ) -> None:
        """Set the field ``key`` of the anchor ``component`` is placed by to ``value``,
        as one undoable edit; ``formula`` is the formula it was evaluated from, as the
        editors show it, and None clears it.

        @throws KeyError The anchor has no such field, or there is no anchor.
        @throws ValueError The value is not one the field takes.
        """
        from setuav_studio.model.expression import set_expression
        from setuav_studio.model.symbol import build_component_symbol_map

        contribution, anchor, field = self._anchor_field(component, key)
        value = field.check(value)
        stored = formula
        if formula is not None and self._project is not None:
            stored = build_component_symbol_map(self._project.data).to_storage(formula)

        def change() -> None:
            anchor[key] = value
            set_expression(anchor, key, stored)
            if contribution.on_field_changed is not None:
                contribution.on_field_changed(anchor, key, value)

        self.edit_component(component, f"Change anchor {key}", change)

    def place_component(
        self,
        component: dict[str, Any],
        position: Mapping[str, float] | None = None,
        rotation: Mapping[str, float] | None = None,
    ) -> None:
        """Set ``component``'s position (mm, its anchor's offset when it has one) and
        rotation (degrees) by axis, as one undoable edit; a value clears the formula
        of its axis.

        @throws ValueError An axis is unknown, its value not a number, or a position
            outside its field's range.
        """
        from setuav_studio.model.expression import set_expression

        fields = {field.key: field for field in self.transform_fields(component)}
        checked: dict[str, dict[str, float]] = {}
        for kind, values, axes in (
            ("position", position, ("x", "y", "z")),
            ("rotation", rotation, ("roll", "pitch", "yaw")),
        ):
            for axis, value in (values or {}).items():
                if axis not in axes:
                    raise ValueError(f"Unknown {kind} axis {axis!r}: expected {', '.join(axes)}")
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(f"{kind.title()} {axis} must be a number, got {value!r}")
                if kind == "position" and (
                    error := fields[f"position_{axis}"].range_error(float(value))
                ):
                    raise ValueError(error)
                checked.setdefault(kind, {})[axis] = float(value)
        _contribution, anchor = self.component_anchor(component)

        def change() -> None:
            transform = component.setdefault("transform", {})
            for kind, values in checked.items():
                if kind == "position" and anchor is not None:
                    target = anchor.setdefault("offset", {"x": 0.0, "y": 0.0, "z": 0.0})
                else:
                    target = transform.setdefault(kind, {})
                for axis, value in values.items():
                    target[axis] = value
                    set_expression(target, axis, None)

        name = str(component.get("name") or component.get("id") or "component")
        self.edit_component(component, f"Edit transform of {name}", change)

    def component_types(self) -> tuple[ComponentTypeContribution, ...]:
        """The registered component types, by id."""
        return tuple(self._component_types[key] for key in sorted(self._component_types))

    def record_types(self) -> tuple[RecordTypeContribution, ...]:
        """The registered record types, by id."""
        return tuple(self._record_types[key] for key in sorted(self._record_types))

    def get_component_type_label(self, type_id: str) -> str:
        """Return the user-friendly label for a component type ID."""
        contrib = self._component_types.get(type_id)
        if contrib is not None and contrib.name:
            return contrib.name
        clean = type_id.split(":")[-1] if ":" in type_id else type_id
        return clean.replace("-", " ").replace("_", " ").title()

    def _remove_component_model(self, component_type: str) -> None:
        """Unregister a registered component model by component type."""
        self._component_models.pop(component_type, None)

    def create_component_model(
        self,
        component: dict[str, Any],
    ) -> Any:
        """Instantiate the domain model object for a given component dictionary."""
        from setuav_studio.model import GenericComponent

        component_type = component.get("type")
        factory = (
            self._component_models.get(component_type) if isinstance(component_type, str) else None
        )
        if factory is not None:
            return factory(component)
        return GenericComponent(component)

    def register_project_deriver(self, deriver_id: str, deriver: ProjectDeriver) -> None:
        """Register a project-wide deriver that runs before formula evaluation."""
        if deriver_id in self._project_derivers:
            raise ValueError(f"A project deriver is already registered for: {deriver_id}")
        self._project_derivers[deriver_id] = deriver
        self._track_entry(self._project_derivers, deriver_id, deriver, self._remove_project_deriver)

    def _remove_project_deriver(self, deriver_id: str) -> None:
        """Unregister a project-wide deriver by ID."""
        self._project_derivers.pop(deriver_id, None)

    def register_project_upgrades(self, owner_id: str, steps: Sequence[ProjectUpgradeStep]) -> None:
        """Register how a plugin's data in projects goes from each version of its layout
        to the next.

        The first step takes data of version 0 to version 1, the second to version 2,
        and so on: the version a plugin writes is the number of its steps. A project
        keeps the version of each plugin's data in its ``data_versions``, and one that
        has none for ``owner_id`` is at 0. Studio runs the steps a project is behind by
        when it opens, before formulas are evaluated, and on the open project when they
        are registered; a project they changed is marked modified. One of a later
        version than Studio knows opens read-only.

        Add a step when a field is renamed or removed or its value comes to mean
        something else, and never change one that was released. A new field needs none.
        """
        if owner_id in self._project_upgrades:
            raise ValueError(f"Project upgrades are already registered for: {owner_id}")
        registered = tuple(steps)
        self._project_upgrades[owner_id] = registered
        self._track_entry(
            self._project_upgrades, owner_id, registered, self._remove_project_upgrades
        )
        if self._project is not None and self._upgrade_project(self._project, (owner_id,)):
            self._dirty_outside_undo = True
            self._sync_modified_state(force_notify=True)

    def _remove_project_upgrades(self, owner_id: str) -> None:
        """Unregister the project upgrades of ``owner_id``."""
        self._project_upgrades.pop(owner_id, None)

    def _upgrade_project(self, project: ProjectDocument, owner_ids: Iterable[str]) -> bool:
        """Bring the data of ``owner_ids`` in ``project`` to the version Studio writes;
        return whether a step changed it. Data of a later version stays as it is, and
        the project becomes read-only."""
        versions = project.data.setdefault("data_versions", {})
        changed = False
        for owner_id in owner_ids:
            steps = self._project_upgrades[owner_id]
            version = versions.get(owner_id, 0)
            if version > len(steps):
                project.refuse_newer_data(owner_id)
                self.show_status(project.format_warning or "", "warning", 0)
                continue
            for number, step in enumerate(steps[version:], start=version + 1):
                changed = step(project.data) or changed
                versions[owner_id] = number
        return changed

    def register_attachment_anchor(self, contribution: AttachmentAnchorContribution) -> None:
        """Register a parametric attachment anchor type contributed by a plugin."""
        if contribution.id in self._attachment_anchors:
            raise ValueError(f"An attachment anchor is already registered for: {contribution.id}")
        self._attachment_anchors[contribution.id] = contribution
        self._track_entry(
            self._attachment_anchors,
            contribution.id,
            contribution,
            self._remove_attachment_anchor,
        )

    def _remove_attachment_anchor(self, anchor_id: str) -> None:
        """Unregister an attachment anchor type by ID."""
        self._attachment_anchors.pop(anchor_id, None)

    def attachment_anchor(self, anchor_id: str) -> AttachmentAnchorContribution | None:
        """Return the registered attachment anchor with ``anchor_id``, or None."""
        return self._attachment_anchors.get(anchor_id)

    def attachment_anchors_for(self, target_type: str) -> tuple[AttachmentAnchorContribution, ...]:
        """Return all registered attachment anchors targeting ``target_type``."""
        if not target_type:
            return ()
        return tuple(
            anchor
            for anchor in self._attachment_anchors.values()
            if anchor.target_type == target_type
        )

    def _apply_registered_anchor(
        self,
        component: dict[str, Any],
        by_id: dict[str, dict[str, Any]],
    ) -> None:
        anchor = component.get("anchor")
        if not isinstance(anchor, dict):
            return
        anchor_id = str(anchor.get("type") or "")
        if not anchor_id:
            return
        contrib = self._attachment_anchors.get(anchor_id)
        if contrib is None:
            return
        target_id = str(component.get("attach_to") or "")
        target = by_id.get(target_id) if target_id else None
        if target is None or str(target.get("type") or "") != contrib.target_type:
            return
        if (
            contrib.component_types is not None
            and str(component.get("type") or "") not in contrib.component_types
        ):
            return
        if contrib.available_when is not None and not contrib.available_when(target, by_id):
            return
        base = contrib.resolve(component, target, anchor, by_id)
        if base is None:
            return

        from setuav_studio.utilities.transform import anchor_offset

        offset = anchor_offset(anchor)
        ox, oy, oz = float(offset["x"]), float(offset["y"]), float(offset["z"])
        tf = component.setdefault("transform", {})
        if not isinstance(tf, dict):
            tf = {}
            component["transform"] = tf
        pos = tf.setdefault("position", {})
        if not isinstance(pos, dict):
            pos = {}
            tf["position"] = pos

        nx = round(base[0] + ox, 3)
        ny = round(base[1] + oy, 3)
        nz = round(base[2] + oz, 3)
        if pos.get("x") != nx or pos.get("y") != ny or pos.get("z") != nz:
            pos["x"] = nx
            pos["y"] = ny
            pos["z"] = nz
            pos.pop("_expressions", None)

    def derive_components(
        self,
        project: ProjectDocument | None = None,
        *,
        report_errors: bool = True,
    ) -> list[str]:
        """Run registered attachment anchors and component derivers in parent-first order."""
        target_project = project if project is not None else self._project
        if target_project is None or (
            not self._component_derivers
            and not self._attachment_anchors
            and not self._project_derivers
        ):
            return []
        components = [c for c in target_project.data["components"] if isinstance(c, dict)]
        # One whose values cannot be read is not derived, nor found by what attaches to it.
        unreadable = [(c, reason) for c in components if (reason := self.unreadable(c))]
        components = [c for c in components if all(c is not u for u, _ in unreadable)]
        by_id = {str(c["id"]): c for c in components}
        ordered: list[dict[str, Any]] = []
        placed: set[str] = set()

        def place(component: dict[str, Any]) -> None:
            component_id = str(component["id"])
            if component_id in placed:
                return
            placed.add(component_id)
            target = by_id.get(str(component.get("attach_to")))
            if target is not None:
                place(target)
            ordered.append(component)

        for component in components:
            place(component)
        with self._not_registering():
            return self._run_derivers(target_project, ordered, by_id, unreadable, report_errors)

    def _run_derivers(
        self,
        target_project: ProjectDocument,
        ordered: list[dict[str, Any]],
        by_id: dict[str, dict[str, Any]],
        unreadable: list[tuple[dict[str, Any], str]],
        report_errors: bool,
    ) -> list[str]:
        failures: list[str] = []
        problems: list[Problem] = []

        def fail(component: dict[str, Any], message: str) -> None:
            cid = str(component.get("id") or "")
            title = str(component.get("name") or cid)
            failures.append(f"{title}: {message}")
            problems.append(
                Problem(
                    id=f"derive.{cid}",
                    title=title,
                    message=message,
                    severity="error",
                    source="Derive",
                    target=cid or None,
                )
            )

        for component, reason in unreadable:
            fail(component, f"Its values cannot be read: {reason}")
        for component in ordered:
            try:
                self._apply_registered_anchor(component, by_id)
                deriver = self._component_derivers.get(str(component.get("type")))
                if deriver is not None:
                    deriver(component, by_id)
            except ValueError as exc:
                fail(component, str(exc))
        for deriver_id, project_deriver in list(self._project_derivers.items()):
            try:
                project_deriver(target_project)
            except ValueError as exc:
                failures.append(f"{deriver_id}: {exc}")
                problems.append(
                    Problem(
                        id=f"derive.{deriver_id}",
                        title=deriver_id,
                        message=str(exc),
                        severity="error",
                        source="Derive",
                    )
                )
        if target_project is self._project and problems != self._plugin_problems.get(
            _DERIVE_PROBLEMS, []
        ):
            self.set_problems(_DERIVE_PROBLEMS, problems)
        if failures and report_errors:
            self.show_status("Cannot update " + "; ".join(failures), "error", 8000)
        return failures

    def register_component_tree_provider(
        self,
        provider_id: str,
        provider: ComponentTreeProvider,
    ) -> None:
        """Register a provider of virtual nodes beneath project components."""
        if provider_id in self._component_tree_providers:
            raise ValueError(f"A component tree provider is already registered for: {provider_id}")
        self._component_tree_providers[provider_id] = provider
        self._track_entry(
            self._component_tree_providers,
            provider_id,
            provider,
            self._remove_component_tree_provider,
        )

    def _remove_component_tree_provider(self, provider_id: str) -> None:
        """Unregister a component-tree provider by ID."""
        self._component_tree_providers.pop(provider_id, None)

    def component_tree_nodes(
        self,
        component: dict[str, Any],
    ) -> tuple[ComponentTreeNodeContribution, ...]:
        nodes: list[ComponentTreeNodeContribution] = []
        for provider in self._component_tree_providers.values():
            nodes.extend(provider(component))
        return tuple(nodes)

    def register_component_menu_provider(
        self,
        provider_id: str,
        provider: ComponentMenuProvider,
    ) -> None:
        """Register a provider of commands for the context menu of a component."""
        if provider_id in self._component_menu_providers:
            raise ValueError(f"A component menu provider is already registered for: {provider_id}")
        self._component_menu_providers[provider_id] = provider
        self._track_entry(
            self._component_menu_providers,
            provider_id,
            provider,
            self._remove_component_menu_provider,
        )

    def _remove_component_menu_provider(self, provider_id: str) -> None:
        """Unregister a component menu provider by ID."""
        self._component_menu_providers.pop(provider_id, None)

    def component_menu_items(
        self,
        component: dict[str, Any],
    ) -> tuple[tuple[ComponentMenuItemContribution, ...], ...]:
        """Context-menu commands the registered providers offer for ``component``:
        those of each provider that offers any, in the order they were registered."""
        groups = (
            tuple(provider(component)) for provider in self._component_menu_providers.values()
        )
        return tuple(group for group in groups if group)

    def component_deletion_scope(self, component_ids: Iterable[str]) -> frozenset[str]:
        """``component_ids`` with the subparts deleted along with them."""
        deleted = {str(component_id) for component_id in component_ids}
        if self._project is None:
            return frozenset(deleted)
        components = [c for c in self._project.data.get("components", []) if isinstance(c, dict)]
        subpart_types = self.subpart_types
        changed = True
        while changed:
            changed = False
            for component in components:
                component_id = str(component.get("id") or "")
                if not component_id or component_id in deleted:
                    continue
                owner = str(component.get("attach_to") or "")
                if component.get("type") in subpart_types and owner in deleted:
                    deleted.add(component_id)
                    changed = True
        return frozenset(deleted)

    def delete_components(self, component_ids: Iterable[str], description: str) -> None:
        """Delete components in one undoable edit.

        The edit deletes the components of :meth:`component_deletion_scope` and
        attaches the components mounted on them to the vehicle where they are.

        @param component_ids Ids of the components to delete.
        @param description Human-readable undo command text.
        """
        from setuav_studio.utilities.transform import attach_component

        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        deleted = self.component_deletion_scope(component_ids)

        def change() -> None:
            components = project.data["components"]
            for component in components:
                if str(component.get("id")) in deleted:
                    continue
                if str(component.get("attach_to") or "") in deleted:
                    attach_component(component, None, components, preserve_world_transform=True)
            components[:] = [c for c in components if str(c.get("id")) not in deleted]
            # A record goes with the component it is about.
            records = project.data.get("records")
            if isinstance(records, list):
                records[:] = [
                    r
                    for r in records
                    if not (isinstance(r, dict) and str(r.get("target") or "") in deleted)
                ]

        self.edit_project(description, change)

    def register_operation(self, contribution: OperationContribution) -> None:
        """Register an operation; see :class:`OperationContribution`.

        @throws ValueError Its id is not ``<group>.<verb>``, is taken, or a plugin
            uses one of Studio's groups.
        """
        if not _OPERATION_ID.fullmatch(contribution.id):
            raise ValueError(f"Operation id {contribution.id!r} is not <group>.<verb> in lowercase")
        group = contribution.id.split(".", 1)[0]
        if self._registering_for is not None and group in STUDIO_OPERATION_GROUPS:
            raise ValueError(
                f"Operation group {group!r} is Studio's; plugin {self._registering_for} "
                "names its operations in a group of its own"
            )
        if contribution.id in self._operations:
            raise ValueError(f"An operation is already registered for: {contribution.id}")
        keys = [field.key for field in contribution.inputs]
        if "" in keys or len(set(keys)) != len(keys):
            raise ValueError(f"Operation {contribution.id}'s inputs need distinct keys: {keys}")
        self._operations[contribution.id] = contribution
        self._track_entry(self._operations, contribution.id, contribution, self._remove_operation)

    def _remove_operation(self, operation_id: str) -> None:
        self._operations.pop(operation_id, None)

    def operations(self) -> tuple[OperationContribution, ...]:
        """The registered operations, by id."""
        return tuple(self._operations[key] for key in sorted(self._operations))

    def get_operation(self, operation_id: str) -> OperationContribution | None:
        """The registered operation ``operation_id``, or None."""
        return self._operations.get(operation_id)

    def register_record_type(self, contribution: RecordTypeContribution) -> None:
        """Register a type of record; see :class:`RecordTypeContribution`.

        A plugin names its record types after itself, ``<plugin id>:<name>``, so a
        project's records tell which plugin they need even while it is not active.
        """
        owner = self._registering_for
        if owner is not None:
            prefix = f"{owner}:"
            name = (
                contribution.id.removeprefix(prefix) if contribution.id.startswith(prefix) else ""
            )
            if not name or ":" in name:
                raise ValueError(
                    f"Record type {contribution.id!r} of plugin {owner} must be named {owner}:<name>"
                )
        if contribution.id in self._record_types:
            raise ValueError(f"A record type is already registered for: {contribution.id}")
        self._record_types[contribution.id] = contribution
        self._own("record_type", contribution.id)
        self._track_entry(
            self._record_types, contribution.id, contribution, self._remove_record_type
        )

    def _remove_record_type(self, type_id: str) -> None:
        self._record_types.pop(type_id, None)
        self._owners.pop(("record_type", type_id), None)

    def get_record_type(self, type_id: str) -> RecordTypeContribution | None:
        """The registered record type ``type_id``, or None."""
        return self._record_types.get(type_id)

    def records(
        self, *, target: str | None = None, type_id: str | None = None
    ) -> list[dict[str, Any]]:
        """The project's records, about ``target`` and of ``type_id`` when given."""
        if self._project is None:
            return []
        return [
            record
            for record in self._project.records
            if (target is None or record.get("target") == target)
            and (type_id is None or record.get("type") == type_id)
        ]

    def add_record(
        self,
        type_id: str,
        target: str | None = None,
        *,
        parameters: Mapping[str, Any] | None = None,
        name: str | None = None,
        id: str | None = None,
    ) -> dict[str, Any]:
        """Add a record of ``type_id`` about the component ``target``, or about the
        project for a project-wide type, as one undoable edit; return it.

        Its id comes from ``id``, else from the type's name, made unique among the
        project's components and records; formulas name the record by it.

        @throws ValueError The type is not registered, or does not allow this target.
        """
        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        contribution = self._record_types.get(type_id)
        if contribution is None:
            raise ValueError(f"Unknown record type: {type_id}")
        if contribution.project_wide:
            if target is not None:
                raise ValueError(f"A {contribution.name} is about the project, not a component")
            if contribution.single and self.records(type_id=type_id):
                raise ValueError(f"The project already has a {contribution.name}")
        else:
            component = project.get_component(target) if target is not None else None
            if component is None:
                raise ValueError(f"A {contribution.name} needs a component of the project")
            component_type = str(component.get("type", ""))
            if contribution.targets and component_type not in contribution.targets:
                label = self.get_component_type_label(component_type)
                raise ValueError(f"A {contribution.name} cannot be on a {label}")
            if contribution.single and self.records(target=target, type_id=type_id):
                raise ValueError(
                    f"{component.get('name') or target} already has a {contribution.name}"
                )
        record: dict[str, Any] = {"id": self._new_item_id(id or contribution.name), "type": type_id}
        if target is not None:
            record["target"] = target
        if name:
            record["name"] = name
        record["parameters"] = deepcopy(dict(parameters or {}))
        self.edit_project(
            f"Add {contribution.name}",
            lambda: project.data.setdefault("records", []).append(record),
        )
        return project.get_record(record["id"]) or record

    def rename_record(self, record_id: str, name: str) -> None:
        """Name the record ``record_id`` ``name``, stripped, as one undoable edit.

        @throws KeyError The project has no such record.
        @throws ValueError The name is empty.
        @throws NameTakenError Another record of its type has the name.
        """
        project = self._require_project()
        record = project.get_record(record_id)
        if record is None:
            raise KeyError(f"No record {record_id!r} in the project")
        clean = name.strip()
        if not clean:
            raise ValueError("A record's name cannot be empty")
        if clean == record.get("name"):
            return
        if any(
            other is not record and other.get("name") == clean
            for other in self.records(type_id=str(record.get("type") or ""))
        ):
            raise NameTakenError(f"Another record is named {clean!r}")
        self._edit_item(record, f"Rename {record_id} to {clean}", lambda r: r.update(name=clean))

    def remove_record(self, record_id: str) -> None:
        """Remove the record ``record_id`` as one undoable edit.

        @throws KeyError The project has no such record.
        """
        project = self._project
        record = project.get_record(record_id) if project is not None else None
        if project is None or record is None:
            raise KeyError(f"No record {record_id!r} in the project")
        contribution = self._record_types.get(str(record.get("type", "")))
        title = contribution.name if contribution is not None else "Record"

        def change() -> None:
            project.data["records"] = [r for r in project.records if r.get("id") != record_id]

        self.edit_project(f"Remove {title}", change)

    def parameters(self) -> list[dict[str, Any]]:
        """The project's parameters as they resolve now: ``name``, ``value`` (in the
        base unit of its ``quantity``), ``formula`` as the editors show it,
        ``quantity`` and ``error``, None when it resolves."""
        from setuav_studio.model.symbol import build_component_symbol_map

        project = self._project
        if project is None:
            return []
        raw = project.data.get("parameters")
        raw = raw if isinstance(raw, dict) else {}
        resolution = self._resolve_parameters(raw)
        errors = {d["path"]: d["message"] for d in resolution.diagnostics}
        symbols = build_component_symbol_map(project.data)
        listed: list[dict[str, Any]] = []
        for name, entry in raw.items():
            stored = entry.get("value") if isinstance(entry, dict) else entry
            quantity = str(entry.get("quantity") or "") if isinstance(entry, dict) else ""
            is_formula = isinstance(stored, str) and stored.strip().startswith("=")
            listed.append(
                {
                    "name": name,
                    "value": resolution.values.get(name),
                    "formula": symbols.to_display(str(stored)) if is_formula else None,
                    "quantity": quantity or None,
                    "error": errors.get(f"parameters.{name}"),
                }
            )
        return listed

    def _resolve_parameters(self, raw: dict[str, Any]) -> Any:
        from setuav_studio.model.parameter import ParameterResolver
        from setuav_studio.model.scope import build_project_base_scope

        project = self._project
        base = build_project_base_scope(project.data, api=self) if project is not None else None
        return ParameterResolver().resolve_all(raw, base_scope=base)

    def set_parameter(self, name: str, value: Any = None, *, formula: str | None = None) -> None:
        """Set the project parameter ``name`` to the number ``value``, in the base unit
        of its quantity, or to ``formula`` written as the editors show formulas, as
        one undoable edit; a parameter not there is added. It keeps its quantity.

        @throws ValueError The name is not one formulas can use, the value is not a
            finite number, or the parameter would not resolve.
        """
        import math

        from setuav_studio.model.symbol import build_component_symbol_map

        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        name = name.strip()
        if not name.replace("-", "_").isidentifier():
            raise ValueError(f"{name!r} is not a name formulas can use")
        if formula is not None:
            text = formula.strip()
            if not text.removeprefix("=").strip():
                raise ValueError(f"The formula of {name} cannot be empty")
            text = text if text.startswith("=") else f"={text}"
            stored: Any = build_component_symbol_map(project.data).to_storage(text)
        elif isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} takes a number, not {value!r}")
        elif not math.isfinite(float(value)):
            raise ValueError(f"{name} takes a finite number, not {value!r}")
        else:
            stored = value
        raw = project.data.get("parameters")
        raw = dict(raw) if isinstance(raw, dict) else {}
        current = raw.get(name)
        entry: Any = {**current, "value": stored} if isinstance(current, dict) else stored
        error = next(
            (
                d["message"]
                for d in self._resolve_parameters({**raw, name: entry}).diagnostics
                if d["path"] == f"parameters.{name}"
            ),
            None,
        )
        if error is not None:
            raise ValueError(error)
        self.edit_project(
            f"Set parameter '{name}'",
            lambda: project.data.setdefault("parameters", {}).__setitem__(name, entry),
        )

    def set_parameter_quantity(self, name: str, quantity: str | None) -> None:
        """Give the project parameter ``name`` the quantity ``quantity`` (length, mass,
        ...), or none, as one undoable edit; its stored value stays.

        @throws KeyError The project has no such parameter.
        @throws ValueError The quantity is unknown.
        """
        from setuav_studio.units.quantities import QUANTITIES

        project = self._project
        raw = project.data.get("parameters") if project is not None else None
        if project is None or not isinstance(raw, dict) or name not in raw:
            raise KeyError(f"No parameter {name!r} in the project")
        if quantity and quantity not in QUANTITIES:
            raise ValueError(f"Unknown quantity {quantity!r}: expected one of {sorted(QUANTITIES)}")
        current = raw[name]
        value = current.get("value", current) if isinstance(current, dict) else current
        entry: Any = {"value": value, "quantity": quantity} if quantity else value
        self.edit_project(f"Change quantity of '{name}'", lambda: raw.__setitem__(name, entry))

    def rename_parameter(self, name: str, new_name: str) -> None:
        """Rename the project parameter ``name`` to ``new_name`` and the formulas that
        use it, as one undoable edit.

        @throws KeyError The project has no such parameter.
        @throws ValueError The new name is not one formulas can use, or is taken.
        """
        from setuav_studio.model.expression import rewrite_project_expression_identifiers

        project = self._project
        raw = project.data.get("parameters") if project is not None else None
        if project is None or not isinstance(raw, dict) or name not in raw:
            raise KeyError(f"No parameter {name!r} in the project")
        new_name = new_name.strip()
        if not new_name.replace("-", "_").isidentifier():
            raise ValueError(f"{new_name!r} is not a name formulas can use")
        if new_name == name:
            return
        if new_name in raw:
            raise ValueError(f"Parameter '{new_name}' already exists.")

        def change() -> None:
            raw[new_name] = raw.pop(name)
            rewrite_project_expression_identifiers(
                project.data,
                {name: new_name, name.replace("-", "_"): new_name.replace("-", "_")},
            )

        self.edit_project(f"Rename parameter '{name}' to '{new_name}'", change)

    def remove_parameter(self, name: str) -> None:
        """Remove the project parameter ``name`` as one undoable edit; formulas that use
        it then report it missing.

        @throws KeyError The project has no such parameter.
        """
        project = self._project
        raw = project.data.get("parameters") if project is not None else None
        if project is None or not isinstance(raw, dict) or name not in raw:
            raise KeyError(f"No parameter {name!r} in the project")
        self.edit_project(f"Delete parameter '{name}'", lambda: raw.pop(name))

    def add_parameter(self, base: str = "param") -> str:
        """Add a project parameter of 0, named ``<base>_<n>`` with the first number free
        in the formula scope, as one undoable edit; return its name."""
        taken = self._formula_names()
        number = 1
        while f"{base}_{number}" in taken:
            number += 1
        name = f"{base}_{number}"
        self.set_parameter(name, 0.0)
        return name

    def _new_item_id(self, name: str) -> str:
        """An id made from ``name``, unique in the project's formula scope."""
        from setuav_studio.model.symbol import slugify_identifier

        base = slugify_identifier(name, fallback="record").replace("_", "-")
        taken = self._formula_names()
        candidate, number = base, 2
        while candidate.replace("-", "_") in taken:
            candidate, number = f"{base}-{number}", number + 1
        return candidate

    def _formula_names(self) -> set[str]:
        """The names the project's formula scope takes, with ``_`` for ``-``."""
        from setuav_studio.model.expression import STANDARD_SYMBOLS
        from setuav_studio.model.scope import extension_alias, extension_features

        taken: set[str] = {s.replace("-", "_") for s in STANDARD_SYMBOLS} | {"total_mass"}
        project = self._project
        if project is not None:
            components = project.data.get("components") or []
            for comp in components:
                if isinstance(comp, dict) and comp.get("id"):
                    taken.add(str(comp["id"]).replace("-", "_"))
            for record in project.records:
                if record.get("id"):
                    taken.add(str(record["id"]).replace("-", "_"))
            for _cid, feature in extension_features(components):
                taken.add(str(feature["id"]).replace("-", "_"))
            raw_params = project.data.get("parameters")
            if isinstance(raw_params, dict):
                taken.update(str(k).replace("-", "_") for k in raw_params)
            raw_exts = project.data.get("extensions")
            if isinstance(raw_exts, dict):
                for ext_key in raw_exts:
                    key_text = str(ext_key)
                    taken.add(key_text.replace("-", "_"))
                    alias = extension_alias(key_text)
                    if alias:
                        taken.add(alias)
        return taken

    def _report_broken_record_references(self) -> None:
        """Report the records whose component references point at no component."""
        project = self._project
        if project is None:
            return
        components = {
            str(c.get("id")) for c in project.data.get("components") or () if isinstance(c, dict)
        }
        problems: list[Problem] = []
        for record in project.records:
            parameters = record.get("parameters")
            parameters = parameters if isinstance(parameters, dict) else {}
            for field in self.record_fields(record):
                # One its type cannot read is reported with its values.
                readable = field.container(parameters) is not None
                value = field.read(parameters) if field.component_type and readable else None
                if value and str(value) not in components:
                    problems.append(
                        Problem(
                            id=f"record.{record.get('id')}.{field.key}",
                            title=str(record.get("name") or record.get("id")),
                            message=f"{field.label} refers to {value!r}, which is no longer in the project",
                            severity="warning",
                            source="Records",
                            target=str(record.get("id") or "") or None,
                        )
                    )
        if problems != self._plugin_problems.get(_RECORD_PROBLEMS, []):
            self.set_problems(_RECORD_PROBLEMS, problems)

    def register_project_tree_provider(
        self,
        provider_id: str,
        provider: ProjectTreeProvider,
    ) -> None:
        """Register a provider of plugin-owned project-root nodes."""
        if provider_id in self._project_tree_providers:
            raise ValueError(f"A project tree provider is already registered for: {provider_id}")
        self._project_tree_providers[provider_id] = provider
        self._track_entry(
            self._project_tree_providers,
            provider_id,
            provider,
            self._remove_project_tree_provider,
        )
        if self._project is not None:
            self.notify_project_content_changed()

    def _remove_project_tree_provider(self, provider_id: str) -> None:
        """Unregister a project-tree provider and refresh the project tree."""
        removed = self._project_tree_providers.pop(provider_id, None)
        if removed is not None and self._project is not None and not self._releasing:
            self.notify_project_content_changed()

    def project_tree_nodes(
        self,
        project: ProjectDocument,
    ) -> tuple[ProjectTreeNodeContribution, ...]:
        nodes: list[ProjectTreeNodeContribution] = []
        for provider in self._project_tree_providers.values():
            nodes.extend(provider(project))
        return tuple(nodes)

    def remove_project_listener(
        self,
        listener: Callable[[ProjectDocument], None],
    ) -> None:
        """Unsubscribe a project replacement listener."""
        if listener in self._project_listeners:
            self._project_listeners.remove(listener)
        self._unbind_destroyed("project", listener)

    def remove_selection_listener(
        self,
        listener: Callable[[Any | None], None],
    ) -> None:
        """Unsubscribe a selection listener."""
        if listener in self._selection_listeners:
            self._selection_listeners.remove(listener)
        self._unbind_destroyed("selection", listener)


__all__ = ["StudioAPI"]
