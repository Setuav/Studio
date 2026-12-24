"""Point cloud primitive component: definition, editor, and 3D scene rendering."""

from __future__ import annotations

import math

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

TYPE_DEBUG_POINT = "org.setuav.debug:point"


class PointComponent(Component):
    """Point cloud primitive component definition with unit and parameter metadata."""

    COMPONENT_TYPE = TYPE_DEBUG_POINT

    count = ParameterField(
        label="Point Count",
        field_type=int,
        default=100,
        min_value=1,
        max_value=10000,
        tooltip="Number of points distributed on sphere surface",
    )
    radius = ParameterField(
        label="Sphere Radius",
        unit="mm",
        quantity="length",
        field_type=float,
        default=150.0,
        min_value=1.0,
        max_value=10000.0,
        decimals=1,
        tooltip="Radius of the distribution sphere",
    )
    point_size = ParameterField(
        label="Point Size",
        unit="px",
        field_type=float,
        default=4.0,
        min_value=1.0,
        max_value=32.0,
        decimals=1,
        tooltip="Rendered point size in pixels",
    )
    color = ParameterField(
        label="Point Color",
        field_type=str,
        default="#E74C3C",
        widget_type="color",
        tooltip="Point color in Hex",
    )


def point_scene_object(pt: PointComponent, position: Point3D, rotation: Point3D) -> SceneObject:
    """The scene object of a point cloud primitive, placed at ``position``."""
    px, py, pz = position
    count = max(1, int(pt.count))
    radius = float(pt.radius)
    pt_size = float(pt.point_size)
    color = parse_color_rgba(pt.color)
    pts: list[tuple[float, float, float]] = []
    phi = math.pi * (math.sqrt(5.0) - 1.0)
    for i in range(count):
        y_norm = 1.0 - (i / float(count - 1)) * 2.0 if count > 1 else 0.0
        r_y = math.sqrt(max(0.0, 1.0 - y_norm * y_norm))
        theta = phi * i
        lx = math.cos(theta) * r_y * radius
        ly = math.sin(theta) * r_y * radius
        lz = y_norm * radius
        rx, ry, rz = rotate_vector((lx, ly, lz), rotation)
        pts.append((px + rx, py + ry, pz + rz))
    # Each point is drawn as three short crossing segments.
    half = pt_size * 0.5
    segments: list[tuple[Point3D, Point3D]] = []
    for x, y, z in pts:
        segments.append(((x - half, y, z), (x + half, y, z)))
        segments.append(((x, y - half, z), (x, y + half, z)))
        segments.append(((x, y, z - half), (x, y, z + half)))
    return SceneObject(
        object_id=pt.id,
        component_id=pt.id,
        layer=DEBUG_LAYER,
        name=pt.name,
        primitives=[LineSegmentsPrimitive(lines=tuple(segments), color=color)],
        envelope=pt.raw_data.get("envelope"),
    )


register_renderer(PointComponent, point_scene_object)
# A point cloud has no volume, so it has no envelope.
register_envelope(PointComponent, no_envelope)
