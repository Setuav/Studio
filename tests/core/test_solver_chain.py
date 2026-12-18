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


def test_three_step_chain_uses_fresh_middle_result_without_checking_its_inputs() -> None:
    """Ö8-1 / Decision 3: in A -> B -> C, if B is fresh, C runs using B and A is untouched."""
    usable_checks: list[str] = []

    class _A(AbstractSolver):
        @classmethod
        def result_usable(cls, result: SolverResult) -> bool:
            usable_checks.append("a")
            return False

        def run(self) -> SolverResult:
            RUNS.append("a")
            return SolverResult(
                solver_id="test.a",
                config=self.config,
                status=SolverStatus.COMPLETED,
                summary={"v": SummaryItem(key="v", value=1)},
            )

    class _B(AbstractSolver):
        INPUTS: ClassVar[dict[str, str]] = {"a": "test.a"}

        def run(self) -> SolverResult:
            RUNS.append("b")
            return SolverResult(
                solver_id="test.b",
                config=self.config,
                status=SolverStatus.COMPLETED,
                summary={"v": SummaryItem(key="v", value=2)},
            )

    class _C(AbstractSolver):
        INPUTS: ClassVar[dict[str, str]] = {"b": "test.b"}

        def run(self) -> SolverResult:
            RUNS.append("c")
            return SolverResult(
                solver_id="test.c",
                config=self.config,
                status=SolverStatus.COMPLETED,
                summary={
                    "v": SummaryItem(key="v", value=float(self.inputs["b"].summary["v"].value) + 1)
                },
            )

    RUNS.clear()
    api = StudioAPI()
    api.register_solver("test.a", _A)
    api.register_solver("test.b", _B)
    api.register_solver("test.c", _C)
    api._host.set_project(ProjectDocument(Path("three.json"), "json", {"components": []}))
    a = SolverConfig(solver_id="test.a", name="A")
    b = SolverConfig(solver_id="test.b", name="B", inputs={"a": a.config_id})
    c = SolverConfig(solver_id="test.c", name="C", inputs={"b": b.config_id})
    api.add_solver_config(a)
    api.add_solver_config(b)
    api.add_solver_config(c)

    # Run all three initially while A's result is still usable via subclass override.
    class _AReady(_A):
        @classmethod
        def result_usable(cls, result: SolverResult) -> bool:
            return True

    api._solver_runner.unregister_solver("test.a")
    api.register_solver("test.a", _AReady)
    assert _run(api, c) == [("A", "completed"), ("B", "completed"), ("C", "completed")]

    # Now delete A's result and restore _A whose result_usable records calls and returns False.
    assert api.project is not None
    for res in api.project.results_of_config(a.config_id):
        api.remove_solver_result(res.id)
    api._solver_runner.unregister_solver("test.a")
    api.register_solver("test.a", _A)
    RUNS.clear()
    usable_checks.clear()

    assert _run(api, c) == [("C", "completed")]
    assert RUNS == ["c"]
    assert usable_checks == []
    assert _latest(api, c).summary["v"].value == pytest.approx(3)


def test_unregistered_or_unmet_step_prevents_any_step_from_starting() -> None:
    """Ö8-2: validate all stale steps before submitting any task."""
    api, _build, split = _studio()
    api._solver_runner.unregister_solver("test.split")

    with pytest.raises(ValueError, match=r"No registered solver found for 'test\.split'"):
        api.run_analysis(split.config_id)
    assert api.tasks.wait_for_done(5)
    assert RUNS == []

    class _BlockedBuild(_Build):
        @classmethod
        def unmet_requirement(cls, project: Any) -> str | None:
            return "Add a wing first."

    api.register_solver("test.split", _Split)
    api._solver_runner.unregister_solver("test.build")
    api.register_solver("test.build", _BlockedBuild)

    with pytest.raises(ValueError, match="Add a wing first"):
        api.run_analysis(split.config_id)
    assert api.tasks.wait_for_done(5)
    assert RUNS == []


def test_run_chain_evaluates_fresh_result_once_and_clones_input_results() -> None:
    """Ö8-4: fresh_result is evaluated once per input and inputs are cloned before worker runs."""
    api, build, split = _studio()
    _run(api, split)

    calls = 0
    seen_same_object: list[bool] = []
    cached = _latest(api, build)

    class _CountingBuild(_Build):
        @classmethod
        def result_usable(cls, result: SolverResult) -> bool:
            nonlocal calls
            calls += 1
            return True

    class _CheckingSplit(_Split):
        def run(self) -> SolverResult:
            seen_same_object.append(self.inputs["parts"] is cached)
            return super().run()

    api._solver_runner.unregister_solver("test.build")
    api.register_solver("test.build", _CountingBuild)
    api._solver_runner.unregister_solver("test.split")
    api.register_solver("test.split", _CheckingSplit)

    _run(api, split)

    assert calls == 1
    assert seen_same_object == [False]


def test_chain_fingerprint_avoids_pipe_delimiter_collisions() -> None:
    import hashlib
    import json

    api = StudioAPI()

    class _DelimA(AbstractSolver):
        INPUTS: ClassVar[dict[str, str]] = {}

        @classmethod
        def input_state(cls, project: Any) -> str:
            return str(project.data.get("a", ""))

        def run(self) -> SolverResult:
            raise AssertionError("not run")

    api.register_solver("test.da", _DelimA)
    api._host.set_project(ProjectDocument(Path("p.json"), "json", data={"a": "x|y"}))
    cfg = SolverConfig(solver_id="test.da", name="A")
    api.add_solver_config(cfg)
    a_id = cfg.config_id

    from setuav_studio.solver.chain import Chain

    expected_parts = ["x|y", json.dumps(cfg.to_dict(), sort_keys=True, default=str)]
    assert (
        Chain(api, a_id).fingerprint(a_id)
        == hashlib.sha256(json.dumps(expected_parts).encode()).hexdigest()
    )


def test_the_running_analyses_are_known_until_they_end() -> None:
    import threading

    api, build, split = _studio()
    gate = threading.Event()

    class _Slow(_Build):
        def run(self) -> SolverResult:
            gate.wait(5)
            return super().run()

    api._solver_runner.unregister_solver("test.build")
    api.register_solver("test.build", _Slow)

    api.run_analysis(split.config_id)
    assert api.running_analyses() == {build.config_id, split.config_id}, "running and waiting"
    gate.set()
    _run(api, split)
    assert api.running_analyses() == frozenset()
