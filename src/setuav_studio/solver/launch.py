"""Starting an analysis from the user interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

    from .base import AbstractSolver, SolverConfig


def analysis_available(api: StudioAPI, solver_cls: type[AbstractSolver]) -> bool:
    """Whether an analysis of ``solver_cls`` can be added to the open project and run."""
    project = api.project
    return project is not None and solver_cls.unmet_requirement(project) is None


def run_analysis(api: StudioAPI, config_id: str | None = None) -> None:
    """Run the analysis ``config_id``, or the current one (the first when none is).

    Progress and the outcome are reported in the status bar.
    """
    if config_id is not None:
        config = api.get_solver_config(config_id)
        if config is None:
            raise KeyError(f"No analysis configuration {config_id!r}")
        api.set_current_solver_config(config_id)
    else:
        config = api.get_current_solver_config()
        if config is None:
            all_configs = api.get_solver_configs()
            if not all_configs:
                api.show_status("No analysis configuration available to run.", "warning", 3000)
                return
            config = next(iter(all_configs.values()))
            api.set_current_solver_config(config.config_id)

    solver_cls = api.get_solver_class(config.solver_id)
    if solver_cls is None:
        api.show_status(f"No registered solver found for '{config.solver_id}'.", "error", 3000)
        return

    name = config.name
    project = api.project
    reason = solver_cls.unmet_requirement(project) if project is not None else None
    if reason is not None:
        api.show_status(f"Analysis '{name}' cannot run. {reason}", "warning", 5000)
        return
    api.show_status(f"Starting analysis '{name}'...", "info", 3000)

    def report(step: SolverConfig, outcome: str, detail: Any) -> None:
        if outcome == "completed":
            message = f"Analysis '{step.name}' completed ({detail.execution_time_ms:.1f} ms)."
            api.show_status(message, "success", 4000)
        elif outcome == "failed":
            api.show_status(f"Analysis '{step.name}' failed: {detail}", "error", 5000)
        elif outcome == "skipped":
            return
        else:
            api.show_status(f"Analysis '{step.name}' cancelled.", "warning", 3000)

    try:
        api.run_analysis(config.config_id, on_step=report)
    except ValueError as exc:
        api.show_status(f"Analysis '{name}' cannot run. {exc}", "warning", 5000)
