"""The fields of a propulsor: how it is mounted and spins, its motor and its propeller.

The motor's and propeller's catalog values come with the pick from the catalog and are
read-only; their masses are set once one is picked. Picking a thrust direction or a
configuration turns the propulsor to it; picking a motor type gives it that type's
dimensions.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model.appearance import is_hex_color
from setuav_studio.model.expression import set_expression

from ..models.propulsor import (
    PropulsorModel,
    has_motor,
    has_propeller,
    motor_geometry_keys,
    motor_type_parameters,
    orientation_for_thrust,
    propulsion_mode,
    thrust_direction,
)

_MODEL = {field.key: field for field in PropulsorModel.get_scalar_fields()}

# The values a pick from the catalog sets.
MOTOR_CATALOG_KEYS = (
    "motor_manufacturer",
    "motor_model",
    "motor_kv",
    "motor_resistance",
    "motor_no_load_current",
    "motor_max_current",
)
PROPELLER_CATALOG_KEYS = (
    "propeller_catalog_id",
    "propeller_diameter",
    "propeller_pitch",
    "propeller_blade_count",
)
COLOR_KEYS = ("motor_color", "motor_accent_color", "propeller_color")


def _turn(component: dict[str, Any], direction: str, mode: str) -> None:
    """Turn the propulsor to thrust along ``direction`` as a ``mode`` propulsor."""
    rotation = component["transform"]["rotation"]
    for axis, angle in zip(
        ("roll", "pitch", "yaw"), orientation_for_thrust(direction, mode), strict=True
    ):
        rotation[axis] = angle
        set_expression(rotation, axis, None)


def _set_thrust_direction(component: dict[str, Any], value: Any, _components: Any) -> None:
    parameters = component["parameters"]
    parameters["thrust_direction"] = value
    _turn(component, value, propulsion_mode(parameters))


def _set_propulsion_mode(component: dict[str, Any], value: Any, _components: Any) -> None:
    parameters = component["parameters"]
    parameters["propulsion_mode"] = value
    _turn(component, thrust_direction(parameters), value)


def _set_motor_type(component: dict[str, Any], value: Any, _components: Any) -> None:
    """Give the motor ``value``'s type and that type's dimensions."""
    parameters = component["parameters"]
    dimensions = motor_type_parameters(str(value))
    for key in dimensions:
        set_expression(parameters, key, None)
    parameters.update(dimensions)


THRUST_DIRECTION = replace(
    _MODEL["thrust_direction"], allow_formula=False, apply=_set_thrust_direction
)
PROPULSION_MODE = replace(
    _MODEL["propulsion_mode"], allow_formula=False, apply=_set_propulsion_mode
)
MOTOR_TYPE = replace(_MODEL["motor_type"], allow_formula=False, apply=_set_motor_type)
ASSEMBLY = (
    THRUST_DIRECTION,
    PROPULSION_MODE,
    _MODEL["rotation_direction"],
    _MODEL["symmetry"],
    _MODEL["mirror_rotation"],
    _MODEL["show_arrows"],
)
# The deriver keeps the mirror in step with the symmetry.
MIRROR = replace(_MODEL["mirror"], readonly=True)
COLORS = {key: replace(_MODEL[key], optional=True, allow_formula=False) for key in COLOR_KEYS}
_READ_ONLY = {
    key: replace(_MODEL[key], readonly=True)
    for key in (*MOTOR_CATALOG_KEYS, *PROPELLER_CATALOG_KEYS, "motor_mass", "propeller_mass")
}


def motor_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The motor's catalog values and its mass, set once it is picked."""
    picked = has_motor(component.get("parameters") or {})
    return (
        *(_READ_ONLY[key] for key in MOTOR_CATALOG_KEYS),
        _MODEL["motor_mass"] if picked else _READ_ONLY["motor_mass"],
    )


def motor_geometry_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The motor's type and the dimensions that type has."""
    parameters = component.get("parameters") or {}
    if MOTOR_TYPE.chosen(parameters) is None:
        return (MOTOR_TYPE,)
    return (MOTOR_TYPE, *(_MODEL[key] for key in motor_geometry_keys(parameters)))


def propeller_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The propeller's catalog values and its mass, set once it is picked."""
    picked = has_propeller(component.get("parameters") or {})
    return (
        *(_READ_ONLY[key] for key in PROPELLER_CATALOG_KEYS),
        _MODEL["propeller_mass"] if picked else _READ_ONLY["propeller_mass"],
    )


def propulsor_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a propulsor as it is now."""
    return (
        *ASSEMBLY,
        MIRROR,
        *motor_fields(component),
        *motor_geometry_fields(component),
        *propeller_fields(component),
        *COLORS.values(),
    )


def check_propulsor(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a color that is not ``#RRGGBB``."""
    for key in COLOR_KEYS:
        color = component["parameters"].get(key)
        if color is not None and not is_hex_color(color):
            raise ValueError(f"{_MODEL[key].label} {color!r} is not a #RRGGBB color")
