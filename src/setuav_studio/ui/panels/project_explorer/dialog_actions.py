from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QWidget

from setuav_studio.project.scripts import name_of

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


def add_parameter_action(
    api: StudioAPI,
    tree: QWidget | None = None,
    is_constant: bool = False,
    parent: QWidget | None = None,
) -> None:
    name = api.add_parameter("const" if is_constant else "param")
    api.set_selection({"kind": "parameter", "id": f"param_{name}", "key": name, "value": 0.0})


def add_constraint_action(
    api: StudioAPI,
    tree: QWidget | None = None,
    parent: QWidget | None = None,
) -> None:
    from setuav_studio.model.constraint import CONSTRAINT_TYPE

    names = {str(r.get("name") or "") for r in api.records(type_id=CONSTRAINT_TYPE)}
    idx = 1
    while f"Constraint {idx}" in names:
        idx += 1
    record = api.add_record(
        CONSTRAINT_TYPE,
        name=f"Constraint {idx}",
        id=f"c_{idx}",
        parameters={
            "expression": "total_mass > 0",
            "severity": "warning",
            "enabled": True,
            "description": "",
        },
    )
    api.set_selection({"kind": "constraint", "id": record["id"], "name": record["name"]})


#: What a new script starts with.
NEW_SCRIPT = """from setuav_studio import Project

project = Project.active()
"""


def new_script_action(api: StudioAPI, *, mine: bool = False) -> None:
    """Add a script to the project, or to My Scripts, and open it."""
    script = api.add_script(api.free_script_name("script", mine=mine), NEW_SCRIPT, mine=mine)
    api.set_selection({"kind": "script", "id": script, "name": name_of(script)})


def toggle_constraint(
    api: StudioAPI,
    _tree: QWidget,
    element: dict[str, Any],
) -> None:
    record = api.project.get_record(str(element.get("id") or "")) if api.project else None
    if record is not None:
        api.set_field(record, "enabled", not api.get_field(record, "enabled"))


def add_plot_action(
    api: StudioAPI,
    element: dict[str, Any] | None = None,
    parent: QWidget | None = None,
) -> Any | None:
    project = api.project
    if project is None:
        return None

    element = element or {}
    result_id = str(element.get("result_id") or "")
    config_id = str(element.get("config_id") or "")

    if not result_id and config_id:
        matching = project.results_of_config(config_id)
        if matching:
            result_id = matching[-1].id

    if not result_id:
        if project.solver_results:
            result_id = next(reversed(project.solver_results.keys()))
        else:
            return None

    result = api.get_solver_result(result_id)
    if result is None or not result.tables:
        return None

    table_id = str(element.get("table_id") or "")
    try:
        plot_id = api.add_plot(result.id, table_id if table_id in result.tables else None)
    except (KeyError, ValueError) as exc:
        api.show_status(str(exc.args[0] if exc.args else exc), "warning", 3000)
        return None

    fresh = api.get_solver_result(result.id)
    new_plot = fresh.plots[plot_id] if fresh is not None else None
    api.set_selection(
        {
            "kind": "analysis_plot",
            "id": f"{result.id}:plot:{plot_id}",
            "result_id": result.id,
            "plot_id": plot_id,
            "config_id": config_id or result.config.config_id,
            "name": new_plot.title if new_plot is not None else plot_id,
        }
    )
    return new_plot
