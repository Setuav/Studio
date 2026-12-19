"""Undoable edits of project data, and the stack that records them."""

from collections.abc import Callable
from copy import deepcopy
from typing import Any

from setuav_studio.project import ProjectDocument
from setuav_studio.signal import Signal

_ABSENT = object()


def compute_dict_diff(
    before: dict[str, Any],
    after: dict[str, Any],
    path: tuple[str, ...] = (),
) -> list[tuple[tuple[str, ...], Any, Any]]:
    """Compute granular field-level diffs between two nested dictionaries.

    Returns list of (path_tuple, old_value, new_value).
    """
    diffs: list[tuple[tuple[str, ...], Any, Any]] = []

    # Check keys present in before
    for k, v_before in before.items():
        if k not in after:
            diffs.append(((*path, k), deepcopy(v_before), _ABSENT))
        else:
            v_after = after[k]
            if v_before != v_after:
                if isinstance(v_before, dict) and isinstance(v_after, dict):
                    diffs.extend(compute_dict_diff(v_before, v_after, (*path, k)))
                else:
                    diffs.append(((*path, k), deepcopy(v_before), deepcopy(v_after)))

    # Check keys added in after
    for k, v_after in after.items():
        if k not in before:
            diffs.append(((*path, k), _ABSENT, deepcopy(v_after)))

    return diffs


