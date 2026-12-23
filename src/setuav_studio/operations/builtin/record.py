"""The project's records: listing, adding and removing them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import INVALID_VALUE, OperationError, api_errors
from .component import _symbol, _text

if TYPE_CHECKING:
    from ..session import Session


def _summary(session: Session, record: dict[str, Any]) -> dict[str, Any]:
    record_type = session.api.get_record_type(str(record.get("type") or ""))
    return {
        "name": str(record.get("id") or "").replace("-", "_"),
        "id": record.get("id"),
        "label": record.get("name") or (record_type.name if record_type else None),
        "type": record.get("type"),
        "target": _symbol(session, record.get("target")),
    }


def _list(session: Session, inputs: dict[str, Any]) -> list[dict[str, Any]]:
    session.require_project()
    target = session.names.component(inputs["target"]).id if inputs["target"] else None
    return [
        _summary(session, r) for r in session.api.records(target=target, type_id=inputs["type"])
    ]


def _add(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    target = session.names.component(inputs["target"]).id if inputs["target"] else None
    with api_errors():
        record = api.add_record(inputs["type"], target, name=inputs["name"], id=inputs["id"])
    # Each value as field.set would take it, so the record holds only what its fields take.
    for key, value in (inputs["values"] or {}).items():
        field = next((f for f in api.record_fields(record) if f.key == key), None)
        if field is None:
            import difflib

            keys = [f.key for f in api.record_fields(record)]
            raise OperationError(
                INVALID_VALUE,
                f"A {inputs['type']} has no field {key!r}",
                closest=difflib.get_close_matches(str(key), keys),
                fields=keys,
            )
        with api_errors():
            api.set_field(record, key, value)
    return _summary(session, session.require_project().get_record(record["id"]) or record)


def _remove(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    item = session.names.item(inputs["record"])
    if item.kind != "record":
        raise OperationError(
            INVALID_VALUE, f"{item.name} is a component; component.remove removes it"
        )
    session.api.remove_record(item.id)
    return {"removed": item.name}


OPERATIONS = (
    OperationContribution(
        "record.list",
        "List Records",
        "The project's records, or those about `target` or of `type`: the name formulas "
        "use, the id, the type and the component it is about.",
        _list,
        inputs=(_text("target", "Target", optional=True), _text("type", "Type", optional=True)),
    ),
    OperationContribution(
        "record.add",
        "Add Record",
        "Add a record of `type` about the component `target` (none for a project-wide "
        "type), with `values` for its fields as field.set takes them; the others start as "
        "Studio's own menus start them. Formulas name it by `id`, by default the "
        "component's and its type's, as main_wing_spar.",
        _add,
        inputs=(
            _text("type", "Type"),
            _text("target", "Target", optional=True),
            _text("name", "Name", optional=True),
            _text("id", "Id", optional=True),
            ParameterField(
                key="values",
                label="Values",
                field_type=dict,
                default=None,
                optional=True,
                allow_formula=False,
            ),
        ),
        mutates=True,
    ),
    OperationContribution(
        "record.remove",
        "Remove Record",
        "Remove a record by the name formulas use, or #<id>.",
        _remove,
        inputs=(_text("record", "Record"),),
        mutates=True,
    ),
)

__all__ = ["OPERATIONS"]
