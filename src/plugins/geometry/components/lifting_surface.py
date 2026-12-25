"""The lifting surface: a wing, tail or fin."""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField, TableParameterField
from setuav_studio.model import Component
from setuav_studio.model.expression import set_expression

from ..engine.airfoil import resolve_airfoil_input, sample_airfoil_points
from ..engine.anchor import effective_wing_y_offset, spans_both_sides
from ..engine.lifting_surface_driver_solver import PLANFORM_PARAM_KEYS, PLANFORM_PARAM_LABELS
from ..engine.lifting_surface_layout import (
    DEFAULT_ACTIVE_DRIVERS,
    DEFAULT_SECTION_DRIVERS,
    SECTION_PARAM_KEYS,
    SECTION_PARAM_LABELS,
    derive_profiles,
    layout_planform,
    next_section,
    section_drivers,
    section_parameters,
    section_root,
    set_overall_angle,
    set_planform,
    set_section_drivers,
    set_section_value,
)
from ..engine.lifting_surface_planform_engine import SWEEP_LOCATIONS, TWIST_LOCATIONS
from .common import geometry_of

_MAX_DRIVERS = 3
# The kind of each planform value; an area is in dm².
_VALUE_KINDS: dict[str, dict[str, Any]] = {
    "span": {"quantity": "length", "decimals": 2},
    "root_chord": {"quantity": "length", "decimals": 2},
    "tip_chord": {"quantity": "length", "decimals": 2},
    "ave_chord": {"quantity": "length", "decimals": 2},
    "mac": {"quantity": "length", "decimals": 2},
    "area": {"quantity": "area", "decimals": 3},
    "aspect_ratio": {"decimals": 3},
    "taper_ratio": {"decimals": 3},
}
_ANGLE_LIMITS = {"sweep": 89.0, "dihedral": 89.0, "twist": 90.0}
_ANGLES = {"sweep": "Sweep", "dihedral": "Dihedral", "twist": "Twist"}
_STATION_AIRFOILS = {"root": "Root Airfoil", "tip": "Tip Airfoil"}


def _geometry(component: dict[str, Any]) -> dict[str, Any]:
    return component["parameters"]["geometry"]


def _angle_kind(key: str) -> dict[str, Any]:
    limit = _ANGLE_LIMITS[key]
    return {"quantity": "angle", "min_value": -limit, "max_value": limit, "decimals": 2}


def _measured_only(field: ParameterField) -> ParameterField:
    """``field`` while others drive it: measured, not set."""
    return replace(
        field,
        path="",
        readonly=True,
        apply=None,
        min_value=None,
        max_value=None,
        exclusive_min=False,
    )


# --- The whole surface ------------------------------------------------------------


def _measured(key: str) -> Callable[[Mapping[str, Any], Any], float]:
    def measure(component: Mapping[str, Any], components: Any) -> float:
        return layout_planform(
            dict(geometry_of(component)),
            symmetric=spans_both_sides(component, components),
            y_offset=effective_wing_y_offset(component, components),
        )[key]

    return measure


def _planform_value(key: str) -> ParameterField:
    """A value of the whole planform: the sections change to it."""

    def apply(component: dict[str, Any], value: Any, components: Any) -> None:
        geometry = _geometry(component)
        geometry["planform"].pop(key, None)
        set_planform(
            geometry,
            {key: value},
            symmetric=spans_both_sides(component, components),
            y_offset=effective_wing_y_offset(component, components),
        )

    return ParameterField(
        path=f"geometry.planform.{key}",
        label=PLANFORM_PARAM_LABELS[key],
        default=0.0,
        min_value=0.0,
        exclusive_min=True,
        measure=_measured(key),
        apply=apply,
        **_VALUE_KINDS[key],
    )


def _overall_angle(key: str, label: str) -> ParameterField:
    """The root-to-tip angle ``key``: the sections change to it."""

    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        geometry = _geometry(component)
        geometry["planform"].pop(key, None)
        set_overall_angle(geometry, key, value)

    return ParameterField(
        path=f"geometry.planform.{key}",
        label=label,
        default=0.0,
        measure=_measured(key),
        apply=apply,
        **_angle_kind(key),
    )


