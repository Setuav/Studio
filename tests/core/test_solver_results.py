"""Unit tests for SolverConfig, SolverResult models, tables, plots, persistence, and results UI panels."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QTableWidget

from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.project import ProjectDocument, create_project, open_project, save_project
from setuav_studio.solver.base import AbstractSolver, SolverConfig, SolverStatus
from setuav_studio.solver.results import (
    PlotDefinition,
    PlotSeriesDef,
    SolverResult,
    SummaryItem,
    TableColumn,
    TableDefinition,
)
from setuav_studio.ui.editor.analysis_plot import AnalysisPlotPropertyEditor
from setuav_studio.ui.editor.analysis_table import AnalysisTablePropertyEditor
from setuav_studio.ui.editor.solver_config import SolverConfigPropertyEditor
from setuav_studio.ui.panels.results import (
    AnalysisChartPanel,
    AnalysisTablePanel,
    ResultViews,
)
from setuav_studio.ui.shell.view_area import ViewArea
from tests._common import get_qapp


@pytest.fixture(autouse=True)
def qapp() -> QApplication:
    return get_qapp()


# ==============================================================================
# 1. SolverStatus & SolverConfig Tests
# ==============================================================================


def test_solver_status_values() -> None:
    assert SolverStatus.QUEUED == "queued"
    assert SolverStatus.RUNNING == "running"
    assert SolverStatus.COMPLETED == "completed"
    assert SolverStatus.FAILED == "failed"
    assert SolverStatus.CANCELLED == "cancelled"


def test_solver_config_serialization_roundtrip() -> None:
    config = SolverConfig(
        solver_id="org.setuav.vlm",
        name="VLM Run Alpha",
        parameters={"alpha": 3.5, "velocity": 22.0},
    )
    raw = config.to_dict()
    assert raw["solver_id"] == "org.setuav.vlm"
    assert raw["parameters"]["alpha"] == 3.5

    restored = SolverConfig.from_dict(raw)
    assert restored.config_id == config.config_id
    assert restored.solver_id == config.solver_id
    assert restored.name == "VLM Run Alpha"
    assert restored.parameters == {"alpha": 3.5, "velocity": 22.0}


def test_solver_config_shares_no_parameters_with_project_data() -> None:
    project = ProjectDocument(Path("config.suav"), {"components": []})
    config = SolverConfig(
        solver_id="org.setuav.vlm",
        parameters={"alpha": 3.5, "_expressions": {"alpha": "=a"}},
    )
    project.add_solver_config(config)
    stored = project.data["solver_configs"][config.config_id]["parameters"]

    config.parameters["alpha"] = 9.0
    config.parameters["_expressions"]["alpha"] = "=b"
    assert stored == {"alpha": 3.5, "_expressions": {"alpha": "=a"}}

    loaded = project.get_solver_config(config.config_id)
    assert loaded is not None
    loaded.parameters["_expressions"]["alpha"] = "=c"
    assert stored["_expressions"] == {"alpha": "=a"}


# ==============================================================================
# 2. SolverResult, Tables, Plots, Summaries
# ==============================================================================


def test_solver_result_tables_plots_serialization() -> None:
    config = SolverConfig(solver_id="org.setuav.aero", name="Polar Sweep")
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=config,
        name="Polar Results",
        status=SolverStatus.COMPLETED,
        execution_time_ms=125.0,
        summary={
            "cl_max": SummaryItem(key="cl_max", value=1.55),
            "cd0": SummaryItem(key="cd0", value=0.021),
        },
    )

    # 1. Summary items
    result.summary["stall_speed"] = SummaryItem(
        key="stall_speed", value=13.8, label="Stall Speed", unit="m/s"
    )

    # 2. Table
    table = TableDefinition(
        id="polar",
        title="Lift-Drag Polar",
        columns=[
            TableColumn(key="alpha", label="Alpha", unit="deg"),
            TableColumn(key="cl", label="Lift Coeff"),
            TableColumn(key="cd", label="Drag Coeff"),
        ],
        data={
            "alpha": [0.0, 5.0, 10.0],
            "cl": [0.25, 0.75, 1.25],
            "cd": [0.021, 0.038, 0.082],
        },
    )
    result.tables[table.id] = table
    assert len(table.get_column("cl")) == 3

    # 3. Plot
    plot = result.add_plot(
        plot_id="cl_alpha",
        table_id="polar",
        x_column="alpha",
        title="CL vs Alpha",
        x_label="Angle of Attack [deg]",
        y_label="Lift Coefficient CL",
        series=[
            PlotSeriesDef(
                y_column="cl",
                label="Baseline Wing",
                color="#0066cc",
            )
        ],
    )
    assert len(plot.series) == 1

    # Roundtrip serialization
    raw = result.to_dict()
    assert raw["status"] == "completed"
    assert raw["summary"]["cl_max"]["value"] == 1.55

    restored = SolverResult.from_dict(raw)
    assert restored.id == result.id
    assert restored.name == "Polar Results"
    assert restored.status == SolverStatus.COMPLETED
    assert restored.execution_time_ms == 125.0

    # Verify tables restored
    assert "polar" in restored.tables
    restored_table = restored.tables["polar"]
    assert len(restored_table.get_column("cl")) == 3
    assert restored_table.get_column("cl")[1] == 0.75

    # Verify plots restored
    assert "cl_alpha" in restored.plots
    restored_plot = restored.plots["cl_alpha"]
    assert len(restored_plot.series) == 1
    assert restored_plot.series[0].label == "Baseline Wing"
    assert restored_plot.series[0].y_column == "cl"


def test_solver_result_csv_export(tmp_path: Path) -> None:
    config = SolverConfig(solver_id="aero", name="Export Case")
    result = SolverResult(
        solver_id="aero",
        config=config,
        name="Export Result",
        status=SolverStatus.COMPLETED,
        summary={"cl_max": SummaryItem(key="cl_max", value=1.45, label="Max CL")},
        tables={
            "sweep": TableDefinition(
                id="sweep",
                columns=[
                    TableColumn(key="alpha", label="AoA", unit="deg"),
                    TableColumn(key="cl", label="CL"),
                ],
                data={"alpha": [0.0, 5.0], "cl": [0.2, 0.7]},
            )
        },
    )

    exported_csvs = result.export_csv(tmp_path)
    assert len(exported_csvs) == 2  # summary.csv and sweep.csv
    assert (tmp_path / "summary.csv").is_file()
    assert (tmp_path / "sweep.csv").is_file()
    assert "AoA [deg],CL" in (tmp_path / "sweep.csv").read_text(encoding="utf-8")


def _swept(project: ProjectDocument) -> SolverResult:
    """The result of an analysis of ``project``: one table and one plot of it."""
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=SolverConfig(solver_id="org.setuav.aero"),
        summary={"cl_max": SummaryItem(key="cl_max", value=1.45, label="Max CL")},
        tables={"sweep": TableDefinition(id="sweep", data={"alpha": [0.0], "cl": [0.1]})},
    )
    result.add_plot("polar", "sweep", "alpha", ["cl"])
    project.add_solver_config(result.config)
    project.add_solver_result(result)
    return result


def test_exported_csv_files_end_their_lines_once_on_windows(tmp_path: Path) -> None:
    result = _swept(ProjectDocument(Path("plot.suav"), {"components": []}))

    def write_on_windows(
        path: Path, data: str, encoding: str, errors: None = None, newline: str | None = None
    ) -> None:
        ended = data.replace("\n", "\r\n") if newline is None else data
        path.write_bytes(ended.encode(encoding))

    with patch.object(Path, "write_text", write_on_windows):
        files = result.export_csv(tmp_path)

    assert len(files) == 2
    for file in files:
        assert b"\r\r\n" not in file.read_bytes()


def test_an_export_that_cannot_be_written_says_so(tmp_path: Path) -> None:
    get_qapp()
    api = StudioAPI()
    project = ProjectDocument(Path("plot.suav"), {"components": []})
    api._host.set_project(project)
    result = _swept(project)
    polar, sweep = result.plots["polar"], result.tables["sweep"]
    (tmp_path / "file").write_text("", encoding="utf-8")
    folder = str(tmp_path / "file")
    target = f"{folder}/x"

    chart = AnalysisChartPanel(api)
    chart.load_plot(polar, sweep, result)
    table = AnalysisTablePanel(api)
    table.load_table(sweep, result)
    area = ViewArea()
    views = ResultViews(api, area)
    table_editor = AnalysisTablePropertyEditor(api, {"result_id": result.id, "table_id": "sweep"})
    analysis_editor = SolverConfigPropertyEditor(api, {"config_id": result.config.config_id})
    exports = (
        chart.export_png,
        chart.export_csv,
        table._export_csv,
        lambda: views._handle_export_csv_action(result, None, "polar"),
        table_editor._on_export_csv_clicked,
        analysis_editor._on_export_results_clicked,
    )
    try:
        with (
            patch.object(QFileDialog, "getSaveFileName", return_value=(target, "")),
            patch.object(QFileDialog, "getExistingDirectory", return_value=folder),
        ):
            for export in exports:
                with patch.object(api, "show_status") as status:
                    export()
                (message, severity), _ = status.call_args
                assert severity == "error"
                assert message.startswith("Export failed: ") and folder in message
    finally:
        for widget in (chart, table, area, table_editor, analysis_editor):
            widget.deleteLater()


# ==============================================================================
# 3. Project Integration & Persistence
# ==============================================================================


def test_project_solver_configs_and_results_lifecycle(tmp_path: Path) -> None:
    project_path = tmp_path / "uav_analysis.suav"
    project = create_project(project_path)

    # 1. Config management
    config1 = SolverConfig(solver_id="org.setuav.vlm", name="Cruise VLM")
    config2 = SolverConfig(solver_id="org.setuav.motor", name="Prop Calc")
    project.add_solver_config(config1)
    project.add_solver_config(config2)
    assert len(project.solver_configs) == 2
    assert project.get_solver_config(config1.config_id) == config1

    # 2. Result management
    result = SolverResult(
        solver_id="org.setuav.vlm",
        config=config1,
        name="Cruise VLM Result",
        status=SolverStatus.COMPLETED,
        summary={"cl": SummaryItem(key="cl", value=0.42)},
    )
    project.add_solver_result(result)
    assert len(project.solver_results) == 1
    assert project.get_solver_result(result.id) is not None

    # 3. Persistence across save and reopen
    save_project(project)
    reopened = open_project(project_path)

    assert len(reopened.solver_configs) == 2
    cfg_reopened = reopened.get_solver_config(config1.config_id)
    assert cfg_reopened is not None
    assert cfg_reopened.name == "Cruise VLM"

    assert len(reopened.solver_results) == 1
    res_reopened = reopened.get_solver_result(result.id)
    assert res_reopened is not None
    assert res_reopened.name == "Cruise VLM Result"
    assert res_reopened.summary["cl"].value == 0.42

    # 4. Removal
    reopened.remove_solver_config(config1.config_id)
    reopened.remove_solver_result(result.id)
    assert len(reopened.solver_configs) == 1
    assert len(reopened.solver_results) == 0


def test_studio_api_solver_config_selection_events() -> None:
    studio_api = StudioAPI()
    project = ProjectDocument(Path("test.suav"), {"components": []})
    studio_api._host.set_project(project)

    config = SolverConfig(solver_id="vlm", name="Test Config")
    selected_configs: list[SolverConfig | None] = []

    studio_api.on_solver_config_selection_changed(selected_configs.append)
    studio_api.add_solver_config(config)

    assert studio_api.current_solver_config_id == config.config_id
    assert studio_api.get_current_solver_config() == config
    assert config in selected_configs


# ==============================================================================
# 4. Results UI Panels & Config Property Editor
# ==============================================================================


def test_solver_config_property_editor(tmp_path: Path) -> None:
    studio_api = StudioAPI()
    project = create_project(tmp_path / "editor_test.suav")
    studio_api._host.set_project(project)

    config = SolverConfig(
        solver_id="vlm_solver",
        name="Aero Run 1",
        parameters={"alpha": 2.0, "speed": 30.0},
    )
    studio_api.add_solver_config(config)

    selection = {
        "kind": "analysis_config",
        "config_id": config.config_id,
    }
    editor = SolverConfigPropertyEditor(studio_api, selection)
    assert editor.general_table.rowCount() >= 2

    # Edits and undo must refresh the SolverConfigPropertyEditor display.
    editor._on_general_cell_changed(0, 1)  # no-op with same text
    name_item = editor.general_table.item(0, 1)
    assert name_item is not None
    name_item.setText("Aero Run 2")
    cfg = studio_api.get_solver_config(config.config_id)
    assert cfg is not None and cfg.name == "Aero Run 2"
    studio_api.undo()
    assert name_item.text() == "Aero Run 1"
    name_item.setText("   ")
    assert name_item.text() == "Aero Run 1"
    editor.deleteLater()


def test_solver_config_editor_edits_the_live_config_not_the_result_copy(
    tmp_path: Path,
) -> None:
    class _Sweep(AbstractSolver):
        PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
            ParameterField(key="alpha", label="Alpha", default=0.0),
            ParameterField(key="speed", label="Speed", default=20.0),
        ]

        def run(self) -> SolverResult:
            raise NotImplementedError

    studio_api = StudioAPI()
    studio_api.register_solver("vlm_solver", _Sweep)
    project = create_project(tmp_path / "live_vs_snapshot.suav")
    studio_api._host.set_project(project)

    config = SolverConfig(
        solver_id="vlm_solver",
        name="Sweep 1",
        parameters={"alpha": 2.0, "speed": 30.0},
    )
    studio_api.add_solver_config(config)
    result = SolverResult(
        solver_id="vlm_solver",
        config=SolverConfig.from_dict(config.to_dict()),
        status=SolverStatus.COMPLETED,
    )
    studio_api.add_solver_result(result)

    # 1. Selection carrying both config_id and result_id (as emitted by ProjectExplorer)
    #    must edit and display the live project config without mutating result.config.
    editor = SolverConfigPropertyEditor(
        studio_api,
        {
            "kind": "analysis_config",
            "config_id": config.config_id,
            "result_id": result.id,
        },
    )
    editor._on_schema_parameter_changed("alpha", 6.0, None)
    editor._on_schema_parameter_changed("speed", 42.0, None)
    live = studio_api.get_solver_config(config.config_id)
    assert live is not None
    assert live.parameters["alpha"] == 6.0
    assert live.parameters["speed"] == 42.0
    assert result.config.parameters["alpha"] == 2.0
    assert result.config.parameters["speed"] == 30.0
    editor.deleteLater()


def test_solver_config_editor_refreshes_summary_units_when_units_change() -> None:
    from setuav_studio.units import get_unit_manager

    units = get_unit_manager()
    units.set_active_preset("si")
    try:
        studio_api = StudioAPI()
        studio_api._host.set_project(ProjectDocument(Path("sc.suav"), {"components": []}))
        config = SolverConfig(solver_id="org.setuav.aero", name="Aero Run 1")
        studio_api.add_solver_config(config)
        result = SolverResult(
            solver_id="org.setuav.aero",
            config=config,
            status=SolverStatus.COMPLETED,
            summary={"x_np": SummaryItem(key="x_np", value=0.25, label="Neutral Point", unit="m")},
        )
        studio_api.add_solver_result(result)

        editor = SolverConfigPropertyEditor(
            studio_api, {"kind": "analysis_config", "config_id": config.config_id}
        )
        item = editor.result_tables[""].item(0, 1)
        assert item is not None
        assert item.text() == "250 mm"

        units.set_display_unit("length", "m")
        units.units_changed.emit()
        item_after = editor.result_tables[""].item(0, 1)
        assert item_after is not None
        assert item_after.text() == "0.25 m"
        editor.deleteLater()
    finally:
        units.set_active_preset("si")
        units.units_changed.emit()


def test_analysis_table_and_plot_editors_reflect_active_display_units() -> None:
    from PySide6.QtWidgets import QComboBox

    from setuav_studio.ui.editor.analysis_plot import AnalysisPlotPropertyEditor
    from setuav_studio.ui.editor.analysis_table import AnalysisTablePropertyEditor
    from setuav_studio.units import get_unit_manager

    units = get_unit_manager()
    units.set_active_preset("si")
    try:
        studio_api = StudioAPI()
        studio_api._host.set_project(ProjectDocument(Path("at.suav"), {"components": []}))
        config = SolverConfig(solver_id="org.setuav.aero", name="Sweep")
        studio_api.add_solver_config(config)
        result = SolverResult(
            solver_id="org.setuav.aero",
            config=config,
            status=SolverStatus.COMPLETED,
            tables={
                "t1": TableDefinition(
                    id="t1",
                    title="Velocity Sweep",
                    columns=[
                        TableColumn(key="v", label="Airspeed", unit="m/s"),
                        TableColumn(key="cl", label="CL"),
                    ],
                    data={"v": [15.0, 20.0], "cl": [0.5, 0.3]},
                )
            },
        )
        result.add_plot("p1", "t1", x_column="v", y_columns=["cl"], title="CL vs V")
        studio_api.add_solver_result(result)

        table_ed = AnalysisTablePropertyEditor(
            studio_api, {"result_id": result.id, "table_id": "t1"}
        )
        plot_ed = AnalysisPlotPropertyEditor(studio_api, {"result_id": result.id, "plot_id": "p1"})

        units.set_display_unit("velocity", "kts")
        units.units_changed.emit()

        val_item = table_ed.columns_table.item(0, 1)
        assert val_item is not None
        assert val_item.text() == "Unit: kts (Speed / Velocity)"

        x_combo = plot_ed.axes_table.cellWidget(0, 1)
        assert isinstance(x_combo, QComboBox)
        assert x_combo.currentText() == "Airspeed [kts]"

        table_ed.deleteLater()
        plot_ed.deleteLater()
    finally:
        units.set_active_preset("si")
        units.units_changed.emit()


def test_result_panel_and_child_views() -> None:
    studio_api = StudioAPI()
    config = SolverConfig(solver_id="org.setuav.aero", name="Case A")
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=config,
        name="Result A",
        status=SolverStatus.COMPLETED,
        summary={"efficiency": SummaryItem(key="efficiency", value=0.88, label="Efficiency")},
        tables={
            "summary_tbl": TableDefinition(
                id="summary_tbl",
                title="Summary Table",
                columns=[
                    TableColumn(key="param", label="Parameter"),
                    TableColumn(key="val", label="Value"),
                ],
                data={"param": ["eta"], "val": [0.88]},
            )
        },
    )
    result.add_plot(
        plot_id="curve",
        table_id="summary_tbl",
        x_column="param",
        title="Efficiency Curve",
        series=[
            PlotSeriesDef(
                y_column="val",
                label="Eta",
            )
        ],
    )

    # 1. ResultViews: each table and plot in its own tab, opened once.
    area = ViewArea()
    views = ResultViews(studio_api, area)
    tbl = result.tables["summary_tbl"]
    plt = result.plots["curve"]
    table_key = f"table:{result.id}:summary_tbl"
    plot_key = f"plot:{result.id}:curve"
    views.show_table(result, tbl)
    assert views.keys == [table_key]

    views.show_plot(result, plt, tbl)
    assert views.keys == [table_key, plot_key]
    views.show_table(result, tbl)
    assert views.keys == [table_key, plot_key]
    assert area.currentWidget() is area.view(table_key)

    # Closing a tab disposes of its view.
    views.close_view(plot_key)
    assert views.keys == [table_key]
    views.clear_all()
    assert area.count() == 0
    area.deleteLater()

    # 2. AnalysisTablePanel
    table_panel = AnalysisTablePanel(studio_api)
    table_panel.load_table(tbl, result)
    assert table_panel._current_table == tbl

    # 3. AnalysisChartPanel
    chart_panel = AnalysisChartPanel(studio_api)
    chart_panel.load_plot(plt, tbl, result)
    assert chart_panel._current_plot == plt


def test_solver_default_parameters_follow_the_schema() -> None:
    from setuav_studio.api import ParameterField
    from setuav_studio.solver.base import AbstractSolver

    class _Solver(AbstractSolver):
        PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
            ParameterField(key="speed", default=12.0),
            ParameterField(key="mode", field_type=str, default="fast"),
        ]

        def run(self) -> SolverResult:
            raise NotImplementedError

    assert _Solver.default_parameters() == {"speed": 12.0, "mode": "fast"}
    assert AbstractSolver.default_parameters() == {}


def test_chart_draws_right_axis_series_and_shades_invalid_ranges() -> None:
    from PySide6.QtCharts import QAreaSeries, QLineSeries
    from PySide6.QtCore import Qt

    get_qapp()
    config = SolverConfig(solver_id="org.setuav.propulsion", name="Sweep")
    result = SolverResult(solver_id=config.solver_id, config=config)
    table = TableDefinition(
        id="sweep",
        columns=[
            TableColumn(key="speed", label="Speed", unit="m/s"),
            TableColumn(key="power", label="Power", unit="W"),
            TableColumn(key="current", label="Current", unit="A"),
            TableColumn(key="ok", label="Feasible"),
        ],
        data={
            "speed": [0.0, 1.0, 2.0, 3.0, 4.0],
            "power": [10.0, 20.0, 30.0, 40.0, 50.0],
            "current": [1.0, 2.0, 3.0, 4.0, 5.0],
            "ok": [False, True, True, False, False],
        },
    )
    result.tables[table.id] = table
    plot = PlotDefinition(
        id="power_current",
        table_id="sweep",
        x_column="speed",
        series=[
            PlotSeriesDef(y_column="power"),
            PlotSeriesDef(y_column="current", axis="right"),
        ],
        valid_column="ok",
        x_label="Airspeed",
    )
    restored = PlotDefinition.from_dict(plot.to_dict())
    assert restored == plot
    with pytest.raises(ValueError, match="'left' or 'right'"):
        PlotSeriesDef(y_column="power", axis="top")

    panel = AnalysisChartPanel(StudioAPI())
    panel.load_plot(plot, table, result)
    chart = panel._chart_widget.chart

    vertical_axes = chart.axes(Qt.Orientation.Vertical)
    assert {axis.titleText() for axis in vertical_axes} == {"Power [W]", "Current [A]"}
    assert [axis.titleText() for axis in chart.axes(Qt.Orientation.Horizontal)] == ["Airspeed"]
    lines = {s.name(): s for s in chart.series() if isinstance(s, QLineSeries)}
    sides = {
        name: {
            axis.alignment()
            for axis in line.attachedAxes()
            if axis.orientation() == Qt.Orientation.Vertical
        }
        for name, line in lines.items()
    }
    assert sides == {
        "Power": {Qt.AlignmentFlag.AlignLeft},
        "Current": {Qt.AlignmentFlag.AlignRight},
    }

    # Two runs are infeasible: 0 m/s, and 3 to 4 m/s; the shades meet the
    # feasible points halfway.
    shades = [s for s in chart.series() if isinstance(s, QAreaSeries)]
    assert len(shades) == 2
    spans = sorted((s.upperSeries().at(0).x(), s.upperSeries().at(1).x()) for s in shades)
    assert spans[0][1] == 0.5
    assert spans[1][0] == 2.5
    assert all(
        not marker.isVisible() for shade in shades for marker in chart.legend().markers(shade)
    )


def test_results_belong_to_their_own_configuration() -> None:
    project = ProjectDocument(Path("results.suav"), {"components": []})
    first = SolverConfig(solver_id="org.setuav.aero", name="Cruise")
    second = SolverConfig(solver_id="org.setuav.aero", name="Climb")
    project.add_solver_result(SolverResult(solver_id="org.setuav.aero", config=first))

    assert [r.config.config_id for r in project.results_of_config(first.config_id)] == [
        first.config_id
    ]
    assert project.results_of_config(second.config_id) == []


def test_solver_config_edits_are_undoable() -> None:
    api = StudioAPI()
    project = ProjectDocument(Path("configs.suav"), {"components": []})
    api._host.set_project(project)
    config = SolverConfig(solver_id="org.setuav.aero", name="Cruise")

    api.add_solver_config(config)
    assert project.get_solver_config(config.config_id) is not None
    api.undo()
    assert project.get_solver_config(config.config_id) is None
    api.redo()

    api.add_solver_result(
        SolverResult(
            solver_id=config.solver_id,
            config=config,
            id="cruise-result",
            name="Cruise",
            status=SolverStatus.COMPLETED,
        )
    )
    assert api.remove_solver_config(config.config_id)
    assert project.get_solver_config(config.config_id) is None
    assert project.solver_results == {}, "its results go with it"
    api.undo()
    assert project.get_solver_config(config.config_id) is not None
    assert list(project.solver_results) == ["cruise-result"]


def _result(config: SolverConfig, result_id: str) -> SolverResult:
    return SolverResult(
        solver_id=config.solver_id,
        config=config,
        id=result_id,
        name=result_id,
        status=SolverStatus.COMPLETED,
    )


def test_a_result_does_not_outlive_its_analysis() -> None:
    api = StudioAPI()
    project = ProjectDocument(Path("results.suav"), {"components": []})
    api._host.set_project(project)
    config = SolverConfig(solver_id="org.setuav.aero", name="Cruise")
    api.add_solver_config(config)
    api.add_solver_result(_result(config, "cruise-result"))

    api.undo()

    assert project.get_solver_config(config.config_id) is None
    assert project.solver_results == {}, "undoing the analysis takes its result"
    assert project.modified
    api.redo()
    assert project.get_solver_config(config.config_id) is not None
    assert project.solver_results == {}

    # A result whose analysis is gone, as an older project may hold, is not kept.
    stray = SolverConfig(solver_id="org.setuav.aero", name="Gone")
    api.add_solver_result(_result(stray, "stray"))
    assert project.solver_results == {}


def test_opening_a_project_drops_results_without_their_analysis() -> None:
    kept = SolverConfig(solver_id="org.setuav.aero", name="Kept")
    gone = SolverConfig(solver_id="org.setuav.aero", name="Gone")
    data = {
        "components": [],
        "solver_configs": {kept.config_id: kept.to_dict()},
        "solver_results": {
            "kept": _result(kept, "kept").to_dict(),
            "gone": _result(gone, "gone").to_dict(),
        },
    }
    api = StudioAPI()
    project = ProjectDocument(Path("old.suav"), data)

    api._host.set_project(project)

    assert list(project.solver_results) == ["kept"]
    assert project.modified, "saving stores the project without it"


def test_summary_and_table_display_unit_conversion() -> None:
    import math

    from setuav_studio.units import get_unit_manager

    um = get_unit_manager()
    um.set_active_preset("si")

    # Neutral point stored in meters must convert to SI display unit (mm): 0.25 m -> 250 mm
    np_item = SummaryItem(key="x_np", value=0.25, label="Neutral Point", unit="m")
    disp_val, disp_unit = np_item.display_value_and_unit()
    assert disp_unit == "mm"
    assert isinstance(disp_val, float)
    assert math.isclose(disp_val, 250.0, rel_tol=1e-12)

    # Boolean summary item must never be coerced to float even if quantity_id is set
    flag_item = SummaryItem(key="ok", value=True, quantity_id="length")
    assert flag_item.display_value_and_unit() == (True, "")

    # Table columns with display symbols ("°", "RPM") or empty unit must convert properly
    um.set_display_unit("angle", "rad")
    um.set_display_unit("frequency", "hz")
    um.set_display_unit("velocity", "km/h")
    table = TableDefinition(
        id="sweep",
        columns=[
            TableColumn(key="alpha", label="AoA", unit="°", quantity_id="angle"),
            TableColumn(key="rpm", label="RPM", unit="RPM", quantity_id="frequency"),
            TableColumn(key="v", label="Speed", unit="", quantity_id="velocity"),
            TableColumn(key="ok", label="OK", unit="", quantity_id="velocity"),
        ],
        data={
            "alpha": [180.0],
            "rpm": [6000.0],
            "v": [10.0],
            "ok": [True],
        },
    )
    assert math.isclose(table.get_column_display_values("alpha")[0], math.pi, rel_tol=1e-12)
    assert math.isclose(table.get_column_display_values("rpm")[0], 100.0, rel_tol=1e-12)
    assert math.isclose(table.get_column_display_values("v")[0], 36.0, rel_tol=1e-12)
    assert table.get_column_display_values("ok") == [True]


def test_analysis_plot_editor_updates_default_label_when_y_column_changes() -> None:
    api = StudioAPI()
    project = ProjectDocument(Path("plot.suav"), {"components": []})
    api._host.set_project(project)

    table = TableDefinition(
        id="sweep",
        columns=[
            TableColumn(key="alpha", label="Angle of Attack"),
            TableColumn(key="cl", label="Lift Coefficient"),
            TableColumn(key="cd", label="Drag Coefficient"),
        ],
        data={"alpha": [0.0, 2.0], "cl": [0.1, 0.3], "cd": [0.02, 0.03]},
    )
    plot = PlotDefinition(
        id="polar",
        title="Polar",
        table_id="sweep",
        x_column="alpha",
        series=[
            PlotSeriesDef(y_column="cl", label="Lift Coefficient"),
            PlotSeriesDef(y_column="cl", label="Custom Curve"),
        ],
    )
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=SolverConfig(solver_id="org.setuav.aero"),
        tables={"sweep": table},
        plots={"polar": plot},
    )
    project.add_solver_config(result.config)  # a result belongs to an analysis
    project.add_solver_result(result)

    editor = AnalysisPlotPropertyEditor(
        api,
        {"kind": "analysis_plot", "result_id": result.id, "plot_id": "polar"},
    )
    try:
        from PySide6.QtWidgets import QComboBox

        # Curve 0 has default label matching column label ("Lift Coefficient") -> must follow new Y
        # Curve 1 has custom label ("Custom Curve") -> must preserve custom label
        for idx, expected_label in ((0, "Drag Coefficient"), (1, "Custom Curve")):
            layout_item = editor._series_layout.itemAt(idx)
            assert layout_item is not None
            card = layout_item.widget()
            assert card is not None
            combos = card.findChildren(QComboBox)
            y_combo = combos[0]
            cd_idx = y_combo.findData("cd")
            assert cd_idx >= 0
            y_combo.setCurrentIndex(cd_idx)
            live = api.get_solver_result(result.id)
            assert live is not None, "the project keeps the edited result"
            assert live.plots["polar"].series[idx].y_column == "cd"
            assert live.plots["polar"].series[idx].label == expected_label
    finally:
        editor.deleteLater()


def test_a_curves_shown_label_is_not_stored_unless_it_is_changed() -> None:
    from PySide6.QtWidgets import QLineEdit

    get_qapp()
    api = StudioAPI()
    project = ProjectDocument(Path("plot.suav"), {"components": []})
    api._host.set_project(project)
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=SolverConfig(solver_id="org.setuav.aero"),
        tables={"sweep": TableDefinition(id="sweep", data={"alpha": [0.0], "cl": [0.1]})},
    )
    result.add_plot("polar", "sweep", "alpha", ["cl"])
    project.add_solver_config(result.config)
    project.add_solver_result(result)
    editor = AnalysisPlotPropertyEditor(api, {"result_id": result.id, "plot_id": "polar"})
    try:
        layout_item = editor._series_layout.itemAt(0)
        card = layout_item.widget() if layout_item is not None else None
        assert card is not None
        (label_edit,) = [e for e in card.findChildren(QLineEdit) if e.text() == "Cl"]
        QTest.keyClick(label_edit, Qt.Key.Key_Return)

        assert api.undo_count == 0
        assert result.plots["polar"].series[0].label is None
    finally:
        editor.deleteLater()


def test_analysis_plot_edits_are_undoable() -> None:
    from PySide6.QtWidgets import QLineEdit

    api = StudioAPI()
    project = ProjectDocument(Path("plot.suav"), {"components": []})
    api._host.set_project(project)
    table = TableDefinition(
        id="sweep",
        columns=[
            TableColumn(key="alpha", label="Angle of Attack"),
            TableColumn(key="cl", label="Lift Coefficient"),
        ],
        data={"alpha": [0.0, 2.0], "cl": [0.1, 0.3]},
    )
    plot = PlotDefinition(
        id="polar",
        title="Polar",
        table_id="sweep",
        x_column="alpha",
        series=[PlotSeriesDef(y_column="cl", label="Lift")],
    )
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=SolverConfig(solver_id="org.setuav.aero"),
        tables={"sweep": table},
        plots={"polar": plot},
    )
    project.add_solver_config(result.config)  # a result belongs to an analysis
    project.add_solver_result(result)
    area = ViewArea()
    panel = ResultViews(api, area)
    panel.show_plot(result, plot, table)
    key = f"plot:{result.id}:polar"

    def tab_title() -> str:
        view = area.view(key)
        assert view is not None
        return area.tabText(area.indexOf(view))

    editor = AnalysisPlotPropertyEditor(
        api, {"kind": "analysis_plot", "result_id": result.id, "plot_id": "polar"}
    )

    def stored() -> PlotDefinition:
        current = api.get_solver_result(result.id)
        assert current is not None
        return current.plots["polar"]

    def label_edit() -> QLineEdit:
        layout_item = editor._series_layout.itemAt(0)
        card = layout_item.widget() if layout_item is not None else None
        assert card is not None
        return card.findChildren(QLineEdit)[0]

    try:
        editor._set_property_value(editor.details_table, "title", "Renamed", editable=True)
        assert stored().title == "Renamed"
        assert project.data["solver_results"][result.id]["plots"]["polar"]["title"] == "Renamed"

        label_edit().setText("Lift Coefficient CL")
        assert stored().series[0].label == "Lift"
        label_edit().editingFinished.emit()
        assert stored().series[0].label == "Lift Coefficient CL"

        api.undo()
        assert stored().series[0].label == "Lift"
        assert label_edit().text() == "Lift"

        api.undo()
        assert stored().title == "Polar"
        assert editor._property_text(editor.details_table, 0) == "Polar"
        assert tab_title() == "Polar"
        assert not api._host.undo_stack.can_undo

        api.redo()
        assert stored().title == "Renamed"
        assert tab_title() == "Renamed"
    finally:
        editor.deleteLater()
        area.deleteLater()


def test_chart_panel_reload_syncs_x_combo_and_units() -> None:
    from setuav_studio.units import get_unit_manager

    units = get_unit_manager()
    units.set_active_preset("si")
    try:
        api = StudioAPI()
        config = SolverConfig(solver_id="org.setuav.aero", name="Sweep")
        result = SolverResult(solver_id=config.solver_id, config=config)
        table = TableDefinition(
            id="sweep",
            columns=[
                TableColumn(key="speed", label="Speed", unit="m/s", quantity_id="velocity"),
                TableColumn(key="alpha", label="AoA", unit="deg", quantity_id="angle"),
                TableColumn(key="cl", label="CL"),
            ],
            data={"speed": [10.0, 20.0], "alpha": [0.0, 5.0], "cl": [0.2, 0.7]},
        )
        plot = PlotDefinition(
            id="curve",
            table_id="sweep",
            x_column="speed",
            series=[PlotSeriesDef(y_column="cl")],
        )
        panel = AnalysisChartPanel(api)
        panel.load_plot(plot, table, result)
        assert panel._x_combo.currentData() == "speed"
        assert "m/s" in panel._x_combo.itemText(0)

        units.set_display_unit("velocity", "kts")
        units.units_changed.emit()
        assert "kts" in panel._x_combo.itemText(0)

        plot.x_column = "alpha"
        panel.reload_plot()
        assert panel._x_combo.currentData() == "alpha"
        panel.deleteLater()
    finally:
        units.set_active_preset("si")
        units.units_changed.emit()


def test_analysis_table_editor_updates_headers_on_units_changed(tmp_path: Path) -> None:
    from setuav_studio.units import get_unit_manager

    units = get_unit_manager()
    units.set_active_preset("si")
    try:
        api = StudioAPI()
        project = create_project(tmp_path / "plane.suav")
        api._host.set_project(project)
        table = TableDefinition(
            id="sweep",
            columns=[TableColumn(key="speed", label="Speed", unit="m/s", quantity_id="velocity")],
            data={"speed": [10.0, 20.0]},
        )
        result = SolverResult(
            solver_id="org.setuav.aero",
            config=SolverConfig(solver_id="org.setuav.aero"),
            tables={"sweep": table},
        )
        project.add_solver_result(result)

        editor = AnalysisTablePropertyEditor(
            api,
            {"kind": "analysis_table", "result_id": result.id, "table_id": "sweep"},
        )
        try:
            speed_label = editor.columns_table.item(0, 0)
            assert speed_label is not None
            assert "m/s" in speed_label.text()

            units.set_display_unit("velocity", "kts")
            units.units_changed.emit()
            speed_label = editor.columns_table.item(0, 0)
            assert speed_label is not None
            assert "kts" in speed_label.text()
        finally:
            editor.deleteLater()
    finally:
        units.set_active_preset("si")
        units.units_changed.emit()


def test_summary_text_has_the_digits_the_user_set() -> None:
    from setuav_studio.units import get_unit_manager

    units = get_unit_manager()
    units.set_active_preset("si")
    try:
        mass = SummaryItem("mass", 1763.1234, "Flight Mass", "g", "mass")
        assert mass.display_text() == "1763.1 g"
        units.result_digits = 6
        assert mass.display_text() == "1763.12 g"
        units.result_digits = 5
        units.set_display_unit("mass", "kg")
        assert mass.display_text() == "1.7631 kg"
        assert SummaryItem("ld", 12.5).display_text() == "12.5"
        assert SummaryItem("feasible", True).display_text() == "Yes"
        assert SummaryItem("feasible", False).display_text() == "No"
    finally:
        units.set_active_preset("si")
        units.result_digits = 5


def test_solver_config_editor_names_the_analysis_type_and_shows_every_result() -> None:
    from setuav_studio.solver.base import AbstractSolver

    class _LabelledSolver(AbstractSolver):
        LABEL = "Readable Analysis"

        def run(self) -> SolverResult:  # pragma: no cover
            raise NotImplementedError

    studio_api = StudioAPI()
    studio_api._host.set_project(ProjectDocument(Path("sc.suav"), {"components": []}))
    studio_api.register_solver("org.example.readable", _LabelledSolver)
    config = SolverConfig(solver_id="org.example.readable", name="Run")
    studio_api.add_solver_config(config)
    summary = {f"k{i}": SummaryItem(key=f"k{i}", value=float(i)) for i in range(20)}
    studio_api.add_solver_result(
        SolverResult(
            solver_id=config.solver_id,
            config=config,
            status=SolverStatus.COMPLETED,
            summary=summary,
        )
    )

    editor = SolverConfigPropertyEditor(
        studio_api, {"kind": "analysis_config", "config_id": config.config_id}
    )
    general = editor.general_table
    rows = {editor._property_key(general, r): general.item(r, 1) for r in range(general.rowCount())}
    assert list(rows) == ["name", "solver_id"]
    type_item = rows["solver_id"]
    assert type_item is not None and type_item.text() == "Readable Analysis"

    table = editor.result_tables[""]
    assert table.rowCount() == 20
    row_height = table.verticalHeader().defaultSectionSize()
    assert table.height() >= 20 * row_height
    editor.deleteLater()


def test_grouped_summary_orders_items_by_their_solvers_groups() -> None:
    from setuav_studio.solver.base import AbstractSolver

    class _GroupedSolver(AbstractSolver):
        SUMMARY_GROUPS: ClassVar[dict[str, tuple[str, ...]]] = {
            "Speeds": ("stall",),
            "Aircraft": ("mass", "area"),
        }

        def run(self) -> SolverResult:  # pragma: no cover
            raise NotImplementedError

    summary = _GroupedSolver.grouped_summary(
        [
            SummaryItem("mass", 1.0),
            SummaryItem("note_1", "n", group="Notes"),
            SummaryItem("stall", 9.0),
            SummaryItem("area", 2.0),
        ]
    )
    assert [(item.key, item.group) for item in summary.values()] == [
        ("stall", "Speeds"),
        ("mass", "Aircraft"),
        ("area", "Aircraft"),
        ("note_1", "Notes"),
    ]
    stored = SummaryItem.from_dict(summary["stall"].to_dict())
    assert stored.group == "Speeds"
    assert "group" not in SummaryItem("x", 1.0).to_dict()


def test_solver_config_editor_shows_a_titled_table_per_group() -> None:
    from setuav_studio.api import ParameterField
    from setuav_studio.solver.base import AbstractSolver
    from setuav_studio.ui.widget.section import SectionTitle

    class _GroupedSolver(AbstractSolver):
        PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
            ParameterField(key="payload", label="Payload", group="Mission"),
            ParameterField(key="altitude", label="Altitude", group="Atmosphere"),
            ParameterField(key="temperature", label="Temperature", group="Atmosphere"),
        ]

        def run(self) -> SolverResult:  # pragma: no cover
            raise NotImplementedError

    studio_api = StudioAPI()
    studio_api._host.set_project(ProjectDocument(Path("sc.suav"), {"components": []}))
    studio_api.register_solver("org.example.grouped", _GroupedSolver)
    config = SolverConfig(
        solver_id="org.example.grouped",
        name="Run",
        parameters=_GroupedSolver.default_parameters(),
    )
    studio_api.add_solver_config(config)
    studio_api.add_solver_result(
        SolverResult(
            solver_id=config.solver_id,
            config=config,
            status=SolverStatus.COMPLETED,
            summary={"only": SummaryItem("only", 1.5, group="Speeds")},
        )
    )

    editor = SolverConfigPropertyEditor(
        studio_api, {"kind": "analysis_config", "config_id": config.config_id}
    )

    def keys(table: object) -> list[str]:
        assert isinstance(table, QTableWidget)
        return [editor._property_key(table, row) for row in range(table.rowCount())]

    assert {g: keys(t) for g, t in editor.parameter_tables.items()} == {
        "Mission": ["payload"],
        "Atmosphere": ["altitude", "temperature"],
    }
    titles = [t.label.text() for t in editor.findChildren(SectionTitle)]
    assert titles == [
        "General",
        "Analysis Parameters",
        "Mission",
        "Atmosphere",
        "Results Summary",
    ]  # A lone summary group needs no title of its own.
    assert list(editor.result_tables) == ["Speeds"]

    # An edit refreshes the values in place, keeping the same tables.
    tables = dict(editor.parameter_tables)
    editor._on_schema_parameter_changed("altitude", 500.0, None)
    assert editor.parameter_tables == tables
    editor.deleteLater()


def test_summary_item_display_text_handles_non_finite_values() -> None:
    assert SummaryItem(key="v_max", value=float("inf"), unit="m/s").display_text() == "inf m/s"
    assert SummaryItem(key="v_min", value=float("-inf"), unit="m/s").display_text() == "-inf m/s"
    assert SummaryItem(key="ratio", value=float("nan")).display_text() == "nan"


def test_analysis_chart_panel_ignores_non_finite_values() -> None:
    import math

    from PySide6.QtCharts import QLineSeries, QValueAxis

    api = StudioAPI()
    table = TableDefinition(
        id="polar",
        columns=[
            TableColumn(key="alpha", label="Alpha"),
            TableColumn(key="cl", label="CL"),
        ],
        data={
            "alpha": [float("nan"), 10.0, 15.0, 20.0],
            "cl": [float("nan"), 0.2, float("inf"), 0.8],
        },
    )
    plot = PlotDefinition(
        id="cl_alpha",
        table_id="polar",
        x_column="alpha",
        series=[PlotSeriesDef(y_column="cl")],
    )
    panel = AnalysisChartPanel(api)
    try:
        panel.load_plot(plot, table)
        axes = [a for a in panel._chart_widget.axes() if isinstance(a, QValueAxis)]
        assert len(axes) == 2
        axis_x, axis_y = axes
        assert math.isfinite(axis_x.min()) and axis_x.min() < 10.0
        assert math.isfinite(axis_x.max()) and axis_x.max() > 20.0
        assert math.isfinite(axis_y.min()) and axis_y.min() < 0.2
        assert math.isfinite(axis_y.max()) and axis_y.max() > 0.8
        series = [s for s in panel._chart_widget.series() if isinstance(s, QLineSeries)]
        assert len(series) == 1
        assert series[0].count() == 2
    finally:
        panel.deleteLater()


def test_result_views_opens_plots_group_in_single_grid_tab_and_tables_stacked_vertically() -> None:
    from setuav_studio.api.events import StudioEvents
    from setuav_studio.ui.panels.results import ResultGroupView
    from setuav_studio.ui.shell.view_area import ViewArea

    get_qapp()
    project = ProjectDocument(Path("group_views.suav"), {"components": []})
    api = StudioAPI()
    api._host.set_project(project)

    t1 = TableDefinition(
        id="polar",
        title="Alpha Polar",
        columns=[
            TableColumn(key="alpha", label="Alpha", unit="deg"),
            TableColumn(key="cl", label="CL"),
            TableColumn(key="cd", label="CD"),
        ],
        data={"alpha": [0.0, 5.0], "cl": [0.1, 0.6], "cd": [0.01, 0.03]},
    )
    t2 = TableDefinition(
        id="stability",
        title="Stability",
        columns=[TableColumn(key="alpha", label="Alpha"), TableColumn(key="cm", label="Cm")],
        data={"alpha": [0.0, 5.0], "cm": [-0.02, -0.05]},
    )
    plots = {
        f"p{i}": PlotDefinition(
            id=f"p{i}",
            title=f"Plot {i}",
            table_id="polar",
            x_column="alpha",
            series=[PlotSeriesDef(y_column="cl", label=f"CL {i}")],
        )
        for i in range(1, 8)
    }
    result = SolverResult(
        solver_id="org.setuav.aero",
        config=SolverConfig(solver_id="org.setuav.aero", name="Alpha Sweep"),
        tables={"polar": t1, "stability": t2},
        plots=plots,
    )
    project.add_solver_config(result.config)  # a result belongs to an analysis
    project.add_solver_result(result)

    area = ViewArea()
    views = ResultViews(api, area)
    try:
        # Clicking the Plots group opens ONE tab with all 7 plots in the progressive 2x3 grid.
        api.set_selection({"kind": "analysis_plots_group", "result_id": result.id})
        plots_key = f"plots_group:{result.id}"
        assert views.keys == [plots_key]
        plots_group = area.view(plots_key)
        assert isinstance(plots_group, ResultGroupView)
        assert area.tabText(area.indexOf(plots_group)) == "Alpha Sweep — Plots"
        assert plots_group.layout_mode == "grid"
        assert plots_group.pane_ids() == [f"p{i}" for i in range(1, 8)]
        # 7th plot is tabified onto the 6th dock.
        assert plots_group._dock_window.tabifiedDockWidgets(plots_group._panes["p7"])

        # Re-selecting Plots focuses the existing tab without opening duplicates.
        api.set_selection({"kind": "analysis_plots_group", "result_id": result.id})
        assert views.keys == [plots_key]

        # Clicking the Tables group opens ONE tab stacking tables vertically.
        api.set_selection({"kind": "analysis_tables_group", "result_id": result.id})
        tables_key = f"tables_group:{result.id}"
        assert views.keys == [plots_key, tables_key]
        tables_group = area.view(tables_key)
        assert isinstance(tables_group, ResultGroupView)
        assert area.tabText(area.indexOf(tables_group)) == "Alpha Sweep — Tables"
        assert tables_group.layout_mode == "vertical"
        assert tables_group.pane_ids() == ["polar", "stability"]

        # The open tabs take the analysis' new name.
        api.rename_analysis(result.config.config_id, "Cruise")
        assert area.tabText(area.indexOf(tables_group)) == "Cruise — Tables"

        # Individual plot selection still opens its own dedicated tab.
        api.set_selection({"kind": "analysis_plot", "result_id": result.id, "plot_id": "p1"})
        assert views.keys == [plots_key, tables_key, f"plot:{result.id}:p1"]

        # get_chart_panel resolves plots inside an open group view when not open standalone.
        assert views.get_chart_panel(result.id, "p2") is plots_group.pane_widget("p2")

        # Plot action (reset_view) works on grouped plots too.
        api.publish(
            str(StudioEvents.ANALYSIS_PLOT_ACTION),
            {"result_id": result.id, "plot_id": "p2", "action": "reset_view"},
        )

        # Updating a plot title or removing a plot syncs into the open Plots group tab.
        result.plots["p2"].title = "Lift Curve"
        del result.plots["p7"]
        project.add_solver_result(result)
        api.notify_project_content_changed()
        assert plots_group._panes["p2"].windowTitle() == "Lift Curve"
        assert "p7" not in plots_group.pane_ids()

        # Closing all panes inside a group view automatically closes its tab.
        for tid in list(tables_group.pane_ids()):
            tables_group.remove_pane(tid)
        assert tables_key not in views.keys
    finally:
        views.clear_all()
        area.deleteLater()
