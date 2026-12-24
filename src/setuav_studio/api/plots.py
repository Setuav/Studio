"""Editing the plots of a result."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .editing import EditingAPI

if TYPE_CHECKING:
    from setuav_studio.solver.results import PlotDefinition, SolverResult, TableDefinition


class PlotsAPI(EditingAPI):
    """The plots of results and their series."""

    def add_plot(self, result_id: str, table_id: str | None = None) -> str:
        """Add a plot of the table ``table_id`` of the result ``result_id``, its first
        table when None: its first column against the next one no plot of the table
        shows yet; return the plot's id.

        @throws KeyError The project has no such result, or the result no such table.
        @throws ValueError The table has no columns.
        """
        from setuav_studio.solver.results import PlotSeriesDef

        result = self._project_result(result_id)
        table_id = table_id or next(iter(result.tables), "")
        table = result.tables.get(table_id)
        if table is None:
            raise KeyError(f"{result_id} has no table {table_id!r}")
        if not table.columns:
            raise ValueError(f"The table {table_id!r} has no columns to plot")
        x = table.columns[0]
        shown = {
            s.y_column for p in result.plots.values() if p.table_id == table_id for s in p.series
        }
        y = next((c for c in table.columns[1:] if c.key not in shown), table.columns[-1])
        number = len(result.plots) + 1
        while f"{table_id}_plot_{number}" in result.plots:
            number += 1
        plot_id = f"{table_id}_plot_{number}"
        title = f"{y.label} vs {x.label}"
        self._edit_result(
            result_id,
            f"Add plot '{title}'",
            lambda r: r.add_plot(
                plot_id=plot_id,
                table_id=table_id,
                x_column=x.key,
                series=[PlotSeriesDef(y_column=y.key, label=f"{y.label} Curve")],
                title=title,
            ),
        )
        return plot_id

    def set_plot(
        self, result_id: str, plot_id: str, *, title: str | None = None, x_column: str | None = None
    ) -> None:
        """Set the title and the x column of a plot, as one undoable edit.

        @throws KeyError No such result, plot or column.
        @throws ValueError The title is empty.
        """
        plot, table = self._plot(result_id, plot_id)
        if title is not None and not title.strip():
            raise ValueError("A plot's title cannot be empty")
        if x_column is not None and table.get_column_def(x_column) is None:
            raise KeyError(f"{table.id} has no column {x_column!r}")

        def change(result: SolverResult) -> None:
            target = result.plots[plot_id]
            if title is not None:
                target.title = title.strip()
            if x_column is not None:
                target.x_column = x_column

        self._edit_result(result_id, f"Edit plot '{plot.title}'", change)

    def reset_plot(self, result_id: str, plot_id: str) -> None:
        """Put a plot back as its analysis made it, as one undoable edit.

        @throws KeyError No such result or plot.
        """
        self._plot(result_id, plot_id)
        self._edit_result(result_id, "Reset plot", lambda r: r.reset_plot(plot_id))

    def remove_plot(self, result_id: str, plot_id: str) -> None:
        """Remove a plot of a result, as one undoable edit.

        @throws KeyError No such result or plot.
        """
        plot, _ = self._plot(result_id, plot_id)
        self._edit_result(result_id, f"Delete plot '{plot.title}'", lambda r: r.plots.pop(plot_id))

    def add_plot_series(self, result_id: str, plot_id: str) -> int:
        """Add a series to a plot, of a column it does not show yet, in the next color;
        return its index.

        @throws KeyError No such result or plot.
        """
        from setuav_studio.solver.results import PLOT_PALETTE, PlotSeriesDef

        plot, table = self._plot(result_id, plot_id)
        used = {s.y_column for s in plot.series}
        column = next(
            (c for c in table.columns if c.key not in used and c.key != plot.x_column),
            table.columns[0],
        )
        series = PlotSeriesDef(
            y_column=column.key,
            label=column.label,
            color=PLOT_PALETTE[len(plot.series) % len(PLOT_PALETTE)],
        )
        self._edit_result(result_id, "Add curve", lambda r: r.plots[plot_id].series.append(series))
        return len(plot.series)

    def set_plot_series(
        self,
        result_id: str,
        plot_id: str,
        index: int,
        *,
        y_column: str | None = None,
        label: str | None = None,
        color: str | None = None,
        style: str | None = None,
    ) -> None:
        """Set what series ``index`` of a plot shows and how, as one undoable edit. A
        series labelled as its column takes the new column's label.

        @throws KeyError No such result, plot or column.
        @throws ValueError The plot has no such series, or the color or style is not
            one a series takes.
        """
        from setuav_studio.model.appearance import is_hex_color
        from setuav_studio.solver.results import PLOT_STYLES

        plot, table = self._plot(result_id, plot_id)
        if not 0 <= index < len(plot.series):
            raise ValueError(f"{plot.title} has no curve {index + 1}")
        if y_column is not None and table.get_column_def(y_column) is None:
            raise KeyError(f"{table.id} has no column {y_column!r}")
        if color is not None and not is_hex_color(color):
            raise ValueError(f"Expected a #RRGGBB color, got {color!r}")
        if style is not None and style not in PLOT_STYLES:
            raise ValueError(f"A curve's style is one of {', '.join(PLOT_STYLES)}, not {style!r}")

        def change(result: SolverResult) -> None:
            series = result.plots[plot_id].series[index]
            if y_column is not None and y_column != series.y_column:
                old = table.get_column_def(series.y_column)
                if not series.label or series.label in (series.y_column, old and old.label):
                    new = table.get_column_def(y_column)
                    series.label = new.label if new is not None else y_column
                series.y_column = y_column
            if label is not None:
                series.label = label
            if color is not None:
                series.color = color
            if style is not None:
                series.style = style

        self._edit_result(result_id, "Edit curve", change)

    def remove_plot_series(self, result_id: str, plot_id: str, index: int) -> None:
        """Remove series ``index`` of a plot, as one undoable edit.

        @throws KeyError No such result or plot.
        @throws ValueError The plot has no such series, or it is its last one.
        """
        plot, _ = self._plot(result_id, plot_id)
        if not 0 <= index < len(plot.series):
            raise ValueError(f"{plot.title} has no curve {index + 1}")
        if len(plot.series) == 1:
            raise ValueError(f"{plot.title} keeps its last curve")
        self._edit_result(result_id, "Remove curve", lambda r: r.plots[plot_id].series.pop(index))

    def _project_result(self, result_id: str) -> SolverResult:
        result = self._require_project().get_solver_result(result_id)
        if result is None:
            raise KeyError(f"No result {result_id!r} in the project")
        return result

    def _plot(self, result_id: str, plot_id: str) -> tuple[PlotDefinition, TableDefinition]:
        result = self._project_result(result_id)
        plot = result.plots.get(plot_id)
        table = result.tables.get(plot.table_id) if plot is not None else None
        if plot is None or table is None:
            raise KeyError(f"{result_id} has no plot {plot_id!r}")
        return plot, table

    def _edit_result(
        self, result_id: str, description: str, change: Callable[[SolverResult], object]
    ) -> None:
        """Apply ``change`` to a copy of the project's result ``result_id`` and keep the
        copy, as one undoable edit, so no one holds a result changed outside undo."""
        from setuav_studio.solver.results import SolverResult

        project = self._require_project()
        copy = SolverResult.from_dict(self._project_result(result_id).to_dict())
        change(copy)
        self.edit_project(description, lambda: project.add_solver_result(copy))
