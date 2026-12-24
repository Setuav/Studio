"""The project a script runs on, and what the script keeps in it."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from setuav_studio.project.scripts import result_id, script_result
from setuav_studio.solver.results import TableDefinition

from .charts import Chart
from .tables import Table

if TYPE_CHECKING:
    from .project import Project


@dataclass
class Run:
    """The script ``script``, an id such as ``project/spans.py``, run on ``project``."""

    project: Project
    script: str
    #: Whether Studio runs it: the project is then a copy of the one open there, which
    #: takes what the script changed once it ended.
    in_studio: bool = False
    #: Whether the script asked for that project to be saved.
    saves: bool = False


_run: Run | None = None


def begin(run: Run) -> None:
    """Make ``run`` the one of this process, without what the script saved before."""
    global _run
    _run = run
    document = run.project.document
    if document.get_solver_result(result_id(run.script)) is not None:
        run.project.session.api.edit_project(
            f"Run {run.script}", lambda: document.data["script_results"].pop(result_id(run.script))
        )


def settle(run: Run) -> None:
    """Mark what the script saved as of the design as it is now; it is out of date once
    that changes."""
    from setuav_studio.solver.chain import project_state

    kept = run.project.document.data.get("script_results", {}).get(result_id(run.script))
    if kept is not None:
        kept["fingerprint"] = project_state(run.project.document)


def saved_by_studio(project: Project) -> bool:
    """Note that the script saves ``project``; False when it is not Studio's to save."""
    if _run is None or _run.project is not project:
        return False
    settle(_run)
    _run.saves = True
    return _run.in_studio


def active() -> Run:
    """The run of this process.

    @throws RuntimeError The script was not run on a project.
    """
    if _run is None:
        raise RuntimeError(
            "No project is active: run the script in Studio, or with "
            "`setuav-studio script SCRIPT.py PROJECT.suav`"
        )
    return _run


def save(item: Table | Chart) -> None:
    """Keep a table or a chart in the active project, where Studio lists it under the
    script. It has the title it was made with, numbered when the script keeps another of
    that title. The table a chart is of is kept with it."""
    if not isinstance(item, Table | Chart):
        raise TypeError(f"save keeps a Table or a Chart, not {item!r}")
    run = active()
    document = run.project.document
    kept = document.get_solver_result(result_id(run.script))
    tables = {} if kept is None else dict(kept.tables)
    plots = {} if kept is None else dict(kept.plots)
    title = _same(item._table, tables) or _numbered(item._table.title, tables)
    tables[title] = replace(item._table, id=title, title=title)
    if isinstance(item, Chart):
        plot = replace(item._plot, table_id=title)
        title = _numbered(plot.title, plots)
        plots[title] = replace(plot, id=title, title=title)
    result = script_result(run.script, tables, plots)
    run.project.session.api.edit_project(
        f"Save {title}", lambda: document.add_solver_result(result)
    )


def _same(table: TableDefinition, kept: Mapping[str, TableDefinition]) -> str | None:
    """The id of ``table`` among those ``kept``."""
    return next(
        (
            key
            for key, other in kept.items()
            if (other.columns, other.data) == (table.columns, table.data)
        ),
        None,
    )


def _numbered(title: str, taken: Collection[str]) -> str:
    """``title``, or ``title 2``, ``title 3``... when it is ``taken``."""
    number, found = 1, title
    while found in taken:
        number += 1
        found = f"{title} {number}"
    return found


__all__ = ["Run", "active", "begin", "save"]
