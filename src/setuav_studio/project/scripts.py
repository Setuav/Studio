"""A project's scripts, and what scripts saved in it.

The scripts are in ``data["scripts"]``, by their names, ``{"spans.py": {"text": ...}}``.
The tables and charts of a script are a solver result of its own in
``data["script_results"]``, so Studio shows and edits them as it does an analysis's.

A script's id is where it is kept and its name: ``project/spans.py`` is the project's
own, and ``mine/report.py`` a file of the user's My Scripts, which run on any project.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from setuav_studio.solver.results import PlotDefinition, SolverResult, TableDefinition

#: The ``solver_id`` of what a script saved.
SCRIPT = "script"


def script_id(name: str, *, mine: bool = False) -> str:
    """The id of the script ``name``."""
    return f"{'mine' if mine else 'project'}/{name}"


def name_of(script: str) -> str:
    """The name of ``script``, an id."""
    return script.partition("/")[2]


def is_mine(script: str) -> bool:
    """Whether ``script``, an id, is one of My Scripts."""
    return script.startswith("mine/")


def scripts_of(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The scripts in project ``data`` by name, in the order they were added."""
    scripts = data.get("scripts")
    return scripts if isinstance(scripts, dict) else {}


def result_id(script: str) -> str:
    """The id of the result that has what ``script`` saved."""
    return f"{SCRIPT}:{script}"


def script_result(
    script: str, tables: dict[str, TableDefinition], plots: dict[str, PlotDefinition]
) -> SolverResult:
    """The result of what ``script`` saved."""
    from setuav_studio.solver.base import SolverConfig
    from setuav_studio.solver.results import SolverResult

    name = name_of(script)
    config = SolverConfig(SCRIPT, name, config_id=script)
    return SolverResult(SCRIPT, config, id=result_id(script), name=name, tables=tables, plots=plots)


__all__ = [
    "SCRIPT",
    "is_mine",
    "name_of",
    "result_id",
    "script_id",
    "script_result",
    "scripts_of",
]
