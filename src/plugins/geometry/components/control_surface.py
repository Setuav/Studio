"""The control surface: a flap, aileron, elevator, rudder or a mix of them, cut from a
lifting surface."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component
from setuav_studio.model.expression import get_expression, set_expression

from ..engine.control_surface_geometry import (
    compute_control_surface_metrics,
    control_area_mm2,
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
_SIZES = frozenset(key for drivers in _DRIVERS.values() for key in drivers)
# The metric of each measured value.
_METRICS = {"area": "area_dm2"}


def _profiles(component: Mapping[str, Any], components: Mapping[str, Any]) -> list[Any]:
    surface = components.get(str(component.get("attach_to") or ""))
    if not isinstance(surface, Mapping) or surface.get("type") != _LIFTING_SURFACE_TYPE:
        raise ValueError(f"{component.get('name') or component.get('id')} is on no lifting surface")
    return surface["parameters"]["geometry"]["profiles"]


def _driver(key: str, label: str, **kind: Any) -> ParameterField:
    """A value that drives the size, or the hinge, in some modes."""
    return ParameterField(path=f"geometry.{key}", label=label, default=0.0, **kind)


def _measured(key: str, field: ParameterField) -> ParameterField:
    """``field`` where others drive it: measured on the lifting surface as ``key``."""
    metric = _METRICS.get(key, key)

    def measure(component: Mapping[str, Any], components: Any) -> float:
        # Measured on a copy: resolving the sizing fills in what the geometry lacks.
        geometry = deepcopy(dict(geometry_of(component)))
        return compute_control_surface_metrics(geometry, _profiles(component, components))[metric]

    return replace(field, path="", readonly=True, measure=measure)


def _set_sizing_mode(component: dict[str, Any], value: Any, components: Any) -> None:
    """A new sizing mode keeps the formulas of its drivers only, and an area starts at
    the one the control surface has."""
    geometry = component["parameters"]["geometry"]
    for key in _SIZES.difference(_DRIVERS[value]):
        set_expression(geometry, key, None)
    had_area = "area" in _DRIVERS.get(geometry.get("sizing_mode"), ())
    geometry["sizing_mode"] = value
    if "area" in _DRIVERS[value] and not had_area:
        area = control_area_mm2(geometry, _profiles(component, components)) / 10000.0
        geometry["area"] = round(area, 3)


def _set_hinge_mode(component: dict[str, Any], value: Any, components: Any) -> None:
    """A fixed sweep starts at the sweep the hinge has; another mode drops its formula."""
    geometry = component["parameters"]["geometry"]
    if value != "fixed_sweep":
        set_expression(geometry, "hinge_sweep", None)
    elif hinge_mode(geometry) != "fixed_sweep" and get_expression(geometry, "hinge_sweep") is None:
        profiles = _profiles(component, components)
        geometry["hinge_sweep"] = round(effective_hinge_sweep(geometry, profiles), 2)
    geometry["hinge_mode"] = value


class ControlSurface(Component):
    """A control surface of the lifting surface it is on.

    The sizing mode picks the values that drive the size; they are set and kept. The
    others are measured on the lifting surface, and the deriver syncs the stored ones
    to the drivers after every edit. So is the hinge's sweep unless it is fixed.
    """

    COMPONENT_TYPE = "org.setuav.core:control-surface"

    function = ParameterField(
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

    sizing_mode = ParameterField(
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
    area = _driver("area", "Area", quantity="area", decimals=3, min_value=0.0, exclusive_min=True)
    area_ratio = _measured(
        "area_ratio", ParameterField(label="Area Ratio", unit="%", default=0.0, decimals=1)
    )
    span_start = _driver("span_start", "Span Start", quantity="length", min_value=0.0)
    span_end = _driver("span_end", "Span End", quantity="length", min_value=0.0)
    span_length = _measured(
        "span_length", ParameterField(label="Span Length", quantity="length", default=0.0)
    )
    eta_start = _driver("eta_start", "Eta Start", decimals=3, min_value=0.0, max_value=1.0)
    eta_end = _driver("eta_end", "Eta End", decimals=3, min_value=0.0, max_value=1.0)
    chord_fraction = _driver(
        "chord_fraction",
        "Chord Fraction",
        unit="c",
        decimals=3,
        min_value=0.0,
        max_value=1.0,
        exclusive_max=True,
    )
    chord = _driver("chord", "Control Chord", quantity="length", min_value=1.0)

    hinge_mode = ParameterField(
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
    hinge_sweep = _driver(
        "hinge_sweep", "Hinge Sweep", quantity="angle", min_value=-85.0, max_value=85.0
    )

    deflection = ParameterField(
        path="geometry.deflection",
        label="Deflection Angle",
        quantity="angle",
        default=0.0,
        min_value=-90.0,
        max_value=90.0,
    )
    symmetry_mode = ParameterField(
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

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """Its fields, a size that does not drive it only measured. Without the sizes
        when its modes cannot be read, which its check reports."""
        parameters = component.get("parameters") or {}
        hinge = cls.hinge_mode.chosen(parameters)
        if hinge is not None:
            hinge = hinge_mode(dict(geometry_of(component)))
        return _fields_of(cls, cls.sizing_mode.chosen(parameters), hinge)


@functools.cache
def _fields_of(
    cls: type[ControlSurface], sizing: str | None, hinge: str | None
) -> tuple[ParameterField, ...]:
    drivers = {
        *_DRIVERS.get(sizing or "", ()),
        *(("hinge_sweep",) if hinge == "fixed_sweep" else ()),
    }
    unread = {*_SIZES, "area_ratio", "span_length", "hinge_sweep"} if sizing is None else set()
    if hinge is None:
        unread.add("hinge_sweep")
    return tuple(
        _measured(field.key, field)
        if field.key in _SIZES | {"hinge_sweep"} and field.key not in drivers
        else field
        for field in cls.get_fields()
        if field.key not in unread
    )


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
