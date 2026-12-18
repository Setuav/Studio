"""Cylinder primitive component: definition, editor, and 3D scene rendering."""

from __future__ import annotations

from typing import Any

from setuav_studio.api import Component, ParameterField
from setuav_studio.scene import CylinderPrimitive, SceneObject
from setuav_studio.utilities.envelope import compute_cylinder_envelope

from .common import (
    DEBUG_LAYER,
    parse_color_rgba,
    register_envelope,
    register_renderer,
    rotate_vector,
)

TYPE_DEBUG_CYLINDER = "org.setuav.debug:cylinder"


class CylinderComponent(Component):
    """Cylinder primitive component definition with unit and parameter metadata."""

    COMPONENT_TYPE = TYPE_DEBUG_CYLINDER

    radius = ParameterField(
        label="Radius",
        unit="mm",
        field_type=float,
        default=50.0,
        min_value=1.0,
        max_value=10000.0,
        decimals=1,
        tooltip="Radius of the cylinder cross section",
    )
    length = ParameterField(
        label="Length",
        unit="mm",
        field_type=float,
        default=200.0,
        min_value=1.0,
        max_value=50000.0,
        decimals=1,
        tooltip="Length of the cylinder along its axis",
    )
    axis = ParameterField(
        label="Alignment Axis",
        field_type=str,
        default="Z",
        options=(("X", "X-Axis"), ("Y", "Y-Axis"), ("Z", "Z-Axis")),
        tooltip="Longitudinal axis of the cylinder",
    )
    segments = ParameterField(
        label="Segments",
        field_type=int,
        default=32,
        min_value=3,
        max_value=128,
        tooltip="Number of circumferential polygon segments",
    )
    color = ParameterField(
        label="Surface Color",
        field_type=str,
        default="#E67E22",
        widget_type="color",
        tooltip="Surface color in Hex (e.g. #E67E22)",
    )


def create_cylinder_component(comp_id: str, name: str) -> CylinderComponent:
    """Create data schema for a Cylinder debug component."""
    return CylinderComponent(id=comp_id, name=name, mass=40.0)


def cylinder_scene_object(
    comp_id: str,
    name: str,
    params: dict[str, Any] | CylinderComponent,
    px: float,
    py: float,
    pz: float,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
    envelope: dict[str, Any] | None = None,
) -> SceneObject:
    """The scene object of a cylinder primitive, placed at ``(px, py, pz)``."""
    cyl = params if isinstance(params, CylinderComponent) else CylinderComponent(params)
    radius = float(cyl.radius)
    length = float(cyl.length)
    axis = str(cyl.axis).upper()
    segments = int(cyl.segments)
    color = parse_color_rgba(cyl.color)
    base_axis = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[axis]
    dir_axis = rotate_vector(base_axis, rotation)
    half = length * 0.5
    start = (px - half * dir_axis[0], py - half * dir_axis[1], pz - half * dir_axis[2])
    end = (px + half * dir_axis[0], py + half * dir_axis[1], pz + half * dir_axis[2])
    return SceneObject(
        object_id=comp_id,
        component_id=comp_id,
        layer=DEBUG_LAYER,
        name=name,
        primitives=[
            CylinderPrimitive(start=start, end=end, radius=radius, color=color, segments=segments)
        ],
        envelope=envelope,
    )


def cylinder_envelope(params: dict[str, Any]) -> dict[str, Any]:
    """Exact envelope of the solid cylinder, centred on the component origin."""
    cyl = CylinderComponent(params)
    axis = str(cyl.axis).lower()
    diameter = 2.0 * float(cyl.radius)
    size = {key: float(cyl.length) if key == axis else diameter for key in "xyz"}
    return compute_cylinder_envelope(size, axis=axis)


register_renderer(TYPE_DEBUG_CYLINDER, cylinder_scene_object)
register_envelope(TYPE_DEBUG_CYLINDER, cylinder_envelope)
