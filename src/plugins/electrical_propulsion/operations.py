"""Operations on propulsors: searching the motor and propeller catalogs, and picking a
propulsor's motor or propeller from them. A pick sets the catalog's values, which are
not set field by field."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from setuav_studio.api import OperationContribution, ParameterField
from setuav_studio.model.expression import set_expression
from setuav_studio.operations import INVALID_VALUE, NOT_FOUND, OperationError

from .catalog import (
    MOTOR_SEARCH_LIMIT,
    motor_parameters,
    propeller_parameters,
    search_motors,
    search_propellers,
)
from .database import get_motor_database, get_propeller_entry
from .models.propulsor import PROPULSOR_TYPE

if TYPE_CHECKING:
    from setuav_studio.operations import Session


def _text(key: str, label: str, *, optional: bool = False) -> ParameterField:
    return ParameterField(
        key=key,
        label=label,
        field_type=str,
        default="",
        optional=optional,
        allow_formula=False,
    )


_PROPULSOR = _text("component", "Propulsor")
_QUERY = _text("query", "Search", optional=True)


def _propulsor(session: Session, name: str) -> dict[str, Any]:
    item = session.names.component(name)
    component = session.require_project().get_component(item.id)
    if component is None or component.get("type") != PROPULSOR_TYPE:
        raise OperationError(INVALID_VALUE, f"{item.name} is not a propulsor")
    return component


def _pick(
    session: Session, component: dict[str, Any], description: str, parameters: dict[str, Any]
) -> None:
    """Set the propulsor's ``parameters`` as one edit; their formulas go."""

    def change() -> None:
        stored = component["parameters"]
        for key in parameters:
            set_expression(stored, key, None)
        stored.update(parameters)

    session.api.edit_component(component, description, change)


def _find_motors(_session: Session, inputs: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"id": motor.id, **motor_parameters(motor)}
        for motor in search_motors(inputs["query"], inputs["manufacturer"])
    ]


def _find_propellers(_session: Session, inputs: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"id": propeller.metadata.id, **propeller_parameters(propeller)}
        for propeller in search_propellers(inputs["query"])
    ]


def _pick_motor(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    component = _propulsor(session, inputs["component"])
    motor = get_motor_database().get(inputs["motor"])
    if motor is None:
        raise OperationError(NOT_FOUND, f"No motor {inputs['motor']!r} in the catalog")
    parameters = motor_parameters(motor)
    _pick(session, component, f"Pick motor '{motor.name}'", parameters)
    return parameters


def _pick_propeller(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    component = _propulsor(session, inputs["component"])
    propeller = get_propeller_entry(inputs["propeller"])
    if propeller is None:
        raise OperationError(NOT_FOUND, f"No propeller {inputs['propeller']!r} in the catalog")
    parameters = propeller_parameters(propeller)
    _pick(session, component, f"Pick propeller '{propeller.metadata.id}'", parameters)
    return parameters


OPERATIONS = (
    OperationContribution(
        "propulsor.find_motors",
        "Find Motors",
        f"The first {MOTOR_SEARCH_LIMIT} catalog motors of `manufacturer` (any when empty) "
        "whose manufacturer, name or id hold every word of `query`, with their id and the "
        "values a pick sets.",
        _find_motors,
        inputs=(_QUERY, _text("manufacturer", "Manufacturer", optional=True)),
        mutates=False,
    ),
    OperationContribution(
        "propulsor.find_propellers",
        "Find Propellers",
        "The catalog propellers whose manufacturer, model or id hold every word of `query`, "
        "with their id and the values a pick sets.",
        _find_propellers,
        inputs=(_QUERY,),
        mutates=False,
    ),
    OperationContribution(
        "propulsor.pick_motor",
        "Pick Motor",
        "Make the catalog motor with id `motor` the motor of the propulsor `component`: its "
        "manufacturer, model, KV, resistance, currents and mass. Returns them.",
        _pick_motor,
        inputs=(_PROPULSOR, _text("motor", "Motor")),
        mutates=True,
    ),
    OperationContribution(
        "propulsor.pick_propeller",
        "Pick Propeller",
        "Make the catalog propeller with id `propeller` the propeller of the propulsor "
        "`component`: its diameter, pitch and blades; its mass stays. Returns them.",
        _pick_propeller,
        inputs=(_PROPULSOR, _text("propeller", "Propeller")),
        mutates=True,
    ),
)
