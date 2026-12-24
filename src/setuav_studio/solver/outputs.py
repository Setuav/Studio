"""Running output solvers: each run adds its result to an output.

See :mod:`setuav_studio.project.outputs` for what an output is.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from copy import deepcopy
from functools import partial
from typing import TYPE_CHECKING, Any

from setuav_studio.project.outputs import outputs_of, result_dicts

from .base import AbstractSolver, SolverConfig
from .results import SolverResult

if TYPE_CHECKING:
    from pathlib import Path

    from setuav_studio.api.editing import EditingAPI
    from setuav_studio.api.solvers import SolversAPI
    from setuav_studio.project.document import ProjectDocument
    from setuav_studio.task import TaskProgress


def find_output(project: ProjectDocument, output_id: str) -> dict[str, Any] | None:
    """The output ``output_id`` of ``project``, as stored."""
    return outputs_of(project.data).get(output_id)


def unique_output_name(project: ProjectDocument, name: str, running: Iterable[str] = ()) -> str:
    """``name``, numbered when another output has it, or one of the names ``running``
    of those not made yet: "3D Print 2"."""
    taken = {str(o.get("name")) for o in outputs_of(project.data).values()} | set(running)
    candidate, number = name, 2
    while candidate in taken:
        candidate = f"{name} {number}"
        number += 1
    return candidate


def solvers_taking(
    api: SolversAPI, results: list[dict[str, Any]], solver_ids: set[str]
) -> set[str]:
    """``solver_ids`` and the solvers of ``results`` that take theirs, directly or not."""
    found = set(solver_ids)
    changed = True
    while changed:
        changed = False
        for result in results:
            solver_id = str(result.get("solver_id"))
            cls = api.get_solver_class(solver_id)
            takes = set(cls.INPUTS.values()) if cls is not None else set()
            if solver_id not in found and takes & found:
                found.add(solver_id)
                changed = True
    return found


class _OutputRun:
    """The plan of one run of output solvers, and what it keeps as they end."""

    def __init__(
        self,
        api: EditingAPI,
        steps: Sequence[str],
        output_id: str | None,
        branch: bool,
        name: str,
    ) -> None:
        project = api.project
        if project is None:
            raise RuntimeError("No project is open.")
        if not steps:
            raise ValueError("No step to run")
        self._api = api
        self._project = project
        self.steps = list(steps)
        self.classes = {s: self._output_solver(s) for s in steps}
        existing = find_output(project, output_id) if output_id is not None else None
        if output_id is not None and existing is None:
            raise ValueError(f"No output {output_id!r}")
        held = result_dicts(existing) if existing is not None else []
        # The results the run keeps of the output: those before the steps.
        dropped = solvers_taking(api, held, set(steps))
        needed = self._upstream(steps) if branch else None
        self.kept = [
            r
            for r in held
            if r.get("solver_id") not in dropped
            and (needed is None or r.get("solver_id") in needed)
        ]
        # Detached copies of the kept results, read by the steps' threads.
        self.available = {str(r.get("solver_id")): deepcopy(r) for r in self.kept}
        self._check_inputs()
        self.new_output = output_id is None or branch
        self.output_id = _new_id() if self.new_output or output_id is None else output_id
        if existing is not None and not branch:
            self.name = str(existing.get("name"))
        else:
            # Of two that run at the same time, the one started first has the name.
            self.name = unique_output_name(
                project,
                name.strip() or self.classes[steps[0]].LABEL or steps[0],
                api._solver_runner.running_outputs().values(),
            )
        self._started = False

    def _output_solver(self, solver_id: str) -> type[AbstractSolver]:
        cls = self._api.get_solver_class(solver_id)
        if cls is None:
            raise ValueError(f"Unknown solver: {solver_id}")
        if cls.KIND != "output":
            raise ValueError(f"{solver_id} is not an output solver")
        return cls

    def _label(self, solver_id: str) -> str:
        cls = self._api.get_solver_class(solver_id)
        return (cls.LABEL if cls is not None else "") or solver_id

    def _upstream(self, solver_ids: Sequence[str]) -> set[str]:
        """The solvers whose results ``solver_ids`` take, directly or not."""
        found: set[str] = set()
        pending = [i for s in solver_ids for i in self.classes[s].INPUTS.values()]
        while pending:
            solver_id = pending.pop()
            if solver_id not in found:
                found.add(solver_id)
                cls = self._api.get_solver_class(solver_id)
                pending.extend(cls.INPUTS.values() if cls is not None else ())
        return found

    def _check_inputs(self) -> None:
        made: set[str] = set(self.available)
        for solver_id in self.steps:
            for input_solver in self.classes[solver_id].INPUTS.values():
                if input_solver not in made:
                    raise ValueError(
                        f"{self._label(solver_id)} needs {self._label(input_solver)} first"
                    )
            made.add(solver_id)

    def keep(self, result: SolverResult) -> None:
        """Keep ``result``, made in its folder, and its files in the output."""
        project = self._project
        project.output_files.keep(result)
        if not isinstance(project.data.get("outputs"), dict):
            project.data["outputs"] = {}
        if not self._started:
            self._started = True
            if self.new_output:
                name = unique_output_name(project, self.name)
                project.data["outputs"][self.output_id] = {"name": name, "results": []}
            target = find_output(project, self.output_id)
            if target is not None:
                target["results"] = deepcopy(self.kept)
        target = find_output(project, self.output_id)
        if target is not None:
            target.setdefault("results", []).append(result.to_dict())
        self._api._results_changed_outside_undo()


def run_output(
    api: EditingAPI,
    steps: Sequence[str],
    *,
    output_id: str | None = None,
    branch: bool = False,
    name: str = "",
    on_step: Callable[[str, str, Any], None] | None = None,
    on_progress: Callable[[str, TaskProgress], None] | None = None,
) -> str:
    """Run the output solvers ``steps`` in order; see ``StudioAPI.run_output``."""
    run = _OutputRun(api, steps, output_id, branch, name)
    files = run._project.output_files
    # The tasks and folders of the run's steps, by solver id.
    handles: dict[str, Any] = {}
    folders: dict[str, Path] = {}
    previous = None
    for solver_id in run.steps:
        cls = run.classes[solver_id]
        result_id, folder = files.new_folder()
        folders[solver_id] = folder
        solver = cls(SolverConfig(solver_id=solver_id, name=cls.LABEL or solver_id))
        solver.directory = folder

        def give_inputs(
            solver: AbstractSolver = solver, cls: type[AbstractSolver] = cls
        ) -> dict[str, SolverResult]:
            # On the step's thread, once the steps before it ended.
            inputs: dict[str, SolverResult] = {}
            for input_name, input_solver in cls.INPUTS.items():
                if input_solver in handles:
                    made = handles[input_solver].result
                    inputs[input_name] = SolverResult.from_dict(made.to_dict())
                    solver.input_directories[input_name] = folders[input_solver]
                else:
                    stored = run.available[input_solver]
                    inputs[input_name] = SolverResult.from_dict(stored)
                    solver.input_directories[input_name] = files.folder(str(stored["id"]))
            return inputs

        def keep(result: SolverResult, result_id: str = result_id) -> None:
            result.id = result_id
            run.keep(result)

        previous = api._solver_runner.run_solver(
            solver,
            on_complete=_reporter(on_step, solver_id, "completed"),
            on_error=_reporter(on_step, solver_id, "failed"),
            on_cancelled=_reporter(on_step, solver_id, "cancelled"),
            on_skipped=_reporter(on_step, solver_id, "skipped"),
            on_progress=partial(on_progress, solver_id) if on_progress is not None else None,
            after=previous,
            inputs=give_inputs,
            keep=keep,
            output_id=run.output_id,
            output_name=run.name,
        )
        handles[solver_id] = previous
    return run.output_id


def _new_id() -> str:
    from uuid import uuid4

    return str(uuid4())


def _reporter(
    on_step: Callable[[str, str, Any], None] | None, solver_id: str, outcome: str
) -> Callable[..., None]:
    def report(*args: Any) -> None:
        if on_step is not None:
            on_step(solver_id, outcome, args[0] if args else None)

    return report
