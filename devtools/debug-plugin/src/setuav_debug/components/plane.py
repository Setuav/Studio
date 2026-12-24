"""Plane primitive component: definition, editor, and 3D scene rendering."""

from __future__ import annotations

from setuav_studio.api import Component, ParameterField
from setuav_studio.scene import PlanePrimitive, Point3D, SceneObject

from .common import (
    DEBUG_LAYER,
    no_envelope,
    parse_color_rgba,
    register_envelope,
    register_renderer,
    rotate_vector,
)

TYPE_DEBUG_PLANE = "org.setuav.debug:plane"


class PlaneComponent(Component):
    """Plane primitive component definition with unit and parameter metadata."""

    COMPONENT_TYPE = TYPE_DEBUG_PLANE

    width = ParameterField(
        label="Width",
        unit="mm",
        quantity="length",
        field_type=float,
        default=200.0,
        min_value=1.0,
        max_value=50000.0,
        decimals=1,
        tooltip="Width of the rectangular plane",
    )
    length = ParameterField(
        label="Length / Height",
        unit="mm",
        quantity="length",
        field_type=float,
        default=200.0,
        min_value=1.0,
        max_value=50000.0,
        decimals=1,
        tooltip="Length or height of the rectangular plane",
    )
    axis = ParameterField(
        label="Orientation Plane",
        field_type=str,
        default="XY",
        options=(
            ("XY", "XY-Plane (Z-up)"),
            ("XZ", "XZ-Plane (Y-up)"),
            ("YZ", "YZ-Plane (X-up)"),
        ),
        tooltip="Reference plane determining normal axis",
    )
    color = ParameterField(
        label="Surface Color",
        field_type=str,
        default="#2ECC71",
        widget_type="color",
        tooltip="Plane surface color in Hex",
    )


def plane_scene_object(plane: PlaneComponent, position: Point3D, rotation: Point3D) -> SceneObject:
    """The scene object of a plane primitive, placed at ``position``."""
    px, py, pz = position
    w = float(plane.width)
    length = float(plane.length)
    axis = str(plane.axis).upper()
    color = parse_color_rgba(plane.color)
    base_normal: tuple[float, float, float]
    if axis == "XZ":
        base_normal = (0.0, 1.0, 0.0)
    elif axis == "YZ":
        base_normal = (1.0, 0.0, 0.0)
    else:
        base_normal = (0.0, 0.0, 1.0)
    normal = rotate_vector(base_normal, rotation)
    return SceneObject(
        object_id=plane.id,
        component_id=plane.id,
        layer=DEBUG_LAYER,
        name=plane.name,
        primitives=[
            PlanePrimitive(center=(px, py, pz), normal=normal, width=w, height=length, color=color)
        ],
        envelope=plane.raw_data.get("envelope"),
    )


register_renderer(PlaneComponent, plane_scene_object)
# A plane is a zero-thickness surface without volume, so it has no envelope.
register_envelope(PlaneComponent, no_envelope)
