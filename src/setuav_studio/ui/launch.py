"""Adding and starting an analysis from the user interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication

from setuav_studio.ui.language import shown

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.solver.base import SolverConfig

translate = QCoreApplication.translate


def add_analysis(api: StudioAPI, solver_id: str) -> None:
    """Add an analysis of ``solver_id`` with its default inputs to the project."""
    if api.project is None:
        api.show_status(translate("launch", "Open or create a project first."), "warning", 3000)
        return
    config = api.add_analysis(solver_id)
    api.show_status(
        translate("launch", "Added {name} configuration.").format(name=config.name),
        "success",
        3000,
    )


def _cannot_run(name: str, reason: str) -> str:
    return translate("launch", "Analysis '{name}' cannot run. {reason}").format(
        name=name, reason=reason
    )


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
                api.show_status(
                    translate("launch", "No analysis configuration available to run."),
                    "warning",
                    3000,
                )
                return
            config = next(iter(all_configs.values()))
            api.set_current_solver_config(config.config_id)

    solver_cls = api.get_solver_class(config.solver_id)
    if solver_cls is None:
        api.show_status(
            translate("launch", "No registered solver found for '{solver}'.").format(
                solver=config.solver_id
            ),
            "error",
            3000,
        )
        return

    name = config.name
    project = api.project
    reason = solver_cls.unmet_requirement(project) if project is not None else None
    if reason is not None:
        api.show_status(_cannot_run(name, shown(reason, api._plugin_of(config))), "warning", 5000)
        return
    api.show_status(
        translate("launch", "Starting analysis '{name}'...").format(name=name), "info", 3000
    )

    def report(step: SolverConfig, outcome: str, detail: Any) -> None:
        if outcome == "completed":
            message = translate("launch", "Analysis '{name}' completed ({time:.1f} ms).").format(
                name=step.name, time=detail.execution_time_ms
            )
            api.show_status(message, "success", 4000)
        elif outcome == "failed":
            api.show_status(
                translate("launch", "Analysis '{name}' failed: {error}").format(
                    name=step.name, error=detail
                ),
                "error",
                5000,
            )
        elif outcome == "skipped":
            return
        else:
            api.show_status(
                translate("launch", "Analysis '{name}' cancelled.").format(name=step.name),
                "warning",
                3000,
            )

    try:
        api.run_analysis(config.config_id, on_step=report)
    except ValueError as exc:
        api.show_status(_cannot_run(name, str(exc)), "warning", 5000)
