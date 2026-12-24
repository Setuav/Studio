"""Box primitive component: definition, editor, and 3D scene rendering."""

from __future__ import annotations

from typing import Any

from setuav_studio.api import Component, ParameterField
from setuav_studio.scene import BoxPrimitive, Point3D, SceneObject
from setuav_studio.utilities.envelope import compute_box_envelope

from .common import (
    DEBUG_LAYER,
    parse_color_rgba,
    register_envelope,
    register_renderer,
)

TYPE_DEBUG_BOX = "org.setuav.debug:box"


class BoxComponent(Component):
    """Box primitive component definition with unit and parameter metadata."""

    COMPONENT_TYPE = TYPE_DEBUG_BOX

    length = ParameterField(
        label="Length (X)",
        unit="mm",
        quantity="length",
        field_type=float,
        default=200.0,
        min_value=1.0,
        max_value=50000.0,
        decimals=1,
        tooltip="Box dimension along X axis",
    )
    width = ParameterField(
        label="Width (Y)",
        unit="mm",
        quantity="length",
        field_type=float,
        default=150.0,
        min_value=1.0,
        max_value=50000.0,
        decimals=1,
        tooltip="Box dimension along Y axis",
    )
    height = ParameterField(
        label="Height (Z)",
        unit="mm",
        quantity="length",
        field_type=float,
        default=100.0,
        min_value=1.0,
        max_value=50000.0,
        decimals=1,
        tooltip="Box dimension along Z axis",
    )
    color = ParameterField(
        label="Surface Color",
        field_type=str,
        default="#4A90E2",
        widget_type="color",
        tooltip="Surface color in Hex (e.g. #4A90E2)",
    )


def box_scene_object(box: BoxComponent, position: Point3D, rotation: Point3D) -> SceneObject:
    """The scene object of a box primitive, placed at ``position``."""
    px, py, pz = position
    return SceneObject(
        object_id=box.id,
        component_id=box.id,
        layer=DEBUG_LAYER,
        name=box.name,
        primitives=[
            BoxPrimitive(
                center=(px, py, pz),
                size=(box.length, box.width, box.height),
                color=parse_color_rgba(box.color),
                rotation=rotation,
            )
        ],
        envelope=box.raw_data.get("envelope"),
    )


def box_envelope(box: BoxComponent) -> dict[str, Any]:
    """Exact envelope of the solid box, centred on the component origin."""
    return compute_box_envelope((float(box.length), float(box.width), float(box.height)))


register_renderer(BoxComponent, box_scene_object)
register_envelope(BoxComponent, box_envelope)