def apply_diff(target: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    """Apply a single diff to a target dictionary along path."""
    curr: Any = target
    for key in path[:-1]:
        if not isinstance(curr, dict):
            return
        if key not in curr or not isinstance(curr[key], dict):
            curr[key] = {}
        curr = curr[key]

    if not isinstance(curr, dict) or not path:
        return

    last_key = path[-1]
    if value is _ABSENT:
        curr.pop(last_key, None)
    else:
        curr[last_key] = deepcopy(value) if isinstance(value, (dict, list)) else value


def restore(target: dict[str, Any], before: dict[str, Any]) -> None:
    """Put ``target`` back as ``before``, a copy taken earlier, in place: the dicts
    and lists in it stay the same objects, so what holds them sees the old data."""
    for key in [k for k in target if k not in before]:
        del target[key]
    for key, value in before.items():
        if key not in target or not _restore_in_place(target[key], value):
            target[key] = deepcopy(value)


def _restore_in_place(current: Any, value: Any) -> bool:
    """Put ``current`` back as ``value`` in place; False when it cannot be, being
    of another kind or a different plain value."""
    if isinstance(current, dict) and isinstance(value, dict):
        restore(current, value)
        return True
    if isinstance(current, list) and isinstance(value, list):
        del current[len(value) :]
        for index, item in enumerate(value):
            if index == len(current):
                current.append(deepcopy(item))
            elif not _restore_in_place(current[index], item):
                current[index] = deepcopy(item)
        return True
    return type(current) is type(value) and current == value


class UndoCommand:
    """One undoable step; ``redo`` applies it and runs once as it is pushed."""

    def __init__(self, text: str) -> None:
        self.text = text

    def undo(self) -> None:
        raise NotImplementedError

    def redo(self) -> None:
        raise NotImplementedError


class _MacroCommand(UndoCommand):
    """Steps grouped into one: undone last to first, redone first to last."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.children: list[UndoCommand] = []

    def undo(self) -> None:
        for child in reversed(self.children):
            child.undo()

    def redo(self) -> None:
        for child in self.children:
            child.redo()


class UndoStack:
    """The undoable steps taken, and the position of the clean, saved state.

    ``changed`` is emitted after every change to what can be undone or redone;
    ``clean_changed`` with the new state when the stack becomes clean or not.
    """

    def __init__(self) -> None:
        self._commands: list[UndoCommand] = []
        self._index = 0
        self._clean_index: int | None = 0
        self._macro: _MacroCommand | None = None
        self._macro_depth = 0
        self.changed = Signal()
        self.clean_changed = Signal()

    def push(self, command: UndoCommand) -> None:
        """Apply ``command`` and record it, dropping the steps that were undone."""
        command.redo()
        if self._macro is not None:
            self._macro.children.append(command)
            return
        self._record(command)

    def begin_macro(self, text: str) -> None:
        """Group the steps pushed until the matching :meth:`end_macro` into one."""
        if self._macro_depth == 0:
            self._macro = _MacroCommand(text)
        self._macro_depth += 1

    def end_macro(self) -> None:
        """Close the group :meth:`begin_macro` opened; a group without steps is dropped."""
        if self._macro_depth == 0:
            raise RuntimeError("end_macro() without begin_macro()")
        self._macro_depth -= 1
        if self._macro_depth > 0:
            return
        macro, self._macro = self._macro, None
        if macro is not None and macro.children:
            self._record(macro)

    def checkpoint(self) -> int:
        """A mark in the open group, for :meth:`rollback`."""
        if self._macro is None:
            raise RuntimeError("checkpoint() without an open macro")
        return len(self._macro.children)

    def rollback(self, mark: int) -> None:
        """Undo and forget the steps the open group took since ``mark``."""
        if self._macro is None:
            raise RuntimeError("rollback() without an open macro")
        taken = self._macro.children[mark:]
        del self._macro.children[mark:]
        for command in reversed(taken):
            command.undo()

    def undo(self) -> None:
        if not self.can_undo:
            return
        was_clean = self.is_clean
        self._index -= 1
        self._commands[self._index].undo()
        self._notify(was_clean)

    def redo(self) -> None:
        if not self.can_redo:
            return
        was_clean = self.is_clean
        self._commands[self._index].redo()
        self._index += 1
        self._notify(was_clean)

    def clear(self) -> None:
        """Forget every step; the empty stack is clean.

        Clearing while a group is open would leave its steps nowhere to go.
        """
        if self._macro is not None:
            raise RuntimeError("clear() while a macro is open")
        was_clean = self.is_clean
        self._commands.clear()
        self._index = 0
        self._clean_index = 0
        self._notify(was_clean)

    def set_clean(self) -> None:
        """Mark the current state as the saved one."""
        was_clean = self.is_clean
        self._clean_index = self._index
        self._notify(was_clean)

    @property
    def is_clean(self) -> bool:
        return self._clean_index == self._index

    @property
    def can_undo(self) -> bool:
        return self._macro is None and self._index > 0

    @property
    def can_redo(self) -> bool:
        return self._macro is None and self._index < len(self._commands)

    @property
    def undo_text(self) -> str:
        return self._commands[self._index - 1].text if self.can_undo else ""

    @property
    def redo_text(self) -> str:
        return self._commands[self._index].text if self.can_redo else ""

    @property
    def count(self) -> int:
        return len(self._commands)

    def _record(self, command: UndoCommand) -> None:
        was_clean = self.is_clean
        del self._commands[self._index :]
        if self._clean_index is not None and self._clean_index > self._index:
            self._clean_index = None
        self._commands.append(command)
        self._index += 1
        self._notify(was_clean)

    def _notify(self, was_clean: bool) -> None:
        if self.is_clean != was_clean:
            self.clean_changed.emit(self.is_clean)
        self.changed.emit()


class _ComponentEditCommand(UndoCommand):
    def __init__(
        self,
        component: dict[str, Any],
        diffs: list[tuple[tuple[str, ...], Any, Any]],
        description: str,
        changed: Callable[[], None],
        source: dict[str, Any] | None = None,
        *,
        project: ProjectDocument | None = None,
        before_id: str | None = None,
        after_id: str | None = None,
    ) -> None:
        super().__init__(description)
        self._component = component
        self._diffs = diffs
        self._changed = changed
        self._source = source
        self._project = project
        comp_id = str(component.get("id") or "")
        self._before_id = before_id if before_id is not None else comp_id
        self._after_id = after_id if after_id is not None else comp_id
        self._applied = False

    def undo(self) -> None:
        self._apply_diffs(forward=False)
        self._changed()

    def redo(self) -> None:
        if not self._applied:
            self._applied = True
            self._changed()
            return
        self._apply_diffs(forward=True)
        self._changed()

    def _resolve_live_component(self, forward: bool) -> dict[str, Any]:
        lookup_id = self._before_id if forward else self._after_id
        if self._project is not None and lookup_id:
            live = self._project.get_component(lookup_id)
            if live is not None:
                return live
        return self._component

    def _apply_diffs(self, forward: bool) -> None:
        items = self._diffs if forward else list(reversed(self._diffs))
        targets: list[dict[str, Any]] = [self._resolve_live_component(forward)]
        for extra in (self._component, self._source):
            if extra is not None and all(extra is not existing for existing in targets):
                targets.append(extra)
        for path, old_val, new_val in items:
            val = new_val if forward else old_val
            for target in targets:
                apply_diff(target, path, val)


class _ProjectEditCommand(UndoCommand):
    def __init__(
        self,
        project: ProjectDocument,
        diffs: list[tuple[tuple[str, ...], Any, Any]],
        description: str,
        changed: Callable[[], None],
    ) -> None:
        super().__init__(description)
        self._project = project
        self._diffs = diffs
        self._changed = changed
        self._applied = False

    def undo(self) -> None:
        self._apply_diffs(forward=False)
        self._changed()

    def redo(self) -> None:
        if not self._applied:
            self._applied = True
            self._changed()
            return
        self._apply_diffs(forward=True)
        self._changed()

    def _apply_diffs(self, forward: bool) -> None:
        items = self._diffs if forward else list(reversed(self._diffs))
        for path, old_val, new_val in items:
            val = new_val if forward else old_val
            apply_diff(self._project.data, path, val)
        if any(path[:1] == ("solver_results",) for path, _, _ in items):
            self._project.discard_cached_solver_results()


__all__ = [
    "UndoCommand",
    "UndoStack",
    "_ComponentEditCommand",
    "_ProjectEditCommand",
    "apply_diff",
    "compute_dict_diff",
]
