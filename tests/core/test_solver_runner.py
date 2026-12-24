"""Unit tests for solver execution, cancellation, and SolverRunner task lifecycle."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, ClassVar

import pytest

from setuav_studio.api import ParameterField, StudioAPI, StudioEvents
from setuav_studio.project import ProjectDocument
from setuav_studio.solver import (
    AbstractSolver,
    SolverConfig,
    SolverResult,
    SolverRunner,
    SolverStatus,
    execute_solver,
)
from setuav_studio.solver.results import SummaryItem
from setuav_studio.task.types import TaskCancelledError
from tests._common import get_qapp


@pytest.fixture(autouse=True)
def qapp() -> Any:
    return get_qapp()


class DummyCancellationToken:
    def __init__(self, cancelled: bool = False) -> None:
        self._cancelled = cancelled

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled

    def check_cancelled(self) -> None:
        if self._cancelled:
            raise TaskCancelledError("Cancelled")

    def report_progress(self, current: int, total: int, message: str = "") -> None:
        pass

    def cancel(self) -> None:
        self._cancelled = True


class SuccessSolver(AbstractSolver):
    def run(self) -> SolverResult:
        self.progress = 50.0
        return SolverResult(
            solver_id=self.config.solver_id,
            config=self.config,
            name=self.config.name,
            status=SolverStatus.COMPLETED,
            summary={
                "lift": SummaryItem(key="lift", value=120.0),
                "drag": SummaryItem(key="drag", value=15.0),
            },
        )


class CancelableSolver(AbstractSolver):
    def run(self) -> SolverResult:
        if self.token:
            self.token.check_cancelled()
        if self.is_cancel_requested:
            raise TaskCancelledError("Cancelled by solver flag")
        return SolverResult(
            solver_id=self.config.solver_id,
            config=self.config,
            name=self.config.name,
            status=SolverStatus.COMPLETED,
        )


class FailingSolver(AbstractSolver):
    def run(self) -> SolverResult:
        raise ValueError("Simulation diverged")


# ==============================================================================
# 1. execute_solver Worker Function Tests
# ==============================================================================


def test_execute_solver_success() -> None:
    config = SolverConfig(solver_id="org.test:aero", name="Aero Run")
    solver = SuccessSolver(config)
    token = DummyCancellationToken()

    result = execute_solver(solver, token)

    assert result.status == SolverStatus.COMPLETED
    assert solver.status == SolverStatus.COMPLETED
    assert result.summary["lift"].value == 120.0
    assert result.execution_time_ms > 0.0


class RangedSolver(SuccessSolver):
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(key="speed", default=5.0, min_value=1.0, max_value=10.0),
        ParameterField(key="method", field_type=str, default="vlm"),
    ]
    ran = False

    def run(self) -> SolverResult:
        RangedSolver.ran = True
        return super().run()


def test_execute_solver_rejects_parameters_outside_their_range() -> None:
    config = SolverConfig(
        solver_id="org.test:aero",
        name="Out Of Range",
        parameters={**RangedSolver.default_parameters(), "speed": 20.0},
    )
    solver = RangedSolver(config)

    with pytest.raises(ValueError, match="speed is at most 10, not 20"):
        execute_solver(solver, DummyCancellationToken())
    assert solver.status == SolverStatus.FAILED
    assert not RangedSolver.ran


def test_check_parameter_ranges_falls_back_to_default_for_missing_key() -> None:
    config = SolverConfig(solver_id="org.test:aero", name="Partial Config", parameters={})
    solver = RangedSolver(config)
    solver.check_parameter_ranges()


def test_execute_solver_cancellation() -> None:
    config = SolverConfig(solver_id="org.test:aero", name="Aero Cancel")
    solver = CancelableSolver(config)
    token = DummyCancellationToken(cancelled=True)

    with pytest.raises(TaskCancelledError):
        execute_solver(solver, token)

    assert solver.status == SolverStatus.CANCELLED


def test_execute_solver_failure() -> None:
    config = SolverConfig(solver_id="org.test:aero", name="Aero Failure")
    solver = FailingSolver(config)
    token = DummyCancellationToken()

    with pytest.raises(ValueError, match="Simulation diverged"):
        execute_solver(solver, token)

    assert solver.status == SolverStatus.FAILED
    assert solver.error_message == "Simulation diverged"


def test_a_result_that_cannot_be_saved_fails_its_solver_and_not_the_project() -> None:
    class Unsaveable(SuccessSolver):
        def run(self) -> SolverResult:
            result = super().run()
            result.warnings = [threading.Lock()]  # type: ignore[list-item]
            return result

    solver = Unsaveable(SolverConfig(solver_id="test.unsaveable", name="Unsaveable"))
    with pytest.raises(TypeError, match=r"cannot be saved with the project: .* lock "):
        execute_solver(solver, DummyCancellationToken())
    assert solver.status == SolverStatus.FAILED


# ==============================================================================
# 2. SolverRunner Registry & Execution Tests
# ==============================================================================


def test_solver_runner_registry() -> None:
    studio_api = StudioAPI()
    runner = SolverRunner(studio_api)

    runner.register_solver("org.test:success", SuccessSolver)
    assert runner.get_solver_class("org.test:success") is SuccessSolver
    assert runner.get_solver_class("org.test:missing") is None

    runner.unregister_solver("org.test:success")
    assert runner.get_solver_class("org.test:success") is None


def test_solver_runner_executes_and_adds_result_to_project() -> None:
    studio_api = StudioAPI()
    project = ProjectDocument(path=Path("runner.suav"), data={"components": []})
    studio_api._host.set_project(project)

    runner = SolverRunner(studio_api)
    config = SolverConfig(solver_id="org.test:aero", name="Async Run")
    project.add_solver_config(config)
    solver = SuccessSolver(config)
    # A configuration the project does not have: its result reaches the
    # callback but is not kept in the project.
    ad_hoc = SolverConfig(solver_id="org.test:aero", name="Script Run")

    completed_results: list[SolverResult] = []

    # Run solver asynchronously via task manager
    _ = runner.run_solver(
        solver,
        on_complete=completed_results.append,
    )
    _ = runner.run_solver(SuccessSolver(ad_hoc), on_complete=completed_results.append)

    # Wait for the task to finish on Qt thread pool
    assert studio_api.tasks.wait_for_done(5)
    get_qapp().processEvents()

    # Results were passed to the callback
    assert len(completed_results) == 2
    res = next(r for r in completed_results if r.config.config_id == config.config_id)
    assert res.status == SolverStatus.COMPLETED
    assert res.summary["lift"].value == 120.0

    # The analysis's result was added to the current project, the other not
    assert list(project.solver_results) == [res.id]


def test_solver_runner_reports_failure_through_on_error() -> None:
    studio_api = StudioAPI()
    project = ProjectDocument(path=Path("runner.suav"), data={"components": []})
    studio_api._host.set_project(project)

    runner = SolverRunner(studio_api)
    solver = FailingSolver(SolverConfig(solver_id="org.test:aero", name="Diverging Run"))
    completed: list[SolverResult] = []
    errors: list[Exception] = []

    runner.run_solver(solver, on_complete=completed.append, on_error=errors.append)
    assert studio_api.tasks.wait_for_done(5)
    get_qapp().processEvents()

    assert completed == []
    assert [str(err) for err in errors] == ["Simulation diverged"]
    assert project.solver_results == {}
    assert solver.status == SolverStatus.FAILED


def test_solver_runner_isolates_project_and_config_snapshots() -> None:
    studio_api = StudioAPI()
    project = ProjectDocument(
        path=Path("snapshot.suav"),
        data={
            "components": [{"id": "wing-1", "name": "Original Wing", "parameters": {"span": 1000}}]
        },
    )
    studio_api._host.set_project(project)

    started = threading.Event()
    proceed = threading.Event()
    observed: dict[str, Any] = {}

    class InspectingSolver(AbstractSolver):
        def run(self) -> SolverResult:
            started.set()
            assert proceed.wait(5.0)
            assert self.project is not None
            observed["project_is_live"] = self.project is project
            observed["read_only"] = self.project.read_only
            observed["span"] = self.project.data["components"][0]["parameters"]["span"]
            observed["speed"] = self.config.parameters["speed"]
            observed["has_api_attr"] = hasattr(self, "api")
            return SolverResult(
                solver_id=self.config.solver_id,
                config=self.config,
                name=self.config.name,
                status=SolverStatus.COMPLETED,
            )

    config = SolverConfig(solver_id="org.test:snap", name="Snap Run", parameters={"speed": 20.0})
    solver = InspectingSolver(config)
    completed: list[SolverResult] = []

    studio_api.run_solver(solver, on_complete=completed.append)
    assert started.wait(5.0)

    # Mutate live project and original config while worker is blocked.
    project.data["components"][0]["parameters"]["span"] = 9999
    project.data["components"].clear()
    config.parameters["speed"] = 999.0
    proceed.set()

    assert studio_api.tasks.wait_for_done(5)
    get_qapp().processEvents()

    assert len(completed) == 1
    assert observed == {
        "project_is_live": False,
        "read_only": True,
        "span": 1000,
        "speed": 20.0,
        "has_api_attr": False,
    }
    assert completed[0].config.parameters["speed"] == 20.0


def test_solver_runner_cancels_and_discards_result_when_project_switches() -> None:
    studio_api = StudioAPI()
    project_a = ProjectDocument(path=Path("a.suav"), data={"components": []})
    project_b = ProjectDocument(path=Path("b.suav"), data={"components": []})
    studio_api._host.set_project(project_a)

    started = threading.Event()
    proceed = threading.Event()

    class UncooperativeSolver(AbstractSolver):
        """Completes without checking cancellation to verify stale-project writeback guard."""

        def run(self) -> SolverResult:
            started.set()
            assert proceed.wait(5.0)
            return SolverResult(
                solver_id=self.config.solver_id,
                config=self.config,
                name=self.config.name,
                status=SolverStatus.COMPLETED,
            )

    completed: list[SolverResult] = []
    cancelled: list[bool] = []
    solver = UncooperativeSolver(SolverConfig(solver_id="org.test:a", name="Run A"))
    handle = studio_api.run_solver(
        solver,
        on_complete=completed.append,
        on_cancelled=lambda: cancelled.append(True),
    )
    assert started.wait(5.0)

    # Switch active project to B while solver for A is still running.
    studio_api._host.set_project(project_b)
    assert handle.is_cancelled
    assert solver.is_cancel_requested

    proceed.set()
    assert studio_api.tasks.wait_for_done(5)
    get_qapp().processEvents()

    assert completed == []
    assert cancelled == [True]
    assert project_a.solver_results == {}
    assert project_b.solver_results == {}
    assert project_b.modified is False


def test_solver_runner_cancels_active_solvers_on_project_closed() -> None:
    studio_api = StudioAPI()
    project = ProjectDocument(path=Path("close.suav"), data={"components": []})
    studio_api._host.set_project(project)

    started = threading.Event()
    proceed = threading.Event()

    class WaitingSolver(AbstractSolver):
        def run(self) -> SolverResult:
            started.set()
            while not proceed.wait(0.01):
                if self.is_cancel_requested:
                    raise TaskCancelledError("Stopped on project close")
            return SolverResult(
                solver_id=self.config.solver_id,
                config=self.config,
                name=self.config.name,
                status=SolverStatus.COMPLETED,
            )

    cancelled: list[bool] = []
    handle = studio_api.run_solver(
        WaitingSolver(SolverConfig(solver_id="org.test:close", name="Close Run")),
        on_cancelled=lambda: cancelled.append(True),
    )
    assert started.wait(5.0)

    studio_api.publish(StudioEvents.PROJECT_CLOSED, project)
    assert handle.is_cancelled

    assert studio_api.tasks.wait_for_done(5)
    get_qapp().processEvents()
    proceed.set()

    assert cancelled == [True]
    assert project.solver_results == {}


def test_abstract_solver_is_cancel_requested_reflects_token() -> None:
    solver = SuccessSolver(SolverConfig(solver_id="org.test:token", name="Token Check"))
    token = DummyCancellationToken()
    solver.token = token
    assert not solver.is_cancel_requested
    token.cancel()
    assert solver.is_cancel_requested
