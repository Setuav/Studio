"""The operations of plugins as functions of a project."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .items import Item
from .project import Project

if TYPE_CHECKING:
    from setuav_studio.api import OperationContribution


class Command:
    """An operation, run on a project: ``print3d.link_masses(talon)``, with its inputs by
    name. A component or record is given as the project's own."""

    def __init__(self, operation: OperationContribution) -> None:
        self._id = operation.id
        self._inputs = ", ".join(["project", *(field.key for field in operation.inputs)])
        self.__doc__ = f"{operation.id}({self._inputs})\n\n{operation.description}"

    def __call__(self, project: Project, **inputs: Any) -> Any:
        if not isinstance(project, Project):
            raise TypeError(f"{self._id} takes a project first, not {project!r}")
        given = {
            key: value._name if isinstance(value, Item) else value for key, value in inputs.items()
        }
        return project.session.run(self._id, **given)

    def __repr__(self) -> str:
        return f"{self._id}({self._inputs})"


class Commands:
    """The operations of a group, by name."""

    def __init__(self, group: str, commands: Mapping[str, Command]) -> None:
        self._group = group
        self._commands = commands

    @staticmethod
    def of(group: str) -> Commands:
        """The operations of the plugins' ``group``.

        @throws AttributeError No plugin has it; a script does what Studio's own do by
            the project itself.
        """
        found = _groups().get(group)
        if found is None:
            raise AttributeError(f"{group!r} is not one of {', '.join(sorted(_groups()))}")
        return found

    def __getattr__(self, name: str) -> Command:
        if name.startswith("_") or name not in self._commands:
            raise AttributeError(f"{self._group} has no {name!r}; it has {', '.join(dir(self))}")
        return self._commands[name]

    def __dir__(self) -> list[str]:
        return sorted(self._commands)

    def __repr__(self) -> str:
        return "\n".join(repr(self._commands[name]) for name in dir(self))


@functools.cache
def _groups() -> dict[str, Commands]:
    from setuav_studio.api.operations import STUDIO_OPERATION_GROUPS
    from setuav_studio.operations import Session

    found: dict[str, dict[str, Command]] = {}
    for operation in Session.headless().api.operations():
        group, _, verb = operation.id.partition(".")
        if group not in STUDIO_OPERATION_GROUPS:
            found.setdefault(group, {})[verb] = Command(operation)
    return {group: Commands(group, commands) for group, commands in found.items()}


__all__ = ["Command", "Commands"]
