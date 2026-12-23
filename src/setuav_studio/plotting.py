"""Charts of an analysis's tables, drawn with Matplotlib, for scripts::

from setuav_studio.plotting import plot

table = result.tables.level_flight
axes = plot(table.velocity, table.power_required, table.power_available)
axes.figure.savefig("power.png")
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from matplotlib.axes import Axes

    from setuav_studio.script.results import Column


def plot(x: Column, *columns: Column) -> Axes:
    """Draw ``columns`` over ``x`` on a chart of its own, its axes titled with their
    names and units, and return the chart's Matplotlib axes, to change or to save."""
    from matplotlib import pyplot

    _, axes = pyplot.subplots()
    for column in columns:
        axes.plot(x.numbers, column.numbers, label=column.label)
    axes.set_xlabel(x.label)
    if len(columns) == 1:
        axes.set_ylabel(columns[0].label)
    else:
        axes.legend()
    axes.grid(visible=True, alpha=0.3)
    return axes


__all__ = ["plot"]
