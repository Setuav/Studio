"""The tip cap: what closes a lifting surface's tip."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component

from ..engine.lifting_surface_tips import (
    RAKED_TIP_DEFAULTS,
    TIP_CAP_DEFAULTS,
    WINGLET_DEFAULTS,
    compute_winglet_projected_dimensions,
    new_tip_cap_geometry,
    tip_airfoil,
    tip_cap_type,
    winglet_parameters,
)
from .common import geometry_of

# The fields each shape has; a winglet has all the others.
_CAP = ("shape", "length", "offset_x")
_RAKED = ("shape", "length", "tip_chord_ratio", "le_curvature")


def _set_shape(component: dict[str, Any], value: Any, _components: Any) -> None:
    """A new shape takes its own parameters: kept from round to sharp and back, the
    defaults of the shape otherwise."""
    component["parameters"]["geometry"] = new_tip_cap_geometry(value, geometry_of(component))


def _length(
    key: str, label: str, limits: tuple[float, float], step: float, default: float
) -> ParameterField:
    return ParameterField(
        path=f"geometry.{key}",
        label=label,
        quantity="length",
        default=default,
        min_value=limits[0],
        max_value=limits[1],
        step=step,
        decimals=1,
    )


def _winglet_length(
    key: str, label: str, limits: tuple[float, float], step: float
) -> ParameterField:
    return _length(key, label, limits, step, getattr(WINGLET_DEFAULTS, key))


def _projected(label: str, axis: int) -> ParameterField:
    """How far a winglet reaches up, or out."""

    def measure(component: Mapping[str, Any], components: Any) -> float:
        wing = components.get(str(component.get("attach_to")))
        wing_geometry = geometry_of(wing) if wing else {}
        if not wing_geometry.get("profiles"):
            return 0.0
        return compute_winglet_projected_dimensions(
            winglet_parameters(geometry_of(component)),
            tip_airfoil(wing_geometry),
            float(wing_geometry["profiles"][-1]["chord"]),
        )[axis]

    return ParameterField(
        label=label, quantity="length", decimals=1, readonly=True, measure=measure
    )


def _angle(key: str, label: str, limit: float, step: float = 5.0) -> ParameterField:
    return ParameterField(
        path=f"geometry.{key}",
        label=label,
        quantity="angle",
        default=getattr(WINGLET_DEFAULTS, key),
        min_value=-limit,
        max_value=limit,
        step=step,
        decimals=1,
    )


def _ratio(key: str, label: str) -> ParameterField:
    """A share, from 0 to 1, of a raked tip."""
    return ParameterField(
        path=f"geometry.{key}",
        label=label,
        default=getattr(RAKED_TIP_DEFAULTS, key),
        min_value=0.0,
        max_value=1.0,
        step=0.05,
        decimals=2,
    )


def _scale(key: str, label: str) -> ParameterField:
    return ParameterField(
        path=f"geometry.{key}",
        label=label,
        unit="x",
        default=getattr(WINGLET_DEFAULTS, key),
        min_value=0.01,
        max_value=5.0,
        step=0.05,
        decimals=2,
    )


class TipCap(Component):
    """A tip cap: a round or sharp one, a raked tip or a winglet, each with its own
    parameters."""

    COMPONENT_TYPE = "org.setuav.core:tip-cap"

    shape = ParameterField(
        path="geometry.type",
        label="Shape",
        field_type=str,
        default="round",
        options=(
            ("round", "Round"),
            ("sharp", "Sharp"),
            ("raked", "Raked"),
            ("winglet", "Winglet"),
        ),
        allow_formula=False,
        apply=_set_shape,
    )

    length = _length("length", "Length", (0.0, 1e6), 2.0, TIP_CAP_DEFAULTS.length)
    offset_x = _length("offset_x", "Sweep Offset", (-1e6, 1e6), 2.0, TIP_CAP_DEFAULTS.offset_x)
    tip_chord_ratio = _ratio("tip_chord_ratio", "Chord Ratio")

    match_wing_tangent = ParameterField(
        path="geometry.match_wing_tangent",
        label="Match Tangent",
        field_type=bool,
        default=WINGLET_DEFAULTS.match_wing_tangent,
        options=((True, "Continuous"), (False, "Manual")),
        allow_formula=False,
    )
    winglet_height = _winglet_length("winglet_height", "Arc Span", (0.0, 5000.0), 10.0)
    projected_height = _projected("Projected Height", 0)
    projected_span = _projected("Projected Span", 1)
    blend_radius = _winglet_length("blend_radius", "Blend Radius", (0.0, 1000.0), 5.0)

    le_sweep_root = _angle("le_sweep_root", "Sweep Root", 85.0)
    le_sweep_tip = _angle("le_sweep_tip", "Sweep Tip", 85.0)
    # Of a raked tip a share of its length; see ``fields_of``.
    le_curvature = _winglet_length("le_curvature", "Curvature", (-500.0, 500.0), 5.0)
    te_sweep_root = _angle("te_sweep_root", "Sweep Root", 85.0)
    te_sweep_tip = _angle("te_sweep_tip", "Sweep Tip", 85.0)
    te_curvature = _winglet_length("te_curvature", "Curvature", (-500.0, 500.0), 5.0)

    cant_root = _angle("cant_root", "Cant Root", 90.0)
    cant_tip = _angle("cant_tip", "Cant Tip", 90.0)
    toe_root = _angle("toe_root", "Toe Root", 45.0, 0.5)
    toe_tip = _angle("toe_tip", "Toe Tip", 45.0, 0.5)

    root_chord_scale = _scale("root_chord_scale", "Root Chord Scale")
    tip_chord_scale = _scale("tip_chord_scale", "Tip Chord Scale")
    tip_thickness_scale = _scale("tip_thickness_scale", "Tip Thickness Scale")

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The fields of its shape: a winglet's root sweeps only when it does not
        continue the wing's."""
        parameters = component.get("parameters") or {}
        return _fields_of(
            cls,
            str(geometry_of(component).get("type")),
            cls.match_wing_tangent.chosen(parameters) is True,
        )


@functools.cache
def _fields_of(cls: type[TipCap], shape: str, continues_wing: bool) -> tuple[ParameterField, ...]:
    if shape == "winglet":
        others = {*_CAP, *_RAKED} - {"shape", "le_curvature"}
        if continues_wing:
            others |= {"le_sweep_root", "te_sweep_root"}
        return tuple(field for field in cls.get_fields() if field.key not in others)
    if shape != "raked":
        return tuple(field for field in cls.get_fields() if field.key in _CAP)
    raked = {
        "length": replace(cls.length, default=RAKED_TIP_DEFAULTS.length),
        "le_curvature": replace(_ratio("le_curvature", "LE Curvature"), key="le_curvature"),
    }
    return tuple(raked.get(f.key, f) for f in cls.get_fields() if f.key in _RAKED)


def check_tip_cap(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a tip cap whose geometry does not hold exactly its shape's parameters."""
    tip_cap_type(geometry_of(component))
