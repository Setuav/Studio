"""Picking a propulsor's motor or propeller from the catalogs. A pick sets the catalog's
values, which are not set field by field."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from setuav_studio.api import CatalogContribution, OperationContribution, ParameterField
from setuav_studio.model.expression import set_expression
from setuav_studio.operations import INVALID_VALUE, NOT_FOUND, OperationError

from .catalog import (
    motor_parameters,
    motor_titles,
    propeller_parameters,
    propeller_titles,
)
from .components import Propulsor
from .database import get_motor_database, get_propeller_entry
from .propulsor import PROPULSOR_TYPE

if TYPE_CHECKING:
    from setuav_studio.operations import Session


def _motor_values(motor_id: str) -> dict[str, Any]:
    """The propulsor parameters a pick of the motor ``motor_id`` sets."""
    motor = get_motor_database().get(motor_id)
    if motor is None:
        raise OperationError(NOT_FOUND, f"No motor {motor_id!r} in the catalog")
    return motor_parameters(motor)


def _propeller_values(propeller_id: str) -> dict[str, Any]:
    """The propulsor parameters a pick of the propeller ``propeller_id`` sets."""
    propeller = get_propeller_entry(propeller_id)
    if propeller is None:
        raise OperationError(NOT_FOUND, f"No propeller {propeller_id!r} in the catalog")
    return propeller_parameters(propeller)


_VALUES = {"motor": _motor_values, "propeller": _propeller_values}


def _pick(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    item = session.names.component(inputs["record"])
    component = session.require_project().get_component(item.id)
    if component is None or component.get("type") != PROPULSOR_TYPE:
        raise OperationError(INVALID_VALUE, f"{item.name} is not a propulsor")
    part, entry = inputs["path"], inputs["entry"]
    parameters = _VALUES[part](entry)

    def change() -> None:
        stored = component["parameters"]
        for key in parameters:
            set_expression(stored, key, None)
        stored.update(parameters)

    session.api.edit_component(component, f"Pick {part} '{entry}'", change)
    return parameters


def _text(key: str, label: str, **kind: Any) -> ParameterField:
    return ParameterField(
        key=key, label=label, field_type=str, default="", allow_formula=False, **kind
    )


PICK = OperationContribution(
    "propulsor.pick",
    "Pick Motor or Propeller",
    "Make the catalog entry with id `entry` the motor or the propeller, as `path` says, of the "
    "propulsor `record`: a motor's manufacturer, model, KV, resistance, currents and mass, or a "
    "propeller's diameter, pitch and blades; its mass stays. Returns them.",
    _pick,
    inputs=(
        _text("record", "Propulsor"),
        replace(_text("path", "Part", options=tuple(_VALUES)), default="motor"),
        _text("entry", "Catalog Entry"),
    ),
    mutates=True,
)

OPERATIONS = (PICK,)


def _catalog(name: str, part: str, titles: Any, *keys: str) -> CatalogContribution:
    """The catalog of the propulsor's ``part``, whose entries have the values a pick sets."""
    return CatalogContribution(
        name,
        titles,
        PICK.id,
        named=False,
        fields=tuple(replace(getattr(Propulsor, f"{part}_{key}"), key=key) for key in keys),
        values=lambda entry: {
            key.removeprefix(f"{part}_"): value for key, value in _VALUES[part](entry).items()
        },
        sets=(PROPULSOR_TYPE, part),
    )


# What scripts pick from: ``setuav_studio.catalog.motors``.
CATALOGS = (
    _catalog(
        "motors",
        "motor",
        motor_titles,
        *("manufacturer", "model", "kv", "resistance", "no_load_current", "max_current", "mass"),
    ),
    _catalog("propellers", "propeller", propeller_titles, "diameter", "pitch", "blade_count"),
)
