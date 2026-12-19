"""The fields of a pod: its symmetry, its loft and its sections, one segment's."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from setuav_studio.api import ParameterField

from ..engine.fuselage_geometry import create_default_section
from .common import SYMMETRY
from .sections import end_condition_fields, new_section_x, section_table

_SEGMENT = "geometry.segments.0"


def _new_section(sections: Sequence[Mapping[str, Any]], index: int) -> dict[str, Any]:
    section = create_default_section(round(new_section_x(sections, index, 60.0), 1), "circle")
    section["profile"]["diameter"] = 48.0
    return section


LOFT_METHOD = ParameterField(
    key="loft",
    label="Loft",
    field_type=str,
    default="smooth",
    options=(("smooth", "Smooth"), ("ruled", "Ruled")),
    allow_formula=False,
    path=f"{_SEGMENT}.loft.method",
)
SECTIONS = section_table("sections", f"{_SEGMENT}.sections", _new_section)
END_CONDITIONS = end_condition_fields(f"{_SEGMENT}.loft")


def pod_fields(_component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a pod."""
    return (SYMMETRY, LOFT_METHOD, SECTIONS, *END_CONDITIONS)
