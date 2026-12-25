"""The fuselage: segments in a row, each a loft through its sections."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any

from setuav_studio.api import ParameterField, TableParameterField
from setuav_studio.model import Component

from ..engine.fuselage_geometry import (
    create_default_section,
    create_default_segment,
    fuselage_size,
    scale_fuselage_geometry,
)
from .sections import end_condition_fields, new_section_x, section_table

_SCALE_ITERATIONS = 30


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


def _size(label: str, axis: int) -> ParameterField:
    """The fuselage's size along ``axis``, its loft's; set, the fuselage scales to it
    along that axis, its radii with the cross-section: by the square root of a
    width or height factor, so that scaling both scales them as much; its end
    fillets by the cube root of any factor."""

    def measure(component: Mapping[str, Any], _components: Any) -> float:
        return fuselage_size(dict(component))[axis]

    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        size = fuselage_size(component)[axis]
        if size <= 0.0:
            raise ValueError(f"The fuselage has no {label.lower()} to scale")

        def scale(target: dict[str, Any], factor: float) -> None:
            scales = {("scale_x", "scale_y", "scale_z")[axis]: factor}
            radius = 1.0 if axis == 0 else math.sqrt(factor)
            scale_fuselage_geometry(target, scale_radius=radius, **scales)

        # What a tilted section reaches past its place does not scale with it, so the
        # factor is corrected until the fuselage has the size.
        factor = 1.0
        for _ in range(_SCALE_ITERATIONS):
            factor *= value / size
            trial = deepcopy(component)
            scale(trial, factor)
            size = fuselage_size(trial)[axis]
            if abs(size - value) <= 1e-3:
                break
        if abs(size - value) >= 0.05:
            raise ValueError(f"The fuselage's {label.lower()} cannot be {value:g} mm")
        scale(component, factor)

    return ParameterField(
        label=label,
        quantity="length",
        min_value=0.0,
        exclusive_min=True,
        decimals=1,
        allow_formula=False,
        measure=measure,
        apply=apply,
    )


END_CONDITIONS = end_condition_fields("loft", in_parameters=False)


class Fuselage(Component):
    """A fuselage: its size, which scales it whole, and its segments."""

    COMPONENT_TYPE = "org.setuav.core:fuselage"

    length = _size("Length", 0)
    width = _size("Width", 1)
    height = _size("Height", 2)
    segments = TableParameterField(
        path="geometry.segments",
        label="Segments",
        min_rows=1,
        new_row=_new_segment,
        columns=(
            ParameterField(
                key="tag",
                label="Tag",
                field_type=str,
                default="",
                allow_formula=False,
                unique=True,
            ),
            ParameterField(
                key="method",
                path="loft.method",
                label="Method",
                field_type=str,
                default="smooth",
                options=(("smooth", "Smooth"), ("ruled", "Ruled")),
                allow_formula=False,
            ),
            section_table("sections", "sections", _new_section),
            *END_CONDITIONS,
        ),
    )
