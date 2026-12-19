"""Operations on a lifting surface's sections: splitting one, adding one at the tip and
deleting one. They are no field edits: each changes how many sections there are."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from typing import TYPE_CHECKING, Any

from setuav_studio.api import OperationContribution, ParameterField
from setuav_studio.operations import INVALID_VALUE, OperationError, api_errors

from .engine.lifting_surface_layout import append_section, delete_section, split_section
from .fields.lifting_surface import check_lifting_surface

if TYPE_CHECKING:
    from setuav_studio.operations import Session

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"

_WING = ParameterField(
    key="component", label="Lifting Surface", field_type=str, default="", allow_formula=False
)
_INDEX = ParameterField(
    key="index", label="Section", field_type=int, default=0, min_value=0, allow_formula=False
)


def _wing(session: Session, name: str) -> dict[str, Any]:
    item = session.names.component(name)
    component = session.require_project().get_component(item.id)
    if component is None or component.get("type") != _LIFTING_SURFACE_TYPE:
        raise OperationError(INVALID_VALUE, f"{item.name} is not a lifting surface")
    return component


def _sections(wing: dict[str, Any]) -> list[dict[str, Any]]:
    return wing["parameters"]["geometry"]["sections"]


def _section_index(wing: dict[str, Any], index: int) -> int:
    if index >= len(_sections(wing)):
        raise OperationError(
            INVALID_VALUE, f"{wing.get('name') or wing['id']} has no section {index}"
        )
    return index


def _edit(
    session: Session,
    wing: dict[str, Any],
    description: str,
    change: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Change the wing's geometry as one edit, refused when the wing cannot be laid out
    from it; return how many sections the wing has now."""
    api = session.api
    trial = deepcopy(wing)
    components = {str(c["id"]): c for c in session.require_project().data["components"]}
    with api_errors():
        change(trial["parameters"]["geometry"])
        check_lifting_surface(trial, components)
    api.edit_component(wing, description, lambda: change(wing["parameters"]["geometry"]))
    return {"sections": len(_sections(wing))}


def _split(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    wing = _wing(session, inputs["component"])
    index = _section_index(wing, inputs["index"])
    return _edit(
        session,
        wing,
        f"Split section {index}",
        lambda geometry: split_section(geometry["root"], geometry["sections"], index),
    )


def _append(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    wing = _wing(session, inputs["component"])
    return _edit(
        session, wing, "Add section", lambda geometry: append_section(geometry["sections"])
    )


def _delete(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    wing = _wing(session, inputs["component"])
    index = _section_index(wing, inputs["index"])
    return _edit(
        session,
        wing,
        f"Delete section {index}",
        lambda geometry: delete_section(geometry["sections"], index),
    )


OPERATIONS = (
    OperationContribution(
        "lifting_surface.split_section",
        "Split Section",
        "Split section `index` (0 at the root) of the lifting surface `component` into two "
        "halves meeting at its mean chord; returns how many sections it has.",
        _split,
        inputs=(_WING, _INDEX),
        mutates=True,
    ),
    OperationContribution(
        "lifting_surface.append_section",
        "Add Section",
        "Add a section at the tip of the lifting surface `component`, continuing its tip "
        "section's angles and airfoil; returns how many sections it has.",
        _append,
        inputs=(_WING,),
        mutates=True,
    ),
    OperationContribution(
        "lifting_surface.delete_section",
        "Delete Section",
        "Delete section `index` (0 at the root) of the lifting surface `component`; the "
        "sections after it move inboard. Returns how many sections it has.",
        _delete,
        inputs=(_WING, _INDEX),
        mutates=True,
    ),
)
