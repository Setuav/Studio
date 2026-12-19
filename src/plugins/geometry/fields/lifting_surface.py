"""The fields of a lifting surface: its symmetry, planform, angles and airfoils, and those
of each of its sections.

Three values drive the planform, and three drive each section; a driver is set, and
the sections follow; the other values are measured from the sections. A section's
fields are named by its index from the root, as formulas name them:
``section_0_span``, ``section_1_tip_airfoil``.
"""

from __future__ import annotations

import functools
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model.expression import set_expression

from ..engine.airfoil import resolve_airfoil_input, sample_airfoil_points
from ..engine.anchor import effective_wing_y_offset
from ..engine.lifting_surface_driver_solver import (
    PLANFORM_PARAM_KEYS,
    PLANFORM_PARAM_LABELS,
)
from ..engine.lifting_surface_layout import (
    DEFAULT_ACTIVE_DRIVERS,
    DEFAULT_SECTION_DRIVERS,
    SECTION_PARAM_KEYS,
    SECTION_PARAM_LABELS,
    derive_profiles,
    layout_planform,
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
# The kind and limits of each planform value; area is in dm², one side.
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
_ANGLE_LABELS = {"sweep": "Sweep Angle", "dihedral": "Dihedral Angle", "twist": "Twist / Washout"}
_ANGLE_LIMITS = {"sweep": 89.0, "dihedral": 89.0, "twist": 90.0}


def _symmetric(component: Mapping[str, Any]) -> bool:
    return geometry_of(component).get("mirror") is True


def _layout(component: Mapping[str, Any], components: Any) -> dict[str, float]:
    return layout_planform(
        dict(geometry_of(component)),
        symmetric=_symmetric(component),
        y_offset=effective_wing_y_offset(component, components),
    )


def _geometry(component: dict[str, Any]) -> dict[str, Any]:
    return component["parameters"]["geometry"]


# --- The whole surface ------------------------------------------------------------


def _set_planform_drivers(component: dict[str, Any], value: Any, _components: Any) -> None:
    """Make ``value`` the planform's drivers; a value that stops driving it loses its
    formula."""
    if (
        len(set(value)) != len(value)
        or len(value) > _MAX_DRIVERS
        or not set(value) <= set(PLANFORM_PARAM_KEYS)
    ):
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


def _set_planform_value(key: str) -> Any:
    def apply(component: dict[str, Any], value: Any, components: Any) -> None:
        geometry = _geometry(component)
        geometry["planform"].pop(key, None)
        set_planform(
            geometry,
            {key: value},
            symmetric=_symmetric(component),
            y_offset=effective_wing_y_offset(component, components),
        )

    return apply


def _set_angle(key: str) -> Any:
    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        geometry = _geometry(component)
        geometry["planform"].pop(key, None)
        set_overall_angle(geometry, key, value)

    return apply


def _measured(key: str) -> Any:
    return lambda component, components: _layout(component, components)[key]


MIRROR = ParameterField(
    key="mirror",
    path="geometry.mirror",
    label="Symmetry",
    field_type=bool,
    default=False,
    options=((False, "Single"), (True, "Bilateral")),
    allow_formula=False,
)
PLANFORM_DRIVERS = ParameterField(
    key="planform_drivers",
    path="geometry.planform.active_drivers",
    label="Planform Drivers",
    field_type=list,
    default=list(DEFAULT_ACTIVE_DRIVERS),
    allow_formula=False,
    apply=_set_planform_drivers,
)
# Each planform value as a driver, set, and as a value measured from the sections.
_PLANFORM_DRIVEN = {
    key: ParameterField(
        key=key,
        path=f"geometry.planform.{key}",
        label=PLANFORM_PARAM_LABELS[key],
        default=0.0,
        min_value=0.0,
        exclusive_min=True,
        measure=_measured(key),
        apply=_set_planform_value(key),
        **_VALUE_KINDS[key],
    )
    for key in PLANFORM_PARAM_KEYS
}
_PLANFORM_MEASURED = {
    key: ParameterField(
        key=key,
        label=PLANFORM_PARAM_LABELS[key],
        default=0.0,
        readonly=True,
        measure=_measured(key),
        **_VALUE_KINDS[key],
    )
    for key in PLANFORM_PARAM_KEYS
}
ANGLES = tuple(
    ParameterField(
        key=key,
        path=f"geometry.planform.{key}",
        label=label,
        quantity="angle",
        default=0.0,
        min_value=-_ANGLE_LIMITS[key],
        max_value=_ANGLE_LIMITS[key],
        decimals=2,
        measure=_measured(key),
        apply=_set_angle(key),
    )
    for key, label in _ANGLE_LABELS.items()
)
SWEEP_LOCATION = ParameterField(
    key="sweep_location",
    path="geometry.sweep_location",
    label="Sweep Reference",
    field_type=float,
    default=0.25,
    options=tuple(SWEEP_LOCATIONS),
    allow_formula=False,
)
TWIST_LOCATION = ParameterField(
    key="twist_location",
    path="geometry.twist_location",
    label="Twist Reference",
    field_type=float,
    default=0.25,
    options=tuple(TWIST_LOCATIONS),
    allow_formula=False,
)
SECTION_ALIGN = ParameterField(
    key="section_align",
    path="geometry.section_align",
    label="Section Alignment",
    field_type=str,
    default="xz",
    options=(("xz", "Planform Parallel"), ("normal", "Dihedral Normal")),
    allow_formula=False,
)
AIRFOIL_SHAPING = (
    ParameterField(
        key="te_thickness",
        path="geometry.airfoil_shaping.te_thickness",
        label="TE Thickness",
        unit="t/c",
        default=0.0,
        min_value=0.0,
        max_value=0.05,
        step=0.002,
        decimals=4,
    ),
    ParameterField(
        key="thickness_scale",
        path="geometry.airfoil_shaping.thickness_scale",
        label="Thickness Scale",
        unit="x",
        default=1.0,
        min_value=0.1,
        max_value=3.0,
        step=0.05,
        decimals=3,
    ),
    ParameterField(
        key="camber_scale",
        path="geometry.airfoil_shaping.camber_scale",
        label="Camber Scale",
        unit="x",
        default=1.0,
        min_value=0.0,
        max_value=3.0,
        step=0.05,
        decimals=3,
    ),
)


def planform_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The planform's values in display order: its drivers set, the others measured."""
    drivers = PLANFORM_DRIVERS.read(component.get("parameters") or {})
    return tuple(
        (_PLANFORM_DRIVEN if key in drivers else _PLANFORM_MEASURED)[key]
        for key in PLANFORM_PARAM_KEYS
    )


# --- The sections -----------------------------------------------------------------


def _section_value_path(index: int, key: str) -> str:
    """Where the formula of section ``index``'s ``key`` is kept: the span on the
    section, the chords on its root and tip profiles, the others on the section."""
    if key == "root_chord":
        return "geometry.root.chord" if index == 0 else f"geometry.sections.{index - 1}.tip.chord"
    if key == "tip_chord":
        return f"geometry.sections.{index}.tip.chord"
    return f"geometry.sections.{index}.{key}"


def _airfoil_path(index: int, station: str) -> str:
    if station == "tip":
        return f"geometry.sections.{index}.tip.airfoil"
    return "geometry.root.airfoil" if index == 0 else f"geometry.sections.{index - 1}.tip.airfoil"


def _section_values(component: Mapping[str, Any], index: int) -> dict[str, float]:
    geometry = geometry_of(component)
    sections = geometry["sections"]
    root_chord = float(section_root(geometry["root"], sections, index)["chord"])
    return section_parameters(root_chord, sections[index])


@functools.cache
def _section_value_field(index: int, key: str, driver: bool) -> ParameterField:
    def measure(component: Mapping[str, Any], _components: Any) -> float:
        return _section_values(component, index)[key]

    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        set_section_value(_geometry(component), index, key, value, None)

    kind = _VALUE_KINDS[key]
    if not driver:
        return ParameterField(
            key=f"section_{index}_{key}",
            label=SECTION_PARAM_LABELS[key],
            default=0.0,
            readonly=True,
            measure=measure,
            **kind,
        )
    return ParameterField(
        key=f"section_{index}_{key}",
        path=_section_value_path(index, key),
        label=SECTION_PARAM_LABELS[key],
        default=0.0,
        min_value=0.0,
        exclusive_min=True,
        measure=measure,
        apply=apply,
        **kind,
    )


@functools.cache
def _section_fields(index: int) -> tuple[ParameterField, ...]:
    """Section ``index``'s drivers, angles and airfoils."""

    def drivers(component: Mapping[str, Any], _components: Any) -> list[str]:
        return section_drivers(dict(geometry_of(component)["sections"][index]))

    def set_drivers(component: dict[str, Any], value: Any, _components: Any) -> None:
        set_section_drivers(_geometry(component), index, list(value))

    def set_airfoil(station: str) -> Any:
        def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
            geometry = _geometry(component)
            profile = (
                geometry["sections"][index]["tip"]
                if station == "tip"
                else section_root(geometry["root"], geometry["sections"], index)
            )
            profile["airfoil"] = (
                resolve_airfoil_input(value) if isinstance(value, str) else deepcopy(value)
            )

        return apply

    angles = tuple(
        ParameterField(
            key=f"section_{index}_{key}",
            path=f"geometry.sections.{index}.{key}",
            label=key.capitalize(),
            quantity="angle",
            default=0.0,
            min_value=-_ANGLE_LIMITS[key],
            max_value=_ANGLE_LIMITS[key],
            decimals=2,
        )
        for key in ("sweep", "dihedral", "twist")
    )
    airfoils = tuple(
        ParameterField(
            key=f"section_{index}_{station}_airfoil",
            path=_airfoil_path(index, station),
            label=f"{station.capitalize()} Airfoil",
            field_type=object,
            default="0012",
            allow_formula=False,
            apply=set_airfoil(station),
            tooltip="A NACA 4- or 5-digit code, an airfoil database name, or coordinates",
        )
        for station in ("root", "tip")
    )
    drivers_field = ParameterField(
        key=f"section_{index}_drivers",
        path=f"geometry.sections.{index}.active_drivers",
        label="Drivers",
        field_type=list,
        default=list(DEFAULT_SECTION_DRIVERS),
        allow_formula=False,
        measure=drivers,
        apply=set_drivers,
    )
    return (drivers_field, *angles, *airfoils)


def section_value_fields(component: Mapping[str, Any], index: int) -> tuple[ParameterField, ...]:
    """Section ``index``'s planform values in display order: its drivers set, the
    others measured."""
    drivers = section_drivers(dict(geometry_of(component)["sections"][index]))
    return tuple(_section_value_field(index, key, key in drivers) for key in SECTION_PARAM_KEYS)


def section_fields(component: Mapping[str, Any], index: int) -> tuple[ParameterField, ...]:
    """Every field of section ``index``."""
    return (*section_value_fields(component, index), *_section_fields(index))


def lifting_surface_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a lifting surface and of its sections."""
    sections = geometry_of(component).get("sections") or ()
    return (
        MIRROR,
        PLANFORM_DRIVERS,
        *planform_fields(component),
        *ANGLES,
        SWEEP_LOCATION,
        TWIST_LOCATION,
        SECTION_ALIGN,
        *AIRFOIL_SHAPING,
        *(field for index in range(len(sections)) for field in section_fields(component, index)),
    )


def check_lifting_surface(component: Mapping[str, Any], components: Any) -> None:
    """Refuse a lifting surface whose airfoils are unknown or whose sections cannot be
    laid out with its formulas."""
    geometry = deepcopy(dict(geometry_of(component)))
    for profile in (geometry["root"], *(section["tip"] for section in geometry["sections"])):
        sample_airfoil_points(profile["airfoil"])
    derive_profiles(
        geometry,
        symmetric=geometry.get("mirror") is True,
        y_offset=effective_wing_y_offset(component, components),
    )
