"""The fields of a fuselage: its segments, each a loft through its sections."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from setuav_studio.api import ParameterField, TableParameterField

from ..engine.fuselage_geometry import (
    create_default_section,
    create_default_segment,
    fuselage_size,
    scale_fuselage_geometry,
)
from .sections import end_condition_fields, new_section_x, section_table


def _new_section(sections: Sequence[Mapping[str, Any]], index: int) -> dict[str, Any]:
    section = create_default_section(new_section_x(sections, index, 100.0), "circle")
    section["skin"] = {"continuity": "curvature", "symmetry": "all"}
    return section


def _new_segment(segments: Sequence[Mapping[str, Any]], _index: int) -> dict[str, Any]:
    tags = {str(segment.get("tag") or "") for segment in segments}
    tag = "segment"
    number = 2
    while tag in tags:
        tag = f"segment-{number}"
        number += 1
    return create_default_segment(tag=tag, x_start=0.0, x_end=100.0)


SECTIONS = section_table("sections", "sections", _new_section)
END_CONDITIONS = end_condition_fields("loft", in_parameters=False)
SEGMENTS = TableParameterField(
    key="segments",
    label="Segments",
    path="geometry.segments",
    min_rows=1,
    new_row=_new_segment,
    columns=(
        ParameterField(
            key="tag",
            label="Tag",
            field_type=str,
            default="",
            allow_formula=False,
            path="tag",
            unique=True,
        ),
        ParameterField(
            key="method",
            label="Method",
            field_type=str,
            default="smooth",
            options=(("smooth", "Smooth"), ("ruled", "Ruled")),
            allow_formula=False,
            path="loft.method",
        ),
        SECTIONS,
        *END_CONDITIONS,
    ),
)


def _size_field(key: str, label: str, axis: int) -> ParameterField:
    """The fuselage's size along ``axis``, its loft's; set, the fuselage scales to it
    along that axis, its radii with the cross-section: by the square root of a
    width or height factor, so that scaling both scales them as much; its end
    fillets by the cube root of any factor."""

    def measure(component: Mapping[str, Any], _components: Any) -> float:
        return fuselage_size(dict(component))[axis]

    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        current = fuselage_size(component)[axis]
        if current <= 0.0:
            raise ValueError(f"The fuselage has no {label.lower()} to scale")
        factor = float(value) / current
        scales = {("scale_x", "scale_y", "scale_z")[axis]: factor}
        radius = 1.0 if axis == 0 else math.sqrt(factor)
        scale_fuselage_geometry(component, scale_radius=radius, **scales)

    return ParameterField(
        key=key,
        label=label,
        quantity="length",
        min_value=0.0,
        exclusive_min=True,
        decimals=1,
        allow_formula=False,
        measure=measure,
        apply=apply,
    )


SIZE = (
    _size_field("length", "Length", 0),
    _size_field("width", "Width", 1),
    _size_field("height", "Height", 2),
)


def fuselage_fields(_component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a fuselage."""
    return (*SIZE, SEGMENTS)
