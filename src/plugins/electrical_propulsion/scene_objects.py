"""The propulsors' and batteries' scene objects, the 3D Viewer layer Studio keeps in step
with the project."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from plugins.electrical_propulsion.models.propulsor import (
    MIRROR_ROTATION_SAME,
    PROPULSOR_TYPE,
    has_propeller,
    is_clockwise,
    is_pusher,
    mirror_rotation,
    show_arrows,
)
from plugins.electrical_propulsion.powertrain import BATTERY_TYPE
from plugins.electrical_propulsion.shapes import Shape, battery_shapes, propulsor_shapes
from setuav_studio.model.appearance import hex_to_rgb, is_hex_color
from setuav_studio.model.mirror import mirror_plane, reflect_point
from setuav_studio.scene import (
    LoftPrimitive,
    RingPrimitive,
    SceneObject,
    TrianglesPrimitive,
    VisualPrimitive,
)
from setuav_studio.scene.kept import kept_shape
from setuav_studio.utilities.transform import (
    Point3D,
    Rotation3D,
    components_by_id,
    euler_to_matrix,
    resolve_world_transform,
    rotate_vector,
)

if TYPE_CHECKING:
    pass

PROPULSION_LAYER = "electrical_propulsion"
PROPULSION_LAYER_NAME = "Electrical Propulsion"
_THRUST_ARROW_COLOR = (0.15, 0.85, 1.0, 1.0)


class _Placement:
    """Takes points and directions from a propulsor's frame to the world."""

    def __init__(self, position: Point3D, rotation: Rotation3D) -> None:
        self._position = position
        self._rotation = euler_to_matrix(*rotation)

    def point(self, point: Point3D) -> Point3D:
        turned = rotate_vector(point, self._rotation)
        return (
            turned[0] + self._position[0],
            turned[1] + self._position[1],
            turned[2] + self._position[2],
        )

    def direction(self, direction: Point3D) -> Point3D:
        return rotate_vector(direction, self._rotation)


class _MirroredPlacement(_Placement):
    """A placement reflected across a plane of the vehicle."""

    def __init__(self, placement: _Placement, plane: str) -> None:
        self._placement = placement
        self._plane = plane

    def point(self, point: Point3D) -> Point3D:
        return reflect_point(self._placement.point(point), self._plane)

    def direction(self, direction: Point3D) -> Point3D:
        return reflect_point(self._placement.direction(direction), self._plane)


def _ortho_basis(axis: Point3D) -> tuple[Point3D, Point3D]:
    ax, ay, az = axis
    ref = (0.0, 0.0, 1.0) if abs(az) < 0.9 else (1.0, 0.0, 0.0)
    vx = ay * ref[2] - az * ref[1]
    vy = az * ref[0] - ax * ref[2]
    vz = ax * ref[1] - ay * ref[0]
    v_len = math.hypot(vx, vy, vz)
    v = (vx / v_len, vy / v_len, vz / v_len)
    w = (
        ay * v[2] - az * v[1],
        az * v[0] - ax * v[2],
        ax * v[1] - ay * v[0],
    )
    return v, w


def _cone_shape(
    base: Point3D,
    tip: Point3D,
    radius: float,
    color: tuple[float, float, float, float],
    *,
    segments: int = 16,
) -> TrianglesPrimitive:
    """Solid 3D cone with analytical side and base normals in local coordinates."""
    dx, dy, dz = tip[0] - base[0], tip[1] - base[1], tip[2] - base[2]
    height = math.hypot(dx, dy, dz)
    u = (dx / height, dy / height, dz / height)
    v, w = _ortho_basis(u)
    slant = math.hypot(height, radius)
    nu = radius / slant
    nr = height / slant

    ring: list[Point3D] = []
    side_normals: list[Point3D] = []
    for i in range(segments):
        angle = 2.0 * math.pi * i / segments
        ca, sa = math.cos(angle), math.sin(angle)
        rx = ca * v[0] + sa * w[0]
        ry = ca * v[1] + sa * w[1]
        rz = ca * v[2] + sa * w[2]
        ring.append((base[0] + radius * rx, base[1] + radius * ry, base[2] + radius * rz))
        side_normals.append((nu * u[0] + nr * rx, nu * u[1] + nr * ry, nu * u[2] + nr * rz))

    neg_u = (-u[0], -u[1], -u[2])
    triangles: list[tuple[Point3D, Point3D, Point3D]] = []
    normals: list[tuple[Point3D, Point3D, Point3D]] = []
    for i in range(segments):
        j = (i + 1) % segments
        na, nb = side_normals[i], side_normals[j]
        mx, my, mz = na[0] + nb[0], na[1] + nb[1], na[2] + nb[2]
        m_len = math.hypot(mx, my, mz) or 1.0
        n_mid = (mx / m_len, my / m_len, mz / m_len)
        triangles.append((ring[i], ring[j], tip))
        normals.append((na, nb, n_mid))
        triangles.append((base, ring[j], ring[i]))
        normals.append((neg_u, neg_u, neg_u))

    return TrianglesPrimitive(
        triangles=tuple(triangles),
        normals=tuple(normals),
        color=color,
        wireframe=False,
    )


