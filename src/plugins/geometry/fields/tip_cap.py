"""The fields of a tip cap: its shape and the parameters of that shape."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from setuav_studio.api import ParameterField

from ..engine.lifting_surface_tips import (
    RAKED_TIP_DEFAULTS,
    TIP_CAP_DEFAULTS,
    WINGLET_DEFAULTS,
    compute_winglet_projected_dimensions,
    new_tip_cap_geometry,
    tip_cap_type,
    winglet_parameters,
)
from .common import geometry_of


def _projected(component: Mapping[str, Any]) -> tuple[float, float]:
    return compute_winglet_projected_dimensions(winglet_parameters(geometry_of(component)))


def _set_shape(component: dict[str, Any], value: Any, _components: Any) -> None:
    """A new shape takes its own parameters: kept from round to sharp and back, the
    defaults of the shape otherwise."""
    component["parameters"]["geometry"] = new_tip_cap_geometry(value, geometry_of(component))


SHAPE = ParameterField(
    key="shape",
    path="geometry.type",
    label="Shape",
    field_type=str,
    default="round",
    options=(("round", "Round"), ("sharp", "Sharp"), ("raked", "Raked"), ("winglet", "Winglet")),
    allow_formula=False,
    apply=_set_shape,
)

CAP: tuple[ParameterField, ...] = (
    ParameterField(
        key="length",
        path="geometry.length",
        label="Length",
        quantity="length",
        default=TIP_CAP_DEFAULTS.length,
        min_value=0.0,
        max_value=1e6,
        step=2.0,
        decimals=1,
    ),
    ParameterField(
        key="offset_x",
        path="geometry.offset_x",
        label="Sweep Offset",
        quantity="length",
        default=TIP_CAP_DEFAULTS.offset_x,
        min_value=-1e6,
        max_value=1e6,
        step=2.0,
        decimals=1,
    ),
)

RAKED: tuple[ParameterField, ...] = (
    ParameterField(
        key="length",
        path="geometry.length",
        label="Length",
        quantity="length",
        default=RAKED_TIP_DEFAULTS.length,
        min_value=0.0,
        max_value=1e6,
        step=2.0,
        decimals=1,
    ),
    ParameterField(
        key="tip_chord_ratio",
        path="geometry.tip_chord_ratio",
        label="Chord Ratio",
        default=RAKED_TIP_DEFAULTS.tip_chord_ratio,
        min_value=0.0,
        max_value=1.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="le_curvature",
        path="geometry.le_curvature",
        label="LE Curvature",
        default=RAKED_TIP_DEFAULTS.le_curvature,
        min_value=0.0,
        max_value=1.0,
        step=0.05,
        decimals=2,
    ),
)

_MATCH_TANGENT_OPTIONS = (
    (True, "Continuous"),
    (False, "Manual"),
)

MATCH_WING_TANGENT = ParameterField(
    key="match_wing_tangent",
    path="geometry.match_wing_tangent",
    label="Match Tangent",
    field_type=bool,
    default=WINGLET_DEFAULTS.match_wing_tangent,
    options=_MATCH_TANGENT_OPTIONS,
    allow_formula=False,
)
WINGLET: tuple[ParameterField, ...] = (
    MATCH_WING_TANGENT,
    ParameterField(
        key="winglet_height",
        path="geometry.winglet_height",
        label="Arc Span",
        quantity="length",
        default=WINGLET_DEFAULTS.winglet_height,
        min_value=0.0,
        max_value=5000.0,
        step=10.0,
        decimals=1,
    ),
    ParameterField(
        key="projected_height",
        label="Projected Height",
        quantity="length",
        default=0.0,
        decimals=1,
        readonly=True,
        measure=lambda component, _components: _projected(component)[0],
    ),
    ParameterField(
        key="projected_span",
        label="Projected Span",
        quantity="length",
        default=0.0,
        decimals=1,
        readonly=True,
        measure=lambda component, _components: _projected(component)[1],
    ),
    ParameterField(
        key="blend_radius",
        path="geometry.blend_radius",
        label="Blend Radius",
        quantity="length",
        default=WINGLET_DEFAULTS.blend_radius,
        min_value=0.0,
        max_value=1000.0,
        step=5.0,
        decimals=1,
    ),
)

_LE_ROOT_FIELD = ParameterField(
    key="le_sweep_root",
    path="geometry.le_sweep_root",
    label="Sweep Root",
    quantity="angle",
    default=WINGLET_DEFAULTS.le_sweep_root,
    min_value=-85.0,
    max_value=85.0,
    step=5.0,
    decimals=1,
)

_LE_COMMON_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="le_sweep_tip",
        path="geometry.le_sweep_tip",
        label="Sweep Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.le_sweep_tip,
        min_value=-85.0,
        max_value=85.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="le_curvature",
        path="geometry.le_curvature",
        label="Curvature",
        quantity="length",
        default=WINGLET_DEFAULTS.le_curvature,
        min_value=-500.0,
        max_value=500.0,
        step=5.0,
        decimals=1,
    ),
)

_TE_ROOT_FIELD = ParameterField(
    key="te_sweep_root",
    path="geometry.te_sweep_root",
    label="Sweep Root",
    quantity="angle",
    default=WINGLET_DEFAULTS.te_sweep_root,
    min_value=-85.0,
    max_value=85.0,
    step=5.0,
    decimals=1,
)

_TE_COMMON_FIELDS: tuple[ParameterField, ...] = (
    ParameterField(
        key="te_sweep_tip",
        path="geometry.te_sweep_tip",
        label="Sweep Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.te_sweep_tip,
        min_value=-85.0,
        max_value=85.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="te_curvature",
        path="geometry.te_curvature",
        label="Curvature",
        quantity="length",
        default=WINGLET_DEFAULTS.te_curvature,
        min_value=-500.0,
        max_value=500.0,
        step=5.0,
        decimals=1,
    ),
)

ORIENTATION: tuple[ParameterField, ...] = (
    ParameterField(
        key="cant_root",
        path="geometry.cant_root",
        label="Cant Root",
        quantity="angle",
        default=WINGLET_DEFAULTS.cant_root,
        min_value=-90.0,
        max_value=90.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="cant_tip",
        path="geometry.cant_tip",
        label="Cant Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.cant_tip,
        min_value=-90.0,
        max_value=90.0,
        step=5.0,
        decimals=1,
    ),
    ParameterField(
        key="toe_root",
        path="geometry.toe_root",
        label="Toe Root",
        quantity="angle",
        default=WINGLET_DEFAULTS.toe_root,
        min_value=-45.0,
        max_value=45.0,
        step=0.5,
        decimals=1,
    ),
    ParameterField(
        key="toe_tip",
        path="geometry.toe_tip",
        label="Toe Tip",
        quantity="angle",
        default=WINGLET_DEFAULTS.toe_tip,
        min_value=-45.0,
        max_value=45.0,
        step=0.5,
        decimals=1,
    ),
)

SCALING: tuple[ParameterField, ...] = (
    ParameterField(
        key="root_chord_scale",
        path="geometry.root_chord_scale",
        label="Root Chord Scale",
        unit="x",
        default=WINGLET_DEFAULTS.root_chord_scale,
        min_value=0.01,
        max_value=5.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="tip_chord_scale",
        path="geometry.tip_chord_scale",
        label="Tip Chord Scale",
        unit="x",
        default=WINGLET_DEFAULTS.tip_chord_scale,
        min_value=0.01,
        max_value=5.0,
        step=0.05,
        decimals=2,
    ),
    ParameterField(
        key="tip_thickness_scale",
        path="geometry.tip_thickness_scale",
        label="Tip Thickness Scale",
        unit="x",
        default=WINGLET_DEFAULTS.tip_thickness_scale,
        min_value=0.01,
        max_value=5.0,
        step=0.05,
        decimals=2,
    ),
)


def _continues_wing(component: Mapping[str, Any]) -> bool:
    return MATCH_WING_TANGENT.chosen(component.get("parameters") or {}) is True


def leading_edge(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The leading edge fields of a winglet; its root sweep only when the winglet
    does not continue the wing's."""
    if _continues_wing(component):
        return _LE_COMMON_FIELDS
    return (_LE_ROOT_FIELD, *_LE_COMMON_FIELDS)


def trailing_edge(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The trailing edge fields of a winglet, as ``leading_edge``."""
    if _continues_wing(component):
        return _TE_COMMON_FIELDS
    return (_TE_ROOT_FIELD, *_TE_COMMON_FIELDS)


def tip_cap_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a tip cap: its shape and that shape's parameters."""
    shape = geometry_of(component).get("type")
    if shape == "winglet":
        return (
            SHAPE,
            *WINGLET,
            *leading_edge(component),
            *trailing_edge(component),
            *ORIENTATION,
            *SCALING,
        )
    return (SHAPE, *(RAKED if shape == "raked" else CAP))


def check_tip_cap(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a tip cap whose geometry does not hold exactly its shape's parameters."""
    tip_cap_type(geometry_of(component))
