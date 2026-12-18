"""Debug primitive components package: definitions, editors, and 3D scene renderers."""

from __future__ import annotations

from .arrow import (
    TYPE_DEBUG_ARROW,
    ArrowComponent,
    arrow_scene_object,
    create_arrow_component,
)
from .box import (
    TYPE_DEBUG_BOX,
    BoxComponent,
    box_scene_object,
    create_box_component,
)
from .common import (
    DEBUG_LAYER,
    add_debug_component,
    clear_debug_components,
    debug_envelope_types,
    debug_scene_objects,
    generate_unique_identity,
    parse_color_rgba,
    resolve_world_transform,
    rotate_vector,
    sync_debug_envelope,
)
from .cylinder import (
    TYPE_DEBUG_CYLINDER,
    CylinderComponent,
    create_cylinder_component,
    cylinder_scene_object,
)
from .line import (
    TYPE_DEBUG_LINE,
    LineComponent,
    create_line_component,
    line_scene_object,
)
from .loft import (
    TYPE_DEBUG_LOFT,
    LoftComponent,
    create_loft_component,
    loft_scene_object,
    naca_airfoil_loop,
)
from .plane import (
    TYPE_DEBUG_PLANE,
    PlaneComponent,
    create_plane_component,
    plane_scene_object,
)
from .point import (
    TYPE_DEBUG_POINT,
    PointComponent,
    create_point_component,
    point_scene_object,
)
from .ring import (
    TYPE_DEBUG_RING,
    RingComponent,
    create_ring_component,
    ring_scene_object,
)
from .triangle import (
    TYPE_DEBUG_TRIANGLE,
    TriangleComponent,
    create_triangle_component,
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
    "create_arrow_component",
    "create_box_component",
    "create_cylinder_component",
    "create_line_component",
    "create_loft_component",
    "create_plane_component",
    "create_point_component",
    "create_ring_component",
    "create_triangle_component",
    "cylinder_scene_object",
    "debug_envelope_types",
    "debug_scene_objects",
    "generate_unique_identity",
    "line_scene_object",
    "loft_scene_object",
    "naca_airfoil_loop",
    "parse_color_rgba",
    "plane_scene_object",
    "point_scene_object",
    "resolve_world_transform",
    "ring_scene_object",
    "rotate_vector",
    "sync_debug_envelope",
    "triangle_scene_object",
]