def _cylinder_shape(
    start: Point3D,
    end: Point3D,
    radius: float,
    color: tuple[float, float, float, float],
    *,
    segments: int = 12,
) -> LoftPrimitive:
    dx, dy, dz = end[0] - start[0], end[1] - start[1], end[2] - start[2]
    height = math.hypot(dx, dy, dz)
    u = (dx / height, dy / height, dz / height)
    v, w = _ortho_basis(u)
    offsets = [
        (
            radius
            * (
                math.cos(2.0 * math.pi * i / segments) * v[0]
                + math.sin(2.0 * math.pi * i / segments) * w[0]
            ),
            radius
            * (
                math.cos(2.0 * math.pi * i / segments) * v[1]
                + math.sin(2.0 * math.pi * i / segments) * w[1]
            ),
            radius
            * (
                math.cos(2.0 * math.pi * i / segments) * v[2]
                + math.sin(2.0 * math.pi * i / segments) * w[2]
            ),
        )
        for i in range(segments)
    ]
    return LoftPrimitive(
        sections=(
            tuple((start[0] + ox, start[1] + oy, start[2] + oz) for ox, oy, oz in offsets),
            tuple((end[0] + ox, end[1] + oy, end[2] + oz) for ox, oy, oz in offsets),
        ),
        color=color,
        interpolation="linear",
        station_spacing=0.0,
        closed_ends=True,
        wireframe=False,
        feature_wire="none",
    )


def _spin_arrow_shapes(
    radius: float,
    *,
    clockwise: bool,
    color: tuple[float, float, float, float],
) -> tuple[Shape, ...]:
    """Two 3D cones on opposite sides of the propeller disk ring indicating spin direction."""
    spin = 1.0 if clockwise else -1.0
    cone_len = min(16.0, max(7.0, 0.16 * radius))
    cone_r = 0.35 * cone_len
    cones: list[Shape] = []
    for azimuth in (0.5 * math.pi, 1.5 * math.pi):
        cos_a, sin_a = math.cos(azimuth), math.sin(azimuth)
        ty, tz = -spin * sin_a, spin * cos_a
        cy, cz = radius * cos_a, radius * sin_a
        base = (0.0, cy - 0.5 * cone_len * ty, cz - 0.5 * cone_len * tz)
        tip = (0.0, cy + 0.5 * cone_len * ty, cz + 0.5 * cone_len * tz)
        cones.append(_cone_shape(base, tip, cone_r, color))
    return tuple(cones)


def _thrust_arrow_shapes(
    diameter: float,
    *,
    pusher: bool,
) -> tuple[Shape, ...]:
    """3D shaft + cone thrust arrow drawn in open air clear of the hub and shaft tip."""
    hub_half = 0.5 * min(20.0, max(5.0, 0.05 * diameter)) if diameter > 0.0 else 0.0
    total_len = min(40.0, max(22.0, 0.17 * diameter)) if diameter > 0.0 else 28.0
    head_len = 0.34 * total_len
    shaft_len = total_len - head_len
    head_r = 0.13 * total_len
    shaft_r = 0.042 * total_len
    clearance = hub_half + 18.0
    if pusher:
        # Open air is behind the propeller (-X local); arrow points +X toward the hub/motor.
        shaft_start = (-clearance - total_len, 0.0, 0.0)
        head_base = (-clearance - head_len, 0.0, 0.0)
        head_tip = (-clearance, 0.0, 0.0)
    else:
        # Puller: open air is ahead of the propeller (-X local); arrow pulls -X away from motor.
        shaft_start = (-clearance, 0.0, 0.0)
        head_base = (-clearance - shaft_len, 0.0, 0.0)
        head_tip = (-clearance - total_len, 0.0, 0.0)

    return (
        _cylinder_shape(shaft_start, head_base, shaft_r, _THRUST_ARROW_COLOR),
        _cone_shape(head_base, head_tip, head_r, _THRUST_ARROW_COLOR),
    )


def _propulsor_primitives(
    component: dict[str, Any], by_id: dict[str, dict[str, Any]]
) -> list[VisualPrimitive]:
    """The propeller disk, 3D spin/thrust arrows, propeller and motor of each unit."""
    position, rotation = resolve_world_transform(str(component["id"]), by_id)
    return list(_placed_propulsor(component, position, rotation, mirror_plane(component, by_id)))


