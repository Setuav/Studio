"""3D raycasting, hit testing, and geometric intersection math."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from functools import cached_property

import numpy as np

from setuav_studio.scene.primitives import Point3D, RingPrimitive, VisualPrimitive
from setuav_studio.scene.scene_object import SceneObject


def _box_corners(
    center: Point3D,
    size: Point3D,
    rotation: Point3D = (0.0, 0.0, 0.0),
) -> list[Point3D]:
    cx, cy, cz = center
    sx, sy, sz = size
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    raw_corners = (
        (-hx, -hy, -hz),
        (hx, -hy, -hz),
        (hx, hy, -hz),
        (-hx, hy, -hz),
        (-hx, -hy, hz),
        (hx, -hy, hz),
        (hx, hy, hz),
        (-hx, hy, hz),
    )
    roll, pitch, yaw = rotation if len(rotation) >= 3 else (0.0, 0.0, 0.0)
    if abs(roll) > 1e-6 or abs(pitch) > 1e-6 or abs(yaw) > 1e-6:
        r = math.radians(roll)
        p = math.radians(pitch)
        y_rad = math.radians(yaw)
        cr, sr = math.cos(r), math.sin(r)
        cp, sp = math.cos(p), math.sin(p)
        c_y, s_y = math.cos(y_rad), math.sin(y_rad)
        rotated: list[Point3D] = []
        for x, y, z in raw_corners:
            rx = (cp * c_y) * x + (c_y * sp * sr - s_y * cr) * y + (c_y * sp * cr + s_y * sr) * z
            ry = (cp * s_y) * x + (s_y * sp * sr + c_y * cr) * y + (s_y * sp * cr - c_y * sr) * z
            rz = (-sp) * x + (cp * sr) * y + (cp * cr) * z
            rotated.append((cx + rx, cy + ry, cz + rz))
        return rotated
    return [(cx + x, cy + y, cz + z) for x, y, z in raw_corners]


def _ring_distance(ring: RingPrimitive, origin: Point3D, direction: Point3D) -> float | None:
    """How far along the ray it meets the disc ``ring`` outlines."""
    length = math.sqrt(sum(value * value for value in ring.normal))
    if length <= 1e-9:
        return None
    normal = [value / length for value in ring.normal]
    slope = sum(n * d for n, d in zip(normal, direction, strict=True))
    if abs(slope) <= 1e-9:
        return None
    distance = sum(n * (c - o) for n, c, o in zip(normal, ring.center, origin, strict=True)) / slope
    hit = [o + distance * d for o, d in zip(origin, direction, strict=True)]
    return distance if distance >= 0.0 and math.dist(hit, ring.center) <= ring.radius else None


class PickMesh:
    """What a ray meets of a scene object: the surface it is drawn with, given as the
    vertices of :func:`build_primitive_solid_vertices` in float32 bytes, and the discs
    of its rings."""

    def __init__(self, solid_vertices: bytes, primitives: Sequence[VisualPrimitive]) -> None:
        # Position, normal and color of each corner, three corners to a triangle.
        vertices = np.frombuffer(solid_vertices, dtype=np.float32).reshape(-1, 9)[:, :3]
        self._corners = vertices.astype(np.float64).reshape(-1, 3, 3)
        if len(vertices):
            # A margin for the rounding of a ray along a face of the box.
            self._low = np.array([vertices[:, axis].min() for axis in range(3)]) - 1e-3
            self._high = np.array([vertices[:, axis].max() for axis in range(3)]) + 1e-3
        self._rings = [prim for prim in primitives if isinstance(prim, RingPrimitive)]

    @cached_property
    def _triangles(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The first corner of each triangle and the edges from it to the others."""
        first = self._corners[:, 0]
        return first, self._corners[:, 1] - first, self._corners[:, 2] - first

    def distance(self, origin: Point3D, direction: Point3D) -> float | None:
        """How far along the ray it first meets the object; None when it misses."""
        distances = [_ring_distance(ring, origin, direction) for ring in self._rings]
        distances.append(self._surface_distance(np.array(origin), np.array(direction)))
        return min((value for value in distances if value is not None), default=None)

    def _surface_distance(self, origin: np.ndarray, direction: np.ndarray) -> float | None:
        if not len(self._corners) or not self._meets_box(origin, direction):
            return None
        first, edge1, edge2 = self._triangles
        across = np.cross(direction, edge2)
        determinant = np.einsum("ij,ij->i", edge1, across)
        # A ray in the plane of a triangle does not cross it.
        crossed = np.abs(determinant) >= 1e-9
        first, edge1, edge2, across = (part[crossed] for part in (first, edge1, edge2, across))
        inverse = 1.0 / determinant[crossed]
        offset = origin - first
        u = np.einsum("ij,ij->i", offset, across) * inverse
        perpendicular = np.cross(offset, edge1)
        v = (perpendicular @ direction) * inverse
        distance = np.einsum("ij,ij->i", edge2, perpendicular) * inverse
        hits = distance[(u >= 0.0) & (v >= 0.0) & (u + v <= 1.0) & (distance >= 0.0)]
        return float(hits.min()) if len(hits) else None

    def _meets_box(self, origin: np.ndarray, direction: np.ndarray) -> bool:
        # Along an axis the ray does not move on, it is between the box's faces or misses.
        moving = np.abs(direction) > 1e-12
        still = ~moving
        if np.any((origin[still] < self._low[still]) | (origin[still] > self._high[still])):
            return False
        to_low = (self._low[moving] - origin[moving]) / direction[moving]
        to_high = (self._high[moving] - origin[moving]) / direction[moving]
        leaves = np.maximum(to_low, to_high).min()
        return bool(leaves >= max(0.0, np.minimum(to_low, to_high).max()))


def hit_test_scene(
    scene_objects: Mapping[str, SceneObject],
    pick_mesh: Callable[[str, SceneObject], PickMesh],
    origin: Point3D,
    direction: Point3D,
) -> str | None:
    """The component of the nearest visible scene object the ray hits; objects
    that draw no component are not picked. ``pick_mesh`` gives an object's mesh."""
    best_distance: float | None = None
    best_id: str | None = None
    for object_id, obj in scene_objects.items():
        if not obj.visible or obj.component_id is None:
            continue
        distance = pick_mesh(object_id, obj).distance(origin, direction)
        if distance is not None and (best_distance is None or distance < best_distance):
            best_distance = distance
            best_id = obj.component_id
    return best_id
