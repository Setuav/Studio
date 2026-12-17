"""Rolling-ball front and rear edge fillet generator for fuselage and pod lofts."""

from __future__ import annotations

import math
from typing import Any, Final, Literal

import numpy as np
from numpy.typing import NDArray

from .data import Section

_ARC_STEPS: Final = 8
_MIN_STATIONS: Final = 1
_MAX_STATIONS: Final = 64
_MIN_POINT_TANGENT_STATIONS: Final = 12
_POINT_RING_TOL: Final = 1e-4
_POINT_TANGENT_FACTOR: Final = 1.65


def _section_parameters(centroids: NDArray[np.float64]) -> NDArray[np.float64]:
    """Arc-length spline parameters matching ``loft_mesh._section_parameters`` exactly."""
    distances = np.linalg.norm(np.diff(centroids, axis=0), axis=1)
    if bool(np.any(distances < 1e-6)):
        return np.arange(len(centroids), dtype=np.float64)
    return np.concatenate(([0.0], np.cumsum(np.maximum(distances, 1e-9))))


def _is_point_ring(ring: NDArray[np.float64]) -> bool:
    """Return True when all vertices of ``ring`` collapse to a single point."""
    centroid = ring.mean(axis=0)
    return float(np.max(np.linalg.norm(ring - centroid, axis=1))) <= _POINT_RING_TOL


def _point_tangent_weight(condition: dict[str, Any] | None) -> float | None:
    """Extract the clamped ``point_tangent`` weight, or ``None`` if not a point_tangent condition."""
    if not isinstance(condition, dict):
        return None
    if str(condition.get("type") or "").lower() != "point_tangent":
        return None
    raw = condition.get("weight", 1.0)
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(val):
        return 1.0
    return max(0.05, val)


def _point_tangent_vectors(
    apex_ring: NDArray[np.float64],
    neighbor_ring: NDArray[np.float64],
    span_h: float,
    weight: float,
    *,
    is_start: bool,
) -> NDArray[np.float64] | None:
    """Compute per-vertex G1 transverse tangents at a ``Point`` apex matching ``setuav-geom``."""
    if span_h <= 1e-9:
        return None
    apex = apex_ring.mean(axis=0)
    neighbor_centroid = neighbor_ring.mean(axis=0)
    axis = neighbor_centroid - apex
    axis_len = float(np.linalg.norm(axis))
    if axis_len <= 1e-9:
        return None
    axis_unit = axis / axis_len
    d = neighbor_ring - apex[None, :]
    radial = d - (d @ axis_unit)[:, None] * axis_unit[None, :]
    sign = 1.0 if is_start else -1.0
    scale = sign * (_POINT_TANGENT_FACTOR * max(0.05, weight) / span_h)
    return radial * scale


def _cubic_spline_sigma(
    params: NDArray[np.float64],
    ctrl: NDArray[np.float64],
    *,
    start_tangent: NDArray[np.float64] | None = None,
    end_tangent: NDArray[np.float64] | None = None,
) -> NDArray[np.float64]:
    """Second derivatives for a natural or clamped cubic spline across ``ctrl (K, N, 3)``."""
    count = len(params)
    sigma = np.zeros_like(ctrl, dtype=np.float64)
    if count < 2:
        return sigma
    if count == 2 and start_tangent is None and end_tangent is None:
        return sigma

    intervals = np.diff(params)
    slopes = np.diff(ctrl, axis=0) / intervals[:, None, None]

    lower = np.zeros(count, dtype=np.float64)
    diag = np.ones(count, dtype=np.float64)
    upper = np.zeros(count, dtype=np.float64)
    rhs = np.zeros_like(ctrl, dtype=np.float64)

    if start_tangent is not None:
        diag[0] = 2.0 * intervals[0]
        upper[0] = intervals[0]
        rhs[0] = 6.0 * (slopes[0] - start_tangent)

    for idx in range(1, count - 1):
        lower[idx] = intervals[idx - 1]
        diag[idx] = 2.0 * (intervals[idx - 1] + intervals[idx])
        upper[idx] = intervals[idx]
        rhs[idx] = 6.0 * (slopes[idx] - slopes[idx - 1])

    if end_tangent is not None:
        lower[count - 1] = intervals[count - 2]
        diag[count - 1] = 2.0 * intervals[count - 2]
        rhs[count - 1] = 6.0 * (end_tangent - slopes[count - 2])

    # Thomas tridiagonal elimination
    for idx in range(1, count):
        if lower[idx] == 0.0:
            continue
        factor = lower[idx] / diag[idx - 1]
        diag[idx] -= factor * upper[idx - 1]
        rhs[idx] -= factor * rhs[idx - 1]

    sigma[count - 1] = rhs[count - 1] / diag[count - 1]
    for idx in range(count - 2, -1, -1):
        sigma[idx] = (rhs[idx] - upper[idx] * sigma[idx + 1]) / diag[idx]
    return sigma


