"""Shapes of a propulsor's motor and propeller in the propulsor's own frame.

The origin is the center of the propeller. The motor lies behind it along +X, with
its shaft through the propeller's hub and its mounting base at the far end.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from functools import cache
from itertools import pairwise
from typing import Any

import numpy as np

from plugins.electrical_propulsion.models.battery import (
    PACK_FORMAT_CYLINDRICAL,
    PACK_FORMAT_NONE,
    PACK_FORMAT_POUCH,
    battery_geometry,
)
from plugins.electrical_propulsion.models.propulsor import (
    MOTOR_TYPE_CLOSED_CAN,
    MOTOR_TYPE_NONE,
    MOTOR_TYPE_OPEN_BELL,
    has_propeller,
    motor_type,
)
from plugins.geometry.engine.airfoil import naca4
from setuav_studio.model.appearance import hex_to_rgb, is_hex_color
from setuav_studio.ui.viewport import LoftPrimitive, TrianglesPrimitive

Point3D = tuple[float, float, float]
Color = tuple[float, float, float, float]
Shape = LoftPrimitive | TrianglesPrimitive

_ANODIZED_BLUE: Color = (0.08, 0.33, 0.70, 1.0)
_SILVER: Color = (0.78, 0.80, 0.83, 1.0)
_STEEL: Color = (0.56, 0.58, 0.61, 1.0)
_BLACK: Color = (0.15, 0.15, 0.17, 1.0)
_COPPER: Color = (0.70, 0.40, 0.20, 1.0)
_HOLE: Color = (0.05, 0.05, 0.06, 1.0)
_BLADE: Color = (0.22, 0.23, 0.25, 1.0)
_LIPO_WRAP: Color = (0.18, 0.18, 0.20, 1.0)
_LIION_CELL: Color = (0.20, 0.75, 0.30, 1.0)

DEFAULT_PROPELLER_COLOR = "#383B40"


def _color_to_hex(color: Color) -> str:
    return f"#{round(color[0] * 255):02X}{round(color[1] * 255):02X}{round(color[2] * 255):02X}"


def default_motor_colors(kind: str) -> tuple[str, str]:
    """Return ``(body_hex, top_hex)`` defaults for a motor geometry type."""
    if kind == MOTOR_TYPE_CLOSED_CAN:
        return _color_to_hex(_SILVER), _color_to_hex(_ANODIZED_BLUE)
    return _color_to_hex(_BLACK), _color_to_hex(_STEEL)


def _resolve_rgba(value: object, default: Color) -> Color:
    if is_hex_color(value):
        r, g, b = hex_to_rgb(str(value))
        return (r, g, b, 1.0)
    return default


def propulsor_mounting_offset(parameters: Mapping[str, Any]) -> float:
    """Distance along local +X from the propeller center (origin) to the motor mounting face."""
    front = (
        0.5 * _hub_thickness(float(parameters["propeller_diameter"]))
        if has_propeller(parameters)
        else 0.0
    )
    kind = motor_type(parameters)
    if kind == MOTOR_TYPE_CLOSED_CAN:
        back = front + float(parameters["motor_body_length"])
    elif kind == MOTOR_TYPE_OPEN_BELL:
        back = (
            front + float(parameters["motor_body_length"]) + float(parameters["motor_base_height"])
        )
    else:
        return front
    plate = float(parameters["motor_x_mount_thickness"]) if parameters.get("motor_x_mount") else 0.0
    return back + plate


# Divisible by the window counts of both motor types.
_SEGMENTS = 60
_SMALL_SEGMENTS = 16
# Holes are dark plugs that stand this far out of the surface they go through.
_HOLE_PROUD = 0.2
# The bolts and the X mount's arms lie on the diagonals.
_DIAGONALS = tuple(math.radians(angle) for angle in (45.0, 135.0, 225.0, 315.0))

# Chord and thickness of a typical propeller blade: radius / R, chord / R, thickness / chord.
_BLADE_PLAN = (
    (0.00, 0.120, 0.30),
    (0.15, 0.130, 0.24),
    (0.25, 0.175, 0.17),
    (0.40, 0.205, 0.13),
    (0.60, 0.180, 0.11),
    (0.80, 0.135, 0.10),
    (0.92, 0.100, 0.09),
    (0.98, 0.065, 0.09),
    (1.00, 0.030, 0.09),
)
_BLADE_STATIONS = 14
_BLADE_AIRFOIL = "4412"
_BLADE_AIRFOIL_THICKNESS = 0.12
# Chord fraction on the blade's radial axis.
_BLADE_AXIS = 0.35
# Inside this fraction of the radius the blade keeps its angle, as molded roots do.
_BLADE_ROOT_TWIST = 0.2


def propulsor_shapes(
    parameters: Mapping[str, Any],
    *,
    pusher: bool,
    clockwise: bool = False,
) -> tuple[Shape, ...]:
    """The motor and the propeller, each when it is known.

    ``pusher`` propellers push toward their motor; the others pull away from it.
    ``clockwise`` sets spin direction viewed from the shaft tip looking toward the motor.
    """
    shapes: list[Shape] = []
    front = 0.0
    if has_propeller(parameters):
        diameter = float(parameters["propeller_diameter"])
        front = 0.5 * _hub_thickness(diameter)
        prop_color = _resolve_rgba(parameters.get("propeller_color"), _BLADE)
        shapes.extend(
            _propeller(
                diameter,
                float(parameters["propeller_pitch"]),
                int(parameters["propeller_blade_count"]),
                pusher,
                clockwise,
                prop_color,
            )
        )
    if motor_type(parameters) != MOTOR_TYPE_NONE:
        shapes.extend(_motor(parameters, front))
    return tuple(shapes)


def battery_shapes(
    parameters: Mapping[str, Any],
    *,
    body_color: object = None,
) -> tuple[Shape, ...]:
    """3D pack shapes for a battery in its local frame (centered on the origin).

    Matches ``setuav-cad`` pouch (rounded wrap + dual side labels) and cylindrical
    (S x P cell matrix) geometry without wires or connectors.
    """
    geom = battery_geometry(parameters)
    if geom.pack_format == PACK_FORMAT_NONE:
        return ()
    if geom.pack_format == PACK_FORMAT_POUCH:
        wrap = _resolve_rgba(body_color, _LIPO_WRAP)
        return tuple(
            _pouch_battery(
                geom.length_mm,
                geom.width_mm,
                geom.height_mm,
                geom.corner_radius_mm,
                wrap,
            )
        )
    if geom.pack_format == PACK_FORMAT_CYLINDRICAL:
        cell_color = _resolve_rgba(body_color, _LIION_CELL)
        return tuple(
            _cylindrical_battery(
                geom.cell_diameter_mm,
                geom.cell_height_mm,
                geom.series,
                geom.parallel,
                geom.cell_spacing_mm,
                cell_color,
            )
        )
    raise ValueError(f"Unknown battery pack format {geom.pack_format!r}")


def _rounded_rect_xy(
    length: float, width: float, radius: float, *, arc_steps: int = 6
) -> list[tuple[float, float]]:
    """Counter-clockwise 2D perimeter of a centered ``length x width`` rectangle with corner arcs."""
    hx, hy = 0.5 * length, 0.5 * width
    r = min(max(0.0, radius), min(hx, hy) - 0.05)
    if r <= 1e-4:
        return [(hx, hy), (-hx, hy), (-hx, -hy), (hx, -hy)]
    corners = (
        (hx - r, hy - r, 0.0),
        (-hx + r, hy - r, 0.5 * math.pi),
        (-hx + r, -hy + r, math.pi),
        (hx - r, -hy + r, 1.5 * math.pi),
    )
    points: list[tuple[float, float]] = []
    for cx, cy, start in corners:
        for step in range(arc_steps + 1):
            angle = start + 0.5 * math.pi * step / arc_steps
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def _pouch_battery(
    length: float,
    width: float,
    height: float,
    corner_radius: float,
    body_color: Color,
) -> Iterator[Shape]:
    """Prismatic LiPo pack with filleted vertical corners."""
    perimeter = _rounded_rect_xy(length, width, corner_radius)
    hz = 0.5 * height
    yield _loft(
        [
            tuple((x, y, -hz) for x, y in perimeter),
            tuple((x, y, hz) for x, y in perimeter),
        ],
        body_color,
    )


def _cylindrical_battery(
    cell_diameter: float,
    cell_height: float,
    series: int,
    parallel: int,
    cell_spacing: float,
    cell_color: Color,
) -> Iterator[Shape]:
    """Matrix of ``series`` (along X) x ``parallel`` (along Y) cylindrical cells along Z."""
    step = cell_diameter + cell_spacing
    total_x = series * step - cell_spacing
    total_y = parallel * step - cell_spacing
    start_x = -0.5 * total_x + 0.5 * cell_diameter
    start_y = -0.5 * total_y + 0.5 * cell_diameter
    radius = 0.5 * cell_diameter
    hz = 0.5 * cell_height
    segments = 24
    turns = [2.0 * math.pi * i / segments for i in range(segments)]
    unit_circle = [(radius * math.cos(t), radius * math.sin(t)) for t in turns]

    for s_idx in range(series):
        cx = start_x + s_idx * step
        for p_idx in range(parallel):
            cy = start_y + p_idx * step
            yield _loft(
                [
                    tuple((cx + dx, cy + dy, -hz) for dx, dy in unit_circle),
                    tuple((cx + dx, cy + dy, hz) for dx, dy in unit_circle),
                ],
                cell_color,
            )


# --- propeller ----------------------------------------------------------------------


def _hub_thickness(diameter: float) -> float:
    return min(20.0, max(5.0, 0.05 * diameter))


@cache
def _propeller(
    diameter: float,
    pitch: float,
    blade_count: int,
    pusher: bool,
    clockwise: bool = False,
    color: Color = _BLADE,
) -> tuple[LoftPrimitive, ...]:
    hub_radius = 0.5 * (8.0 + 0.035 * diameter)
    half_hub = 0.5 * _hub_thickness(diameter)
    hub = _revolved([(-half_hub, hub_radius), (half_hub, hub_radius)], color)
    return (
        hub,
        *(
            _blade(
                0.5 * diameter,
                pitch,
                0.5 * hub_radius,
                2.0 * math.pi * i / blade_count,
                pusher,
                clockwise,
                color,
            )
            for i in range(blade_count)
        ),
    )


def _blade(
    radius: float,
    pitch: float,
    root: float,
    azimuth: float,
    pusher: bool,
    clockwise: bool = False,
    color: Color = _BLADE,
) -> LoftPrimitive:
    """Airfoil sections from the hub to the tip, each at the angle the pitch gives there."""
    fractions, chords, thicknesses = zip(*_BLADE_PLAN, strict=True)
    airfoil = naca4(_BLADE_AIRFOIL, 10)
    thrust_x = 1.0 if pusher else -1.0
    spin = 1.0 if clockwise else -1.0
    radial = (math.cos(azimuth), math.sin(azimuth))
    rotation = (-spin * math.sin(azimuth), spin * math.cos(azimuth))
    sections: list[tuple[Point3D, ...]] = []
    for index in range(_BLADE_STATIONS):
        # Stations close up toward the tip, where the outline rounds off.
        along = math.sin(0.5 * math.pi * index / (_BLADE_STATIONS - 1))
        r = root + (radius - root) * along
        chord = radius * float(np.interp(r / radius, fractions, chords))
        relative = float(np.interp(r / radius, fractions, thicknesses)) / _BLADE_AIRFOIL_THICKNESS
        angle = math.atan2(pitch, 2.0 * math.pi * max(r, _BLADE_ROOT_TWIST * radius))
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        points: list[Point3D] = []
        for x, z in airfoil:
            ahead = (_BLADE_AXIS - x) * chord
            up = z * chord * relative
            turn = ahead * cos_a - up * sin_a
            points.append(
                (
                    thrust_x * (ahead * sin_a + up * cos_a),
                    r * radial[0] + turn * rotation[0],
                    r * radial[1] + turn * rotation[1],
                )
            )
        sections.append(tuple(points))
    return _loft(sections, color)


# --- motor --------------------------------------------------------------------------


def _motor(parameters: Mapping[str, Any], front: float) -> Iterator[Shape]:
    """The motor with the front of its body at ``front``."""
    kind = motor_type(parameters)
    shaft_radius = 0.5 * float(parameters["motor_shaft_diameter"])
    tip = front - float(parameters["motor_shaft_length"])
    chamfer = min(0.5, 0.3 * shaft_radius)
    yield _revolved(
        [(tip, shaft_radius - chamfer), (tip + chamfer, shaft_radius), (front, shaft_radius)],
        _STEEL,
    )
    boss = 0.0
    if kind == MOTOR_TYPE_CLOSED_CAN:
        yield from _closed_can(parameters, front)
        back = front + float(parameters["motor_body_length"])
        spacings = (
            float(parameters["motor_bolt_spacing_a"]),
            float(parameters["motor_bolt_spacing_b"]),
        )
        if float(parameters["motor_boss_height"]) > 0.0:
            boss = 0.5 * float(parameters["motor_boss_diameter"])
    elif kind == MOTOR_TYPE_OPEN_BELL:
        yield from _open_bell(parameters, front)
        back = (
            front + float(parameters["motor_body_length"]) + float(parameters["motor_base_height"])
        )
        spacings = (float(parameters["motor_bolt_circle"]),) * 2
    else:
        raise ValueError(f"Unknown motor type {kind!r}")

    plate = 0.0
    if parameters["motor_x_mount"]:
        plate = float(parameters["motor_x_mount_thickness"])
        yield from _x_mount(parameters, back, boss)
    bolt_radius = 0.5 * float(parameters["motor_bolt_diameter"])
    for center in _on_diagonals(*spacings):
        yield _revolved(
            [(back - _HOLE_PROUD, bolt_radius), (back + plate + _HOLE_PROUD, bolt_radius)],
            _HOLE,
            center=center,
            segments=_SMALL_SEGMENTS,
        )


def _closed_can(parameters: Mapping[str, Any], front: float) -> Iterator[Shape]:
    """A long can between a slotted front ring and a metallic-gray flat base with six arms."""
    radius = 0.5 * float(parameters["motor_body_diameter"])
    length = float(parameters["motor_body_length"])
    back = front + length
    chamfer = min(1.0, 0.05 * length, 0.1 * radius)
    ring_end = front + 0.24 * length
    base_start = back - 0.10 * length
    inside = 0.92 * radius
    body_color = _resolve_rgba(parameters.get("motor_color"), _SILVER)
    top_color = _resolve_rgba(parameters.get("motor_accent_color"), _ANODIZED_BLUE)

    # Front ring: a closed face, then a wall with cooling slots over a dark inside.
    yield _revolved([(front, radius - chamfer), (front + chamfer, radius)], top_color)
    slots = [front + chamfer, front + 0.07 * length, front + 0.19 * length, ring_end]
    yield _windowed([(x, radius) for x in slots], 20, 2, top_color)
    yield _revolved([(front + chamfer, inside), (ring_end, inside)], _HOLE, wire=False)

    yield _revolved([(ring_end, radius), (base_start, radius)], body_color, closed=False)

    # Base: metallic gray with windows showing the windings.
    yield _revolved(
        [(base_start, radius), (back - chamfer, radius), (back, radius - chamfer)],
        _STEEL,
        closed=False,
    )
    face = [(back, radius - chamfer), (back, 0.84 * radius), (back, 0.50 * radius), (back, 0.0)]
    yield _windowed(face, 6, 7, _STEEL)
    yield _disk(base_start, inside, _COPPER)

    boss_height = float(parameters["motor_boss_height"])
    if boss_height > 0.0:
        boss_radius = 0.5 * float(parameters["motor_boss_diameter"])
        yield _revolved([(back, boss_radius), (back + boss_height, boss_radius)], _STEEL)


def _open_bell(parameters: Mapping[str, Any], front: float) -> Iterator[Shape]:
    """A short bell with a spoked front cap, standing on a metallic-gray base with four feet."""
    radius = 0.5 * float(parameters["motor_body_diameter"])
    length = float(parameters["motor_body_length"])
    base_height = float(parameters["motor_base_height"])
    bell_end = front + length
    back = bell_end + base_height
    chamfer = min(1.5, 0.08 * length, 0.1 * radius)
    rim_end = front + 0.18 * length
    inside = 0.90 * radius
    body_color = _resolve_rgba(parameters.get("motor_color"), _BLACK)
    top_color = _resolve_rgba(parameters.get("motor_accent_color"), _STEEL)

    yield _revolved(
        [(front, radius - chamfer), (front + chamfer, radius), (rim_end, radius)],
        top_color,
        closed=False,
    )
    face = [(front, radius - chamfer), (front, 0.84 * radius), (front, 0.34 * radius), (front, 0.0)]
    yield _windowed(face, 5, 9, top_color)
    yield _disk(rim_end, inside, _COPPER)

    yield _revolved([(rim_end, radius), (bell_end, radius)], body_color, closed=False)
    yield _disk(bell_end - 0.05 * length, inside, _COPPER)

    # Base: a neck out of the stator, a plate, and a foot around each bolt (always metallic gray).
    circle = 0.5 * float(parameters["motor_bolt_circle"])
    foot_radius = 0.5 * float(parameters["motor_bolt_diameter"]) + 1.7
    plate_start = back - 0.6 * base_height
    yield _revolved([(bell_end - 0.05 * length, 0.6 * circle), (plate_start, circle)], _BLACK)
    yield _revolved([(plate_start, circle), (back, circle)], _STEEL)
    for center in _on_diagonals(2.0 * circle, 2.0 * circle):
        yield _revolved(
            [(plate_start, foot_radius), (back, foot_radius)],
            _STEEL,
            center=center,
            segments=_SMALL_SEGMENTS,
        )


def _x_mount(parameters: Mapping[str, Any], start: float, boss: float) -> Iterator[Shape]:
    """Two crossed arms and a middle disk behind the motor, with the airframe holes."""
    end = start + float(parameters["motor_x_mount_thickness"])
    span = float(parameters["motor_x_mount_span"])
    half_width = 0.5 * float(parameters["motor_x_mount_arm_width"])
    hole_radius = 0.5 * float(parameters["motor_x_mount_hole_diameter"])
    for angle in _DIAGONALS[:2]:
        outline = _stadium(0.5 * span, half_width, angle)
        yield _loft([tuple((x, y, z) for y, z in outline) for x in (start, end)], _STEEL)
    middle = max(1.6 * half_width, boss + 2.0)
    yield _revolved([(start, middle), (end, middle)], _STEEL)
    if boss > 0.0:
        bore = boss + 0.4
        yield _revolved([(start, bore), (end + _HOLE_PROUD, bore)], _HOLE, wire=False)
    for center in _on_diagonals(span, span):
        yield _revolved(
            [(start - _HOLE_PROUD, hole_radius), (end + _HOLE_PROUD, hole_radius)],
            _HOLE,
            center=center,
            segments=_SMALL_SEGMENTS,
        )


# --- surfaces -----------------------------------------------------------------------


def _on_diagonals(first: float, second: float) -> list[tuple[float, float]]:
    """The ends (y, z) of two diagonals ``first`` and ``second`` long."""
    return [
        (0.5 * length * math.cos(angle), 0.5 * length * math.sin(angle))
        for angle, length in zip(_DIAGONALS, (first, second) * 2, strict=True)
    ]


def _loft(
    sections: list[tuple[Point3D, ...]], color: Color, *, closed: bool = True, wire: bool = True
) -> LoftPrimitive:
    return LoftPrimitive(
        sections=tuple(sections),
        color=color,
        interpolation="linear",
        station_spacing=0.0,
        closed_ends=closed,
        wireframe=wire,
        feature_wire="ends" if wire else "none",
    )


def _revolved(
    profile: list[tuple[float, float]],
    color: Color,
    *,
    center: tuple[float, float] = (0.0, 0.0),
    segments: int = _SEGMENTS,
    closed: bool = True,
    wire: bool = True,
) -> LoftPrimitive:
    """The (x, radius) ``profile`` turned around the X axis through ``center``."""
    turns = [2.0 * math.pi * i / segments for i in range(segments)]
    return _loft(
        [
            tuple((x, center[0] + r * math.cos(t), center[1] + r * math.sin(t)) for t in turns)
            for x, r in profile
        ],
        color,
        closed=closed,
        wire=wire,
    )


def _disk(x: float, radius: float, color: Color) -> TrianglesPrimitive:
    return _windowed([(x, radius), (x, 0.0)], 1, 0, color)


def _windowed(
    profile: list[tuple[float, float]], count: int, width: int, color: Color
) -> TrianglesPrimitive:
    """The turned ``profile`` with ``count`` windows, each ``width`` segments wide, cut
    through its second band."""
    period = _SEGMENTS // count
    turns = [2.0 * math.pi * i / _SEGMENTS for i in range(_SEGMENTS + 1)]
    triangles: list[tuple[Point3D, Point3D, Point3D]] = []
    normals: list[tuple[Point3D, Point3D, Point3D]] = []
    for band, ((x0, r0), (x1, r1)) in enumerate(pairwise(profile)):
        slope = math.hypot(x1 - x0, r1 - r0)
        normal_x, normal_r = (r0 - r1) / slope, (x1 - x0) / slope
        for i in range(_SEGMENTS):
            if band == 1 and i % period < width:
                continue
            cos_a, sin_a = math.cos(turns[i]), math.sin(turns[i])
            cos_b, sin_b = math.cos(turns[i + 1]), math.sin(turns[i + 1])
            a0, b0 = (x0, r0 * cos_a, r0 * sin_a), (x0, r0 * cos_b, r0 * sin_b)
            a1, b1 = (x1, r1 * cos_a, r1 * sin_a), (x1, r1 * cos_b, r1 * sin_b)
            na = (normal_x, normal_r * cos_a, normal_r * sin_a)
            nb = (normal_x, normal_r * cos_b, normal_r * sin_b)
            triangles.append((a0, b0, a1))
            normals.append((na, nb, na))
            if r1 > 0.0:
                triangles.append((b0, b1, a1))
                normals.append((nb, nb, na))
    return TrianglesPrimitive(
        triangles=tuple(triangles), normals=tuple(normals), color=color, wireframe=False
    )


def _stadium(half_length: float, half_width: float, angle: float) -> list[tuple[float, float]]:
    """A bar along ``angle`` with round ends centered ``half_length`` from its middle."""
    steps = _SMALL_SEGMENTS // 2
    points: list[tuple[float, float]] = []
    for side in (0.0, math.pi):
        center = (half_length * math.cos(angle + side), half_length * math.sin(angle + side))
        for step in range(steps + 1):
            turn = angle + side - 0.5 * math.pi + math.pi * step / steps
            points.append(
                (center[0] + half_width * math.cos(turn), center[1] + half_width * math.sin(turn))
            )
    return points


__all__ = [
    "DEFAULT_PROPELLER_COLOR",
    "Shape",
    "battery_shapes",
    "default_motor_colors",
    "propulsor_mounting_offset",
    "propulsor_shapes",
]
