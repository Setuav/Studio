"""Ring primitive component: definition, editor, and 3D scene rendering."""

from __future__ import annotations

from setuav_studio.api import Component, ParameterField
from setuav_studio.scene import Point3D, RingPrimitive, SceneObject

from .common import (
    DEBUG_LAYER,
    no_envelope,
    parse_color_rgba,
    register_envelope,
    register_renderer,
    rotate_vector,
)

TYPE_DEBUG_RING = "org.setuav.debug:ring"


class RingComponent(Component):
    """Ring primitive component definition with unit and parameter metadata."""

    COMPONENT_TYPE = TYPE_DEBUG_RING

    outer_radius = ParameterField(
        label="Outer Radius",
        unit="mm",
        quantity="length",
        field_type=float,
        default=125.0,
        min_value=1.0,
        max_value=10000.0,
        decimals=1,
        tooltip="Outer boundary radius",
    )
    axis = ParameterField(
        label="Normal Axis",
        field_type=str,
        default="Z",
        options=(("X", "X-Axis"), ("Y", "Y-Axis"), ("Z", "Z-Axis")),
        tooltip="Normal axis of the ring plane",
    )
    color = ParameterField(
        label="Wireframe Color",
        field_type=str,
        default="#F1C40F",
        widget_type="color",
        tooltip="Ring wireframe color in Hex",
    )


def ring_scene_object(ring: RingComponent, position: Point3D, rotation: Point3D) -> SceneObject:
    """The scene object of a ring primitive, placed at ``position``."""
    px, py, pz = position
    outer_r = float(ring.outer_radius)
    axis = str(ring.axis).upper()
    base_normal: tuple[float, float, float]
    if axis == "X":
        base_normal = (1.0, 0.0, 0.0)
    elif axis == "Y":
        base_normal = (0.0, 1.0, 0.0)
    else:
        base_normal = (0.0, 0.0, 1.0)
    normal = rotate_vector(base_normal, rotation)
    color = parse_color_rgba(ring.color)
    return SceneObject(
        object_id=ring.id,
        component_id=ring.id,
        layer=DEBUG_LAYER,
        name=ring.name,
        primitives=[RingPrimitive(center=(px, py, pz), normal=normal, radius=outer_r, color=color)],
        envelope=ring.raw_data.get("envelope"),
    )


register_renderer(RingComponent, ring_scene_object)
# A ring is a wireframe circle without volume, so it has no envelope.
register_envelope(RingComponent, no_envelope)
