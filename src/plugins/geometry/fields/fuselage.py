"""The fields of a fuselage: its segments, each a loft through its sections."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from setuav_studio.api import ParameterField, TableParameterField

from ..engine.fuselage_geometry import create_default_section, create_default_segment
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
            key="tag", label="Tag", field_type=str, default="", allow_formula=False, path="tag"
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


def fuselage_fields(_component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a fuselage."""
    return (SEGMENTS,)