def _eval_ring_at_fraction(
    ctrl: NDArray[np.float64],
    params: NDArray[np.float64] | None,
    sigma: NDArray[np.float64] | None,
    idx: int,
    end: float,
) -> NDArray[np.float64]:
    start = 1.0 - end
    if params is None or sigma is None:
        return ctrl[idx] * start + ctrl[idx + 1] * end
    h = float(params[idx + 1] - params[idx])
    h2_6 = (h * h) / 6.0
    return (
        start * ctrl[idx]
        + end * ctrl[idx + 1]
        + ((start**3 - start) * sigma[idx] + (end**3 - end) * sigma[idx + 1]) * h2_6
    )


def _sample_segment_rings(
    sections: tuple[Section, ...],
    interpolation: str,
    station_spacing: float,
    *,
    start_point_weight: float | None = None,
    end_point_weight: float | None = None,
) -> tuple[
    NDArray[np.float64],
    NDArray[np.float64],
    list[float],
    NDArray[np.float64],
    NDArray[np.float64] | None,
    NDArray[np.float64] | None,
    list[int],
]:
    """Sample a segment with the exact loop spacing of ``loft_mesh.tessellated_loops``."""
    ctrl = np.asarray([sec.points for sec in sections], dtype=np.float64)
    k_count = ctrl.shape[0]
    centroids = ctrl.mean(axis=1)
    params = _section_parameters(centroids)

    start_tangent = (
        _point_tangent_vectors(
            ctrl[0], ctrl[1], float(params[1] - params[0]), start_point_weight, is_start=True
        )
        if interpolation == "smooth" and start_point_weight is not None and _is_point_ring(ctrl[0])
        else None
    )
    end_tangent = (
        _point_tangent_vectors(
            ctrl[-1],
            ctrl[-2],
            float(params[-1] - params[-2]),
            end_point_weight,
            is_start=False,
        )
        if interpolation == "smooth" and end_point_weight is not None and _is_point_ring(ctrl[-1])
        else None
    )

    use_spline = interpolation == "smooth" and (
        k_count > 2 or start_tangent is not None or end_tangent is not None
    )
    spline_params = params if use_spline else None
    sigma = (
        _cubic_spline_sigma(params, ctrl, start_tangent=start_tangent, end_tangent=end_tangent)
        if use_spline
        else None
    )
    effective_spacing = station_spacing * 0.5 if use_spline else station_spacing

    rings_list: list[NDArray[np.float64]] = [ctrl[0]]
    station_indices: list[int] = [0]

    for idx in range(k_count - 1):
        span_len = float(np.linalg.norm(centroids[idx + 1] - centroids[idx]))
        if effective_spacing > 0.0:
            inserted = min(max(round(span_len / effective_spacing), _MIN_STATIONS), _MAX_STATIONS)
        else:
            inserted = 0
        if (idx == 0 and start_tangent is not None) or (
            idx == k_count - 2 and end_tangent is not None
        ):
            inserted = min(max(inserted, _MIN_POINT_TANGENT_STATIONS), _MAX_STATIONS)
        steps = inserted + 1
        for j in range(1, steps + 1):
            rings_list.append(_eval_ring_at_fraction(ctrl, spline_params, sigma, idx, j / steps))
        station_indices.append(len(rings_list) - 1)

    rings = np.stack(rings_list, axis=0)
    ring_centroids = rings.mean(axis=1)
    diffs = np.linalg.norm(np.diff(ring_centroids, axis=0), axis=1)
    s_coords = np.concatenate(([0.0], np.cumsum(diffs)))
    station_s = [float(s_coords[i]) for i in station_indices]
    return rings, s_coords, station_s, ctrl, spline_params, sigma, station_indices


