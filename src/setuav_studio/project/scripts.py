"""A project's scripts, and what scripts saved in it.

The scripts are in ``data["scripts"]``, by their names, ``{"spans.py": {"text": ...}}``.
The tables and charts of a script are a solver result of its own in
``data["script_results"]``, so Studio shows and edits them as it does an analysis's.

A script's id is whose it is and its name: ``project/spans.py`` is the project's own, and
``registered/report.py`` a file registered with Studio, which runs on any project.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from setuav_studio.solver.results import PlotDefinition, SolverResult, TableDefinition

#: The ``solver_id`` of what a script saved.
SCRIPT = "script"

#: What a new script starts with.
NEW_SCRIPT = """from setuav_studio import Project

project = Project.active()
"""


def script_id(name: str, *, registered: bool = False) -> str:
    """The id of the script ``name``."""
    return f"{'registered' if registered else 'project'}/{name}"


def name_of(script: str) -> str:
    """The name of ``script``, an id."""
    return script.partition("/")[2]


def is_registered(script: str) -> bool:
    """Whether ``script``, an id, is one registered with Studio."""
    return script.startswith("registered/")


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
    "NEW_SCRIPT",
    "SCRIPT",
    "is_registered",
    "name_of",
    "result_id",
    "script_id",
    "script_result",
    "scripts_of",
]
