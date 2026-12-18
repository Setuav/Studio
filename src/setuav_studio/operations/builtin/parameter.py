"""The project's parameters: the named numbers and formulas formulas use."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import INVALID_VALUE, NOT_FOUND, OperationError, api_errors
from .component import _text

if TYPE_CHECKING:
    from ..session import Session


def _described(session: Session, name: str) -> dict[str, Any]:
    from setuav_studio.units.quantities import QUANTITIES

    found = next((p for p in session.api.parameters() if p["name"] == name), None)
    if found is None:
        import difflib

        names = [p["name"] for p in session.api.parameters()]
        raise OperationError(
            NOT_FOUND, f"No parameter {name!r}", closest=difflib.get_close_matches(name, names)
        )
    quantity = QUANTITIES.get(found["quantity"] or "")
    return {**found, "unit": quantity.base_unit_id if quantity else None}


def _list(session: Session, _inputs: dict[str, Any]) -> list[dict[str, Any]]:
    session.require_project()
    return [_described(session, p["name"]) for p in session.api.parameters()]


def _set(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    name, value, formula = inputs["name"], inputs["value"], inputs["formula"]
    if value is not None and formula is not None:
        raise OperationError(INVALID_VALUE, "Give either a value or a formula")
    if value is None and formula is None and inputs["quantity"] is None:
        raise OperationError(INVALID_VALUE, "Give a value, a formula or a quantity")
    with api_errors():
        if value is not None or formula is not None:
            api.set_parameter(name, value, formula=formula)
        if inputs["quantity"] is not None:
            api.set_parameter_quantity(name.strip(), inputs["quantity"] or None)
    return _described(session, name.strip())


def _remove(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    with api_errors():
        session.api.remove_parameter(inputs["name"])
    return {"removed": inputs["name"]}


OPERATIONS = (
    OperationContribution(
        "parameter.list",
        "List Parameters",
        "The project's parameters as they resolve now: value in the base unit of their "
        "quantity, formula, quantity and error.",
        _list,
    ),
    OperationContribution(
        "parameter.set",
        "Set Parameter",
        "Set the parameter `name`, adding it when not there, to `value` (a number in the "
        "base unit of its quantity) or `formula`; `quantity` (length, mass, ...; '' for "
        "none) gives what it measures. A parameter that would not resolve is refused.",
        _set,
        inputs=(
            _text("name", "Name"),
            ParameterField(
                key="value", label="Value", default=None, optional=True, allow_formula=False
            ),
            _text("formula", "Formula", optional=True),
            _text("quantity", "Quantity", optional=True),
        ),
        mutates=True,
    ),
    OperationContribution(
        "parameter.remove",
        "Remove Parameter",
        "Remove the parameter `name`; formulas that use it then report it missing.",
        _remove,
        inputs=(_text("name", "Name"),),
        mutates=True,
    ),
)

__all__ = ["OPERATIONS"]
