"""Debug primitive components package: definitions, editors, and 3D scene renderers."""

from __future__ import annotations

from .arrow import (
    TYPE_DEBUG_ARROW,
    ArrowComponent,
    arrow_scene_object,
)
from .box import (
    TYPE_DEBUG_BOX,
    BoxComponent,
    box_scene_object,
)
from .common import (
    DEBUG_LAYER,
    add_debug_component,
    clear_debug_components,
    debug_scene_objects,
    new_primitive,
    parse_color_rgba,
    resolve_world_transform,
    rotate_vector,
    sync_debug_envelope,
)
from .cylinder import (
    TYPE_DEBUG_CYLINDER,
    CylinderComponent,
    cylinder_scene_object,
)
from .line import (
    TYPE_DEBUG_LINE,
    LineComponent,
    line_scene_object,
)
from .loft import (
    TYPE_DEBUG_LOFT,
    LoftComponent,
    loft_scene_object,
    naca_airfoil_loop,
)
from .plane import (
    TYPE_DEBUG_PLANE,
    PlaneComponent,
    plane_scene_object,
)
from .point import (
    TYPE_DEBUG_POINT,
    PointComponent,
    point_scene_object,
)
from .ring import (
    TYPE_DEBUG_RING,
    RingComponent,
    ring_scene_object,
)
from .triangle import (
    TYPE_DEBUG_TRIANGLE,
    TriangleComponent,
    triangle_scene_object,
)

ALL_DEBUG_TYPES = (
    TYPE_DEBUG_BOX,
    TYPE_DEBUG_CYLINDER,
    TYPE_DEBUG_RING,
    TYPE_DEBUG_PLANE,
    TYPE_DEBUG_LINE,
    TYPE_DEBUG_TRIANGLE,
    TYPE_DEBUG_LOFT,
    TYPE_DEBUG_POINT,
    TYPE_DEBUG_ARROW,
)

__all__ = [
    "ALL_DEBUG_TYPES",
    "DEBUG_LAYER",
    "TYPE_DEBUG_ARROW",
    "TYPE_DEBUG_BOX",
    "TYPE_DEBUG_CYLINDER",
    "TYPE_DEBUG_LINE",
    "TYPE_DEBUG_LOFT",
    "TYPE_DEBUG_PLANE",
    "TYPE_DEBUG_POINT",
    "TYPE_DEBUG_RING",
    "TYPE_DEBUG_TRIANGLE",
    "ArrowComponent",
    "BoxComponent",
    "CylinderComponent",
    "LineComponent",
    "LoftComponent",
    "PlaneComponent",
    "PointComponent",
    "RingComponent",
    "TriangleComponent",
    "add_debug_component",
    "arrow_scene_object",
    "box_scene_object",
    "clear_debug_components",
    "cylinder_scene_object",
    "debug_scene_objects",
    "line_scene_object",
    "loft_scene_object",
    "naca_airfoil_loop",
    "new_primitive",
    "parse_color_rgba",
    "plane_scene_object",
    "point_scene_object",
    "resolve_world_transform",
    "ring_scene_object",
    "rotate_vector",
    "sync_debug_envelope",
    "triangle_scene_object",
]
