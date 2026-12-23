"""The solvers, and running them for the project's analyses."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .base import BaseAPI
from .contributions import ParameterField
from .problem import Problem

if TYPE_CHECKING:
    from setuav_studio.solver.base import AbstractSolver, SolverConfig
    from setuav_studio.solver.runner import SolverRunner
    from setuav_studio.task import TaskProgress


# The problems source for analyses whose result no longer holds.
_RESULT_PROBLEMS = "org.setuav.studio.results"


class SolversAPI(BaseAPI):
    """The registered solvers, the analyses that use them, and their runs."""

    # Made by StudioAPI, as it adds the results to the project.
    _solver_runner: SolverRunner

    def __init__(self) -> None:
        super().__init__()
        self._solver_icons: dict[str, str] = {}
        self._output_icons: dict[str, str] = {}

    def register_solver(
        self,
        solver_id: str,
        solver_cls: Any,
        icon: str | None = None,
        output_icon: str | None = None,
    ) -> None:
        """Register a solver class by solver ID.

        @param icon Optional icon name shown for the solver's analyses in the project tree.
        @param output_icon Optional icon name of the outputs the solver is the first step
            of; ``icon`` unless given.
        """
        self._solver_runner.register_solver(solver_id, solver_cls)
        if icon is not None:
            self._solver_icons[solver_id] = icon
        if output_icon is not None:
            self._output_icons[solver_id] = output_icon
        self._own("solver", solver_id)
        self._tracked(
            lambda: (
                self._remove_solver(solver_id)
                if self.get_solver_class(solver_id) is solver_cls
                else None
            )
        )

    def _remove_solver(self, solver_id: str) -> None:
        """Unregister a solver class by solver ID."""
        self._solver_runner.unregister_solver(solver_id)
        self._solver_icons.pop(solver_id, None)
        self._output_icons.pop(solver_id, None)
        self._owners.pop(("solver", solver_id), None)

    def get_solver_class(self, solver_id: str) -> type[AbstractSolver] | None:
        """Return the registered solver class for ``solver_id``, or ``None``."""
        return self._solver_runner.get_solver_class(solver_id)

    def solver_ids(self) -> tuple[str, ...]:
        """The IDs of the registered solvers, sorted."""
        return self._solver_runner.solver_ids()

    def solver_icon(self, solver_id: str) -> str:
        """The icon name of the solver's analyses; a generic chart unless one was registered."""
        return self._solver_icons.get(solver_id, "chart--line")

    def output_icon(self, solver_id: str) -> str:
        """The icon name of the outputs whose first step is the solver ``solver_id``."""
        return self._output_icons.get(solver_id) or self.solver_icon(solver_id)

    def get_solver_configs(self) -> dict[str, SolverConfig]:
        """Return all SolverConfig objects stored in the current project."""
        if self._project is None:
            return {}
        return self._project.solver_configs

    def get_solver_config(self, config_id: str) -> SolverConfig | None:
        """Retrieve a SolverConfig by ID from the current project."""
        if self._project is None:
            return None
        return self._project.get_solver_config(config_id)

    def analysis_fields(self, config: SolverConfig) -> tuple[ParameterField, ...]:
        """The parameter fields of the analysis ``config``: its solver's; none when no
        active plugin registers the solver."""
        solver_cls = self.get_solver_class(config.solver_id)
        return tuple(solver_cls.PARAMETER_FIELDS) if solver_cls is not None else ()

    def run_solver(
        self,
        solver: Any,
        on_complete: Callable[[Any], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
        priority: Any = None,
    ) -> Any:
        """Run a solver asynchronously in the background via TaskManager."""
        from setuav_studio.task import TaskPriority

        task_priority = priority if priority is not None else TaskPriority.NORMAL
        return self._solver_runner.run_solver(
            solver,
            on_complete=on_complete,
            on_error=on_error,
            on_cancelled=on_cancelled,
            priority=task_priority,
        )

    def run_analysis(
        self,
        config_id: str,
        *,
        on_step: Callable[[SolverConfig, str, Any], None] | None = None,
        on_progress: Callable[[SolverConfig, TaskProgress], None] | None = None,
    ) -> Any:
        """Run the analysis ``config_id`` in the background, after the analyses it
        takes results from whose latest result is missing or stale.

        ``on_step(config, outcome, detail)`` reports each step as it ends, with
        outcome ``"completed"`` (detail: the result), ``"failed"`` (the error),
        ``"cancelled"`` or ``"skipped"``; ``on_progress(config, progress)`` how far
        the running one is. Returns the task of the last step.

        @throws ValueError Its inputs name no suitable analysis, or loop.
        """
        from setuav_studio.solver.chain import run_chain

        return run_chain(self, config_id, on_step=on_step, on_progress=on_progress)

    def cancel_analysis(self, config_id: str) -> bool:
        """Cancel the run of the analysis ``config_id``, with the analyses run for it;
        False when it does not run. What it was computing is dropped."""
        return self._solver_runner.cancel_run(config_id) > 0

    def running_analyses(self) -> frozenset[str]:
        """The config ids of the analyses running or waiting to run in the background."""
        return self._solver_runner.running_configs()

    def _report_result_problems(self) -> None:
        """Report the analyses whose latest result no longer holds, and what the others'
        results warn of, and the scripts whose tables and charts no longer do. An
        analysis whose solver is not there, as its plugin is missing,
        cannot tell whether its result holds."""
        from setuav_studio.solver.chain import project_state, result_state

        project = self._project
        if project is None:
            return
        problems = []
        for config_id, config in project.solver_configs.items():
            results = project.results_of_config(config_id)
            if not results or self.get_solver_class(config.solver_id) is None:
                continue
            messages = {f"warning.{i}": text for i, text in enumerate(results[-1].warnings)}
            if result_state(self, config_id) == "stale":
                messages = {
                    "stale": "Its result is out of date: the design, the analysis or how it "
                    "computes changed since. Run it again."
                }
            problems += [
                Problem(
                    id=f"analysis.{config_id}.{key}",
                    title=config.name,
                    message=message,
                    severity="warning",
                    source="Analysis",
                    target=config_id,
                )
                for key, message in messages.items()
            ]
        saved = project.script_results
        state = project_state(project) if saved else ""
        problems += [
            Problem(
                id=f"script.{result.config.config_id}.stale",
                title=result.name,
                message="What it saved is out of date: the design changed since. Run it again.",
                severity="warning",
                source="Script",
                target=result.config.config_id,
            )
            for result in saved.values()
            if result.fingerprint not in ("", state)
        ]
        if problems != self._plugin_problems.get(_RESULT_PROBLEMS, []):
            self.set_problems(_RESULT_PROBLEMS, problems)
