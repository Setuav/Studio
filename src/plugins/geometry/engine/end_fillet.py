"""Rolling-ball front and rear edge fillets of a fuselage or pod segment."""

from __future__ import annotations

import math
from typing import Final

import numpy as np
from numpy.typing import NDArray

from .body_loft import BodyRows

_ARC_STEPS: Final = 8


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


def round_ends(rows: BodyRows, front_radius: float, rear_radius: float) -> BodyRows:
    """``rows`` with the edges of their flat end faces rolled over a quarter circle, the
    faces staying where they are. A radius of 0 leaves its end as it is."""
    points = rows.points
    middles = points.mean(axis=1)
    along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(middles, axis=0), axis=1))])
    length = float(along[-1])
    front_way = _ring_plane_normal(points[0], middles[1] - middles[0])
    rear_way = _ring_plane_normal(points[-1], middles[-1] - middles[-2])
    front_most = _ring_inscribed_radius(points[0], front_way) * 0.98
    rear_most = _ring_inscribed_radius(points[-1], rear_way) * 0.98
    front = min(front_radius, front_most, length * 0.49)
    rear = min(rear_radius, rear_most, length * 0.49)
    if front + rear > 0.96 * length:
        fit = 0.96 * length / (front + rear)
        front, rear = front * fit, rear * fit
    front = front if front > 1e-4 else 0.0
    rear = rear if rear > 1e-4 else 0.0

    def row_at(distance: float) -> NDArray[np.float64]:
        index = int(np.clip(np.searchsorted(along, distance, side="right") - 1, 0, len(along) - 2))
        gap = along[index + 1] - along[index]
        share = (distance - along[index]) / gap if gap > 1e-9 else 0.0
        return points[index] + (points[index + 1] - points[index]) * share

    result: list[NDArray[np.float64]] = []
    stations: list[int] = [0]
    if front > 0.0:
        for step in range(_ARC_STEPS + 1):
            angle = 0.5 * math.pi * (1.0 - step / _ARC_STEPS)
            row = row_at(front * (1.0 - math.sin(angle)))
            inset = front * (1.0 - math.cos(angle))
            result.append(_offset_ring_inward(row, front_way, inset, front_most))
    else:
        result.append(points[0])
    for index in range(1, len(points) - 1):
        if (front == 0.0 or along[index] > front + 1e-4) and (
            rear == 0.0 or along[index] < length - rear - 1e-4
        ):
            if index in rows.stations:
                stations.append(len(result))
            result.append(points[index])
    if rear > 0.0:
        for step in range(_ARC_STEPS + 1):
            angle = 0.5 * math.pi * step / _ARC_STEPS
            row = row_at(length - rear * (1.0 - math.sin(angle)))
            inset = rear * (1.0 - math.cos(angle))
            result.append(_offset_ring_inward(row, rear_way, inset, rear_most))
    else:
        result.append(points[-1])
    stations.append(len(result) - 1)
    return BodyRows(np.stack(result), tuple(stations), rows.straight)
