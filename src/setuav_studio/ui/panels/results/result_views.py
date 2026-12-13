"""Analysis tables and plots, each opened in its own tab of the view area."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject

from setuav_studio.api.events import StudioEvents
from setuav_studio.solver.results import PlotDefinition, SolverResult, TableDefinition

from .chart_panel import AnalysisChartPanel
from .table_panel import AnalysisTablePanel

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.shell.view_area import ViewArea


class ResultViews(QObject):
    """Opens the selected analysis table or plot as a tab of the view area, or
    brings its tab forward when it is already open."""

    def __init__(self, api: StudioAPI, area: ViewArea) -> None:
        super().__init__(area)
        self._api = api
        self._area = area
        self._keys: set[str] = set()
        area.view_closed.connect(self._on_view_closed)
        self._api.on_selection_changed(self._on_selection_changed)
        self._api.on_project_changed(self._on_project_changed)
        self._api.on_project_content_changed(self._on_project_content_changed)
        self._api.subscribe(str(StudioEvents.ANALYSIS_PLOT_ACTION), self._on_plot_action)

    @property
    def keys(self) -> list[str]:
        """Keys of the open result views, in tab order."""
        return [key for key in self._area.view_keys() if key in self._keys]

    def show_plot(self, result: SolverResult, plot: PlotDefinition, table: TableDefinition) -> None:
        """Open a plot in its own tab."""
        key = f"plot:{result.id}:{plot.id}"
        if self._area.show_view(key):
            return
        chart_panel = AnalysisChartPanel(
            self._api,
            auto_sync_selection=False,
            show_close_button=False,
            show_toolbar=False,
        )
        chart_panel.load_plot(plot, table, result)
        self._keys.add(key)
        self._area.add_view(key, plot.title or plot.id, chart_panel)

    def show_table(self, result: SolverResult, table: TableDefinition) -> None:
        """Open a table in its own tab."""
        key = f"table:{result.id}:{table.id}"
        if self._area.show_view(key):
            return
        table_panel = AnalysisTablePanel(
            self._api,
            auto_sync_selection=False,
            show_close_button=False,
        )
        table_panel.load_table(table, result)
        self._keys.add(key)
        self._area.add_view(key, table.title or table.id, table_panel)

    def close_view(self, key: str) -> None:
        if key in self._keys:
            self._area.close_view(key)

    def clear_all(self) -> None:
        """Close every open table and plot."""
        for key in list(self._keys):
            self._area.close_view(key)

    def _on_view_closed(self, key: str, widget: QObject) -> None:
        if key in self._keys:
            self._keys.discard(key)
            widget.deleteLater()

    def get_chart_panel(self, result_id: str, plot_id: str) -> AnalysisChartPanel | None:
        """Return the active AnalysisChartPanel instance for a given plot if open."""
        widget = self._area.view(f"plot:{result_id}:{plot_id}")
        return widget if isinstance(widget, AnalysisChartPanel) else None

    def _on_project_content_changed(self, _project: Any = None) -> None:
        """Close views of removed results, plots or tables and redraw the open plots."""
        for key in list(self._keys):
            kind, _, ids = key.partition(":")
            if kind == "table":
                result_id, _, table_id = ids.partition(":")
                res = self._api.get_solver_result(result_id)
                if res is None or table_id not in res.tables:
                    self.close_view(key)
                continue
            if kind != "plot":
                continue
            result_id, _, plot_id = ids.partition(":")
            res = self._api.get_solver_result(result_id)
            if res is None or plot_id not in res.plots:
                self.close_view(key)
                continue
            plot = res.plots[plot_id]
            self._area.set_view_title(key, plot.title or plot.id)
            chart = self._area.view(key)
            if isinstance(chart, AnalysisChartPanel):
                table = res.tables.get(plot.table_id)
                chart._current_plot = plot
                if table is not None:
                    chart._current_table = table
                chart.reload_plot()

    def _handle_reset_action(
        self,
        action: str,
        res: SolverResult | None,
        chart: AnalysisChartPanel | None,
        plot_id: str,
    ) -> None:
        if action == "reset_plot" and res:
            res.reset_plot(plot_id)
        if chart and res and plot_id in res.plots:
            plot = res.plots[plot_id]
            table = res.tables.get(plot.table_id)
            chart._current_plot = plot
            if table is not None:
                chart._current_table = table
            chart.reload_plot()
        elif chart:
            chart.reload_plot()

    def _handle_export_png_action(
        self,
        res: SolverResult | None,
        chart: AnalysisChartPanel | None,
        result_id: str,
        plot_id: str,
    ) -> None:
        if chart:
            chart.export_png()
        elif res and plot_id in res.plots:
            plot = res.plots[plot_id]
            table = res.tables.get(plot.table_id)
            if table:
                self.show_plot(res, plot, table)
                c = self.get_chart_panel(result_id, plot_id)
                if c:
                    c.export_png()

    def _handle_export_csv_action(
        self,
        res: SolverResult | None,
        chart: AnalysisChartPanel | None,
        plot_id: str,
    ) -> None:
        if chart:
            chart.export_csv()
        elif res and plot_id in res.plots:
            table = res.tables.get(res.plots[plot_id].table_id)
            if table:
                from PySide6.QtWidgets import QFileDialog

                file_path, _ = QFileDialog.getSaveFileName(
                    self._area,
                    "Export Table Data",
                    f"{table.id}.csv",
                    "CSV Files (*.csv);;All Files (*)",
                )
                if file_path:
                    res.export_table_csv(table.id, file_path, use_display_units=True)
                    self._api.show_status(f"Table data exported to {file_path}", "success")

    def _on_plot_action(self, payload: Any) -> None:
        """Handle user actions (reset view, export PNG, export CSV) from properties panel."""
        if not isinstance(payload, dict):
            return
        result_id = str(payload.get("result_id", ""))
        plot_id = str(payload.get("plot_id", ""))
        action = str(payload.get("action", ""))

        chart = self.get_chart_panel(result_id, plot_id)
        res = self._api.get_solver_result(result_id)

        if action in ("reset_plot", "reset_view"):
            self._handle_reset_action(action, res, chart, plot_id)
        elif action == "export_png":
            self._handle_export_png_action(res, chart, result_id, plot_id)
        elif action == "export_csv":
            self._handle_export_csv_action(res, chart, plot_id)

    def _open_plots_group(self, result: SolverResult) -> None:
        """Open all plots of a solver result, bringing the first forward."""
        if not result.plots:
            self._api.show_status("No plots available for this analysis.", "info", 2000)
            return
        first: str | None = None
        for plot in result.plots.values():
            table = result.tables.get(plot.table_id)
            if table is None and result.tables:
                table = next(iter(result.tables.values()))
            if table:
                self.show_plot(result, plot, table)
                first = first or f"plot:{result.id}:{plot.id}"
        if first is not None:
            self._area.show_view(first)

    def _open_tables_group(self, result: SolverResult) -> None:
        """Open all tables of a solver result, bringing the first forward."""
        if not result.tables:
            self._api.show_status("No tables available for this analysis.", "info", 2000)
            return
        for table in result.tables.values():
            self.show_table(result, table)
        self._area.show_view(f"table:{result.id}:{next(iter(result.tables))}")

    def _on_selection_changed(self, selection: Any | None) -> None:
        """Open the selected table or plot, or every one of a selected group."""
        if not isinstance(selection, dict):
            return
        kind = selection.get("kind")
        result = self._api.get_solver_result(str(selection.get("result_id", "")))
        if not result:
            return
        if kind == "analysis_plot":
            plot_id = str(selection.get("plot_id", ""))
            if plot_id in result.plots:
                plot = result.plots[plot_id]
                table = result.tables.get(plot.table_id)
                if table:
                    self.show_plot(result, plot, table)
        elif kind == "analysis_table":
            table_id = str(selection.get("table_id", ""))
            if table_id in result.tables:
                self.show_table(result, result.tables[table_id])
        elif kind == "analysis_plots_group":
            self._open_plots_group(result)
        elif kind == "analysis_tables_group":
            self._open_tables_group(result)

    def _on_project_changed(self, _project: Any) -> None:
        """Close every table and plot when the project is switched or closed."""
        self.clear_all()


__all__ = ["ResultViews"]
