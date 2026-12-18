"""An analysis that takes another's result runs after it, when that one is missing or stale."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import pytest

from setuav_studio.api import StudioAPI
from setuav_studio.project import ProjectDocument
from setuav_studio.solver import SolverConfig, SolverResult, SolverStatus
from setuav_studio.solver.base import AbstractSolver
from setuav_studio.solver.results import SummaryItem

RUNS: list[str] = []


class _Build(AbstractSolver):
    fail = False

    def run(self) -> SolverResult:
        RUNS.append("build")
        if _Build.fail:
            raise RuntimeError("no engine")
        assert self.project is not None
        span = float(self.project.data["parameters"]["span"])
        return SolverResult(
            solver_id="test.build",
            config=self.config,
            status=SolverStatus.COMPLETED,
            summary={"parts": SummaryItem(key="parts", value=span / 100)},
        )


class _Split(AbstractSolver):
    INPUTS: ClassVar[dict[str, str]] = {"parts": "test.build"}

    def run(self) -> SolverResult:
        RUNS.append("split")
        parts = float(self.inputs["parts"].summary["parts"].value)
        return SolverResult(
            solver_id="test.split",
            config=self.config,
            status=SolverStatus.COMPLETED,
            summary={"pieces": SummaryItem(key="pieces", value=parts * 2)},
        )


def _studio() -> tuple[StudioAPI, SolverConfig, SolverConfig]:
    RUNS.clear()
    _Build.fail = False
    api = StudioAPI()
    api.register_solver("test.build", _Build)
    api.register_solver("test.split", _Split)
    data = {"components": [], "parameters": {"span": 1200.0}}
    api._host.set_project(ProjectDocument(Path("chain.json"), "json", data))
    build = SolverConfig(solver_id="test.build", name="Build")
    split = SolverConfig(solver_id="test.split", name="Split", inputs={"parts": build.config_id})
    api.add_solver_config(build)
    api.add_solver_config(split)
    return api, build, split


def _run(api: StudioAPI, config: SolverConfig) -> list[tuple[str, str]]:
    steps: list[tuple[str, str]] = []
    api.run_analysis(
        config.config_id, on_step=lambda c, outcome, _d: steps.append((c.name, outcome))
    )
    for _ in range(20):
        if api.tasks.wait_for_done(5) and not api.tasks.active_tasks:
            break
    return steps


def _latest(api: StudioAPI, config: SolverConfig) -> SolverResult:
    assert api.project is not None
    return api.project.results_of_config(config.config_id)[-1]


def test_a_missing_input_runs_first() -> None:
    api, _build, split = _studio()

    assert _run(api, split) == [("Build", "completed"), ("Split", "completed")]

    assert RUNS == ["build", "split"]
    assert _latest(api, split).summary["pieces"].value == pytest.approx(24.0)


def test_a_current_input_is_not_run_again_and_a_stale_one_is() -> None:
    api, _build, split = _studio()
    _run(api, split)
    RUNS.clear()

    _run(api, split)
    assert RUNS == ["split"], "the build result is current"

    assert api.project is not None
    project = api.project
    api.edit_project("Span", lambda: project.data["parameters"].update(span=1500.0))
    RUNS.clear()
    _run(api, split)
    assert RUNS == ["build", "split"], "the project changed"
    assert _latest(api, split).summary["pieces"].value == pytest.approx(30.0)


def test_when_an_input_fails_the_rest_is_skipped() -> None:
    api, _build, split = _studio()
    _Build.fail = True

    assert _run(api, split) == [("Build", "failed"), ("Split", "skipped")]
    assert RUNS == ["build"]


@pytest.mark.parametrize(
    ("inputs", "message"),
    [({}, "needs its input 'parts'"), ({"parts": "nothing"}, "needs its input 'parts'")],
)
def test_an_analysis_without_its_input_cannot_run(inputs: dict[str, str], message: str) -> None:
    api, _build, _split = _studio()
    lone = SolverConfig(solver_id="test.split", name="Lone", inputs=inputs)
    api.add_solver_config(lone)

    with pytest.raises(ValueError, match=message):
        api.run_analysis(lone.config_id)


def test_an_input_of_another_solver_is_refused_and_a_config_keeps_its_inputs() -> None:
    api, _build, split = _studio()
    wrong = SolverConfig(solver_id="test.split", name="Wrong", inputs={"parts": split.config_id})
    api.add_solver_config(wrong)

    with pytest.raises(ValueError, match=r"takes a test\.build analysis"):
        api.run_analysis(wrong.config_id)
    stored: Any = api.get_solver_config(split.config_id)
    assert stored.inputs == split.inputs
    assert SolverConfig.from_dict(split.to_dict()).inputs == split.inputs


def test_a_solver_that_reads_less_stays_current_when_the_rest_changes() -> None:
    api, _build, split = _studio()

    class _SpanOnly(_Build):
        @classmethod
        def input_state(cls, project: Any) -> str:
            return str(project.data["parameters"]["span"])

    api._solver_runner.unregister_solver("test.build")
    api.register_solver("test.build", _SpanOnly)
    _run(api, split)
    assert api.project is not None
    project = api.project
    api.edit_project("Note", lambda: project.data.update(notes="unrelated"))
    RUNS.clear()

    _run(api, split)

    assert RUNS == ["split"], "the build read only the span"


def test_a_result_no_longer_usable_is_run_again() -> None:
    api, _build, split = _studio()
    usable = {"value": True}

    class _Files(_Build):
        @classmethod
        def result_usable(cls, result: SolverResult) -> bool:
            return usable["value"]

    api._solver_runner.unregister_solver("test.build")
    api.register_solver("test.build", _Files)
    _run(api, split)
    usable["value"] = False
    RUNS.clear()

    _run(api, split)

    assert RUNS == ["build", "split"], "its files are gone"


def test_skipped_step_reports_skipped_even_when_predecessor_fails_synchronously(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """K2: synchronous SKIPPED inside submit(after=...) must report 'skipped', not 'cancelled'."""
    api, _build, split = _studio()
    _Build.fail = True
    original_run_solver = api._solver_runner.run_solver

    def _delayed_run_solver(*args: Any, **kwargs: Any) -> Any:
        # Ensure step 1 has already failed before step 2 is submitted.
        if kwargs.get("after") is not None:
            api.tasks.wait_for_done(5)
        return original_run_solver(*args, **kwargs)

    monkeypatch.setattr(api._solver_runner, "run_solver", _delayed_run_solver)

    assert _run(api, split) == [("Build", "failed"), ("Split", "skipped")]


def test_active_tasks_does_not_leak_synchronously_skipped_or_finished_solver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """K3: SolverRunner._active_tasks must be empty after a synchronously ended task."""
    api, _build, split = _studio()
    _Build.fail = True
    original_run_solver = api._solver_runner.run_solver

    def _delayed_run_solver(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("after") is not None:
            api.tasks.wait_for_done(5)
        return original_run_solver(*args, **kwargs)

    monkeypatch.setattr(api._solver_runner, "run_solver", _delayed_run_solver)
    _run(api, split)

    assert api._solver_runner._active_tasks == {}
