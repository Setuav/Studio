"""What solvers gave the project: results of analyses, and outputs with their files."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from .editing import EditingAPI
from .errors import NameTakenError

if TYPE_CHECKING:
    from pathlib import Path

    from setuav_studio.solver.results import SolverResult
    from setuav_studio.task import TaskProgress


class ResultsAPI(EditingAPI):
    """The results of analyses, and the outputs."""

    def get_solver_results(self) -> dict[str, SolverResult]:
        """Return the dictionary of solver results in the current project."""
        if self._project is None:
            return {}
        return self._project.solver_results

    def get_solver_result(self, result_id: str) -> SolverResult | None:
        """Retrieve a solver result by ID: one of the project's analyses or scripts,
        else of its outputs."""
        if self._project is None:
            return None
        result = self._project.get_solver_result(result_id)
        if result is not None:
            return result
        for output in self.outputs().values():
            for stored in output.get("results") or ():
                if isinstance(stored, dict) and stored.get("id") == result_id:
                    from setuav_studio.solver.results import SolverResult

                    return SolverResult.from_dict(stored)
        return None

    def add_solver_result(self, result: SolverResult) -> None:
        """Add or update a result of one of the current project's analyses.

        A result of an analysis the project does not have, from a script that
        ran a configuration of its own for example, is not kept.
        """
        if (
            self._project is None
            or self._project.get_solver_config(result.config.config_id) is None
        ):
            return
        self._project.add_solver_result(result)
        self._results_changed_outside_undo()

    def remove_solver_result(self, result_id: str) -> bool:
        """Remove a solver result by ID from the current project."""
        if self._project is None:
            return False
        removed = self._project.remove_solver_result(result_id)
        if removed:
            self._dirty_outside_undo = True
            self._sync_modified_state()
            self._notify_project_content_changed()
        return removed

    def run_output(
        self,
        steps: Sequence[str],
        *,
        output_id: str | None = None,
        branch: bool = False,
        name: str = "",
        on_step: Callable[[str, str, Any], None] | None = None,
        on_progress: Callable[[str, TaskProgress], None] | None = None,
    ) -> str:
        """Run the output solvers ``steps`` in the background, each after the one
        before, and return the id of the output their results go to.

        Without ``output_id`` the results make a new output, named ``name`` or
        the first step's ``LABEL``, numbered when taken. With it they go to that
        output: in place of its results of the steps and of those that take
        theirs; with ``branch`` to a new output that shares with it the results
        the steps take. A step takes its ``INPUTS`` from the steps before it,
        else from the output. The output shows once the first step ends.

        ``on_step(solver_id, outcome, detail)`` reports each step as it ends, and
        ``on_progress(solver_id, progress)`` how far the running one is, as
        :meth:`run_analysis` does.

        @throws ValueError A step is no output solver, or takes a result neither
            the output nor a step before it gives.
        @throws KeyError The project has no output ``output_id``.
        """
        from setuav_studio.solver.outputs import run_output

        if output_id is not None and output_id not in self.outputs():
            raise KeyError(f"No output {output_id!r} in the project")
        return run_output(
            self,
            steps,
            output_id=output_id,
            branch=branch,
            name=name,
            on_step=on_step,
            on_progress=on_progress,
        )

    def cancel_output(self, output_id: str) -> bool:
        """Cancel the solvers that run or wait to run for the output ``output_id``;
        False when none does. It keeps the results they made before."""
        return self._solver_runner.cancel_output(output_id) > 0

    def running_outputs(self) -> frozenset[str]:
        """The ids of the outputs a solver runs or waits to run for."""
        return frozenset(self._solver_runner.running_outputs())

    def outputs(self) -> dict[str, dict[str, Any]]:
        """The project's outputs by id, in the order they were made, as stored:
        ``{"name", "results"}``, its results' dicts in the order they were made.

        An output is what output solvers made, files included; see
        :meth:`run_output`.
        """
        from setuav_studio.project.outputs import outputs_of

        return outputs_of(self._project.data) if self._project is not None else {}

    def output_results(self, output_id: str) -> list[SolverResult]:
        """The results of the output ``output_id``, in the order they were made.

        @throws KeyError The project has no such output.
        """
        from setuav_studio.project.outputs import result_dicts
        from setuav_studio.solver.results import SolverResult

        output = self.outputs().get(output_id)
        if output is None:
            raise KeyError(f"No output {output_id!r} in the project")
        return [SolverResult.from_dict(r) for r in result_dicts(output)]

    def rename_output(self, output_id: str, name: str) -> None:
        """Name the output ``output_id`` ``name`` as one undoable edit.

        @throws KeyError The project has no such output.
        @throws ValueError The name is empty.
        @throws NameTakenError Another output has the name.
        """
        project = self._require_project()
        outputs = self.outputs()
        output = outputs.get(output_id)
        if output is None:
            raise KeyError(f"No output {output_id!r} in the project")
        clean = name.strip()
        if not clean:
            raise ValueError("An output's name cannot be empty")
        if clean == output.get("name"):
            return
        if any(o.get("name") == clean for o in outputs.values()):
            raise NameTakenError(f"Another output is named {clean!r}")

        def change() -> None:
            project.data["outputs"][output_id]["name"] = clean

        self.edit_project(f"Rename output to {clean}", change)

    def remove_output(self, output_id: str) -> bool:
        """Remove the output ``output_id``. Like a result it is not undone: its
        files are gone from the project's file when it is saved next."""
        project = self._project
        if project is None or output_id not in self.outputs():
            return False
        del project.data["outputs"][output_id]
        self._results_changed_outside_undo()
        return True

    def output_results_from(self, output_id: str, result_id: str) -> list[SolverResult]:
        """The result ``result_id`` of the output ``output_id``, then its results made
        from it, directly or not.

        @throws KeyError The project has no such output, or it no such result.
        """
        from setuav_studio.solver.outputs import solvers_taking

        results = self.output_results(output_id)
        first = next((r for r in results if r.id == result_id), None)
        if first is None:
            raise KeyError(f"No result {result_id!r} in the output")
        made = solvers_taking(self, [r.to_dict() for r in results], {first.solver_id})
        return [first, *(r for r in results if r.solver_id in made and r is not first)]

    def remove_output_result(self, output_id: str, result_id: str) -> None:
        """Remove the result ``result_id`` from the output ``output_id``, with those made
        from it; the output too when none is left. Not undone, as :meth:`remove_output`.

        @throws KeyError The project has no such output, or it no such result.
        @throws ValueError The output is being made.
        """
        removed = {result.id for result in self.output_results_from(output_id, result_id)}
        if output_id in self.running_outputs():
            raise ValueError("The output is being made")
        output = self._require_project().data["outputs"][output_id]
        output["results"] = [r for r in output["results"] if r.get("id") not in removed]
        if output["results"]:
            self._results_changed_outside_undo()
        else:
            self.remove_output(output_id)

    def output_folder(self, result_id: str) -> Path:
        """The local folder of the files of the output result ``result_id``, at the
        paths its ``artifacts`` give; read them there, change none.

        @throws KeyError No output of the project holds the result.
        """
        from setuav_studio.project.outputs import kept_result_ids

        project = self._require_project()
        if result_id not in kept_result_ids(project.data):
            raise KeyError(f"No output result {result_id!r} in the project")
        return project.output_files.folder(result_id)

    def save_output_file(self, result_id: str, artifact: str, destination: Path) -> Path:
        """Save the file, or folder, ``artifact`` of the output result ``result_id``
        at ``destination`` as its solver's ``save_artifact`` does, replacing what
        is there, and return ``destination``.

        @throws KeyError No output of the project holds the result, or it has no
            such artifact.
        """
        from setuav_studio.solver.base import AbstractSolver

        result = self.get_solver_result(result_id)
        folder = self.output_folder(result_id)
        if result is None or artifact not in result.artifacts:
            raise KeyError(f"The output result has no {artifact!r}")
        solver = self.get_solver_class(result.solver_id) or AbstractSolver
        solver.save_artifact(result, artifact, folder / result.artifacts[artifact], destination)
        return destination
