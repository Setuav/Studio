"""A result's plots are added, set and removed through the API, each edit one undo step."""

from __future__ import annotations

from pathlib import Path

import pytest

from setuav_studio.api import StudioAPI
from setuav_studio.project import ProjectDocument
from setuav_studio.solver.base import SolverConfig
from setuav_studio.solver.results import (
    PlotDefinition,
    SolverResult,
    TableColumn,
    TableDefinition,
)


def _studio() -> tuple[StudioAPI, str]:
    api = StudioAPI()
    project = ProjectDocument(Path("plot.json"), "json", {"components": []})
    api._host.set_project(project)
    table = TableDefinition(
        id="sweep",
        columns=[
            TableColumn(key="alpha", label="Alpha"),
            TableColumn(key="cl", label="CL"),
            TableColumn(key="cd", label="CD"),
        ],
        data={"alpha": [0.0, 2.0], "cl": [0.1, 0.3], "cd": [0.02, 0.03]},
    )
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=SolverConfig(solver_id="org.setuav.aero"),
        tables={"sweep": table},
    )
    project.add_solver_config(result.config)
    project.add_solver_result(result)
    return api, result.id


def _plot(api: StudioAPI, result_id: str, plot_id: str) -> PlotDefinition:
    result = api.get_solver_result(result_id)
    assert result is not None
    return result.plots[plot_id]


def test_a_plot_shows_the_next_column_and_is_set_with_undo() -> None:
    api, result_id = _studio()

    first = api.add_plot(result_id)
    second = api.add_plot(result_id, "sweep")
    assert [s.y_column for s in _plot(api, result_id, first).series] == ["cl"]
    assert [s.y_column for s in _plot(api, result_id, second).series] == ["cd"]

    api.set_plot(result_id, first, title=" Lift ", x_column="cd")
    assert (_plot(api, result_id, first).title, _plot(api, result_id, first).x_column) == (
        "Lift",
        "cd",
    )
    api.undo()
    assert _plot(api, result_id, first).title == "CL vs Alpha"
    with pytest.raises(ValueError, match="cannot be empty"):
        api.set_plot(result_id, first, title=" ")
    with pytest.raises(KeyError, match="no column"):
        api.set_plot(result_id, first, x_column="cm")


def test_a_plot_s_series_are_added_set_and_kept_one_at_least() -> None:
    api, result_id = _studio()
    plot_id = api.add_plot(result_id)

    assert api.add_plot_series(result_id, plot_id) == 1
    api.set_plot_series(result_id, plot_id, 1, y_column="cl", color="#FF0000", style="dashed")
    series = _plot(api, result_id, plot_id).series[1]
    assert (series.y_column, series.label, series.color, series.style) == (
        "cl",
        "CL",
        "#FF0000",
        "dashed",
    ), "a series labelled as its column follows the new one"
    with pytest.raises(ValueError, match="style"):
        api.set_plot_series(result_id, plot_id, 1, style="wavy")
    api.remove_plot_series(result_id, plot_id, 1)
    with pytest.raises(ValueError, match="last curve"):
        api.remove_plot_series(result_id, plot_id, 0)
    api.remove_plot(result_id, plot_id)
    result = api.get_solver_result(result_id)
    assert result is not None and plot_id not in result.plots
