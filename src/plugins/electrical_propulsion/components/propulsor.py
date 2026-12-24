"""The propulsor: an electric motor with the propeller on its shaft."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component
from setuav_studio.model.appearance import is_hex_color
from setuav_studio.model.expression import set_expression

from ..propulsor import (
    MIRROR_ROTATION_COUNTER,
    MIRROR_ROTATION_OPTIONS,
    MOTOR_TYPE_DIMENSIONS,
    MOTOR_TYPE_NONE,
    MOTOR_TYPE_OPTIONS,
    PROPULSION_MODE_OPTIONS,
    PROPULSION_MODE_PULLER,
    PROPULSOR_TYPE,
    ROTATION_CCW,
    ROTATION_DIRECTION_OPTIONS,
    THRUST_DIRECTION_OPTIONS,
    has_motor,
    has_propeller,
    motor_geometry_keys,
    motor_type_parameters,
    orientation_for_thrust,
    propulsion_mode,
    thrust_direction,
)

_COLORS = ("motor_color", "motor_accent_color", "propeller_color")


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


def _choice(label: str, default: str, options: Any, tooltip: str, apply: Any = None) -> Any:
    return ParameterField(
        label=label,
        field_type=str,
        default=default,
        options=options,
        allow_formula=False,
        tooltip=tooltip,
        apply=apply,
    )


def _from_catalog(label: str, field_type: type = float, **kind: Any) -> ParameterField:
    """A value of the motor or propeller picked from the catalog."""
    return ParameterField(label=label, field_type=field_type, default=None, readonly=True, **kind)


def _mass(tooltip: str = "") -> ParameterField:
    return ParameterField(
        label="Mass",
        quantity="mass",
        default=None,
        min_value=0.0,
        max_value=1e5,
        decimals=1,
        tooltip=tooltip,
    )


def _length(label: str, tooltip: str = "", *, min_value: float = 0.1) -> ParameterField:
    return ParameterField(
        label=label,
        quantity="length",
        default=None,
        min_value=min_value,
        max_value=500.0,
        decimals=1,
        tooltip=tooltip,
    )


def _color(label: str, tooltip: str) -> ParameterField:
    return ParameterField(
        label=label,
        field_type=str,
        default=None,
        optional=True,
        allow_formula=False,
        tooltip=tooltip,
    )


class Propulsor(Component):
    """An electric motor and the propeller on its shaft, each picked from the catalogs.

    A new propulsor has neither, and their values are empty until they are picked; then
    those of the catalog are read-only and their masses are set. Setting the thrust
    direction or the configuration turns the propulsor to it, and setting the motor's
    type gives it that type's dimensions. The component's mass is that of its motor and
    propeller.
    """

    COMPONENT_TYPE = PROPULSOR_TYPE

    thrust_direction = _choice(
        "Thrust Direction",
        "-x",
        THRUST_DIRECTION_OPTIONS,
        "Target thrust axis in the parent frame (-X is forward, +Z is up).",
        _set_thrust_direction,
    )
    propulsion_mode = _choice(
        "Configuration",
        PROPULSION_MODE_PULLER,
        PROPULSION_MODE_OPTIONS,
        "Puller pulls away from the motor; Pusher pushes toward the motor.",
        _set_propulsion_mode,
    )
    rotation_direction = _choice(
        "Rotation",
        ROTATION_CCW,
        ROTATION_DIRECTION_OPTIONS,
        "Spin direction viewed from the shaft tip looking toward the motor (top-down for vertical rotors).",
    )
    mirror_rotation = _choice(
        "Mirror Spin",
        MIRROR_ROTATION_COUNTER,
        MIRROR_ROTATION_OPTIONS,
        "Counter-Rotating cancels torque on bilateral pairs; Co-Rotating uses identical propellers.",
    )
    show_arrows = ParameterField(
        label="Show Arrows",
        field_type=bool,
        default=True,
        tooltip="Show 3D rotation and thrust direction arrows in the viewport.",
    )

    motor_manufacturer = _from_catalog("Manufacturer", str)
    motor_model = _from_catalog("Model", str)
    motor_kv = _from_catalog(
        "Velocity Constant (KV)",
        unit="RPM/V",
        decimals=0,
        tooltip="Motor velocity constant in revolutions per minute per volt.",
    )
    motor_resistance = _from_catalog(
        "Winding Resistance (Rm)",
        quantity="resistance",
        decimals=4,
        tooltip="Phase-to-phase winding resistance.",
    )
    motor_no_load_current = _from_catalog(
        "No-Load Current (I0)",
        quantity="current",
        tooltip="No-load current at the reference test voltage.",
    )
    motor_max_current = _from_catalog(
        "Max Current", quantity="current", decimals=1, tooltip="Maximum continuous motor current."
    )
    motor_mass = _mass()

    motor_type = _choice(
        "Motor Type",
        MOTOR_TYPE_NONE,
        MOTOR_TYPE_OPTIONS,
        "Closed Can: a long can on a flat base. Open Bell: a short bell on a base with feet.",
        _set_motor_type,
    )
    motor_body_diameter = _length("Body Diameter")
    motor_body_length = _length("Body Length", "Length of the can or bell, without shaft and base.")
    motor_base_height = _length("Base Height", "From the back of the bell to the mounting face.")
    motor_shaft_diameter = _length("Shaft Diameter")
    motor_shaft_length = _length("Shaft Length", "From the front of the body to the shaft's tip.")
    motor_boss_diameter = _length("Rear Boss Diameter", "Bearing boss under the motor base.")
    motor_boss_height = _length("Rear Boss Height", "0 for no boss.", min_value=0.0)
    motor_bolt_spacing_a = _length("Bolt Spacing A", "Between the two bolts on the first diagonal.")
    motor_bolt_spacing_b = _length(
        "Bolt Spacing B", "Between the two bolts on the second diagonal."
    )
    motor_bolt_circle = _length("Bolt Circle", "Diameter of the circle through the four bolts.")
    motor_bolt_diameter = _length("Bolt Diameter", "Thread of the mounting bolts: 3 for M3.")
    motor_x_mount = ParameterField(
        label="X Mount",
        field_type=bool,
        default=False,
        tooltip="The X-shaped adapter plate between the motor and the airframe.",
    )
    motor_x_mount_span = _length("X Mount Hole Span", "Between opposite airframe holes.")
    motor_x_mount_thickness = _length("X Mount Thickness")
    motor_x_mount_arm_width = _length("X Mount Arm Width")
    motor_x_mount_hole_diameter = _length("X Mount Hole")

    propeller_catalog_id = _from_catalog(
        "Catalog Entry",
        str,
        tooltip="PyThrust catalog entry of the propeller's thrust and power data.",
    )
    propeller_diameter = _from_catalog("Diameter", quantity="length", decimals=1)
    propeller_pitch = _from_catalog("Pitch", quantity="length", decimals=1)
    propeller_blade_count = _from_catalog("Blades", int, decimals=0)
    propeller_mass = _mass("The catalog has no propeller masses; enter the propeller's own.")

    motor_color = _color("Body Color", "Motor side/bell housing color (#RRGGBB).")
    motor_accent_color = _color("Top Color", "Motor front cap/ring accent color (#RRGGBB).")
    propeller_color = _color("Color", "Propeller hub and blade color (#RRGGBB).")

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """Its fields, with the dimensions the motor's type has; the masses read-only
        while nothing is picked."""
        parameters = component.get("parameters") or {}
        known = cls.motor_type.chosen(parameters) is not None
        return _fields_of(
            cls,
            motor_geometry_keys(parameters) if known else (),
            has_motor(parameters),
            has_propeller(parameters),
        )


@functools.cache
def _fields_of(
    cls: type[Propulsor], dimensions: tuple[str, ...], motor: bool, propeller: bool
) -> tuple[ParameterField, ...]:
    unused = {key for keys in MOTOR_TYPE_DIMENSIONS.values() for key in keys}.difference(dimensions)
    unset = {
        key for key, picked in (("motor_mass", motor), ("propeller_mass", propeller)) if not picked
    }
    return tuple(
        replace(field, readonly=True) if field.key in unset else field
        for field in cls.get_fields()
        if field.key not in unused
    )


def check_propulsor(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a color that is not ``#RRGGBB``."""
    for key in _COLORS:
        color = component["parameters"].get(key)
        if color is not None and not is_hex_color(color):
            raise ValueError(f"{getattr(Propulsor, key).label} {color!r} is not a #RRGGBB color")
