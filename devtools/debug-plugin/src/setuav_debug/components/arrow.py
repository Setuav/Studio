"""Arrow primitive component: definition, editor, and 3D scene rendering."""

from __future__ import annotations

from setuav_studio.api import Component, ParameterField
from setuav_studio.scene import LineSegmentsPrimitive, Point3D, SceneObject

from .common import (
    DEBUG_LAYER,
    no_envelope,
    parse_color_rgba,
    register_envelope,
    register_renderer,
    rotate_vector,
)

TYPE_DEBUG_ARROW = "org.setuav.debug:arrow"


class ArrowComponent(Component):
    """Arrow primitive component definition with unit and parameter metadata."""

    COMPONENT_TYPE = TYPE_DEBUG_ARROW

    length = ParameterField(
        label="Length",
        unit="mm",
        quantity="length",
        field_type=float,
        default=150.0,
        min_value=1.0,
        max_value=10000.0,
        decimals=1,
        tooltip="Length of each directional arrow",
    )
    axis = ParameterField(
        label="Axes",
        field_type=str,
        default="All",
        options=(
            ("All", "All Axes (X, Y, Z)"),
            ("X", "X-Axis"),
            ("Y", "Y-Axis"),
            ("Z", "Z-Axis"),
        ),
        tooltip="Axes along which arrows are rendered",
    )
    color = ParameterField(
        label="Arrow Color",
        field_type=str,
        default="#1ABC9C",
        widget_type="color",
        tooltip="Arrow color in Hex",
    )


def arrow_scene_object(arrow: ArrowComponent, position: Point3D, rotation: Point3D) -> SceneObject:
    """The scene object of an arrow primitive, placed at ``position``."""
    px, py, pz = position
    length = float(arrow.length)
    axis = str(arrow.axis)
    color = parse_color_rgba(arrow.color)
    arrows: list[tuple[Point3D, Point3D]] = []
    base_dirs: list[tuple[float, float, float]]
    if axis == "X":
        base_dirs = [(length, 0.0, 0.0)]
    elif axis == "Y":
        base_dirs = [(0.0, length, 0.0)]
    elif axis == "Z":
        base_dirs = [(0.0, 0.0, length)]
    else:
        base_dirs = [(length, 0.0, 0.0), (0.0, length, 0.0), (0.0, 0.0, length)]

    for bdir in base_dirs:
        rdir = rotate_vector(bdir, rotation)
        arrows.append(((px, py, pz), (px + rdir[0], py + rdir[1], pz + rdir[2])))

    return SceneObject(
        object_id=arrow.id,
        component_id=arrow.id,
        layer=DEBUG_LAYER,
        name=arrow.name,
        primitives=[LineSegmentsPrimitive(lines=tuple(arrows), color=color)],
        envelope=arrow.raw_data.get("envelope"),
    )


register_renderer(ArrowComponent, arrow_scene_object)
# Arrows are line segments without volume, so they have no envelope.
register_envelope(ArrowComponent, no_envelope)
