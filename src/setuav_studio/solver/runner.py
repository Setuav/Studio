"""Asynchronous solver execution runner integrated with TaskManager and StudioAPI."""

from __future__ import annotations

import threading
import time
import weakref
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING, Any, NamedTuple

from setuav_studio.api.events import StudioEvents
from setuav_studio.project.document import ProjectDocument, project_json
from setuav_studio.task.types import (
    CancellationToken,
    TaskCancelledError,
    TaskPriority,
    TaskProgress,
)

from .base import AbstractSolver, SolverConfig, SolverStatus
from .results import SolverResult

if TYPE_CHECKING:
    from setuav_studio.api.api import StudioAPI


def _execute_with_inputs(
    solver: AbstractSolver,
    inputs: Callable[[], dict[str, SolverResult]] | None,
    fingerprint: str,
    token: CancellationToken,
) -> SolverResult:
    """Give ``solver`` its inputs, run it, and stamp the result with ``fingerprint``."""
    if inputs is not None:
        solver.inputs = inputs()
    result = execute_solver(solver, token)
    result.fingerprint = fingerprint
    return result


def execute_solver(solver: AbstractSolver, token: CancellationToken) -> SolverResult:
    """Run a solver synchronously and return its completed result.

    Cancellation raises ``TaskCancelledError`` and solver failures propagate, so the
    task manager reports them through its cancelled and error callbacks.
    """
    start_time = time.perf_counter()
    solver.status = SolverStatus.RUNNING
    solver.token = token
    token.report_progress(0, 100, f"Running {solver.config.name}...")

    try:
        token.check_cancelled()
        if solver.is_cancel_requested:
            raise TaskCancelledError(f"Solver {solver.config.name} cancelled.")
        solver.check_parameter_ranges()
        result = solver.run()
        _check_can_be_saved(result)
    except TaskCancelledError:
        solver.status = SolverStatus.CANCELLED
        raise
    except Exception as exc:
        solver.status = SolverStatus.FAILED
        solver.error_message = str(exc)
        raise

    result.execution_time_ms = (time.perf_counter() - start_time) * 1000.0
    solver.status = result.status
    token.report_progress(100, 100, f"Completed {solver.config.name}.")
    return result


def _check_can_be_saved(result: SolverResult) -> None:
    """Refuse a result a project file cannot hold: once in the project, it would keep
    the project from being saved.

    @throws TypeError It holds something other than text, numbers, lists and mappings.
    """
    try:
        project_json(result.to_dict())
    except (TypeError, ValueError) as exc:
        raise TypeError(f"Its result cannot be saved with the project: {exc}") from exc


class _ActiveTask(NamedTuple):
    """A running or waiting solver task."""

    project: weakref.ref[ProjectDocument] | None
    handle: Any
    config_id: str
    # The output it is for, with its name, or the analysis whose run it is part of.
    output_id: str | None
    output_name: str
    run_id: str | None


