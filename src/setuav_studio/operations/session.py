"""A session runs operations on a Studio, with or without a user interface."""

from __future__ import annotations

import difflib
from collections.abc import Collection, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.task.types import TaskCancelledError

from .errors import (
    CANCELLED,
    INVALID_VALUE,
    NO_PROJECT,
    NOT_FOUND,
    READ_ONLY,
    OperationError,
)
from .names import Names

if TYPE_CHECKING:
    from setuav_studio.api import OperationContribution, StudioAPI
    from setuav_studio.plugin import PluginLoadIssue, PluginManager
    from setuav_studio.project import ProjectDocument


class Session:
    """Runs operations on ``api``: one Studio, its plugins and its open project.

    A session made with :meth:`headless` has a Studio of its own; one made from
    a running Studio's api works on what its user sees, and its changes are
    undone with theirs.
    """

    def __init__(self, api: StudioAPI, manager: PluginManager | None = None) -> None:
        self.api = api
        self.manager = manager
        self.plugin_issues: list[PluginLoadIssue] = []

    @classmethod
    def headless(cls, plugins: Collection[str] | None = None) -> Session:
        """A session with a Studio of its own and no user interface.

        It loads the plugins Studio would, or only those ``plugins`` names; the
        ones that could not load are in :attr:`plugin_issues`.
        """
        from setuav_studio.api import StudioAPI
        from setuav_studio.plugin import PluginManager

        api = StudioAPI()
        manager = PluginManager(api)
        session = cls(api, manager)
        session.plugin_issues = manager.discover(only=plugins)
        return session

    @property
    def project(self) -> ProjectDocument | None:
        return self.api.project

    def open(self, path: str | Path) -> ProjectDocument:
        """Open the project at ``path``, upgraded and evaluated with the plugins."""
        from setuav_studio.project import ProjectOpenError, open_project

        if not Path(path).expanduser().exists():
            raise OperationError(NOT_FOUND, f"No project at {path}")
        try:
            project = open_project(Path(path), api=self.api)
        except ProjectOpenError as error:
            raise OperationError(INVALID_VALUE, str(error)) from error
        self.api._host.set_project(project)
        return project

    @property
    def names(self) -> Names:
        """The names of the open project's components, records and fields, as now.

        @throws OperationError ``no_project`` when none is open.
        """
        return Names(self.api)

    def require_project(self) -> ProjectDocument:
        """The open project.

        @throws OperationError ``no_project`` when none is open.
        """
        project = self.api.project
        if project is None:
            raise OperationError(NO_PROJECT, "No project is open")
        return project

    def run(self, operation_id: str, **inputs: Any) -> Any:
        """Run the operation ``operation_id`` with ``inputs`` and return its result.

        The inputs are checked against the operation's; a mutating operation is
        one undoable step, undone as a whole when it fails.

        @throws OperationError When the operation is unknown, an input is wrong,
            or the operation cannot do what it was asked.
        """
        operation = self.api.get_operation(operation_id)
        if operation is None:
            known = [op.id for op in self.api.operations()]
            raise OperationError(
                NOT_FOUND,
                f"No operation {operation_id!r}",
                closest=difflib.get_close_matches(operation_id, known),
            )
        checked = _checked_inputs(operation, inputs)
        if not operation.mutates:
            return _translated(operation.run, self, checked)
        project = self.require_project()
        if project.read_only:
            raise OperationError(READ_ONLY, f"{project.name} is open read-only")
        with self.api.transaction(operation.title):
            return _translated(operation.run, self, checked)

    @contextmanager
    def transaction(self, title: str) -> Generator[None, None, None]:
        """Make the operations run inside one undoable step, all or none: when the
        block raises, what they changed is undone."""
        with self.api.transaction(title):
            yield


def _checked_inputs(operation: OperationContribution, inputs: Mapping[str, Any]) -> dict[str, Any]:
    fields = {field.key: field for field in operation.inputs}
    unknown = sorted(set(inputs) - set(fields))
    if unknown:
        raise OperationError(
            INVALID_VALUE,
            f"{operation.id} takes no input {', '.join(map(repr, unknown))}",
            inputs=sorted(fields),
        )
    checked: dict[str, Any] = {}
    for key, field in fields.items():
        if key not in inputs:
            if not field.optional:
                raise OperationError(INVALID_VALUE, f"{operation.id} needs {key!r}", input=key)
            checked[key] = field.default
            continue
        try:
            checked[key] = field.check(inputs[key])
        except ValueError as error:
            raise OperationError(INVALID_VALUE, str(error), input=key) from error
    return checked


def _translated(run: Any, session: Session, inputs: dict[str, Any]) -> Any:
    """Run ``run``; the errors Studio's API documents become operation errors."""
    try:
        return run(session, inputs)
    except OperationError:
        raise
    except TaskCancelledError as error:
        raise OperationError(CANCELLED, str(error) or "Cancelled") from error
    except KeyError as error:
        message = error.args[0] if error.args else str(error)
        raise OperationError(NOT_FOUND, str(message)) from error
    except ValueError as error:
        raise OperationError(INVALID_VALUE, str(error)) from error


__all__ = ["Session"]
