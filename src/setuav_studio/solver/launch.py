"""Whether an analysis can be added and run."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

    from .base import AbstractSolver


def analysis_available(api: StudioAPI, solver_cls: type[AbstractSolver]) -> bool:
    """Whether an analysis of ``solver_cls`` can be added to the open project and run."""
    project = api.project
    return project is not None and solver_cls.unmet_requirement(project) is None
