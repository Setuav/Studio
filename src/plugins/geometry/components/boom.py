"""The boom: a tube of one section along its length, or a lofted boom that tapers."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component

from ..engine.boom_geometry import BOOM_DEFAULTS, boom_parameters
from .common import geometry_of

# The fields only one construction has.
_TUBE = ("cross_section", "diameter", "inner_diameter")
_LOFTED = ("root_diameter", "tip_diameter", "aspect_ratio")


def _aft_length(component: Mapping[str, Any], _components: Any) -> float:
    geometry = geometry_of(component)
    return float(geometry.get("length", BOOM_DEFAULTS.length)) - float(
        geometry.get("forward_extension", BOOM_DEFAULTS.forward_extension)
    )


def _along(key: str, label: str, minimum: float) -> ParameterField:
    return ParameterField(
        path=f"geometry.{key}",
        label=label,
        quantity="length",
        default=getattr(BOOM_DEFAULTS, key),
        min_value=minimum,
        max_value=20000.0,
        step=10.0,
        decimals=1,
    )


def _across(key: str, label: str) -> ParameterField:
    return ParameterField(
        path=f"geometry.{key}",
        label=label,
        quantity="length",
        default=getattr(BOOM_DEFAULTS, key),
        min_value=1.0,
        max_value=5000.0,
        step=1.0,
        decimals=1,
    )


class Boom(Component):
    """A boom, from its forward end; a tail or a pod attaches along it."""

    COMPONENT_TYPE = "org.setuav.core:boom"

    construction = ParameterField(
        path="geometry.construction",
        label="Construction",
        field_type=str,
        default=BOOM_DEFAULTS.construction,
        options=(("tube", "Tube"), ("lofted", "Lofted")),
        allow_formula=False,
    )
    length = _along("length", "Length", 1.0)
    forward_extension = _along("forward_extension", "Forward Extension", 0.0)
    aft_length = ParameterField(
        label="Aft Length",
        quantity="length",
        default=BOOM_DEFAULTS.aft_length,
        decimals=1,
        readonly=True,
        measure=_aft_length,
    )

    cross_section = ParameterField(
        path="geometry.cross_section",
        label="Profile",
        field_type=str,
        default=BOOM_DEFAULTS.cross_section,
        options=(("circle", "Round"), ("square", "Square")),
        allow_formula=False,
    )
    diameter = _across("diameter", "Diameter")
    inner_diameter = replace(
        _across("inner_diameter", "Inner Diameter"),
        default=0.0,
        min_value=0.0,
        tooltip="Bore of the tube, the room for cables. 0 for a solid rod.",
    )

    root_diameter = _across("root_diameter", "Root Diameter")
    tip_diameter = _across("tip_diameter", "Tip Diameter")
    aspect_ratio = ParameterField(
        path="geometry.aspect_ratio",
        label="Height / Width Ratio",
        unit="x",
        default=BOOM_DEFAULTS.aspect_ratio,
        min_value=0.2,
        max_value=5.0,
        step=0.05,
        decimals=2,
    )

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """Its fields, with the cross-section's its construction and profile take."""
        parameters = component.get("parameters") or {}
        tube = cls.construction.chosen(parameters) == "tube"
        return _fields_of(cls, tube, tube and cls.cross_section.chosen(parameters) == "square")


@functools.cache
def _fields_of(cls: type[Boom], tube: bool, square: bool) -> tuple[ParameterField, ...]:
    dropped = _LOFTED if tube else _TUBE
    across = {
        "diameter": replace(cls.diameter, label="Width"),
        "inner_diameter": replace(
            cls.inner_diameter,
            label="Inner Width",
            tooltip="Inside width of the tube, the room for cables. 0 for a solid rod.",
        ),
    }
    return tuple(
        across.get(field.key, field) if square else field
        for field in cls.get_fields()
        if field.key not in dropped
    )


def check_boom(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a boom whose parameters do not go together, such as a bore not
    smaller than its tube."""
    boom_parameters(geometry_of(component))