def _set_planform_drivers(component: dict[str, Any], value: Any, _components: Any) -> None:
    """Make ``value`` the planform's drivers; a value that stops driving it loses its
    formula."""
    if len(set(value)) != len(value) or len(value) > _MAX_DRIVERS:
        raise ValueError(
            f"The planform takes up to {_MAX_DRIVERS} different drivers out of "
            f"{', '.join(PLANFORM_PARAM_KEYS)}, not {value!r}"
        )
    planform = _geometry(component)["planform"]
    planform["active_drivers"] = list(value)
    for key in PLANFORM_PARAM_KEYS:
        if key not in value:
            set_expression(planform, key, None)
            planform.pop(key, None)


# --- The sections -----------------------------------------------------------------


# The columns of a section, each where the section keeps it. Its root chord and airfoil
# are those of the tip of the section before it, or of the wing's root.
_SECTION_COLUMNS = (
    *(
        ParameterField(
            key=key,
            path="tip.chord" if key == "tip_chord" else key,
            label=SECTION_PARAM_LABELS[key],
            default=0.0,
            min_value=0.0,
            exclusive_min=True,
            **_VALUE_KINDS[key],
        )
        for key in SECTION_PARAM_KEYS
    ),
    ParameterField(
        key="drivers",
        path="active_drivers",
        label="Drivers",
        field_type=list,
        options=tuple(SECTION_PARAM_KEYS),
        default=list(DEFAULT_SECTION_DRIVERS),
        allow_formula=False,
    ),
    *(
        ParameterField(key=key, label=_ANGLES[key], default=0.0, **_angle_kind(key))
        for key in _ANGLE_LIMITS
    ),
    *(
        ParameterField(
            key=f"{station}_airfoil",
            path="tip.airfoil" if station == "tip" else "",
            label=_STATION_AIRFOILS[station],
            field_type=object,
            default="0012",
            allow_formula=False,
            tooltip="A NACA 4- or 5-digit code, an airfoil database name, or coordinates",
        )
        for station in _STATION_AIRFOILS
    ),
)


def _section_value(column: ParameterField, index: int) -> ParameterField:
    """A planform value of section ``index``, driving it."""
    key = column.key

    def measure(component: Mapping[str, Any], _components: Any) -> float:
        geometry = geometry_of(component)
        sections = geometry["sections"]
        root_chord = float(section_root(geometry["root"], sections, index)["chord"])
        return section_parameters(root_chord, sections[index])[key]

    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        set_section_value(_geometry(component), index, key, value)

    return replace(column, measure=measure, apply=apply)


def _section_drivers(column: ParameterField, index: int) -> ParameterField:
    def measure(component: Mapping[str, Any], _components: Any) -> list[str]:
        return section_drivers(dict(geometry_of(component)["sections"][index]))

    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        set_section_drivers(_geometry(component), index, list(value))

    return replace(column, measure=measure, apply=apply)


def _section_airfoil(column: ParameterField, index: int) -> ParameterField:
    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        geometry = _geometry(component)
        sections = geometry["sections"]
        profile = (
            sections[index]["tip"]
            if column.key == "tip_airfoil"
            else section_root(geometry["root"], sections, index)
        )
        profile["airfoil"] = (
            resolve_airfoil_input(value) if isinstance(value, str) else deepcopy(value)
        )

    return replace(column, apply=apply)


@functools.cache
def _section_cells(index: int, drivers: tuple[str, ...]) -> tuple[ParameterField, ...]:
    """The cells of section ``index`` driven by ``drivers``."""
    section = f"geometry.sections.{index}"
    root = "geometry.root" if index == 0 else f"geometry.sections.{index - 1}.tip"
    cells = []
    for column in _SECTION_COLUMNS:
        station, _, value = column.key.partition("_")
        path = f"{root}.{value}" if station == "root" else f"{section}.{'.'.join(column.location)}"
        cell = replace(column, path=path)
        if column.key in SECTION_PARAM_KEYS:
            cell = _section_value(cell, index)
            if column.key not in drivers:
                cell = _measured_only(cell)
        elif column.key == "drivers":
            cell = _section_drivers(cell, index)
        elif value == "airfoil":
            cell = _section_airfoil(cell, index)
        cells.append(cell)
    return tuple(cells)


def _cells_of(component: Mapping[str, Any], index: int) -> tuple[ParameterField, ...]:
    return _section_cells(
        index, tuple(section_drivers(dict(geometry_of(component)["sections"][index])))
    )


