"""Opening, creating, saving and checking the project, and undoing its edits."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import CONFLICT, FAILED, INVALID_VALUE, OperationError

if TYPE_CHECKING:
    from setuav_studio.api.problem import Problem
    from setuav_studio.project import ProjectDocument

    from ..session import Session

_PATH = ParameterField(key="path", label="Path", field_type=str, default="", allow_formula=False)


def info(project: ProjectDocument) -> dict[str, Any]:
    """What a caller needs to know of ``project``."""
    return {
        "name": project.name,
        "path": str(project.path),
        "modified": project.modified,
        "read_only": project.read_only,
        "components": len(project.data.get("components") or ()),
        "records": len(project.records),
        "analyses": len(project.solver_configs),
        "plugins": [
            str(p.get("id")) for p in project.data.get("plugins") or () if isinstance(p, dict)
        ],
        "plugin_issues": list(project.plugin_issues),
        "format_warning": project.format_warning,
    }


def _new(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    from setuav_studio.project import create_project

    path = Path(inputs["path"]).expanduser()
    current = session.project
    if current is not None and current.modified:
        raise OperationError(CONFLICT, f"{current.name} has unsaved changes; save it first")
    if path.exists():
        raise OperationError(CONFLICT, f"{path} already exists; open it or choose another path")
    project = create_project(path)
    session.api._host.set_project(project)
    return info(project)


def _open(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    return info(session.open(inputs["path"]))


def _save(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    from setuav_studio.project import ProjectSaveError, save_project

    project = session.require_project()
    target = inputs["path"] or None
    if target is None and project.untitled:
        raise OperationError(INVALID_VALUE, f"{project.name} has no file yet; give a path")
    try:
        save_project(project, target, api=session.api)
    except ProjectSaveError as error:
        raise OperationError(FAILED, str(error)) from error
    project.untitled = False
    session.api._host.mark_project_saved()
    return info(project)


def _info(session: Session, _inputs: dict[str, Any]) -> dict[str, Any]:
    return info(session.require_project())


def problems(session: Session) -> list[Problem]:
    """What Studio reports of the open project: what plugins found, constraints that do
    not hold, formulas that fail and plugins that are missing."""
    from setuav_studio.api.problem import Problem
    from setuav_studio.model.constraint import ConstraintChecker

    project = session.require_project()
    checked = ConstraintChecker().check_all(project.data, api=session.api)
    return [
        *session.api.plugin_problems(),
        *(
            Problem(
                id=f"constraint:{result.id}",
                title=result.name,
                message=result.message or f"Rule violated: {result.expression}",
                severity=result.problem_severity,
                source="Constraint",
                target=result.id,
            )
            for result in checked
            if result.problem_severity is not None
        ),
        *(
            Problem(
                id=f"formula:{d.get('component_id', '')}:{d.get('path', '')}",
                title=str(d.get("path", "")),
                message=str(d.get("message", "")),
                severity=str(d.get("severity", "error")),
                source="Formula",
                target=d.get("component_id") or None,
            )
            for d in project.expression_diagnostics
        ),
        *(
            Problem(
                id=f"plugin:{number}",
                title="Plugins",
                message=issue,
                severity="error",
                source="Plugins",
            )
            for number, issue in enumerate(project.plugin_issues)
        ),
    ]


def _validate(session: Session, _inputs: dict[str, Any]) -> dict[str, Any]:
    found = [
        {
            "severity": problem.severity,
            "source": problem.source,
            "title": problem.title,
            "message": problem.message,
            "target": problem.target,
        }
        for problem in problems(session)
    ]
    return {"valid": not any(p["severity"] == "error" for p in found), "problems": found}


def _undo(session: Session, _inputs: dict[str, Any]) -> dict[str, str]:
    api = session.api
    text = api.undo_text
    if not text:
        raise OperationError(CONFLICT, "Nothing to undo")
    api.undo()
    return {"undone": text}


def _redo(session: Session, _inputs: dict[str, Any]) -> dict[str, str]:
    api = session.api
    text = api.redo_text
    if not text:
        raise OperationError(CONFLICT, "Nothing to redo")
    api.redo()
    return {"redone": text}


OPERATIONS = (
    OperationContribution(
        "project.new",
        "New Project",
        "Create an empty project to be saved at `path` and make it the open one. "
        "Returns the project's info.",
        _new,
        inputs=(_PATH,),
    ),
    OperationContribution(
        "project.open",
        "Open Project",
        "Open the .suav project at `path`, "
        "upgraded and evaluated with the active plugins. Returns the project's info.",
        _open,
        inputs=(_PATH,),
    ),
    OperationContribution(
        "project.save",
        "Save Project",
        "Save the open project, at `path` when given (Save As). Returns its info.",
        _save,
        inputs=(
            ParameterField(
                key="path",
                label="Path",
                field_type=str,
                default="",
                optional=True,
                allow_formula=False,
            ),
        ),
        mutates=True,
        undoable=False,
    ),
    OperationContribution(
        "project.info",
        "Project Info",
        "The open project's name, path, whether it has unsaved changes or is read-only, "
        "how many components, records and analyses it has, and the plugins it needs.",
        _info,
    ),
    OperationContribution(
        "project.validate",
        "Validate Project",
        "The open project's problems: formula errors, broken references, plugins it "
        "lacks, and those plugins report. `valid` is false when any is an error.",
        _validate,
    ),
    OperationContribution(
        "project.undo",
        "Undo",
        "Undo the last edit of the open project. Returns what was undone.",
        _undo,
        mutates=True,
        undoable=False,
    ),
    OperationContribution(
        "project.redo",
        "Redo",
        "Redo the last undone edit of the open project. Returns what was redone.",
        _redo,
        mutates=True,
        undoable=False,
    ),
)

__all__ = ["OPERATIONS", "info"]
