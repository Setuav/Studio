"""The fields of a control surface: its function, sizing, hinge, deflection and symmetry.

The sizing mode picks the values that drive the size; they are fields set and kept.
The others are measured on the lifting surface, and the deriver syncs the stored ones
to the drivers after every edit.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model.expression import get_expression, set_expression

from ..engine.control_surface_geometry import (
    compute_control_surface_metrics,
    effective_hinge_sweep,
    hinge_mode,
    resolve_span_values,
    sizing_mode,
    surface_span_info,
    sync_sizing_values,
)
from .common import geometry_of

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
# The span values are kept to 0.1 mm.
_SPAN_TOLERANCE = 0.05

# The values that drive the size in each sizing mode.
_DRIVERS: dict[str, tuple[str, ...]] = {
    "ratio": ("eta_start", "eta_end", "chord_fraction"),
    "dimension": ("span_start", "span_end", "chord"),
    "area_chord": ("area", "span_start", "chord_fraction"),
    "area_span": ("area", "span_start", "span_end"),
}
# The sizing values, in display order, each with its label, its kind and its limits.
_SIZING: dict[str, dict[str, Any]] = {
    "area": {"label": "Area", "quantity": "area", "decimals": 3, "min_value": 0.0},
    "area_ratio": {"label": "Area Ratio", "unit": "%", "decimals": 1},
    "span_start": {"label": "Span Start", "quantity": "length", "decimals": 2, "min_value": 0.0},
    "span_end": {"label": "Span End", "quantity": "length", "decimals": 2, "min_value": 0.0},
    "span_length": {"label": "Span Length", "quantity": "length", "decimals": 2},
    "eta_start": {"label": "Eta Start", "decimals": 3, "min_value": 0.0, "max_value": 1.0},
    "eta_end": {"label": "Eta End", "decimals": 3, "min_value": 0.0, "max_value": 1.0},
    "chord_fraction": {
        "label": "Chord Fraction",
        "unit": "c",
        "decimals": 3,
        "min_value": 0.0,
        "max_value": 1.0,
        "exclusive_max": True,
    },
    "chord": {"label": "Control Chord", "quantity": "length", "decimals": 2, "min_value": 1.0},
}
_HINGE_SWEEP = {
    "label": "Hinge Sweep",
    "quantity": "angle",
    "decimals": 2,
    "min_value": -85.0,
    "max_value": 85.0,
}
# The metric of each measured value.
_METRICS = {"area": "area_dm2"}


def _profiles(component: Mapping[str, Any], components: Mapping[str, Any]) -> list[Any]:
    surface = components.get(str(component.get("attach_to") or ""))
    if not isinstance(surface, Mapping) or surface.get("type") != _LIFTING_SURFACE_TYPE:
        raise ValueError(f"{component.get('name') or component.get('id')} is on no lifting surface")
    return surface["parameters"]["geometry"]["profiles"]


def _measured(key: str, spec: Mapping[str, Any]) -> ParameterField:
    metric = _METRICS.get(key, key)

    def measure(component: Mapping[str, Any], components: Any) -> float:
        # Measured on a copy: resolving the sizing fills in what the geometry lacks.
        geometry = deepcopy(dict(geometry_of(component)))
        return compute_control_surface_metrics(geometry, _profiles(component, components))[metric]

    return ParameterField(key=key, default=0.0, readonly=True, measure=measure, **spec)


def _driven(key: str, spec: Mapping[str, Any]) -> ParameterField:
    return ParameterField(
        key=key, path=f"geometry.{key}", default=0.0, exclusive_min=key == "area", **spec
    )


_MEASURED = {key: _measured(key, spec) for key, spec in _SIZING.items()}
_DRIVEN = {key: _driven(key, spec) for key, spec in _SIZING.items()}
_MEASURED_SWEEP = _measured("hinge_sweep", _HINGE_SWEEP)
_DRIVEN_SWEEP = _driven("hinge_sweep", _HINGE_SWEEP)


def _set_sizing_mode(component: dict[str, Any], value: Any, _components: Any) -> None:
    """A new sizing mode keeps the formulas of its drivers only."""
    geometry = component["parameters"]["geometry"]
    for key in _SIZING:
        if key not in _DRIVERS[value]:
            set_expression(geometry, key, None)
    geometry["sizing_mode"] = value


def _set_hinge_mode(component: dict[str, Any], value: Any, components: Any) -> None:
    """A fixed sweep starts at the sweep the hinge has; another mode drops its formula."""
    geometry = component["parameters"]["geometry"]
    if value != "fixed_sweep":
        set_expression(geometry, "hinge_sweep", None)
    elif hinge_mode(geometry) != "fixed_sweep" and get_expression(geometry, "hinge_sweep") is None:
        profiles = _profiles(component, components)
        geometry["hinge_sweep"] = round(effective_hinge_sweep(geometry, profiles), 2)
    geometry["hinge_mode"] = value


FUNCTION = ParameterField(
    key="function",
    path="geometry.type",
    label="Function",
    field_type=str,
    default="aileron",
    options=(
        ("aileron", "Aileron"),
        ("flap", "Flap"),
        ("elevator", "Elevator"),
        ("rudder", "Rudder"),
        ("elevon", "Elevon"),
        ("ruddervator", "Ruddervator"),
    ),
    allow_formula=False,
)
SIZING_MODE = ParameterField(
    key="sizing_mode",
    path="geometry.sizing_mode",
    label="Sizing Driver Mode",
    field_type=str,
    default="ratio",
    options=(
        ("ratio", "Ratio"),
        ("dimension", "Dimension"),
        ("area_chord", "Area + Chord"),
        ("area_span", "Area + Span"),
    ),
    allow_formula=False,
    apply=_set_sizing_mode,
)
HINGE_MODE = ParameterField(
    key="hinge_mode",
    path="geometry.hinge_mode",
    label="Hinge Mode",
    field_type=str,
    default="constant_ratio",
    options=(
        ("constant_ratio", "Constant %c"),
        ("constant_chord", "Constant Chord"),
        ("fixed_sweep", "Fixed Sweep"),
    ),
    allow_formula=False,
    measure=lambda component, _components: hinge_mode(dict(geometry_of(component))),
    apply=_set_hinge_mode,
)
DEFLECTION = ParameterField(
    key="deflection",
    path="geometry.deflection",
    label="Deflection Angle",
    quantity="angle",
    default=0.0,
    min_value=-90.0,
    max_value=90.0,
    decimals=2,
)
SYMMETRY_MODE = ParameterField(
    key="symmetry_mode",
    path="geometry.symmetry_mode",
    label="Symmetry Mode",
    field_type=str,
    default="auto",
    options=(
        ("auto", "Auto"),
        ("antisymmetric", "Antisymmetric"),
        ("symmetric", "Symmetric"),
        ("none", "None"),
    ),
    allow_formula=False,
)


def sizing_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The sizing and hinge fields of a control surface, in display order: its
    drivers set, the others measured."""
    parameters = component.get("parameters") or {}
    sizing = SIZING_MODE.chosen(parameters)
    sizes = (
        ()
        if sizing is None
        else tuple((_DRIVEN if key in _DRIVERS[sizing] else _MEASURED)[key] for key in _SIZING)
    )
    sweep: tuple[ParameterField, ...] = ()
    if sizing is not None and HINGE_MODE.chosen(parameters) is not None:
        fixed = hinge_mode(dict(geometry_of(component))) == "fixed_sweep"
        sweep = (_DRIVEN_SWEEP if fixed else _MEASURED_SWEEP,)
    return (SIZING_MODE, *sizes, HINGE_MODE, *sweep, DEFLECTION, SYMMETRY_MODE)


