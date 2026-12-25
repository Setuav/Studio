"""Analysis tables and plots, each opened in its own tab of the view area."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject

from setuav_studio.api.events import StudioEvents
from setuav_studio.solver.results import PlotDefinition, SolverResult, TableDefinition
from setuav_studio.ui.language import shown

from .chart_panel import AnalysisChartPanel
from .result_group_view import ResultGroupView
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

    def _title(self, result: SolverResult, shown_in: PlotDefinition | TableDefinition) -> str:
        """The title of a plot or table of ``result``."""
        return shown(shown_in.title, self._api._plugin_of(result)) or shown_in.id

    def show_plot(self, result: SolverResult, plot: PlotDefinition, table: TableDefinition) -> None:
        """Open a plot in its own tab."""
        key = f"plot:{result.id}:{plot.id}"
        if self._area.show_view(key):
            return
        chart_panel = AnalysisChartPanel(
            self._api,
            auto_sync_selection=False,
            show_toolbar=False,
        )
        chart_panel.load_plot(plot, table, result)
        self._keys.add(key)
        self._area.add_view(key, self._title(result, plot), chart_panel)

    def show_table(self, result: SolverResult, table: TableDefinition) -> None:
        """Open a table in its own tab."""
        key = f"table:{result.id}:{table.id}"
        if self._area.show_view(key):
            return
        table_panel = AnalysisTablePanel(
            self._api,
            auto_sync_selection=False,
        )
        table_panel.load_table(table, result)
        self._keys.add(key)
        self._area.add_view(key, self._title(result, table), table_panel)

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
            if isinstance(widget, ResultGroupView):
                widget.clear()
            widget.deleteLater()

    def _result_label(self, result: SolverResult) -> str:
        config, project = result.config, self._api.project
        if config is not None and project is not None:
            # The analysis may have been renamed since it ran.
            config = project.solver_configs.get(config.config_id, config)
        if config is not None and config.name:
            return config.name
        return result.name or result.id

    @staticmethod
    def _plot_table(result: SolverResult, plot: PlotDefinition) -> TableDefinition | None:
        table = result.tables.get(plot.table_id)
        if table is None and result.tables:
            return next(iter(result.tables.values()))
        return table

    def _chart_panels(self, result_id: str, plot_id: str) -> list[AnalysisChartPanel]:
        panels: list[AnalysisChartPanel] = []
        standalone = self._area.view(f"plot:{result_id}:{plot_id}")
        if isinstance(standalone, AnalysisChartPanel):
            panels.append(standalone)
        group = self._area.view(f"plots_group:{result_id}")
        if isinstance(group, ResultGroupView):
            pane = group.pane_widget(plot_id)
            if isinstance(pane, AnalysisChartPanel):
                panels.append(pane)
        return panels

    def get_chart_panel(self, result_id: str, plot_id: str) -> AnalysisChartPanel | None:
        """Return an active AnalysisChartPanel for a given plot if open (standalone or grouped)."""
        panels = self._chart_panels(result_id, plot_id)
        return panels[0] if panels else None

    def _sync_plots_group_view(self, key: str, result_id: str) -> None:
        res = self._api.get_solver_result(result_id)
        group = self._area.view(key)
        if res is None or not res.plots or not isinstance(group, ResultGroupView):
            self.close_view(key)
            return
        self._area.set_view_title(
            key, self.tr("{result} — Plots").format(result=self._result_label(res))
        )
        for plot_id in list(group.pane_ids()):
            if plot_id not in res.plots:
                group.remove_pane(plot_id)
        for plot_id, plot in res.plots.items():
            table = self._plot_table(res, plot)
            if table is None:
                continue
            existing = group.pane_widget(plot_id)
            if isinstance(existing, AnalysisChartPanel):
                group.set_pane_title(plot_id, self._title(res, plot))
                existing._current_plot = plot
                existing._current_table = table
                existing.reload_plot()
            else:
                chart_panel = AnalysisChartPanel(
                    self._api,
                    auto_sync_selection=False,
                    show_toolbar=False,
                )
                chart_panel.load_plot(plot, table, res)
                group.add_pane(plot_id, self._title(res, plot), chart_panel)

    def _sync_tables_group_view(self, key: str, result_id: str) -> None:
        res = self._api.get_solver_result(result_id)
        group = self._area.view(key)
        if res is None or not res.tables or not isinstance(group, ResultGroupView):
            self.close_view(key)
            return
        self._area.set_view_title(
            key, self.tr("{result} — Tables").format(result=self._result_label(res))
        )
        for table_id in list(group.pane_ids()):
            if table_id not in res.tables:
                group.remove_pane(table_id)
        for table_id, table in res.tables.items():
            existing = group.pane_widget(table_id)
            if isinstance(existing, AnalysisTablePanel):
                group.set_pane_title(table_id, self._title(res, table))
                self._reload_table(existing, table, res)
            else:
                table_panel = AnalysisTablePanel(
                    self._api,
                    auto_sync_selection=False,
                )
                table_panel.load_table(table, res)
                group.add_pane(table_id, self._title(res, table), table_panel)

    @staticmethod
    def _reload_table(
        panel: AnalysisTablePanel, table: TableDefinition, result: SolverResult
    ) -> None:
        """Show ``table`` in ``panel`` when a script that ran again saved another."""
        if panel._current_table != table:
            panel.load_table(table, result)

    def _on_project_content_changed(self, _project: Any = None) -> None:
        """Close views of removed results, plots or tables and redraw the open plots."""
        for key in list(self._keys):
            kind, _, ids = key.partition(":")
            if kind == "plots_group":
                self._sync_plots_group_view(key, ids)
                continue
            if kind == "tables_group":
                self._sync_tables_group_view(key, ids)
                continue
            if kind == "table":
                result_id, _, table_id = ids.partition(":")
                res = self._api.get_solver_result(result_id)
                panel = self._area.view(key)
                if res is None or table_id not in res.tables:
                    self.close_view(key)
                elif isinstance(panel, AnalysisTablePanel):
                    self._reload_table(panel, res.tables[table_id], res)
                continue
            if kind != "plot":
                continue
            result_id, _, plot_id = ids.partition(":")
            res = self._api.get_solver_result(result_id)
            if res is None or plot_id not in res.plots:
                self.close_view(key)
                continue
            plot = res.plots[plot_id]
            self._area.set_view_title(key, self._title(res, plot))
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
        charts: list[AnalysisChartPanel],
        plot_id: str,
    ) -> None:
        if action == "reset_plot" and res:
            res.reset_plot(plot_id)
        for chart in charts:
            if res and plot_id in res.plots:
                plot = res.plots[plot_id]
                table = res.tables.get(plot.table_id)
                chart._current_plot = plot
                if table is not None:
                    chart._current_table = table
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
                    self.tr("Export Table Data"),
                    f"{table.id}.csv",
                    self.tr("CSV Files (*.csv);;All Files (*)"),
                )
                if file_path:
                    try:
                        res.export_table_csv(table.id, file_path, use_display_units=True)
                    except OSError as error:
                        self._api.show_status(
                            self.tr("Export failed: {error}").format(error=error), "error"
                        )
                        return
                    self._api.show_status(
                        self.tr("Table data exported to {file}").format(file=file_path),
                        "success",
                    )

    def _on_plot_action(self, payload: Any) -> None:
        """Handle user actions (reset view, export PNG, export CSV) from properties panel."""
        if not isinstance(payload, dict):
            return
        result_id = str(payload.get("result_id", ""))
        plot_id = str(payload.get("plot_id", ""))
        action = str(payload.get("action", ""))

        charts = self._chart_panels(result_id, plot_id)
        chart = charts[0] if charts else None
        res = self._api.get_solver_result(result_id)

        if action in ("reset_plot", "reset_view"):
            self._handle_reset_action(action, res, charts, plot_id)
        elif action == "export_png":
            self._handle_export_png_action(res, chart, result_id, plot_id)
        elif action == "export_csv":
            self._handle_export_csv_action(res, chart, plot_id)

    def _open_plots_group(self, result: SolverResult) -> None:
        """Open all plots of a solver result inside one tab using the 2x3 progressive grid."""
        if not result.plots:
            self._api.show_status(self.tr("No plots available for this analysis."), "info", 2000)
            return
        key = f"plots_group:{result.id}"
        if self._area.show_view(key):
            return
        group = ResultGroupView(layout_mode="grid")
        for plot_id, plot in result.plots.items():
            table = self._plot_table(result, plot)
            if table is None:
                continue
            chart_panel = AnalysisChartPanel(
                self._api,
                auto_sync_selection=False,
                show_toolbar=False,
            )
            chart_panel.load_plot(plot, table, result)
            group.add_pane(plot_id, self._title(result, plot), chart_panel)
        if not group.pane_ids():
            group.deleteLater()
            self._api.show_status(self.tr("No plots available for this analysis."), "info", 2000)
            return
        group.emptied.connect(lambda: self.close_view(key))
        self._keys.add(key)
        self._area.add_view(
            key,
            self.tr("{result} — Plots").format(result=self._result_label(result)),
            group,
        )

    def _open_tables_group(self, result: SolverResult) -> None:
        """Open all tables of a solver result stacked vertically inside one tab."""
        if not result.tables:
            self._api.show_status(self.tr("No tables available for this analysis."), "info", 2000)
            return
        key = f"tables_group:{result.id}"
        if self._area.show_view(key):
            return
        group = ResultGroupView(layout_mode="vertical")
        for table_id, table in result.tables.items():
            table_panel = AnalysisTablePanel(
                self._api,
                auto_sync_selection=False,
            )
            table_panel.load_table(table, result)
            group.add_pane(table_id, self._title(result, table), table_panel)
        group.emptied.connect(lambda: self.close_view(key))
        self._keys.add(key)
        self._area.add_view(
            key,
            self.tr("{result} — Tables").format(result=self._result_label(result)),
            group,
        )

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
