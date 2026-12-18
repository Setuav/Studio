"""The component and record types a project can hold."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import NOT_FOUND, OperationError
from .describe import field_info

if TYPE_CHECKING:
    from ..session import Session


def _list(session: Session, _inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    return {
        "components": [
            {
                "type": t.id,
                "name": t.name,
                "category": t.category,
                "subpart": t.subpart,
                "attaches_to": list(t.attachable_targets) if t.attachable_targets else None,
            }
            for t in api.component_types()
        ],
        "records": [
            {
                "type": t.id,
                "name": t.name,
                "project_wide": t.project_wide,
                "single": t.single,
                "targets": list(t.targets),
            }
            for t in api.record_types()
        ],
        "analyses": [
            {
                "solver": solver_id,
                "name": solver_cls.LABEL or solver_id,
                "inputs": dict(solver_cls.INPUTS),
            }
            for solver_id in api.solver_ids()
            if (solver_cls := api.get_solver_class(solver_id)) is not None
        ],
    }


def _get(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    from setuav_studio.model.component import Component

    api = session.api
    type_id = inputs["type"]
    record_type = api.get_record_type(type_id)
    if record_type is not None:
        fields = record_type.fields
        return {
            "type": type_id,
            "kind": "record",
            "name": record_type.name,
            # Fields that follow a record's own values are listed with the record.
            "fields": None if callable(fields) else [field_info(f) for f in fields],
        }
    component_type = api.get_component_type(type_id)
    if component_type is None:
        import difflib

        known = [t.id for t in api.component_types()] + [t.id for t in api.record_types()]
        raise OperationError(
            NOT_FOUND, f"No type {type_id!r}", closest=difflib.get_close_matches(type_id, known)
        )
    model = component_type.model
    has_model = isinstance(model, type) and issubclass(model, Component)
    return {
        "type": type_id,
        "kind": "component",
        "name": component_type.name,
        "fields": (
            None
            if component_type.fields is not None or not has_model
            else [field_info(f) for f in model.get_fields()]
        ),
    }


OPERATIONS = (
    OperationContribution(
        "types.list",
        "List Types",
        "The component, record and analysis types the active plugins give: their ids, "
        "names, and where they can go. Component and record fields come from types.get.",
        _list,
    ),
    OperationContribution(
        "types.get",
        "Get Type",
        "The fields of the component or record type `type`: key, kind, unit, limits, "
        "options and default. `fields` is null when they follow each item's own values; "
        "field.list gives them for one item.",
        _get,
        inputs=(
            ParameterField(
                key="type", label="Type", field_type=str, default="", allow_formula=False
            ),
        ),
    ),
)

__all__ = ["OPERATIONS"]
