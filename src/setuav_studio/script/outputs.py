"""What a project's outputs made, as a script reads it."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .results import Result

if TYPE_CHECKING:
    from setuav_studio.solver.results import SolverResult

    from .project import Project


class Output(Result):
    """An output of a :class:`Project`, such as a 3D print: what its steps gave, a later
    step's in place of an earlier one's, and their files."""

    def __init__(self, project: Project, output_id: str) -> None:
        super().__init__(None)
        self._project = project
        self._id = output_id

    def _get(self) -> SolverResult:
        session = self._project.session
        results = session.api.output_results(session.names.output(f"#{self._id}"))
        last = results[-1]
        last.summary = {key: item for each in results for key, item in each.summary.items()}
        last.tables = {key: table for each in results for key, table in each.tables.items()}
        return last

    @property
    def name(self) -> str:
        """The name Studio shows it by."""
        session = self._project.session
        return str(session.api.outputs()[session.names.output(f"#{self._id}")]["name"])

    def save_files(self, folder: str | Path) -> None:
        """Save its files into ``folder``, those of each step in a folder of its name,
        replacing what is there."""
        self._project.session.run("output.save_files", output=f"#{self._id}", folder=str(folder))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Output) and other._where() == self._where()

    def __hash__(self) -> int:
        return hash(self._where())

    def _where(self) -> tuple[int, str]:
        return id(self._project), self._id

    def __dir__(self) -> list[str]:
        return ["name", "save_files", "tables", *self._get().summary]


__all__ = ["Output"]
