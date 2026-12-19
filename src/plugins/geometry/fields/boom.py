"""The fields of a boom: its construction, length and cross-section."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField

from ..engine.boom_geometry import BOOM_DEFAULTS, boom_parameters

SYMMETRY_OPTIONS = (("auto", "Follow Parent"), ("bilateral", "Bilateral"), ("single", "Single"))


def _geometry(component: Mapping[str, Any]) -> Mapping[str, Any]:
    parameters = component.get("parameters")
    geometry = parameters.get("geometry") if isinstance(parameters, Mapping) else None
    return geometry if isinstance(geometry, Mapping) else {}


def _set_symmetry(component: dict[str, Any], value: Any, _components: Any) -> None:
    geometry = component.setdefault("parameters", {}).setdefault("geometry", {})
    geometry["symmetry"] = value
    if value in ("bilateral", "single"):
        geometry["mirror"] = value == "bilateral"


def _aft_length(component: Mapping[str, Any], _components: Any) -> float:
    geometry = _geometry(component)
    return float(geometry.get("length", BOOM_DEFAULTS.length)) - float(
        geometry.get("forward_extension", BOOM_DEFAULTS.forward_extension)
    )


def _length(key: str, label: str, default: float, minimum: float, **extra: Any) -> ParameterField:
    return ParameterField(
        key=key,
        label=label,
        quantity="length",
        default=default,
        min_value=minimum,
        max_value=20000.0 if key in ("length", "forward_extension") else 5000.0,
        step=10.0 if key in ("length", "forward_extension") else 1.0,
        decimals=1,
        path=f"geometry.{key}",
        **extra,
    )


CONSTRUCTION = ParameterField(
    key="construction",
    label="Construction",
    field_type=str,
    default=BOOM_DEFAULTS.construction,
    options=(("tube", "Tube"), ("lofted", "Lofted")),
    allow_formula=False,
    path="geometry.construction",
)
SYMMETRY = ParameterField(
    key="symmetry",
    label="Symmetry",
    field_type=str,
    default=BOOM_DEFAULTS.symmetry,
    options=SYMMETRY_OPTIONS,
    allow_formula=False,
    path="geometry.symmetry",
    apply=_set_symmetry,
)
DIMENSIONS = (
    _length("length", "Length", BOOM_DEFAULTS.length, 1.0),
    _length("forward_extension", "Forward Extension", BOOM_DEFAULTS.forward_extension, 0.0),
    ParameterField(
        key="aft_length",
        label="Aft Length",
        quantity="length",
        default=BOOM_DEFAULTS.aft_length,
        decimals=1,
        readonly=True,
        measure=_aft_length,
    ),
)
_CROSS_SECTION = ParameterField(
    key="cross_section",
    label="Profile",
    field_type=str,
    default=BOOM_DEFAULTS.cross_section,
    options=(("circle", "Round"), ("square", "Square")),
    allow_formula=False,
    path="geometry.cross_section",
)
_DIAMETER = _length("diameter", "Diameter", BOOM_DEFAULTS.diameter, 1.0)
_INNER = _length(
    "inner_diameter",
    "Inner Diameter",
    0.0,
    0.0,
    tooltip="Bore of the tube, the room for cables. 0 for a solid rod.",
)
ROUND_TUBE = (_CROSS_SECTION, _DIAMETER, _INNER)
SQUARE_TUBE = (
    _CROSS_SECTION,
    replace(_DIAMETER, label="Width"),
    replace(
        _INNER,
        label="Inner Width",
        tooltip="Inside width of the tube, the room for cables. 0 for a solid rod.",
    ),
)
LOFTED = (
    _length("root_diameter", "Root Diameter", BOOM_DEFAULTS.root_diameter, 1.0),
    _length("tip_diameter", "Tip Diameter", BOOM_DEFAULTS.tip_diameter, 1.0),
    ParameterField(
        key="aspect_ratio",
        label="Height / Width Ratio",
        unit="x",
        default=BOOM_DEFAULTS.aspect_ratio,
        min_value=0.2,
        max_value=5.0,
        step=0.05,
        decimals=2,
        path="geometry.aspect_ratio",
    ),
)


def cross_section_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The cross-section fields its construction and profile take."""
    geometry = _geometry(component)
    if geometry.get("construction", BOOM_DEFAULTS.construction) != "tube":
        return LOFTED
    if geometry.get("cross_section", BOOM_DEFAULTS.cross_section) == "square":
        return SQUARE_TUBE
    return ROUND_TUBE


def boom_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of the boom ``component`` as it is now."""
    return (CONSTRUCTION, SYMMETRY, *DIMENSIONS, *cross_section_fields(component))


def check_boom(component: Mapping[str, Any]) -> None:
    """Refuse a boom whose parameters do not go together, such as a bore not
    smaller than its tube."""
    boom_parameters(_geometry(component))
