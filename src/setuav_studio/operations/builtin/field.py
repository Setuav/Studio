"""The parameter fields of components and records: reading and setting them."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import INVALID_VALUE, OperationError, api_errors
from .describe import field_info

if TYPE_CHECKING:
    from ..names import FieldRef
    from ..session import Session


def _state(session: Session, ref: FieldRef) -> dict[str, Any]:
    """``ref``'s description with its value, in its unit, and its formula."""
    api = session.api
    return {
        "name": ref.name,
        **field_info(ref.field),
        "value": deepcopy(api.get_field(ref.item.data, ref.field.key)),
        "formula": api.field_formula(ref.item.data, ref.field.key),
    }


def _list(session: Session, inputs: dict[str, Any]) -> list[dict[str, Any]]:
    names = session.names
    item = names.item(inputs["item"])
    return [
        _state(session, names.field(f"#{item.id}.{place.key}"))
        for field in session.api.fields(item.data)
        for place in field.with_cells(item.data)
    ]


def _get(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    return _state(session, session.names.field(inputs["field"]))


def _set(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    ref = session.names.field(inputs["field"])
    formula = inputs["formula"]
    if inputs["value"] is not None and formula is not None:
        raise OperationError(INVALID_VALUE, "Give a value or a formula, not both")
    with api_errors():
        session.api.set_field(ref.item.data, ref.field.key, inputs["value"], formula=formula)
    return _state(session, ref)


_ITEM_HELP = "a component or record by the name formulas use, or #<id>"

OPERATIONS = (
    OperationContribution(
        "field.list",
        "List Fields",
        f"The fields of `item` ({_ITEM_HELP}) as they are now, a table followed by its "
        "cells, each with its value in its unit and its formula, if any.",
        _list,
        inputs=(
            ParameterField(
                key="item", label="Item", field_type=str, default="", allow_formula=False
            ),
        ),
    ),
    OperationContribution(
        "field.get",
        "Get Field",
        "One field, `<item>.<key>` (main_wing.span), or a table's cell, rows from 0 "
        "(main_wing.sections[0].span): its value in its unit, its formula and what it "
        "takes.",
        _get,
        inputs=(
            ParameterField(
                key="field", label="Field", field_type=str, default="", allow_formula=False
            ),
        ),
    ),
    OperationContribution(
        "field.set",
        "Set Field",
        "Set the field `<item>.<key>` to `value`, a plain number in the field's unit "
        "(text, true/false, or rows for a table as the field takes), or to `formula`, "
        "written as the editors show formulas. A value clears the formula; no value (null) "
        "empties an optional field, which then follows from the others or its default.",
        _set,
        inputs=(
            ParameterField(
                key="field", label="Field", field_type=str, default="", allow_formula=False
            ),
            ParameterField(
                key="value",
                label="Value",
                field_type=object,
                default=None,
                optional=True,
                allow_formula=False,
            ),
            ParameterField(
                key="formula",
                label="Formula",
                field_type=str,
                default=None,
                optional=True,
                allow_formula=False,
            ),
        ),
        mutates=True,
    ),
)

__all__ = ["OPERATIONS"]