@kept_shape("parameters", "color")
def _placed_propulsor(
    component: dict[str, Any], position: Point3D, rotation: Rotation3D, plane: str | None
) -> tuple[VisualPrimitive, ...]:
    parameters = component["parameters"]
    primary = _Placement(position, rotation)
    pusher = (
        is_pusher(parameters)
        if parameters.get("propulsion_mode") is not None
        else primary.direction((1.0, 0.0, 0.0))[0] < 0.0
    )
    clockwise = is_clockwise(parameters)
    same_mirror_spin = mirror_rotation(parameters) == MIRROR_ROTATION_SAME

    units: list[tuple[_Placement, bool]] = [(primary, clockwise)]
    if plane is not None:
        # Mirroring reverses spin handedness; invert before mirroring to co-rotate.
        mirrored_cw = (not clockwise) if same_mirror_spin else clockwise
        units.append((_MirroredPlacement(primary, plane), mirrored_cw))

    raw_ring_color = component.get("color")
    ring_color = (
        (*hex_to_rgb(str(raw_ring_color)), 1.0)
        if is_hex_color(raw_ring_color)
        else (1.0, 1.0, 1.0, 1.0)
    )
    primitives: list[VisualPrimitive] = []
    diameter = float(parameters["propeller_diameter"]) if has_propeller(parameters) else 0.0
    draw_arrows = show_arrows(parameters)
    for placement, unit_cw in units:
        if has_propeller(parameters):
            radius = 0.5 * diameter
            primitives.append(
                RingPrimitive(
                    center=placement.point((0.0, 0.0, 0.0)),
                    normal=placement.direction((1.0, 0.0, 0.0)),
                    radius=radius,
                    color=ring_color,
                    segments=48,
                )
            )
            if draw_arrows:
                primitives.extend(
                    _placed(shape, placement)
                    for shape in _spin_arrow_shapes(radius, clockwise=unit_cw, color=ring_color)
                )
        shapes = propulsor_shapes(parameters, pusher=pusher, clockwise=unit_cw)
        if shapes:
            if draw_arrows:
                primitives.extend(
                    _placed(shape, placement)
                    for shape in _thrust_arrow_shapes(diameter, pusher=pusher)
                )
            primitives.extend(_placed(shape, placement) for shape in shapes)
    return tuple(primitives)


def _battery_primitives(
    component: dict[str, Any], by_id: dict[str, dict[str, Any]]
) -> list[VisualPrimitive]:
    """The 3D battery pack shapes in world coordinates."""
    return list(_placed_battery(component, *resolve_world_transform(str(component["id"]), by_id)))


@kept_shape("parameters", "color")
def _placed_battery(
    component: dict[str, Any], position: Point3D, rotation: Rotation3D
) -> tuple[VisualPrimitive, ...]:
    placement = _Placement(position, rotation)
    shapes = battery_shapes(component["parameters"], body_color=component.get("color"))
    return tuple(_placed(shape, placement) for shape in shapes)


def _placed(shape: Shape, placement: _Placement) -> Shape:
    if isinstance(shape, LoftPrimitive):
        return replace(
            shape,
            sections=tuple(
                tuple(placement.point(point) for point in section) for section in shape.sections
            ),
        )
    assert shape.normals is not None
    return replace(
        shape,
        triangles=tuple(
            (placement.point(a), placement.point(b), placement.point(c))
            for a, b, c in shape.triangles
        ),
        normals=tuple(
            (placement.direction(a), placement.direction(b), placement.direction(c))
            for a, b, c in shape.normals
        ),
    )


def propulsion_scene_objects(project: Any) -> list[SceneObject]:
    """The scene objects of the propulsors and batteries of ``project``."""
    comps = project.data["components"]
    comps_by_id = components_by_id(comps)
    objects: list[SceneObject] = []
    for comp in comps:
        if not isinstance(comp, dict):
            continue
        ctype = str(comp.get("type") or "")
        if ctype not in (PROPULSOR_TYPE, BATTERY_TYPE):
            continue
        comp_id = str(comp["id"])
        if ctype == PROPULSOR_TYPE:
            primitives = _propulsor_primitives(comp, comps_by_id)
        else:
            primitives = _battery_primitives(comp, comps_by_id)
        # Without a geometry there is nothing to draw.
        if not primitives:
            continue
        objects.append(
            SceneObject(
                object_id=comp_id,
                component_id=comp_id,
                layer=PROPULSION_LAYER,
                name=str(comp.get("name") or comp_id),
                primitives=primitives,
                # Components keep their own per-part colors; component-level color
                # tints the propeller ring (propulsor) or pack wrap (battery).
                own_colors=True,
            )
        )
    return objects
