"""Charts of a table's columns, which ``plot`` shows and ``save`` keeps in the project."""

from __future__ import annotations

import atexit
import math
from collections.abc import Sequence
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.kinds import Choice, Choices
from setuav_studio.model.appearance import is_hex_color
from setuav_studio.solver.results import (
    PLOT_AXES,
    PLOT_PALETTE,
    PLOT_STYLES,
    PlotDefinition,
    PlotSeriesDef,
    TableDefinition,
)

from .tables import Column, Failed

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure


class Curve:
    """A curve of a chart: a table's column, and how it is drawn::

        Curve(table.mass, label="Mass", style=Curve.style.dashed, axis=Curve.axis.right)

    Without a ``label`` it has the column's title, and without a ``color``, as
    ``"#ef4444"``, the next one of Studio's.
    """

    style = Choices(PLOT_STYLES)
    axis = Choices(PLOT_AXES)

    def __init__(
        self,
        column: Column,
        *,
        label: str | None = None,
        color: str | None = None,
        style: Choice = style.solid,
        axis: Choice = axis.left,
    ) -> None:
        if not isinstance(column, Column):
            raise TypeError(f"A curve is of a table's column, not {column!r}")
        if color is not None and not is_hex_color(color):
            raise ValueError(f"A curve's color is as '#ef4444', not {color!r}")
        for given, choices in ((style, Curve.style), (axis, Curve.axis)):
            if given not in choices:
                raise ValueError(f"A curve takes one of {choices!r}, not {given!r}")
        self.column = column
        self._series = PlotSeriesDef(
            y_column=column._column.key,
            label=column._column.label if label is None else label,
            style=style.value,
            color=color,
            axis=axis.value,
        )


class Chart:
    """Curves over a column of the same table::

        Chart("Effect of the span", x=table.span, curves=[table.stall, Curve(table.mass)])

    The axes are titled with their columns and units, or with ``x_label``, ``y_label``
    and, on the right, ``y2_label``. ``valid`` is a column of true and false: where it
    is false the chart is shaded.

    @throws ValueError The columns are not of one table.
    """

    def __init__(
        self,
        title: str,
        /,
        *,
        x: Column,
        curves: Sequence[Column | Curve],
        x_label: str | None = None,
        y_label: str | None = None,
        y2_label: str | None = None,
        valid: Column | None = None,
    ) -> None:
        drawn = [curve if isinstance(curve, Curve) else Curve(curve) for curve in curves]
        if not drawn:
            raise ValueError(f"{title!r} has no curves")
        columns = [x, *(curve.column for curve in drawn), *([] if valid is None else [valid])]
        table = x._table
        if table is None or any(column._table != table for column in columns):
            raise ValueError(
                f"The columns of {title!r} are not of one table; put them in a Table first"
            )
        self._table: TableDefinition = table
        self._plot = PlotDefinition(
            title,
            title,
            table.id,
            x._column.key,
            [
                replace(series, color=series.color or PLOT_PALETTE[index % len(PLOT_PALETTE)])
                for index, series in enumerate(curve._series for curve in drawn)
            ],
            x_label,
            y_label,
            y2_label,
            None if valid is None else valid._column.key,
        )

    def to_png(self, path: str | Path) -> None:
        """Draw the chart to the PNG file ``path``."""
        from matplotlib.figure import Figure

        figure = Figure(layout="constrained")
        _draw(self, figure)
        figure.savefig(path, format="png", dpi=150)

    def __repr__(self) -> str:
        curves = ", ".join(str(series.label) for series in self._plot.series)
        return f"{self._plot.title}: {curves}"


def plot(chart: Chart) -> None:
    """Show ``chart`` in a window of its own. The script goes on, and its process stays
    until the windows it opened are closed."""
    from matplotlib import pyplot

    if not isinstance(chart, Chart):
        raise TypeError(f"plot shows a Chart, not {chart!r}")
    figure = pyplot.figure(chart._plot.title, layout="constrained", clear=True)
    _draw(chart, figure)
    if figure.canvas.required_interactive_framework is not None:
        figure.show()
        atexit.unregister(pyplot.show)
        atexit.register(pyplot.show)


_LINES = {"solid": "-", "dashed": "--", "dotted": ":"}


def _draw(chart: Chart, figure: Figure) -> None:
    """Draw ``chart`` on ``figure`` as Studio does, in the units the user set there."""
    table, plot = chart._table, chart._plot
    left = figure.add_subplot()
    sides: dict[str, Axes] = {"left": left}
    if any(series.axis == "right" for series in plot.series):
        sides["right"] = left.twinx()
    x = _numbers(table, plot.x_column)
    lines = [
        sides[series.axis].plot(
            x,
            _numbers(table, series.y_column),
            _LINES[series.style],
            color=series.color,
            label=series.label,
        )[0]
        for series in plot.series
    ]
    left.set_title(plot.title)
    left.set_xlabel(plot.x_label or _header(table, plot.x_column))
    for side, label in (("left", plot.y_label), ("right", plot.y2_label)):
        first = next((series for series in plot.series if series.axis == side), None)
        if first is not None:
            sides[side].set_ylabel(label or _header(table, first.y_column))
    left.legend(handles=lines)
    left.grid(visible=True, alpha=0.3)
    if plot.valid_column is not None:
        points = sorted(
            (value, isinstance(valid, Failed) or bool(valid))
            for value, valid in zip(x, table.get_column(plot.valid_column), strict=True)
            if math.isfinite(value)
        )
        places = [value for value, _ in points]
        # The shade reaches halfway to the points beside.
        edges = [*places[:1], *((a + b) / 2 for a, b in pairwise(places)), *places[-1:]]
        for (_, valid), (low, high) in zip(points, pairwise(edges), strict=True):
            if not valid:
                left.axvspan(low, high, color="0.5", alpha=0.2, linewidth=0)


def _numbers(table: TableDefinition, key: str) -> list[Any]:
    """The column ``key`` with a gap where it has no number."""
    values = table.get_column_display_values(key)
    return [
        float("nan") if value is None or isinstance(value, Failed) else value for value in values
    ]


def _header(table: TableDefinition, key: str) -> str:
    column = table.get_column_def(key)
    return column.header_text(use_display_units=True) if column is not None else key


__all__ = ["Chart", "Curve", "plot"]
