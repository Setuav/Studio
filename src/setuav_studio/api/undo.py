"""Undoable edits of project data, and the stack that records them."""

from collections.abc import Callable
from copy import deepcopy
from typing import Any

from setuav_studio.project import ProjectDocument
from setuav_studio.signal import Signal
from setuav_studio.utilities.listeners import run_all

_ABSENT = object()


Path = tuple[str | int, ...]


class _KeyOrder(tuple[Any, ...]):
    """The keys of a dictionary in their order, for it to be put back in."""


def compute_dict_diff(
    before: dict[str, Any],
    after: dict[str, Any],
    path: Path = (),
) -> list[tuple[Path, Any, Any]]:
    """The changes from ``before`` to ``after``, value by value, as (path, old value,
    new value): a path steps through dictionaries by key and through lists by
    index when their items stay in place. The order of a dictionary's keys comes
    after its values when these do not give it, as a key put back goes to the end."""
    diffs: list[tuple[Path, Any, Any]] = []
    for key, old in before.items():
        if key not in after:
            diffs.append(((*path, key), deepcopy(old), _ABSENT))
        else:
            diffs.extend(_value_diff(old, after[key], (*path, key)))
    for key, new in after.items():
        if key not in before:
            diffs.append(((*path, key), _ABSENT, deepcopy(new)))
    if diffs and list(after)[: len(before)] != list(before):
        diffs.append((path, _KeyOrder(before), _KeyOrder(after)))
    return diffs


def _value_diff(old: Any, new: Any, path: Path) -> list[tuple[Path, Any, Any]]:
    if old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        return compute_dict_diff(old, new, path)
    if isinstance(old, list) and isinstance(new, list) and _in_place(old, new):
        diffs: list[tuple[Path, Any, Any]] = []
        for index, (old_item, new_item) in enumerate(zip(old, new, strict=True)):
            diffs.extend(_value_diff(old_item, new_item, (*path, index)))
        return diffs
    return [(path, deepcopy(old), deepcopy(new))]


def _item_id(item: Any) -> Any:
    return item.get("id") if isinstance(item, dict) else None


def _in_place(old: list[Any], new: list[Any]) -> bool:
    """Whether the items of ``new`` are those of ``old`` at the same places: as many,
    with the same ids, where they have them."""
    return len(old) == len(new) and all(
        _item_id(a) == _item_id(b) for a, b in zip(old, new, strict=True)
    )


def apply_diff(target: dict[str, Any], path: Path, value: Any) -> None:
    """Put ``value`` at ``path`` in ``target``; remove what is there when ``value`` is the
    absent marker, and order its keys when it is their order. Nothing is put in what is
    no longer in ``target``."""
    ordered = isinstance(value, _KeyOrder)
    if not path and not ordered:
        return
    node: Any = target
    for step in path if ordered else path[:-1]:
        if isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            node = node[step]
        else:
            node = node.get(step) if isinstance(node, dict) else None
    if ordered:
        if isinstance(node, dict):
            for key in [*value, *(key for key in node if key not in value)]:
                if key in node:
                    node[key] = node.pop(key)
        return
    last = path[-1]
    new = deepcopy(value) if isinstance(value, (dict, list)) else value
    if isinstance(node, dict):
        if value is _ABSENT:
            node.pop(last, None)
        else:
            node[last] = new
    elif isinstance(node, list) and isinstance(last, int) and 0 <= last < len(node):
        node[last] = new


def changes_as_json(before: dict[str, Any], after: dict[str, Any]) -> list[list[Any]]:
    """The changes from ``before`` to ``after`` for :func:`apply_json_changes`, also in
    another process: each a path and the new value, none for what is removed, or a
    path, None and the order of the keys there."""
    changes: list[list[Any]] = []
    for path, _, new in compute_dict_diff(before, after):
        if isinstance(new, _KeyOrder):
            changes.append([list(path), None, list(new)])
        else:
            changes.append([list(path)] if new is _ABSENT else [list(path), new])
    return changes


def apply_json_changes(target: dict[str, Any], changes: list[list[Any]]) -> None:
    """Make in ``target`` the changes :func:`changes_as_json` gave."""
    for path, *new in changes:
        value = _KeyOrder(new[1]) if len(new) == 2 else new[0] if new else _ABSENT
        apply_diff(target, tuple(path), value)


def restore(target: dict[str, Any], before: dict[str, Any]) -> None:
    """Put ``target`` back as ``before``, a copy taken earlier, in place and in its
    order: the dicts and lists in it stay the same objects, so what holds them sees
    the old data."""
    for key in [k for k in target if k not in before]:
        del target[key]
    for key, value in before.items():
        if key not in target or not _restore_in_place(target[key], value):
            target[key] = deepcopy(value)
    if list(target) != list(before):
        for key in before:
            target[key] = target.pop(key)


def _restore_in_place(current: Any, value: Any) -> bool:
    """Put ``current`` back as ``value`` in place; False when it cannot be, being
    of another kind or a different plain value. An item of a list with an id goes
    back as the item that has the id now."""
    if isinstance(current, dict) and isinstance(value, dict):
        restore(current, value)
        return True
    if isinstance(current, list) and isinstance(value, list):
        by_id = {_item_id(item): item for item in current if _item_id(item) is not None}
        restored: list[Any] = []
        for index, item in enumerate(value):
            key = _item_id(item)
            if key is not None:
                mate = by_id.pop(key, None)
            elif index < len(current) and _item_id(current[index]) is None:
                mate = current[index]
            else:
                mate = None
            restored.append(
                mate if mate is not None and _restore_in_place(mate, item) else deepcopy(item)
            )
        current[:] = restored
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
        run_all([child.undo for child in reversed(self.children)])

    def redo(self) -> None:
        run_all([child.redo for child in self.children])


class UndoStack:
    """The undoable steps taken, and the position of the clean, saved state.

    ``changed`` is emitted after every change to what can be undone or redone;
    ``clean_changed`` with the new state when the stack becomes clean or not.
    A command raises when a listener of its change does, with the change made: the
    stack keeps the step, and the error goes on.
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
        try:
            command.redo()
        finally:
            if self._macro is not None:
                self._macro.children.append(command)
            else:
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
        run_all([command.undo for command in reversed(taken)])

    def undo(self) -> None:
        if not self.can_undo:
            return
        was_clean = self.is_clean
        self._index -= 1
        try:
            self._commands[self._index].undo()
        finally:
            self._notify(was_clean)

    def redo(self) -> None:
        if not self.can_redo:
            return
        was_clean = self.is_clean
        try:
            self._commands[self._index].redo()
        finally:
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


class _ProjectEditCommand(UndoCommand):
    def __init__(
        self,
        project: ProjectDocument,
        diffs: list[tuple[Path, Any, Any]],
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
        for path, old_val, new_val in self._diffs:
            val = new_val if forward else old_val
            apply_diff(self._project.data, path, val)
        if any(path[:1] == ("solver_results",) for path, _, _ in self._diffs):
            self._project.discard_cached_solver_results()


__all__ = [
    "UndoCommand",
    "UndoStack",
    "_ProjectEditCommand",
    "apply_diff",
    "apply_json_changes",
    "changes_as_json",
    "compute_dict_diff",
]
