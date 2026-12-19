"""The fields of a root extension: its shape and the parameters of that shape."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from setuav_studio.api import ParameterField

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


SHAPE = ParameterField(
    key="fairing_type",
    path="geometry.type",
    label="Shape",
    field_type=str,
    default="fairing",
    options=(("straight", "Straight"), ("continue_wing", "Continuous"), ("fairing", "Blend")),
    allow_formula=False,
    apply=_set_shape,
)
DIRECTION = ParameterField(
    key="direction",
    path="geometry.direction",
    label="Direction",
    field_type=str,
    default=CARRY_THROUGH_DEFAULTS.direction,
    options=(("horizontal", "Horizontal"), ("follow_dihedral", "Follow Dihedral")),
    allow_formula=False,
)
BLEND_SPAN = ParameterField(
    key="blend_span",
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


def _edge(edge: str, label: str) -> tuple[ParameterField, ...]:
    defaults = getattr(ROOT_BLEND_DEFAULTS, edge)
    return (
        ParameterField(
            key=f"{edge}_extension",
            path=f"geometry.{edge}.extension",
            label="Extension",
            unit="x",
            default=defaults.extension,
            min_value=0.0,
            max_value=3.0,
            step=0.05,
            decimals=2,
            tooltip=f"{label} extension, as a fraction of the root chord.",
        ),
        ParameterField(
            key=f"{edge}_angle_deg",
            path=f"geometry.{edge}.angle_deg",
            label="Takeoff Angle",
            quantity="angle",
            default=defaults.angle_deg,
            min_value=0.0,
            max_value=90.0,
            step=2.0,
            decimals=1,
        ),
        ParameterField(
            key=f"{edge}_fullness",
            path=f"geometry.{edge}.fullness",
            label="Fullness",
            default=defaults.fullness,
            min_value=0.0,
            max_value=1.0,
            step=0.05,
            decimals=2,
        ),
        ParameterField(
            key=f"{edge}_z_offset",
            path=f"geometry.{edge}.z_offset",
            label="Z Offset",
            quantity="length",
            default=defaults.z_offset,
            min_value=-1000.0,
            max_value=1000.0,
            step=1.0,
            decimals=1,
        ),
    )


LEADING_EDGE = _edge("le", "Leading edge")
TRAILING_EDGE = _edge("te", "Trailing edge")
THICKNESS_SCALE = ParameterField(
    key="thickness_scale",
    path="geometry.thickness_scale",
    label="Thickness Scale",
    unit="x",
    default=ROOT_BLEND_DEFAULTS.thickness_scale,
    min_value=0.1,
    max_value=4.0,
    step=0.05,
    decimals=2,
)


def root_fairing_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a root extension: its shape and that shape's parameters."""
    shape = geometry_of(component).get("type")
    if shape == "straight":
        return (SHAPE, DIRECTION)
    if shape == "fairing":
        return (SHAPE, BLEND_SPAN, *LEADING_EDGE, *TRAILING_EDGE, THICKNESS_SCALE)
    return (SHAPE,)


def check_root_fairing(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a root extension whose geometry does not hold its shape's parameters."""
    geometry = geometry_of(component)
    shape = root_fairing_type(geometry)
    if shape == "straight":
        carry_through_parameters(geometry)
    elif shape == "fairing":
        root_blend_parameters(geometry)
