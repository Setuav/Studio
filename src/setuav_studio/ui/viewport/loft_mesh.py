"""Loft surface and wireframe vertices for the viewport."""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import pairwise
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from setuav_studio.scene.primitives import Point3D
from setuav_studio.scene.tessellation import _centroid, _lerp
from setuav_studio.scene.types import LoftGeometry

if TYPE_CHECKING:
    from setuav_studio.scene.scene_object import SceneObject

SELECTED_WIRE: Point3D = (0.95, 0.58, 0.28)
SECTION_RING: Point3D = (0.0, 0.85, 1.0)

_LONGITUDINAL_LINES = 12
_WIRE_GREY: Point3D = (0.82, 0.82, 0.82)
_WIRE_GREY_LIGHT: Point3D = (0.24, 0.26, 0.30)
_SOLID_GREY: Point3D = (0.44, 0.44, 0.44)
FEATURE_EDGE_COLOR: Point3D = (0.22, 0.24, 0.28)


def theme_wire_grey() -> Point3D:
    """Monochrome wireframe color with clear contrast against the active theme's viewer."""
    from setuav_studio.ui.style import carbon

    return _WIRE_GREY_LIGHT if carbon.is_light_theme() else _WIRE_GREY


def theme_annotation_color(raw: Sequence[float]) -> Point3D:
    """Adapt neutral near-white annotation lines (e.g. propeller disc) for light themes."""
    from setuav_studio.ui.style import carbon

    r, g, b = float(raw[0]), float(raw[1]), float(raw[2])
    if carbon.is_light_theme() and min(r, g, b) >= 0.88 and (max(r, g, b) - min(r, g, b)) <= 0.12:
        return FEATURE_EDGE_COLOR
    return (r, g, b)


_CREASE_COS = math.cos(math.radians(38.0))


def _add_line(vertices: list[float], start: Point3D, end: Point3D, color: Point3D) -> None:
    vertices.extend((*start, *color, *end, *color))


def _append_ring(
    vertices: list[float],
    loop: Sequence[Point3D] | tuple[Point3D, ...],
    color: Point3D,
) -> None:
    for index, point in enumerate(loop):
        _add_line(vertices, point, loop[(index + 1) % len(loop)], color)


def _append_loft_feature_wire(
    vertices: list[float],
    loft: LoftGeometry,
    loops: list[tuple[Point3D, ...]],
    color: Point3D,
) -> None:
    if not loops or loft.feature_wire == "none":
        return

    if loft.feature_wire == "chords":
        _append_tip_cap_feature_wire(vertices, loops, color)
        return

    point_count = len(loops[0])

    if loft.feature_wire == "ends":
        if len(loops) >= 2:
            _append_ring(vertices, loops[0], color)
            _append_ring(vertices, loops[-1], color)
    else:
        start_idx = max(0, min(loft.wire_start_section, len(loft.sections) - 1))
        last_index = len(loft.sections) - 1
        for idx in range(start_idx, len(loft.sections)):
            section = loft.sections[idx]
            if section.points and (
                section.is_station or (idx == 0 and loft.start_normals is None) or idx == last_index
            ):
                _append_ring(vertices, section.points, color)

    long_loops = loops
    if loft.wire_start_section > 0 and loft.wire_start_section < len(loft.sections):
        # Skip longitudinal lines over leading fillet blend rings; start at the wing skin.
        first_wing_pt = loft.sections[loft.wire_start_section].points[0]
        for loop_idx, loop in enumerate(loops):
            if math.dist(loop[0], first_wing_pt) < 1e-4:
                long_loops = loops[loop_idx:]
                break

    rails: tuple[float, ...] = (
        loft.feature_rails
        if loft.feature_rails is not None
        else tuple(float(int(frac * point_count) % point_count) for frac in (0.0, 0.25, 0.5, 0.75))
    )
    for rail in rails:
        for current, following in pairwise(long_loops):
            _add_line(
                vertices,
                _sample_loop_point(current, rail),
                _sample_loop_point(following, rail),
                color,
            )


