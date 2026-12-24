"""The pod: a nacelle lofted through its sections."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component

from ..engine.fuselage_geometry import create_default_section
from ..engine.pod_geometry import pod_extent_mm
from .common import geometry_of
from .sections import end_condition_fields, new_section_x, section_table

_SEGMENT = "geometry.segments.0"


def _new_section(sections: Sequence[Mapping[str, Any]], index: int) -> dict[str, Any]:
    section = create_default_section(round(new_section_x(sections, index, 60.0), 1), "circle")
    section["profile"]["diameter"] = 48.0
    return section


def _size(label: str, axis: int) -> ParameterField:
    """The pod's size along ``axis``, its loft's."""
    return ParameterField(
        label=label,
        quantity="length",
        decimals=1,
        readonly=True,
        measure=lambda component, _components: pod_extent_mm(dict(geometry_of(component)))[axis],
    )


class Pod(Component):
    """A pod: one loft through its sections, as a fuselage segment is."""

    COMPONENT_TYPE = "org.setuav.core:pod"

    length = _size("Length", 0)
    width = _size("Width", 1)
    height = _size("Height", 2)
    loft = ParameterField(
        path=f"{_SEGMENT}.loft.method",
        label="Loft",
        field_type=str,
        default="smooth",
        options=(("smooth", "Smooth"), ("ruled", "Ruled")),
        allow_formula=False,
    )
    sections = section_table("sections", f"{_SEGMENT}.sections", _new_section)
    start_condition, start_condition_weight, end_condition, end_condition_weight = (
        end_condition_fields(f"{_SEGMENT}.loft")
    )
