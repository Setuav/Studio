"""What the 3D scene shows: objects, their primitives and layers, without any renderer."""

from __future__ import annotations

from setuav_studio.scene.layer import DEFAULT_LAYER, MASS_LAYER, Layer
from setuav_studio.scene.primitives import (
    BoxPrimitive,
    ColorRGB,
    ColorRGBA,
    CylinderPrimitive,
    LineSegmentsPrimitive,
    LoftPrimitive,
    PlanePrimitive,
    Point3D,
    RingPrimitive,
    TrianglesPrimitive,
    VisualPrimitive,
)
from setuav_studio.scene.scene_object import SceneObject
from setuav_studio.scene.tessellation import tessellated_loops
from setuav_studio.scene.types import (
    EnvelopeWireGeometry,
    GeometryData,
    LoftGeometry,
    Section,
    SurfaceMeshGeometry,
)

__all__ = [
    "DEFAULT_LAYER",
    "MASS_LAYER",
    "BoxPrimitive",
    "ColorRGB",
    "ColorRGBA",
    "CylinderPrimitive",
    "EnvelopeWireGeometry",
    "GeometryData",
    "Layer",
    "LineSegmentsPrimitive",
    "LoftGeometry",
    "LoftPrimitive",
    "PlanePrimitive",
    "Point3D",
    "RingPrimitive",
    "SceneObject",
    "Section",
    "SurfaceMeshGeometry",
    "TrianglesPrimitive",
    "VisualPrimitive",
    "tessellated_loops",
]