def _sample_loop_point(loop: tuple[Point3D, ...], rail: float) -> Point3D:
    """Sample a closed section loop at an integer or fractional vertex index."""
    point_count = len(loop)
    wrapped = rail % point_count
    idx0 = math.floor(wrapped) % point_count
    frac = wrapped - math.floor(wrapped)
    if frac <= 1e-9:
        return loop[idx0]
    idx1 = (idx0 + 1) % point_count
    return _lerp(loop[idx0], loop[idx1], frac)


def _append_tip_cap_feature_wire(
    vertices: list[float],
    loops: list[tuple[Point3D, ...]],
    color: Point3D,
) -> None:
    chord_indices = (0, len(loops) // 2, len(loops) - 1) if len(loops) > 2 else range(len(loops))
    for index in set(chord_indices):
        section_points = loops[index]
        for current, following in pairwise(section_points):
            _add_line(vertices, current, following, color)

    for current, following in pairwise(loops):
        _add_line(vertices, current[0], following[0], color)
        _add_line(vertices, current[-1], following[-1], color)


def _append_loft_wire(
    vertices: list[float],
    loops: list[tuple[Point3D, ...]],
    color: Point3D,
) -> None:
    for loop in loops:
        for index, point in enumerate(loop):
            _add_line(vertices, point, loop[(index + 1) % len(loop)], color)
    point_count = len(loops[0])
    for i in range(_LONGITUDINAL_LINES):
        point_index = int(i * point_count / _LONGITUDINAL_LINES)
        for current, following in pairwise(loops):
            _add_line(vertices, current[point_index], following[point_index], color)


def build_section_ring_vertices(
    scene_objects: dict[str, SceneObject],
    component_id: str | None,
    segment_index: int | None,
    section_index: int | None,
    color: Point3D = SECTION_RING,
) -> list[float]:
    """Ring around one section of the component's loft primitive."""
    if component_id is None or section_index is None:
        return []

    from setuav_studio.scene.primitives import LoftPrimitive

    vertices: list[float] = []
    for obj in scene_objects.values():
        if obj.component_id != component_id:
            continue
        prims = [p for p in obj.primitives if isinstance(p, LoftPrimitive) and p.sections]
        if not prims:
            continue
        if segment_index is not None and 0 <= segment_index < len(prims):
            target_prim = prims[segment_index]
        else:
            target_prim = prims[0]
        station_loops = (
            [
                loop
                for loop, is_station in zip(
                    target_prim.sections, target_prim.section_stations, strict=True
                )
                if is_station
            ]
            if target_prim.section_stations is not None
            and len(target_prim.section_stations) == len(target_prim.sections)
            else list(target_prim.sections)
        )
        if 0 <= section_index < len(station_loops):
            _append_ring(vertices, station_loops[section_index], color)
    return vertices


def _add_loft_surface(
    vertices: list[float],
    loops: Sequence[Sequence[Point3D]],
    color: Point3D,
    *,
    start_normals: Sequence[Point3D] | None = None,
) -> None:
    """Append crease-aware smooth-shaded quad strips for an entire loft ring grid."""
    if len(loops) < 2 or len(loops[0]) < 3:
        return
    pts = np.asarray(loops, dtype=np.float64)  # (R, N, 3)
    p00 = pts[:-1]
    p01 = np.roll(p00, -1, axis=1)
    p10 = pts[1:]
    p11 = np.roll(p10, -1, axis=1)

    fn = np.cross(p11 - p00, p10 - p01)  # Area-weighted quad normals (Q, N, 3)
    fn_len = np.linalg.norm(fn, axis=2, keepdims=True)
    valid = fn_len > 1e-12
    fallback = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    unit_fn = np.where(valid, fn / np.where(valid, fn_len, 1.0), fallback)

    def _corner_normal(dr: int, dj: int) -> NDArray[np.float64]:
        acc = fn.copy()
        for qr_shift in (dr - 1, dr):
            for qj_shift in (dj - 1, dj):
                if qr_shift == 0 and qj_shift == 0:
                    continue
                nb_fn = np.roll(fn, -qj_shift, axis=1)
                nb_unit = np.roll(unit_fn, -qj_shift, axis=1)
                nb_valid = np.roll(valid, -qj_shift, axis=1)
                if qr_shift == -1:
                    nb_fn = np.concatenate([np.zeros_like(nb_fn[:1]), nb_fn[:-1]], axis=0)
                    nb_unit = np.concatenate([np.zeros_like(nb_unit[:1]), nb_unit[:-1]], axis=0)
                    nb_valid = np.concatenate([np.zeros_like(nb_valid[:1]), nb_valid[:-1]], axis=0)
                elif qr_shift == 1:
                    nb_fn = np.concatenate([nb_fn[1:], np.zeros_like(nb_fn[:1])], axis=0)
                    nb_unit = np.concatenate([nb_unit[1:], np.zeros_like(nb_unit[:1])], axis=0)
                    nb_valid = np.concatenate([nb_valid[1:], np.zeros_like(nb_valid[:1])], axis=0)
                dots = np.sum(unit_fn * nb_unit, axis=2, keepdims=True)
                acc += np.where(nb_valid & (dots >= _CREASE_COS), nb_fn, 0.0)
        acc_len = np.linalg.norm(acc, axis=2, keepdims=True)
        return np.where(acc_len > 1e-12, acc / np.where(acc_len > 1e-12, acc_len, 1.0), unit_fn)

    n00 = _corner_normal(0, 0)
    n01 = _corner_normal(0, 1)
    n10 = _corner_normal(1, 0)
    n11 = _corner_normal(1, 1)

    if start_normals is not None and len(start_normals) == p00.shape[1]:
        sn = np.asarray(start_normals, dtype=np.float64)
        sn_len = np.linalg.norm(sn, axis=1, keepdims=True)
        sn_valid = sn_len > 1e-9
        sn_unit = np.where(sn_valid, sn / np.where(sn_valid, sn_len, 1.0), n00[0])
        # Match the loft's own quad normal hemisphere so smooth interpolation never flips through 0.
        row0_dots = np.sum(sn_unit * unit_fn[0], axis=1)
        if float(np.sum(row0_dots * valid[0, :, 0])) < 0.0:
            sn_unit = -sn_unit
        n00[0] = sn_unit
        n01[0] = np.roll(sn_unit, -1, axis=0)

    q_count, n_pts = p00.shape[0], p00.shape[1]
    out = np.empty((q_count, n_pts, 6, 9), dtype=np.float64)
    out[:, :, 0, 0:3] = p00
    out[:, :, 0, 3:6] = n00
    out[:, :, 1, 0:3] = p01
    out[:, :, 1, 3:6] = n01
    out[:, :, 2, 0:3] = p10
    out[:, :, 2, 3:6] = n10
    out[:, :, 3, 0:3] = p01
    out[:, :, 3, 3:6] = n01
    out[:, :, 4, 0:3] = p11
    out[:, :, 4, 3:6] = n11
    out[:, :, 5, 0:3] = p10
    out[:, :, 5, 3:6] = n10
    out[:, :, :, 6:9] = color
    vertices.extend(out.ravel().tolist())


def _add_quad_strip(
    vertices: list[float],
    first: Sequence[Point3D],
    second: Sequence[Point3D],
    color: Point3D,
) -> None:
    _add_loft_surface(vertices, (first, second), color)


def _cap_loop(
    vertices: list[float],
    loop: Sequence[Point3D],
    color: Point3D,
    flip: bool,
) -> None:
    centre = _centroid(loop)
    for index, point in enumerate(loop):
        following = loop[(index + 1) % len(loop)]
        if flip:
            _add_triangle(vertices, centre, following, point, color)
        else:
            _add_triangle(vertices, centre, point, following, color)


def _add_triangle(
    vertices: list[float],
    first: Point3D,
    second: Point3D,
    third: Point3D,
    color: Point3D,
) -> None:
    normal = _normal(first, second, third)
    for point in (first, second, third):
        vertices.extend((*point, *normal, *color))


def _normal(first: Point3D, second: Point3D, third: Point3D) -> Point3D:
    left = (second[0] - first[0], second[1] - first[1], second[2] - first[2])
    right = (third[0] - first[0], third[1] - first[1], third[2] - first[2])
    value = (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )
    length = math.sqrt(sum(component * component for component in value))
    return (
        (value[0] / length, value[1] / length, value[2] / length)
        if length > 1e-9
        else (0.0, 0.0, 1.0)
    )
