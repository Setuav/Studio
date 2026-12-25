"""Project document lifecycle, persistence, archive packaging, and validation."""

from __future__ import annotations

from setuav_studio.project.document import (
    ProjectChangedError,
    ProjectDocument,
    ProjectOpenError,
    ProjectSaveError,
    create_project,
    open_project,
    save_project,
)
from setuav_studio.project.evaluator import recompute_project_expressions
from setuav_studio.project.validation import (
    Issue,
    validate_project,
)

__all__ = [
    "Issue",
    "ProjectChangedError",
    "ProjectDocument",
    "ProjectOpenError",
    "ProjectSaveError",
    "create_project",
    "open_project",
    "recompute_project_expressions",
    "save_project",
    "validate_project",
]