class LiftingSurface(Component):
    """A wing, tail or fin: a chain of sections from its root.

    Three values drive the planform, and three drive each section: a driver is set and
    the sections follow; the other values are measured from the sections. Setting a
    value of the whole wing scales its sections, and an angle turns them all.
    """

    COMPONENT_TYPE = "org.setuav.core:lifting-surface"

    planform_drivers = ParameterField(
        path="geometry.planform.active_drivers",
        label="Planform Drivers",
        field_type=list,
        options=tuple(PLANFORM_PARAM_KEYS),
        default=list(DEFAULT_ACTIVE_DRIVERS),
        allow_formula=False,
        apply=_set_planform_drivers,
    )
    area = _planform_value("area")
    span = _planform_value("span")
    aspect_ratio = _planform_value("aspect_ratio")
    taper_ratio = _planform_value("taper_ratio")
    root_chord = _planform_value("root_chord")
    tip_chord = _planform_value("tip_chord")
    ave_chord = _planform_value("ave_chord")
    mac = _planform_value("mac")

    sweep = _overall_angle("sweep", "Sweep Angle")
    dihedral = _overall_angle("dihedral", "Dihedral Angle")
    twist = _overall_angle("twist", "Twist / Washout")
    sweep_location = ParameterField(
        path="geometry.sweep_location",
        label="Sweep Reference",
        default=0.25,
        options=tuple(SWEEP_LOCATIONS),
        allow_formula=False,
    )
    twist_location = ParameterField(
        path="geometry.twist_location",
        label="Twist Reference",
        default=0.25,
        options=tuple(TWIST_LOCATIONS),
        allow_formula=False,
    )

    section_align = ParameterField(
        path="geometry.section_align",
        label="Section Alignment",
        field_type=str,
        default="xz",
        options=(("xz", "Planform Parallel"), ("normal", "Dihedral Normal")),
        allow_formula=False,
    )
    te_thickness = ParameterField(
        path="geometry.airfoil_shaping.te_thickness",
        label="TE Thickness",
        unit="t/c",
        default=0.0,
        min_value=0.0,
        max_value=0.05,
        step=0.002,
        decimals=4,
    )
    thickness_scale = ParameterField(
        path="geometry.airfoil_shaping.thickness_scale",
        label="Thickness Scale",
        unit="x",
        default=1.0,
        min_value=0.1,
        max_value=3.0,
        step=0.05,
        decimals=3,
    )
    camber_scale = ParameterField(
        path="geometry.airfoil_shaping.camber_scale",
        label="Camber Scale",
        unit="x",
        default=1.0,
        min_value=0.0,
        max_value=3.0,
        step=0.05,
        decimals=3,
    )

    sections = TableParameterField(
        path="geometry.sections",
        label="Sections",
        columns=_SECTION_COLUMNS,
        min_rows=1,
        new_row=next_section,
        item_cells=_cells_of,
    )
    # The stations the sections run between, from the root, each in the wing's axes.
    profiles = TableParameterField(
        path="geometry.profiles",
        label="Profiles",
        readonly=True,
        columns=(
            ParameterField(key="chord", label="Chord", quantity="length"),
            ParameterField(key="x", path="position.x", label="X", quantity="length"),
            ParameterField(key="y", path="position.y", label="Y", quantity="length"),
            ParameterField(key="z", path="position.z", label="Z", quantity="length"),
            ParameterField(key="roll", path="rotation.x", label="Roll", quantity="angle"),
            ParameterField(key="twist", path="rotation.y", label="Twist", quantity="angle"),
            ParameterField(key="airfoil", label="Airfoil", field_type=object, allow_formula=False),
        ),
    )

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """Its fields, a planform value that does not drive it only measured."""
        drivers = cls.planform_drivers.chosen(component.get("parameters") or {}) or ()
        return _fields_driven_by(cls, tuple(drivers))


@functools.cache
def _fields_driven_by(
    cls: type[LiftingSurface], drivers: tuple[str, ...]
) -> tuple[ParameterField, ...]:
    return tuple(
        _measured_only(field)
        if field.key in PLANFORM_PARAM_KEYS and field.key not in drivers
        else field
        for field in cls.get_fields()
    )


def check_lifting_surface(component: Mapping[str, Any], components: Any) -> None:
    """Refuse a lifting surface whose airfoils are unknown or whose sections cannot be
    laid out."""
    geometry = deepcopy(dict(geometry_of(component)))
    for profile in (geometry["root"], *(section["tip"] for section in geometry["sections"])):
        sample_airfoil_points(profile["airfoil"])
    derive_profiles(
        geometry,
        symmetric=spans_both_sides(component, components),
        y_offset=effective_wing_y_offset(component, components),
    )