def _eval_ring_at_s(
    ctrl: NDArray[np.float64],
    params: NDArray[np.float64] | None,
    sigma: NDArray[np.float64] | None,
    station_s: list[float],
    s_val: float,
) -> NDArray[np.float64]:
    """Evaluate the exact underlying loft curve at arc-length ``s_val``."""
    s_arr = np.asarray(station_s, dtype=np.float64)
    s_clamped = max(float(s_arr[0]), min(float(s_arr[-1]), s_val))
    idx = int(np.searchsorted(s_arr, s_clamped, side="right")) - 1
    idx = max(0, min(len(s_arr) - 2, idx))
    s0 = float(s_arr[idx])
    s1 = float(s_arr[idx + 1])
    end = (s_clamped - s0) / (s1 - s0) if (s1 - s0) > 1e-9 else 0.0
    return _eval_ring_at_fraction(ctrl, params, sigma, idx, end)


def _ring_plane_normal(
    ring: NDArray[np.float64],
    fallback_axial: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Return the unit plane normal of a closed 3D ring, oriented along ``fallback_axial``."""
    rel = ring - ring.mean(axis=0)
    normal = np.sum(np.cross(rel, np.roll(rel, -1, axis=0)), axis=0)
    n_len = float(np.linalg.norm(normal))
    if n_len > 1e-9:
        normal = normal / n_len
        if float(np.dot(normal, fallback_axial)) < 0.0:
            normal = -normal
        return normal
    f_len = float(np.linalg.norm(fallback_axial))
    return fallback_axial / f_len if f_len > 1e-9 else np.array([1.0, 0.0, 0.0])


def _plane_basis(axial: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    n_len = float(np.linalg.norm(axial))
    axis = axial / n_len if n_len > 1e-9 else np.array([1.0, 0.0, 0.0])
    ref = np.array([0.0, 1.0, 0.0]) if abs(axis[1]) < 0.9 else np.array([0.0, 0.0, 1.0])
    e_u = np.cross(axis, ref)
    e_u /= float(np.linalg.norm(e_u)) or 1.0
    e_v = np.cross(axis, e_u)
    e_v /= float(np.linalg.norm(e_v)) or 1.0
    return e_u, e_v


def _ring_2d_inward_normals(q: NDArray[np.float64]) -> tuple[NDArray[np.float64], float]:
    """Return unit inward normals ``(N, 2)`` and safe inscribed radius of a 2D closed loop."""
    q_next = np.roll(q, -1, axis=0)
    q_prev = np.roll(q, 1, axis=0)
    signed_area = 0.5 * float(np.sum(q[:, 0] * q_next[:, 1] - q_next[:, 0] * q[:, 1]))
    tangents = q_next - q_prev
    t_len = np.linalg.norm(tangents, axis=1, keepdims=True)
    tangents = np.where(t_len > 1e-9, tangents / np.maximum(t_len, 1e-9), 0.0)
    if signed_area >= 0.0:
        n_in = np.stack((-tangents[:, 1], tangents[:, 0]), axis=1)
    else:
        n_in = np.stack((tangents[:, 1], -tangents[:, 0]), axis=1)

    radial_dist = np.linalg.norm(q, axis=1)
    # Normal-projected distance from loop to centroid gives exact inscribed radius for convex shapes.
    normal_proj = np.sum(-q * n_in, axis=1)
    min_proj = float(np.min(normal_proj))
    min_rad = float(np.min(radial_dist))
    r_inscribed = min(min_proj, min_rad) if min_proj > 1e-4 else min_rad * 0.5
    return n_in, max(0.0, r_inscribed)


def _ring_inscribed_radius(ring: NDArray[np.float64], axial: NDArray[np.float64]) -> float:
    centroid = ring.mean(axis=0)
    e_u, e_v = _plane_basis(axial)
    rel = ring - centroid
    q = np.stack((rel @ e_u, rel @ e_v), axis=1)
    _n_in, r_inscribed = _ring_2d_inward_normals(q)
    return r_inscribed


def _offset_ring_inward(
    ring: NDArray[np.float64],
    axial: NDArray[np.float64],
    dist: float,
    r_max: float,
) -> NDArray[np.float64]:
    """Offset a 3D closed cross-section ring inward by ``dist`` in its plane without fishtails."""
    if dist <= 1e-6 or r_max <= 1e-6:
        return ring.copy()

    centroid = ring.mean(axis=0)
    e_u, e_v = _plane_basis(axial)
    rel = ring - centroid
    q = np.stack((rel @ e_u, rel @ e_v), axis=1)
    n_in, local_r = _ring_2d_inward_normals(q)
    eff_r = max(local_r, 1e-6)
    clamped_dist = min(dist, eff_r * 0.995)

    # Exact fishtail-free inward offset via tangent half-plane support distances:
    # each sample j defines outward normal n_out_j and inset support h'_j = max(0, q_j·n_out_j - d).
    n_out = -n_in
    h_orig = np.sum(q * n_out, axis=1)
    radial = np.linalg.norm(q, axis=1)
    valid_rays = radial > 1e-9
    u_dir = np.where(valid_rays[:, None], q / np.maximum(radial[:, None], 1e-9), 0.0)

    if float(np.min(h_orig)) > 1e-4:
        h_inset = np.maximum(eff_r * 0.005, h_orig - clamped_dist)
        cos_mat = u_dir @ n_out.T
        t_mat = np.where(cos_mat > 1e-6, h_inset[None, :] / np.maximum(cos_mat, 1e-6), np.inf)
        t_inset = np.minimum(radial, np.min(t_mat, axis=1))
        q_safe = u_dir * t_inset[:, None]
    else:
        scale = max(0.005, 1.0 - clamped_dist / eff_r)
        q_safe = q * scale

    # Preserve each vertex's original out-of-plane coordinate (keeps tilted/rotated faces planar).
    axis_n = axial / (float(np.linalg.norm(axial)) or 1.0)
    axial_comp = (rel @ axis_n)[:, None] * axis_n[None, :]
    return (
        centroid[None, :]
        + axial_comp
        + q_safe[:, 0:1] * e_u[None, :]
        + q_safe[:, 1:2] * e_v[None, :]
    )


def _to_section(ring: NDArray[np.float64], *, is_station: bool) -> Section:
    return Section(
        tuple((float(p[0]), float(p[1]), float(p[2])) for p in ring),
        is_station=is_station,
    )


def apply_rolling_end_fillets(
    sections: tuple[Section, ...],
    interpolation: Literal["linear", "smooth"],
    *,
    front_radius: float = 0.0,
    rear_radius: float = 0.0,
    start_condition: dict[str, Any] | None = None,
    end_condition: dict[str, Any] | None = None,
    station_spacing: float = 10.0,
) -> tuple[tuple[Section, ...], Literal["linear", "smooth"], float]:
    """Apply rolling-ball end fillets and/or ``point_tangent`` end conditions to a loft segment.

    Total segment length is preserved: flat end faces stay at their original axial planes
    while edges roll smoothly inward over a quarter-circle arc of radius ``R``, and
    ``point_tangent`` ends clamp the smooth spline tangent perpendicular to the loft axis
    for a G1-smooth dome/ogive closure. When either is active, the returned sections are
    already tessellated to match ``loft_mesh``'s loop density and ``station_spacing`` is
    returned as ``0.0`` to prevent a second subdivision pass.
    """
    rf_req = max(0.0, float(front_radius))
    rr_req = max(0.0, float(rear_radius))
    if len(sections) < 2:
        return sections, interpolation, station_spacing

    start_pt_w = _point_tangent_weight(start_condition) if interpolation == "smooth" else None
    end_pt_w = _point_tangent_weight(end_condition) if interpolation == "smooth" else None
    has_start_pt = start_pt_w is not None and _is_point_ring(
        np.asarray(sections[0].points, dtype=np.float64)
    )
    has_end_pt = end_pt_w is not None and _is_point_ring(
        np.asarray(sections[-1].points, dtype=np.float64)
    )

    if rf_req <= 1e-4 and rr_req <= 1e-4 and not has_start_pt and not has_end_pt:
        return sections, interpolation, station_spacing

    rings, s_coords, station_s, ctrl, params, sigma, station_indices = _sample_segment_rings(
        sections,
        interpolation,
        station_spacing,
        start_point_weight=start_pt_w if has_start_pt else None,
        end_point_weight=end_pt_w if has_end_pt else None,
    )
    total_len = float(s_coords[-1])
    if total_len <= 1e-4:
        return sections, interpolation, station_spacing

    c0, c1 = rings[0].mean(axis=0), rings[min(1, len(rings) - 1)].mean(axis=0)
    cn_prev, cn = rings[max(0, len(rings) - 2)].mean(axis=0), rings[-1].mean(axis=0)
    axial_front = _ring_plane_normal(rings[0], c1 - c0)
    axial_rear = _ring_plane_normal(rings[-1], cn - cn_prev)

    r_max_front = _ring_inscribed_radius(rings[0], axial_front) * 0.98
    r_max_rear = _ring_inscribed_radius(rings[-1], axial_rear) * 0.98

    r_front = min(rf_req, r_max_front, total_len * 0.49) if rf_req > 1e-4 else 0.0
    r_rear = min(rr_req, r_max_rear, total_len * 0.49) if rr_req > 1e-4 else 0.0
    if r_front + r_rear > 0.96 * total_len and (r_front + r_rear) > 1e-9:
        scale = (0.96 * total_len) / (r_front + r_rear)
        r_front *= scale
        r_rear *= scale

    if r_front <= 1e-4 and r_rear <= 1e-4:
        if not has_start_pt and not has_end_pt:
            return sections, interpolation, station_spacing
        station_set = set(station_indices)
        return (
            tuple(_to_section(rings[i], is_station=(i in station_set)) for i in range(len(rings))),
            "linear",
            0.0,
        )

    out: list[Section] = []

    # 1. Front rolling-ball fillet arc: theta = pi/2 (end face, s=0) -> 0 (shoulder, s=r_front)
    if r_front > 1e-4:
        for k in range(_ARC_STEPS + 1):
            theta = (math.pi * 0.5) * (1.0 - k / _ARC_STEPS)
            s_k = r_front * (1.0 - math.sin(theta))
            d_in = r_front * (1.0 - math.cos(theta))
            base = _eval_ring_at_s(ctrl, params, sigma, station_s, s_k)
            ring_k = _offset_ring_inward(base, axial_front, d_in, r_max_front)
            out.append(_to_section(ring_k, is_station=(k == 0)))
        s_body_start = r_front
    else:
        out.append(_to_section(rings[0], is_station=True))
        s_body_start = 0.0

    # 2. Trimmed middle body rings strictly between front shoulder and rear shoulder
    s_body_end = total_len - r_rear if r_rear > 1e-4 else total_len
    interior_stations = station_s[1:-1]
    for idx in range(1, len(rings) - 1):
        s_i = float(s_coords[idx])
        if s_i <= s_body_start + 1e-4 or s_i >= s_body_end - 1e-4:
            continue
        is_user_station = any(abs(s_i - st) < 1e-3 for st in interior_stations)
        out.append(_to_section(rings[idx], is_station=is_user_station))

    # 3. Rear rolling-ball fillet arc: theta = 0 (shoulder, s=L-r_rear) -> pi/2 (end face, s=L)
    if r_rear > 1e-4:
        for k in range(_ARC_STEPS + 1):
            theta = (math.pi * 0.5) * (k / _ARC_STEPS)
            s_k = total_len - r_rear * (1.0 - math.sin(theta))
            d_in = r_rear * (1.0 - math.cos(theta))
            base = _eval_ring_at_s(ctrl, params, sigma, station_s, s_k)
            ring_k = _offset_ring_inward(base, axial_rear, d_in, r_max_rear)
            out.append(_to_section(ring_k, is_station=(k == _ARC_STEPS)))
    else:
        out.append(_to_section(rings[-1], is_station=True))

    return tuple(out), "linear", 0.0


sample_segment_rings = _sample_segment_rings

__all__ = ["apply_rolling_end_fillets", "sample_segment_rings"]
