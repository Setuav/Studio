"""What scripts keep in a project: the tables and charts they saved, those of each as a
solver result of its own in ``data["script_results"]``, so Studio shows and edits them
as it does an analysis's.

A script is named by where it is kept and its file name, ``project/spans.py`` or
``mine/report.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from setuav_studio.solver.results import PlotDefinition, SolverResult, TableDefinition

#: The ``solver_id`` of what a script saved.
SCRIPT = "script"


def result_id(script: str) -> str:
    """The id of the result that has what ``script`` saved."""
    return f"{SCRIPT}:{script}"


def script_result(
    script: str, tables: dict[str, TableDefinition], plots: dict[str, PlotDefinition]
) -> SolverResult:
    """The result of what ``script`` saved."""
    from setuav_studio.solver.base import SolverConfig
    from setuav_studio.solver.results import SolverResult

    name = script.partition("/")[2]
    config = SolverConfig(SCRIPT, name, config_id=script)
    return SolverResult(SCRIPT, config, id=result_id(script), name=name, tables=tables, plots=plots)


__all__ = ["SCRIPT", "result_id", "script_result"]