class SolverRunner:
    """Manages asynchronous solver execution, progress callbacks, and project document updates."""

    def __init__(self, api: StudioAPI) -> None:
        self._api_ref = weakref.ref(api)
        self._registry: dict[str, type[AbstractSolver]] = {}
        # By task id.
        self._active_tasks: dict[str, _ActiveTask] = {}
        self._active_tasks_lock = threading.Lock()
        runner_ref = weakref.ref(self)

        def _on_project_closed(project: Any) -> None:
            runner = runner_ref()
            if runner is not None and isinstance(project, ProjectDocument):
                runner.cancel_project_solvers(project)

        def _on_project_opened(project: Any) -> None:
            runner = runner_ref()
            if runner is not None:
                runner._cancel_other_project_solvers(project)

        api.subscribe(StudioEvents.PROJECT_CLOSED, _on_project_closed)
        api.subscribe(StudioEvents.PROJECT_OPENED, _on_project_opened)

    @property
    def _api(self) -> StudioAPI:
        api = self._api_ref()
        if api is None:
            raise RuntimeError("StudioAPI is no longer alive.")
        return api

    def register_solver(self, solver_id: str, solver_cls: type[AbstractSolver]) -> None:
        """Register a solver class by solver ID."""
        self._registry[solver_id] = solver_cls

    def unregister_solver(self, solver_id: str) -> None:
        """Unregister a solver class by solver ID."""
        self._registry.pop(solver_id, None)

    def get_solver_class(self, solver_id: str) -> type[AbstractSolver] | None:
        """Get registered solver class by ID."""
        return self._registry.get(solver_id)

    def solver_ids(self) -> tuple[str, ...]:
        """The registered solver IDs, sorted."""
        return tuple(sorted(self._registry))

    def cancel_project_solvers(self, project: ProjectDocument) -> int:
        """Cancel all active solver tasks bound to ``project``."""
        return self._cancel(lambda task: task.project is not None and task.project() is project)

    def cancel_run(self, config_id: str) -> int:
        """Cancel the run of the analysis ``config_id``, with the analyses run for it."""
        return self._cancel(lambda task: task.run_id == config_id)

    def cancel_output(self, output_id: str) -> int:
        """Cancel the solvers that run or wait to run for the output ``output_id``."""
        return self._cancel(lambda task: task.output_id == output_id)

    def _cancel_other_project_solvers(self, active_project: Any) -> int:
        """Cancel active project-bound solver tasks whose owner is no longer ``active_project``."""
        return self._cancel(
            lambda task: (
                task.project is not None
                and (task.project() is None or task.project() is not active_project)
            )
        )

    def _cancel(self, chosen: Callable[[_ActiveTask], bool]) -> int:
        """Cancel the active tasks that are ``chosen``; how many were."""
        with self._active_tasks_lock:
            ids = [task_id for task_id, task in self._active_tasks.items() if chosen(task)]
            tasks = [self._active_tasks.pop(task_id) for task_id in ids]
        return sum(1 for task in tasks if task.handle.cancel())

    def run_solver(
        self,
        solver: AbstractSolver,
        on_complete: Callable[[SolverResult], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
        priority: TaskPriority = TaskPriority.NORMAL,
        *,
        on_skipped: Callable[[], None] | None = None,
        on_progress: Callable[[TaskProgress], None] | None = None,
        after: Any = None,
        inputs: Callable[[], dict[str, SolverResult]] | None = None,
        fingerprint: str = "",
        keep: Callable[[SolverResult], None] | None = None,
        output_id: str | None = None,
        output_name: str = "",
        run_id: str | None = None,
    ) -> Any:
        """Submit a solver instance to run asynchronously on an isolated snapshot.

        With ``after`` it waits for that task; ``inputs`` gives the solver its input
        results when it starts, and ``fingerprint`` is stamped on its result.
        Its result goes to the project's analysis results, or to ``keep`` while
        the project it ran for is open: an output solver's, for the output
        ``output_id``, named ``output_name``. ``run_id`` names the analysis it runs for, itself or one that
        takes its result; see :meth:`cancel_run`.
        """
        api = self._api
        target_project = api.project
        source_project = solver.project if solver.project is not None else target_project
        if isinstance(source_project, ProjectDocument):
            solver.project = source_project.snapshot()
        elif source_project is not None:
            solver.project = source_project
        solver.config = SolverConfig.from_dict(solver.config.to_dict())

        had_target_project = target_project is not None
        target_project_ref = weakref.ref(target_project) if target_project is not None else None
        task_id_box: list[str] = []
        finished = False
        name = f"Solver: {solver.config.name}"

        def _release_tracking() -> None:
            nonlocal finished
            with self._active_tasks_lock:
                finished = True
                if task_id_box:
                    self._active_tasks.pop(task_id_box[0], None)

        def _on_finished(result: SolverResult) -> None:
            _release_tracking()
            current_api = self._api_ref()
            if current_api is None:
                return
            if had_target_project:
                owner = target_project_ref() if target_project_ref is not None else None
                if owner is None or current_api.project is not owner:
                    return
                (keep or current_api.add_solver_result)(result)
            if on_complete:
                on_complete(result)

        def _end(callback: Callable[..., None] | None, *args: Any) -> None:
            _release_tracking()
            if callback is not None:
                callback(*args)

        handle = api.tasks.submit(
            name=name,
            target=partial(_execute_with_inputs, solver, inputs, fingerprint),
            priority=priority,
            on_finished=_on_finished,
            on_error=partial(_end, on_error),
            on_cancelled=partial(_end, on_cancelled),
            on_skipped=partial(_end, on_skipped or on_cancelled),
            on_progress=on_progress,
            after=after,
        )
        with self._active_tasks_lock:
            task_id_box.append(handle.id)
            if not finished:
                self._active_tasks[handle.id] = _ActiveTask(
                    target_project_ref,
                    handle,
                    solver.config.config_id,
                    output_id,
                    output_name,
                    run_id,
                )
        return handle

    def running_configs(self) -> frozenset[str]:
        """The config ids of the analyses running or waiting to run."""
        with self._active_tasks_lock:
            return frozenset(
                task.config_id for task in self._active_tasks.values() if task.output_id is None
            )

    def running_outputs(self) -> dict[str, str]:
        """The names of the outputs a solver runs or waits to run for, by id."""
        with self._active_tasks_lock:
            return {
                task.output_id: task.output_name
                for task in self._active_tasks.values()
                if task.output_id is not None
            }
