"""The root extension: how a lifting surface runs into the body it sits on."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component

from ..engine.lifting_surface_root_fairing import (
    CARRY_THROUGH_DEFAULTS,
    ROOT_BLEND_DEFAULTS,
    carry_through_parameters,
    new_root_fairing_geometry,
    root_blend_parameters,
    root_fairing_type,
)
from .common import geometry_of


def _set_shape(component: dict[str, Any], value: Any, _components: Any) -> None:
    """A new shape takes its own parameters, a fairing's kept from before."""
    component["parameters"]["geometry"] = new_root_fairing_geometry(value, geometry_of(component))


def _extension(edge: str, name: str) -> ParameterField:
    return ParameterField(
        path=f"geometry.{edge}.extension",
        label="Extension",
        unit="x",
        default=getattr(ROOT_BLEND_DEFAULTS, edge).extension,
        min_value=0.0,
        max_value=3.0,
        step=0.05,
        decimals=2,
        tooltip=f"{name} extension, as a fraction of the root chord.",
    )


def _takeoff_angle(edge: str) -> ParameterField:
    return ParameterField(
        path=f"geometry.{edge}.angle_deg",
        label="Takeoff Angle",
        quantity="angle",
        default=getattr(ROOT_BLEND_DEFAULTS, edge).angle_deg,
        min_value=0.0,
        max_value=90.0,
        step=2.0,
        decimals=1,
    )


def _fullness(edge: str) -> ParameterField:
    return ParameterField(
        path=f"geometry.{edge}.fullness",
        label="Fullness",
        default=getattr(ROOT_BLEND_DEFAULTS, edge).fullness,
        min_value=0.0,
        max_value=1.0,
        step=0.05,
        decimals=2,
    )


def _z_offset(edge: str) -> ParameterField:
    return ParameterField(
        path=f"geometry.{edge}.z_offset",
        label="Z Offset",
        quantity="length",
        default=getattr(ROOT_BLEND_DEFAULTS, edge).z_offset,
        min_value=-1000.0,
        max_value=1000.0,
        step=1.0,
        decimals=1,
    )


class RootFairing(Component):
    """A root extension: straight to the body, the wing continued, or a blend that
    widens into it, each with its own parameters."""

    COMPONENT_TYPE = "org.setuav.core:root-fairing"

    fairing_type = ParameterField(
        path="geometry.type",
        label="Shape",
        field_type=str,
        default="fairing",
        options=(("straight", "Straight"), ("continue_wing", "Continuous"), ("fairing", "Blend")),
        allow_formula=False,
        apply=_set_shape,
    )

    direction = ParameterField(
        path="geometry.direction",
        label="Direction",
        field_type=str,
        default=CARRY_THROUGH_DEFAULTS.direction,
        options=(("horizontal", "Horizontal"), ("follow_dihedral", "Follow Dihedral")),
        allow_formula=False,
    )

    blend_span = ParameterField(
        path="geometry.blend_span",
        label="Span",
        quantity="length",
        default=ROOT_BLEND_DEFAULTS.blend_span,
        min_value=0.0,
        max_value=2000.0,
        step=1.0,
        decimals=1,
        tooltip="Spanwise length of the blend; 0 reaches the wing root.",
    )
    le_extension = _extension("le", "Leading edge")
    le_angle_deg = _takeoff_angle("le")
    le_fullness = _fullness("le")
    le_z_offset = _z_offset("le")
    te_extension = _extension("te", "Trailing edge")
    te_angle_deg = _takeoff_angle("te")
    te_fullness = _fullness("te")
    te_z_offset = _z_offset("te")
    thickness_scale = ParameterField(
        path="geometry.thickness_scale",
        label="Thickness Scale",
        unit="x",
        default=ROOT_BLEND_DEFAULTS.thickness_scale,
        min_value=0.1,
        max_value=4.0,
        step=0.05,
        decimals=2,
    )

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The fields of its shape."""
        return _fields_of(cls, str(geometry_of(component).get("type")))


@functools.cache
def _fields_of(cls: type[RootFairing], shape: str) -> tuple[ParameterField, ...]:
    if shape == "fairing":
        return tuple(field for field in cls.get_fields() if field.key != "direction")
    return (cls.fairing_type, cls.direction) if shape == "straight" else (cls.fairing_type,)


def check_root_fairing(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a root extension whose geometry does not hold its shape's parameters."""
    geometry = geometry_of(component)
    shape = root_fairing_type(geometry)
    if shape == "straight":
        carry_through_parameters(geometry)
    elif shape == "fairing":
        root_blend_parameters(geometry)
