"""A session runs operations on a Studio, with or without a user interface."""

from __future__ import annotations

import copy
import difflib
import time
from collections.abc import Callable, Collection, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.task.types import TaskCancelledError

from .errors import (
    CANCELLED,
    CONFLICT,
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
    from setuav_studio.task import TaskProgress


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
        #: Called with the name of what runs, an analysis for example, and how far it is.
        self.on_progress: Callable[[str, TaskProgress], None] | None = None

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

        current = self.api.project
        if current is not None and current.modified:
            raise OperationError(
                CONFLICT, f"{current.name} has unsaved changes; save it before opening another"
            )
        if not Path(path).expanduser().exists():
            raise OperationError(NOT_FOUND, f"No project at {path}")
        try:
            # Evaluated once upgraded, when it is set as the open project.
            project = open_project(Path(path), recompute=False)
        except ProjectOpenError as error:
            raise OperationError(INVALID_VALUE, str(error)) from error
        self.api._host.set_project(project)
        return project

    def wait_until(self, condition: Callable[[], bool], timeout: float | None = None) -> bool:
        """Wait until ``condition()`` holds; False when ``timeout`` seconds pass first.

        Headless it waits for the background work; inside Studio it keeps the
        window drawn and holds the user's input back meanwhile.
        """
        if self.api.has_ui:
            return self.api.ui.wait_until(condition, timeout)
        deadline = None if timeout is None else time.monotonic() + timeout
        while not condition():
            if deadline is not None and time.monotonic() >= deadline:
                return False
            self.api.tasks.wait_for_done(0.05)
            time.sleep(0.002)
        return True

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
        if not operation.undoable:
            return _translated(operation.run, self, checked)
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
        # An optional input given as None is not given.
        if key not in inputs or (field.optional and inputs[key] is None):
            if not field.optional:
                raise OperationError(INVALID_VALUE, f"{operation.id} needs {key!r}", input=key)
            # A copy: a mutable default is not shared between runs.
            checked[key] = copy.deepcopy(field.default)
            continue
        try:
            checked[key] = field.check(inputs[key])
        except ValueError as error:
            raise OperationError(INVALID_VALUE, str(error), input=key) from error
    return checked


def _translated(run: Any, session: Session, inputs: dict[str, Any]) -> Any:
    """Run ``run``; a cancelled task becomes an operation error. Other errors go on
    as they are: an operation raises OperationError for what it was asked wrong,
    with :func:`api_errors` around the API calls that document theirs."""
    try:
        return run(session, inputs)
    except TaskCancelledError as error:
        raise OperationError(CANCELLED, str(error) or "Cancelled") from error


__all__ = ["Session"]