def control_surface_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a control surface."""
    return (FUNCTION, *sizing_fields(component))


def check_control_surface(component: Mapping[str, Any], components: Any) -> None:
    """Refuse a control surface whose sizing or hinge mode is unknown, or that does
    not end beyond where it starts within the half span of its lifting surface."""
    geometry = deepcopy(dict(geometry_of(component)))
    sizing_mode(geometry)
    hinge_mode(geometry)
    surface = components.get(str(component.get("attach_to") or ""))
    if not isinstance(surface, Mapping) or surface.get("type") != _LIFTING_SURFACE_TYPE:
        return
    profiles = surface["parameters"]["geometry"].get("profiles") or []
    if len(profiles) < 2:
        return
    semi_span, root_chord, *_ = surface_span_info(profiles)
    # Its drivers decide the span, as the deriver sets it after the edit.
    sync_sizing_values(geometry, semi_span, root_chord, profiles)
    start, _eta_start, end, _eta_end = resolve_span_values(geometry, semi_span)
    name = component.get("name") or component.get("id")
    if start < -_SPAN_TOLERANCE or end > semi_span + _SPAN_TOLERANCE:
        raise ValueError(
            f"{name} runs from {start:g} to {end:g} mm, beyond the {semi_span:g} mm half "
            "span of its surface"
        )
    if end - start <= _SPAN_TOLERANCE:
        raise ValueError(f"{name} ends at {end:g} mm, not beyond where it starts ({start:g} mm)")
