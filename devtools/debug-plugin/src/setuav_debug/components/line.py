"""Line primitive component: definition, editor, and 3D scene rendering."""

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

TYPE_DEBUG_LINE = "org.setuav.debug:line"


class LineComponent(Component):
    """Line primitive component definition with unit and parameter metadata."""

    COMPONENT_TYPE = TYPE_DEBUG_LINE

    length = ParameterField(
        label="Length",
        unit="mm",
        quantity="length",
        field_type=float,
        default=200.0,
        min_value=1.0,
        max_value=50000.0,
        decimals=1,
        tooltip="Length of the line segment",
    )
    axis = ParameterField(
        label="Direction Axis",
        field_type=str,
        default="X",
        options=(("X", "X-Axis"), ("Y", "Y-Axis"), ("Z", "Z-Axis")),
        tooltip="Direction of the line",
    )
    color = ParameterField(
        label="Line Color",
        field_type=str,
        default="#E74C3C",
        widget_type="color",
        tooltip="Line segment color in Hex",
    )


def line_scene_object(line: LineComponent, position: Point3D, rotation: Point3D) -> SceneObject:
    """The scene object of a line primitive, placed at ``position``."""
    px, py, pz = position
    length = float(line.length)
    axis = str(line.axis).upper()
    color = parse_color_rgba(line.color)
    base_dir: tuple[float, float, float]
    if axis == "Y":
        base_dir = (0.0, 1.0, 0.0)
    elif axis == "Z":
        base_dir = (0.0, 0.0, 1.0)
    else:
        base_dir = (1.0, 0.0, 0.0)
    half = length * 0.5
    dir_v = rotate_vector((half * base_dir[0], half * base_dir[1], half * base_dir[2]), rotation)
    line_pts = (
        (px - dir_v[0], py - dir_v[1], pz - dir_v[2]),
        (px + dir_v[0], py + dir_v[1], pz + dir_v[2]),
    )
    return SceneObject(
        object_id=line.id,
        component_id=line.id,
        layer=DEBUG_LAYER,
        name=line.name,
        primitives=[LineSegmentsPrimitive(lines=(line_pts,), color=color)],
        envelope=line.raw_data.get("envelope"),
    )


register_renderer(LineComponent, line_scene_object)
# A line segment has no volume, so it has no envelope.
register_envelope(LineComponent, no_envelope)
