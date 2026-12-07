"""Parametric 3D wing-fuselage intersection fillet loft generation.

Builds a smooth concave fillet collar along the 3D intersection curve where a
lifting surface (with or without a Root Fairing, on either starboard or port
mirrored side, including dihedral wings and V-tails) exits a fuselage body.

To eliminate coplanar Z-fighting and shading seams:
- On the **wing side**, the inboard wing loft is trimmed right at the fillet's
  outer wing-contact curve ``P_w(u)`` and stitched directly onto the fillet arc
  rings as ONE continuous ``LoftGeometry`` with shared vertices and smooth normals.
- On the **fuselage side**, the fillet's inner ring ``P_f(u)`` locks its vertex
  normals to the exact fuselage surface normals ``N_f(u)`` and returns a
  ``FuselageFilletHole`` so the fuselage surface can be cleanly cut and stitched
  around ``P_f(u)`` with shared vertices and normals.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from .data import LoftGeometry, Point3D, Section
from .transforms import Matrix4, invert_matrix, transform_point

ROOT_FILLET_DEFAULT_RADIUS: Final = 8.0
_FILLET_ARC_SEGMENTS: Final = 12
_WING_TRANSITION_RINGS: Final = 8
_PERIMETER_HALF_SAMPLES: Final = 64  # 128 distinct perimeter points around airfoil
_LE_BLEND_CHORD_FRAC: Final = 0.08
_TE_TAPER_CHORD_FRAC: Final = 0.16


@dataclass(frozen=True, slots=True)
class RootFilletParameters:
    """Validated wing-fuselage intersection fillet parameters."""

    upper_radius: float
    lower_radius: float


@dataclass(frozen=True, slots=True)
class FuselageFilletHole:
    """Closed 3D seam on the fuselage skin where a wing fillet attaches tangentially."""

    points: tuple[Point3D, ...]
    normals: tuple[Point3D, ...]


@dataclass(frozen=True, slots=True)
class StitchedWingFillet:
    """Result of building a wing-fuselage fillet stitched onto the trimmed inboard wing."""

    loft: LoftGeometry
    replaces_inboard: bool
    fuselage_hole: FuselageFilletHole


def _check_non_negative_number(label: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Root fillet {label!r} must be a number, got {value!r}")
    num = float(value)
    if not math.isfinite(num) or num < 0.0:
        raise ValueError(f"Root fillet {label!r} must be finite and >= 0, got {value!r}")
    return num


def new_root_fillet(
    upper_radius: float = ROOT_FILLET_DEFAULT_RADIUS,
    lower_radius: float = ROOT_FILLET_DEFAULT_RADIUS,
) -> dict[str, Any]:
    """Return a canonical ``parameters.geometry.root_fillet`` dict."""
    return {
        "upper_radius": _check_non_negative_number("upper_radius", upper_radius),
        "lower_radius": _check_non_negative_number("lower_radius", lower_radius),
    }


def root_fillet_parameters(geometry: Mapping[str, Any]) -> RootFilletParameters | None:
    """Return validated ``RootFilletParameters`` if an active fillet is configured, else None."""
    raw = geometry.get("root_fillet")
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError(f"Root fillet must be an object, got {raw!r}")
    upper = _check_non_negative_number("upper_radius", raw.get("upper_radius", 0.0))
    lower = _check_non_negative_number("lower_radius", raw.get("lower_radius", 0.0))
    if upper <= 1e-6 and lower <= 1e-6:
        return None
    return RootFilletParameters(upper_radius=upper, lower_radius=lower)


def _natural_cubic_spline_eval(
    ts: NDArray[np.float64],
    ys: NDArray[np.float64],
    query_ts: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Evaluate natural cubic spline on ``(ts, ys)`` where ``ys`` has shape ``(S, ...)``."""
    count = len(ts)
    if count <= 2:
        u = np.clip((query_ts - ts[0]) / max(ts[-1] - ts[0], 1e-12), 0.0, 1.0)
        shape = (len(query_ts),) + (1,) * (ys.ndim - 1)
        return ys[0] + u.reshape(shape) * (ys[-1] - ys[0])

    flat = ys.reshape(count, -1)
    h = np.maximum(np.diff(ts), 1e-9)
    slopes = np.diff(flat, axis=0) / h[:, None]

    n_inner = count - 2
    diag = np.empty(n_inner, dtype=np.float64)
    rhs = np.empty((n_inner, flat.shape[1]), dtype=np.float64)
    diag[0] = 2.0 * (h[0] + h[1])
    rhs[0] = 6.0 * (slopes[1] - slopes[0])
    for i in range(1, n_inner):
        factor = h[i] / diag[i - 1]
        diag[i] = 2.0 * (h[i] + h[i + 1]) - factor * h[i]
        rhs[i] = 6.0 * (slopes[i + 1] - slopes[i]) - factor * rhs[i - 1]

    sigma = np.zeros_like(flat)
    sigma[count - 2] = rhs[-1] / diag[-1]
    for i in range(n_inner - 2, -1, -1):
        sigma[i + 1] = (rhs[i] - h[i + 1] * sigma[i + 2]) / diag[i]

    idx = np.clip(np.searchsorted(ts, query_ts, side="right") - 1, 0, count - 2)
    h_seg = h[idx]
    a = (ts[idx + 1] - query_ts) / h_seg
    b = (query_ts - ts[idx]) / h_seg
    a3 = (a * a * a - a) * (h_seg * h_seg) / 6.0
    b3 = (b * b * b - b) * (h_seg * h_seg) / 6.0

    out = (
        a[:, None] * flat[idx]
        + b[:, None] * flat[idx + 1]
        + a3[:, None] * sigma[idx]
        + b3[:, None] * sigma[idx + 1]
    )
    return out.reshape((len(query_ts), *ys.shape[1:]))


class _FuselageSegmentSampler:
    """Fast local-frame inside/projection/smooth-normal sampler for one fuselage loft."""

    def __init__(self, loft: LoftGeometry, world_matrix: Matrix4) -> None:
        self._world_matrix = world_matrix
        self._inv_matrix = invert_matrix(world_matrix)

        raw_sections = np.array([sec.points for sec in loft.sections], dtype=np.float64)
        centroids_x = raw_sections[:, :, 0].mean(axis=1)
        if centroids_x[-1] < centroids_x[0]:
            raw_sections = raw_sections[::-1].copy()
            centroids_x = centroids_x[::-1].copy()

        x_span = float(centroids_x[-1] - centroids_x[0])
        if x_span <= 1e-6 or raw_sections.shape[1] < 3:
            self.valid = False
            self.x_min = 0.0
            self.x_max = 0.0
            self._xs = np.zeros(0, dtype=np.float64)
            self._yz = np.zeros((0, 0, 2), dtype=np.float64)
            self._ccw = 1.0
            self._straddles_y0 = False
            return

        keep = [0]
        for i in range(1, len(centroids_x)):
            if centroids_x[i] - centroids_x[keep[-1]] > 1e-5:
                keep.append(i)
        if len(keep) < 2:
            self.valid = False
            self.x_min = 0.0
            self.x_max = 0.0
            self._xs = np.zeros(0, dtype=np.float64)
            self._yz = np.zeros((0, 0, 2), dtype=np.float64)
            self._ccw = 1.0
            self._straddles_y0 = False
            return

        src_x = centroids_x[keep]
        src_yz = raw_sections[keep, :, 1:3]

        n_samples = max(64, min(200, math.ceil(x_span / 5.0) + 1))
        query_x = np.linspace(src_x[0], src_x[-1], n_samples)

        if loft.interpolation == "smooth" and len(src_x) >= 3:
            sampled_yz = _natural_cubic_spline_eval(src_x, src_yz, query_x)
        else:
            idx = np.clip(np.searchsorted(src_x, query_x, side="right") - 1, 0, len(src_x) - 2)
            t = (query_x - src_x[idx]) / np.maximum(src_x[idx + 1] - src_x[idx], 1e-9)
            sampled_yz = src_yz[idx] + t[:, None, None] * (src_yz[idx + 1] - src_yz[idx])

        self.valid = True
        self.x_min = float(query_x[0])
        self.x_max = float(query_x[-1])
        self._xs = query_x
        self._yz = sampled_yz

        mid = sampled_yz[len(sampled_yz) // 2]
        nxt = np.roll(mid, -1, axis=0)
        area2 = float(np.sum(mid[:, 0] * nxt[:, 1] - nxt[:, 0] * mid[:, 1]))
        self._ccw = 1.0 if area2 >= 0.0 else -1.0
        self._straddles_y0 = float(np.min(mid[:, 0])) < -1.0 and float(np.max(mid[:, 0])) > 1.0

    def _slice_yz(self, x: float) -> NDArray[np.float64]:
        xc = min(max(x, self.x_min), self.x_max)
        idx = int(np.searchsorted(self._xs, xc, side="right")) - 1
        idx = max(0, min(len(self._xs) - 2, idx))
        x0 = self._xs[idx]
        x1 = self._xs[idx + 1]
        t = (xc - x0) / max(x1 - x0, 1e-12)
        return self._yz[idx] + t * (self._yz[idx + 1] - self._yz[idx])

    @staticmethod
    def _point_in_polygon(y: float, z: float, poly: NDArray[np.float64]) -> bool:
        y0 = poly[:, 0]
        z0 = poly[:, 1]
        y1 = np.roll(y0, -1)
        z1 = np.roll(z0, -1)
        cond = (z0 > z) != (z1 > z)
        denom = np.where(cond, z1 - z0, 1.0)
        x_int = y0 + (z - z0) * (y1 - y0) / denom
        return (int(np.sum(cond & (y < x_int))) % 2) == 1

    @staticmethod
    def _nearest_on_polygon(
        y: float,
        z: float,
        poly: NDArray[np.float64],
    ) -> tuple[float, float, float, int, float]:
        p0 = poly
        p1 = np.roll(poly, -1, axis=0)
        seg = p1 - p0
        seg_len2 = seg[:, 0] * seg[:, 0] + seg[:, 1] * seg[:, 1]
        dy = y - p0[:, 0]
        dz = z - p0[:, 1]
        t = np.where(seg_len2 > 1e-12, (dy * seg[:, 0] + dz * seg[:, 1]) / seg_len2, 0.0)
        t = np.clip(t, 0.0, 1.0)
        qy = p0[:, 0] + t * seg[:, 0]
        qz = p0[:, 1] + t * seg[:, 1]
        d2 = (y - qy) ** 2 + (z - qz) ** 2
        best = int(np.argmin(d2))
        return math.sqrt(float(d2[best])), float(qy[best]), float(qz[best]), best, float(t[best])

    def is_inside_world(self, pt_world: Point3D) -> bool:
        lx, ly, lz = transform_point(self._inv_matrix, pt_world)
        if lx < self.x_min or lx > self.x_max:
            return False
        return self._point_in_polygon(ly, lz, self._slice_yz(lx))

    def signed_distance_world(self, pt_world: Point3D) -> float:
        lx, ly, lz = transform_point(self._inv_matrix, pt_world)
        if lx < self.x_min or lx > self.x_max:
            dx = self.x_min - lx if lx < self.x_min else lx - self.x_max
            poly = self._slice_yz(lx)
            dist2d, _, _, _, _ = self._nearest_on_polygon(ly, lz, poly)
            return dx if self._point_in_polygon(ly, lz, poly) else math.hypot(dx, dist2d)

        poly = self._slice_yz(lx)
        dist2d, _, _, _, _ = self._nearest_on_polygon(ly, lz, poly)
        if self._point_in_polygon(ly, lz, poly):
            return -min(dist2d, lx - self.x_min, self.x_max - lx)
        return dist2d

    def project_and_normal_world(
        self,
        pt_world: Point3D,
        *,
        y_side_sign: float = 0.0,
    ) -> tuple[Point3D, Point3D]:
        """Project ``pt_world`` onto the fuselage skin and return ``(q_world, smooth_normal_world)``."""
        lx, ly, lz = transform_point(self._inv_matrix, pt_world)
        if self._straddles_y0 and y_side_sign != 0.0:
            if y_side_sign > 0.0 and ly < 0.5:
                ly = 0.5
            elif y_side_sign < 0.0 and ly > -0.5:
                ly = -0.5

        xc = min(max(lx, self.x_min), self.x_max)
        poly = self._slice_yz(xc)
        _dist, qy, qz, seg_idx, seg_t = self._nearest_on_polygon(ly, lz, poly)

        n_pts = len(poly)
        span_idx = max(1, min(3, n_pts // 16))
        p_back = poly[(seg_idx - span_idx) % n_pts]
        p_fwd = poly[(seg_idx + span_idx + 1) % n_pts]
        ty = float(p_fwd[0] - p_back[0])
        tz = float(p_fwd[1] - p_back[1])
        t_len = math.hypot(ty, tz)
        if t_len <= 1e-9:
            p0 = poly[seg_idx]
            p1 = poly[(seg_idx + 1) % n_pts]
            ty = float(p1[0] - p0[0])
            tz = float(p1[1] - p0[1])
            t_len = max(math.hypot(ty, tz), 1e-9)
        ty /= t_len
        tz /= t_len

        n2d_y = self._ccw * tz
        n2d_z = -self._ccw * ty

        dx = min(3.0, (self.x_max - self.x_min) * 0.05)
        xm = max(self.x_min, xc - dx)
        xp = min(self.x_max, xc + dx)
        if xp - xm > 1e-6:
            poly_m = self._slice_yz(xm)
            poly_p = self._slice_yz(xp)
            qm = poly_m[seg_idx] + seg_t * (poly_m[(seg_idx + 1) % n_pts] - poly_m[seg_idx])
            qp = poly_p[seg_idx] + seg_t * (poly_p[(seg_idx + 1) % n_pts] - poly_p[seg_idx])
            tx_vec = (xp - xm, float(qp[0] - qm[0]), float(qp[1] - qm[1]))
        else:
            tx_vec = (1.0, 0.0, 0.0)

        tloop_vec = (0.0, ty, tz)
        nx = tx_vec[1] * tloop_vec[2] - tx_vec[2] * tloop_vec[1]
        ny = tx_vec[2] * tloop_vec[0] - tx_vec[0] * tloop_vec[2]
        nz = tx_vec[0] * tloop_vec[1] - tx_vec[1] * tloop_vec[0]
        if ny * n2d_y + nz * n2d_z < 0.0:
            nx, ny, nz = -nx, -ny, -nz
        n_len = math.sqrt(nx * nx + ny * ny + nz * nz)
        if n_len <= 1e-9:
            nx, ny, nz = 0.0, n2d_y, n2d_z
        else:
            nx, ny, nz = nx / n_len, ny / n_len, nz / n_len

        q_world = transform_point(self._world_matrix, (xc, qy, qz))
        m = self._world_matrix
        wnx = m[0][0] * nx + m[0][1] * ny + m[0][2] * nz
        wny = m[1][0] * nx + m[1][1] * ny + m[1][2] * nz
        wnz = m[2][0] * nx + m[2][1] * ny + m[2][2] * nz
        wn_len = math.sqrt(wnx * wnx + wny * wny + wnz * wnz)
        if wn_len > 1e-9:
            wnx, wny, wnz = wnx / wn_len, wny / wn_len, wnz / wn_len
        return q_world, (wnx, wny, wnz)

    def local_y(self, pt_world: Point3D) -> float:
        return transform_point(self._inv_matrix, pt_world)[1]


class FuselageSurface:
    """Multi-segment fuselage surface wrapper for wing-fuselage fillet queries."""

    def __init__(self, segments: Sequence[tuple[LoftGeometry, Matrix4]]) -> None:
        self._samplers = [
            sampler
            for loft, mat in segments
            if (sampler := _FuselageSegmentSampler(loft, mat)).valid
        ]

    @property
    def valid(self) -> bool:
        return bool(self._samplers)

    def is_inside(self, pt_world: Point3D) -> bool:
        return any(s.is_inside_world(pt_world) for s in self._samplers)

    def signed_distance(self, pt_world: Point3D) -> float:
        return min(s.signed_distance_world(pt_world) for s in self._samplers)

    def project_and_normal(
        self,
        pt_world: Point3D,
        *,
        y_side_sign: float = 0.0,
    ) -> tuple[Point3D, Point3D]:
        if len(self._samplers) == 1:
            return self._samplers[0].project_and_normal_world(pt_world, y_side_sign=y_side_sign)
        best = min(self._samplers, key=lambda s: abs(s.signed_distance_world(pt_world)))
        return best.project_and_normal_world(pt_world, y_side_sign=y_side_sign)

    def local_y(self, pt_world: Point3D) -> float:
        return self._samplers[0].local_y(pt_world) if self._samplers else pt_world[1]


def _stitch_and_resample_wing(
    wing_lofts: Sequence[LoftGeometry],
    *,
    half_samples: int = _PERIMETER_HALF_SAMPLES,
) -> tuple[NDArray[np.float64], list[bool], list[float], list[bool]] | None:
    """Stitch root-to-tip wing lofts and resample to a clean, duplicate-free dense airfoil loop.

    Returns ``(wing_pts[S, M, 3], section_is_station[S], chord_fracs[M], is_upper[M])``.
    """
    sections: list[NDArray[np.float64]] = []
    station_flags: list[bool] = []
    expected_m: int | None = None
    for loft in wing_lofts:
        if len(loft.sections) < 2:
            continue
        for sec in loft.sections:
            pts = np.asarray(sec.points, dtype=np.float64)
            if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 16:
                continue
            if expected_m is None:
                expected_m = int(pts.shape[0])
            elif int(pts.shape[0]) != expected_m:
                continue
            if sections and float(np.max(np.abs(pts - sections[-1]))) < 1e-4:
                if sec.is_station:
                    station_flags[-1] = True
                continue
            sections.append(pts)
            station_flags.append(bool(sec.is_station))
    if len(sections) < 2 or expected_m is None:
        return None

    raw = np.stack(sections, axis=0)

    if expected_m == 64:
        upper_src = raw[:, 0:28, :]
        lower_src = raw[:, 29:57, :]
        n_src = 28
        u_xc_src = np.array(
            [0.5 * (1.0 + math.cos(math.pi * i / (n_src - 1))) for i in range(n_src)]
        )
        l_xc_src = np.array(
            [0.5 * (1.0 - math.cos(math.pi * i / (n_src - 1))) for i in range(n_src)]
        )

        n_half = max(8, int(half_samples))
        fracs = np.linspace(0.0, 1.0, n_half + 1)
        u_xc_target = 0.15 * (1.0 - fracs) + 0.85 * (0.5 * (1.0 + np.cos(np.pi * fracs)))
        l_xc_target = 0.15 * fracs[1:-1] + 0.85 * (0.5 * (1.0 - np.cos(np.pi * fracs[1:-1])))

        def _interp_branch(
            branch: NDArray[np.float64],
            xc_src: NDArray[np.float64],
            xc_q: NDArray[np.float64],
            descending: bool,
        ) -> NDArray[np.float64]:
            src_ord = xc_src[::-1] if descending else xc_src
            br_ord = branch[:, ::-1, :] if descending else branch
            idx = np.clip(np.searchsorted(src_ord, xc_q, side="right") - 1, 0, len(src_ord) - 2)
            x0 = src_ord[idx]
            x1 = src_ord[idx + 1]
            t = (xc_q - x0) / np.maximum(x1 - x0, 1e-12)
            return br_ord[:, idx, :] + t[None, :, None] * (
                br_ord[:, idx + 1, :] - br_ord[:, idx, :]
            )

        upper_pts = _interp_branch(upper_src, u_xc_src, u_xc_target, descending=True)
        lower_pts = _interp_branch(lower_src, l_xc_src, l_xc_target, descending=False)
        upper_pts[:, 0, :] = 0.5 * (raw[:, 0, :] + raw[:, 56, :])

        resampled = np.concatenate([upper_pts, lower_pts], axis=1)
        chord_fracs = [float(x) for x in u_xc_target] + [float(x) for x in l_xc_target]
        is_upper = [True] * len(u_xc_target) + [False] * len(l_xc_target)
        return resampled, station_flags, chord_fracs, is_upper

    m = expected_m
    half = m // 2
    chord_fracs = [
        (1.0 - u / max(half, 1)) if u <= half else ((u - half) / max(m - half, 1)) for u in range(m)
    ]
    is_upper = [u <= half for u in range(m)]
    return raw, station_flags, chord_fracs, is_upper


def _eval_wing_point(
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    s: float,
    u: int,
) -> Point3D:
    sc = min(max(s, float(s_coords[0])), float(s_coords[-1]))
    idx = int(np.searchsorted(s_coords, sc, side="right")) - 1
    idx = max(0, min(len(s_coords) - 2, idx))
    s0 = float(s_coords[idx])
    s1 = float(s_coords[idx + 1])
    t = (sc - s0) / max(s1 - s0, 1e-12)
    p = wing_pts[idx, u] + t * (wing_pts[idx + 1, u] - wing_pts[idx, u])
    return (float(p[0]), float(p[1]), float(p[2]))


def _eval_wing_section(
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    s: float,
) -> NDArray[np.float64]:
    sc = min(max(s, float(s_coords[0])), float(s_coords[-1]))
    idx = int(np.searchsorted(s_coords, sc, side="right")) - 1
    idx = max(0, min(len(s_coords) - 2, idx))
    s0 = float(s_coords[idx])
    s1 = float(s_coords[idx + 1])
    t = (sc - s0) / max(s1 - s0, 1e-12)
    return wing_pts[idx] + t * (wing_pts[idx + 1] - wing_pts[idx])


def _normalize(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (0.0, 0.0, 0.0) if n <= 1e-12 else (v[0] / n, v[1] / n, v[2] / n)


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _sub(a: Point3D, b: Point3D) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add_scaled(a: Point3D, v: tuple[float, float, float], scale: float) -> Point3D:
    return (a[0] + v[0] * scale, a[1] + v[1] * scale, a[2] + v[2] * scale)


def _smoothstep(x: float) -> float:
    c = max(0.0, min(1.0, x))
    return c * c * (3.0 - 2.0 * c)


def _radius_for_station(xc: float, is_upper: bool, upper_r: float, lower_r: float) -> float:
    if xc <= 1e-6:
        alpha = 0.5
    elif is_upper:
        alpha = 0.5 + 0.5 * _smoothstep(xc / _LE_BLEND_CHORD_FRAC)
    else:
        alpha = 0.5 - 0.5 * _smoothstep(xc / _LE_BLEND_CHORD_FRAC)
    te_weight = _smoothstep((1.0 - xc) / _TE_TAPER_CHORD_FRAC)
    return (alpha * upper_r + (1.0 - alpha) * lower_r) * te_weight


def _find_intersection_span(
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    u: int,
    fuselage: FuselageSurface,
) -> float | None:
    s_max = float(s_coords[-1])
    if s_max <= 1e-6:
        return None

    n_probe = max(16, min(64, math.ceil(s_max / 18.0) + 1))
    probe_s = np.linspace(float(s_coords[0]), s_max, n_probe)

    prev_s = float(probe_s[0])
    inside = fuselage.is_inside(_eval_wing_point(wing_pts, s_coords, prev_s, u))
    start_k = 1
    if not inside:
        entered = False
        for k in range(1, n_probe):
            cur_s = float(probe_s[k])
            if fuselage.is_inside(_eval_wing_point(wing_pts, s_coords, cur_s, u)):
                prev_s = cur_s
                start_k = k + 1
                entered = True
                break
        if not entered:
            return None

    bracket_lo: float | None = None
    bracket_hi: float | None = None
    for k in range(start_k, n_probe):
        cur_s = float(probe_s[k])
        if not fuselage.is_inside(_eval_wing_point(wing_pts, s_coords, cur_s, u)):
            bracket_lo = prev_s
            bracket_hi = cur_s
            break
        prev_s = cur_s

    if bracket_lo is None or bracket_hi is None:
        return None

    lo, hi = bracket_lo, bracket_hi
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        if fuselage.is_inside(_eval_wing_point(wing_pts, s_coords, mid, u)):
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _fill_missing_hits(s_hits: list[float | None]) -> list[float]:
    m = len(s_hits)
    filled: list[float] = [0.0] * m
    for u, hit in enumerate(s_hits):
        if hit is not None:
            filled[u] = hit
            continue
        for step in range(1, m):
            left = s_hits[(u - step) % m]
            if left is not None:
                filled[u] = left
                break
            right = s_hits[(u + step) % m]
            if right is not None:
                filled[u] = right
                break
    return filled


def _smooth_cyclic_scalars(values: list[float], passes: int = 2) -> list[float]:
    m = len(values)
    out = list(values)
    for _ in range(passes):
        nxt = [0.0] * m
        for u in range(m):
            nxt[u] = 0.25 * out[(u - 1) % m] + 0.5 * out[u] + 0.25 * out[(u + 1) % m]
        out = nxt
    return out


def _smooth_cyclic_points(points: list[Point3D], passes: int = 2) -> list[Point3D]:
    m = len(points)
    out = list(points)
    for _ in range(passes):
        nxt: list[Point3D] = []
        for u in range(m):
            a = out[(u - 1) % m]
            b = out[u]
            c = out[(u + 1) % m]
            nxt.append(
                (
                    0.25 * a[0] + 0.5 * b[0] + 0.25 * c[0],
                    0.25 * a[1] + 0.5 * b[1] + 0.25 * c[1],
                    0.25 * a[2] + 0.5 * b[2] + 0.25 * c[2],
                )
            )
        out = nxt
    return out


def _wing_intersection_frame(
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    filled_s: list[float],
) -> tuple[list[Point3D], list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    m = len(filled_s)
    s_total = float(s_coords[-1])
    ds_eps = max(min(s_total * 0.01, 2.0), 0.25)
    p0_list: list[Point3D] = []
    tw_list: list[tuple[float, float, float]] = []
    nw_raw: list[tuple[float, float, float]] = []
    outward_votes = 0.0

    for u, s0 in enumerate(filled_s):
        p0 = _eval_wing_point(wing_pts, s_coords, s0, u)
        p0_list.append(p0)

        s_out = min(s_total, s0 + ds_eps)
        if s_out - s0 > 1e-4:
            pb = _eval_wing_point(wing_pts, s_coords, s_out, u)
            tw = _normalize(_sub(pb, p0))
        else:
            pa = _eval_wing_point(wing_pts, s_coords, max(0.0, s0 - ds_eps), u)
            tw = _normalize(_sub(p0, pa))
        tw_list.append(tw)

        sec = _eval_wing_section(wing_pts, s_coords, s0)
        u_prev = (u - 1) % m
        u_next = (u + 1) % m
        tu = _normalize(
            (
                float(sec[u_next, 0] - sec[u_prev, 0]),
                float(sec[u_next, 1] - sec[u_prev, 1]),
                float(sec[u_next, 2] - sec[u_prev, 2]),
            )
        )
        nw = _normalize(_cross(tw, tu))
        nw_raw.append(nw)

        sec_center = sec.mean(axis=0)
        outward_votes += _dot(
            nw,
            (
                p0[0] - float(sec_center[0]),
                p0[1] - float(sec_center[1]),
                p0[2] - float(sec_center[2]),
            ),
        )

    normal_sign = 1.0 if outward_votes >= 0.0 else -1.0
    nw_list = [(n[0] * normal_sign, n[1] * normal_sign, n[2] * normal_sign) for n in nw_raw]
    return p0_list, tw_list, nw_list


def _compute_contact_pair(
    *,
    p0: Point3D,
    s0: float,
    s_limit: float,
    tw: tuple[float, float, float],
    nw: tuple[float, float, float],
    r_target: float,
    y_side_sign: float,
    fuselage: FuselageSurface,
) -> tuple[float, Point3D, Point3D, float, bool]:
    """Compute ``(s_w, qf, p_f, arc_weight, active)`` for one perimeter station."""
    qf, nf = fuselage.project_and_normal(p0, y_side_sign=y_side_sign)
    if r_target <= 1e-4:
        return s0, qf, qf, 0.7071, False

    dot_nw_nf = _dot(nw, nf)
    tf = _normalize(
        (nw[0] - dot_nw_nf * nf[0], nw[1] - dot_nw_nf * nf[1], nw[2] - dot_nw_nf * nf[2])
    )
    tw_perp = _normalize(
        (nf[0] - dot_nw_nf * nw[0], nf[1] - dot_nw_nf * nw[1], nf[2] - dot_nw_nf * nw[2])
    )
    if _dot(tw_perp, tw) < 0.0:
        tw_perp = tw
    if _dot(tf, tf) <= 1e-6 or _dot(tw_perp, tw_perp) <= 1e-6:
        return s0, qf, qf, 0.7071, False

    cos_theta = max(-0.88, min(0.88, _dot(tf, tw_perp)))
    half_theta = 0.5 * math.acos(cos_theta)
    tan_half = max(math.tan(half_theta), 0.45)
    remaining = max(s_limit - s0, 0.0)
    leg_d = min(r_target / tan_half, r_target * 2.0, remaining * 0.85)
    if leg_d <= 1e-4:
        return s0, qf, qf, 0.7071, False

    s_w = min(s_limit, s0 + leg_d / max(_dot(tw, tw_perp), 0.4))

    p_mid, nf_mid = fuselage.project_and_normal(
        _add_scaled(qf, tf, leg_d * 0.5), y_side_sign=y_side_sign
    )
    dot_mid = _dot(tf, nf_mid)
    tf_mid = _normalize(
        (tf[0] - dot_mid * nf_mid[0], tf[1] - dot_mid * nf_mid[1], tf[2] - dot_mid * nf_mid[2])
    )
    if _dot(tf_mid, tf_mid) <= 1e-6:
        tf_mid = tf
    p_f, _ = fuselage.project_and_normal(
        _add_scaled(p_mid, tf_mid, leg_d * 0.5), y_side_sign=y_side_sign
    )

    weight = max(0.35, min(0.96, math.sin(half_theta)))
    return s_w, qf, p_f, weight, True


def _build_trimmed_wing_sections(
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    station_flags: list[bool],
    sw_smooth: list[float],
    s_bay_end: float,
) -> list[Section]:
    """Build smooth transition rings from ``s_w(u)`` out to ``s_bay_end`` along the exact wing skin."""
    m = len(sw_smooth)
    max_sw = max(sw_smooth)
    s_trans_target = min(s_bay_end, max_sw + max(22.0, (max_sw - min(sw_smooth)) * 0.7))

    # Do not swallow an original station ring (e.g. Root Fairing blend_end_y) inside the transition.
    snap_station_flag = False
    for idx, s_val in enumerate(s_coords):
        sf = float(s_val)
        if station_flags[idx] and max_sw + 2.0 < sf <= s_trans_target:
            s_trans_target = sf
            snap_station_flag = True
            break

    s_trans = max(s_trans_target, max_sw + 0.5)
    s_trans = min(s_trans, s_bay_end)

    out: list[Section] = []
    # Transition rings k = 1 .. N_trans (k = 0 is already P_w at the end of the fillet rings!)
    for k in range(1, _WING_TRANSITION_RINGS + 1):
        frac = k / _WING_TRANSITION_RINGS
        ring = tuple(
            _eval_wing_point(wing_pts, s_coords, sw_smooth[u] + frac * (s_trans - sw_smooth[u]), u)
            for u in range(m)
        )
        is_st = snap_station_flag if k == _WING_TRANSITION_RINGS else False
        out.append(Section(ring, is_station=is_st))

    # Remaining planar inboard wing stations strictly beyond s_trans up to s_bay_end
    for idx, s_val in enumerate(s_coords):
        sf = float(s_val)
        if sf > s_trans + 1e-2 and sf <= s_bay_end + 1e-2:
            ring = tuple(
                (float(wing_pts[idx, u, 0]), float(wing_pts[idx, u, 1]), float(wing_pts[idx, u, 2]))
                for u in range(m)
            )
            out.append(Section(ring, is_station=station_flags[idx]))

    return out


def build_stitched_wing_fillet(
    *,
    component_id: str,
    owner_id: str,
    inboard_lofts: Sequence[LoftGeometry],
    fuselage: FuselageSurface,
    params: RootFilletParameters,
    stitch_wing: bool = True,
    half_samples: int = _PERIMETER_HALF_SAMPLES,
    arc_segments: int = _FILLET_ARC_SEGMENTS,
) -> StitchedWingFillet | None:
    """Build a wing-fuselage fillet stitched seamlessly onto the trimmed inboard wing loft."""
    if not fuselage.valid or not inboard_lofts:
        return None
    prepared = _stitch_and_resample_wing(inboard_lofts, half_samples=half_samples)
    if prepared is None:
        return None
    wing_pts, station_flags, chord_fracs, is_upper = prepared

    centroids = wing_pts.mean(axis=1)
    s_coords = np.concatenate(
        ([0.0], np.cumsum(np.linalg.norm(np.diff(centroids, axis=0), axis=1)))
    )
    s_bay_end = float(s_coords[-1])
    if s_bay_end <= 1e-4:
        return None

    m = int(wing_pts.shape[1])
    s_hits: list[float | None] = [
        _find_intersection_span(wing_pts, s_coords, u, fuselage) for u in range(m)
    ]
    if sum(hit is not None for hit in s_hits) < max(12, m // 4):
        return None

    filled_s = _smooth_cyclic_scalars(_fill_missing_hits(s_hits), passes=2)
    p0_list, tw_list, nw_list = _wing_intersection_frame(wing_pts, s_coords, filled_s)

    mean_local_y = sum(fuselage.local_y(p) for p in p0_list) / m
    y_side_sign = 1.0 if mean_local_y > 1.0 else (-1.0 if mean_local_y < -1.0 else 0.0)

    can_stitch = stitch_wing and max(filled_s) < s_bay_end - 4.0
    s_limit = s_bay_end - 1.5 if can_stitch else s_bay_end

    sw_raw: list[float] = []
    qf_list: list[Point3D] = []
    pf_list: list[Point3D] = []
    weight_list: list[float] = []
    active_mask: list[bool] = []

    for u in range(m):
        r_target = (
            _radius_for_station(
                chord_fracs[u], is_upper[u], params.upper_radius, params.lower_radius
            )
            if s_hits[u] is not None
            else 0.0
        )
        s_w, qf, p_f, w, active = _compute_contact_pair(
            p0=p0_list[u],
            s0=filled_s[u],
            s_limit=s_limit,
            tw=tw_list[u],
            nw=nw_list[u],
            r_target=r_target,
            y_side_sign=y_side_sign,
            fuselage=fuselage,
        )
        sw_raw.append(s_w)
        qf_list.append(qf)
        pf_list.append(p_f)
        weight_list.append(w)
        active_mask.append(active)

    if not any(active_mask):
        return None

    # Smooth contact span scalar s_w so P_w stays 100% EXACT on the wing skin!
    sw_smooth = _smooth_cyclic_scalars(sw_raw, passes=2)
    for u in range(m):
        if not active_mask[u]:
            sw_smooth[u] = filled_s[u]
        else:
            sw_smooth[u] = min(max(sw_smooth[u], filled_s[u]), s_limit)

    pf_smooth = _smooth_cyclic_points(pf_list, passes=3)
    qf_smooth = _smooth_cyclic_points(qf_list, passes=2)
    w_smooth = _smooth_cyclic_scalars(weight_list, passes=2)

    # Rings order: ring[0] = P_f (on fuselage) -> ... -> ring[N_arc] = P_w (on wing skin)
    # Matching the wing's root-to-tip span direction so normals never flip across P_w!
    n_arc = max(4, int(arc_segments))
    n_rings = n_arc + 1
    fillet_rings: list[list[Point3D]] = [[] for _ in range(n_rings)]
    hole_pts: list[Point3D] = []
    hole_normals: list[Point3D] = []

    for u in range(m):
        if not active_mask[u]:
            p_pin, n_pin = fuselage.project_and_normal(p0_list[u], y_side_sign=y_side_sign)
            hole_pts.append(p_pin)
            hole_normals.append(n_pin)
            for ring in fillet_rings:
                ring.append(p_pin)
            continue

        p_f, n_f = fuselage.project_and_normal(pf_smooth[u], y_side_sign=y_side_sign)
        p_w = _eval_wing_point(wing_pts, s_coords, sw_smooth[u], u)
        qf = qf_smooth[u]
        w = w_smooth[u]

        hole_pts.append(p_f)
        hole_normals.append(n_f)

        for k in range(n_rings):
            tau = k / n_arc  # 0 at fuselage P_f -> 1 at wing P_w
            om = 1.0 - tau
            b0 = om * om
            b1 = 2.0 * tau * om * w
            b2 = tau * tau
            denom = b0 + b1 + b2
            fillet_rings[k].append(
                (
                    (b0 * p_f[0] + b1 * qf[0] + b2 * p_w[0]) / denom,
                    (b0 * p_f[1] + b1 * qf[1] + b2 * p_w[1]) / denom,
                    (b0 * p_f[2] + b1 * qf[2] + b2 * p_w[2]) / denom,
                )
            )

    fillet_sections = [Section(tuple(ring), is_station=False) for ring in fillet_rings]

    if can_stitch and max(sw_smooth) < s_bay_end - 0.5:
        wing_sections = _build_trimmed_wing_sections(
            wing_pts, s_coords, station_flags, sw_smooth, s_bay_end
        )
        all_sections = (*fillet_sections, *wing_sections)
        last_inboard = inboard_lofts[-1]
        stitched_loft = LoftGeometry(
            component_id=last_inboard.component_id,
            owner_id=owner_id,
            sections=all_sections,
            interpolation="linear",
            station_spacing=last_inboard.station_spacing,
            closed_ends=last_inboard.closed_ends,
            feature_wire=last_inboard.feature_wire,
            start_normals=tuple(hole_normals),
            wire_start_section=n_arc,
        )
        replaces_inboard = True
    else:
        stitched_loft = LoftGeometry(
            component_id=component_id,
            owner_id=owner_id,
            sections=tuple(fillet_sections),
            interpolation="linear",
            station_spacing=10.0,
            closed_ends=False,
            feature_wire="none",
            start_normals=tuple(hole_normals),
        )
        replaces_inboard = False

    return StitchedWingFillet(
        loft=stitched_loft,
        replaces_inboard=replaces_inboard,
        fuselage_hole=FuselageFilletHole(
            points=tuple(hole_pts),
            normals=tuple(hole_normals),
        ),
    )


def build_wing_fuselage_fillet_loft(
    *,
    component_id: str,
    owner_id: str,
    wing_lofts: Sequence[LoftGeometry],
    fuselage: FuselageSurface,
    params: RootFilletParameters,
    half_samples: int = _PERIMETER_HALF_SAMPLES,
    arc_segments: int = _FILLET_ARC_SEGMENTS,
) -> LoftGeometry | None:
    """Build a standalone wing-fuselage fillet loft (without replacing the wing loft)."""
    result = build_stitched_wing_fillet(
        component_id=component_id,
        owner_id=owner_id,
        inboard_lofts=wing_lofts,
        fuselage=fuselage,
        params=params,
        stitch_wing=False,
        half_samples=half_samples,
        arc_segments=arc_segments,
    )
    return result.loft if result is not None else None


@dataclass(frozen=True, slots=True)
class _SolvedFilletStation:
    """Resolved G1 fillet cross-section frame at one perimeter sample."""

    p_f: Point3D
    n_f: Point3D
    q_ctrl: Point3D
    p_w: Point3D
    n_w: Point3D
    p0: Point3D
    weight: float
    active: bool


def _tangent_plane_corner(
    p_f: Point3D,
    n_f: Point3D,
    p_w: Point3D,
    n_w: Point3D,
    fallback: Point3D,
) -> Point3D:
    """Point on intersection of tangent planes at ``p_f`` and ``p_w`` closest to ``fallback``."""
    dot_nn = _dot(n_f, n_w)
    det = 1.0 - dot_nn * dot_nn
    if det < 1e-4:
        return fallback
    r0 = _dot(n_f, _sub(p_f, fallback))
    r1 = _dot(n_w, _sub(p_w, fallback))
    c0 = (r0 - dot_nn * r1) / det
    c1 = (r1 - dot_nn * r0) / det
    q = (
        fallback[0] + c0 * n_f[0] + c1 * n_w[0],
        fallback[1] + c0 * n_f[1] + c1 * n_w[1],
        fallback[2] + c0 * n_f[2] + c1 * n_w[2],
    )
    if math.dist(q, fallback) > max(2.0 * math.dist(p_w, p_f), 1.0):
        return fallback
    return q


def _project_le_rail(
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    *,
    s0: float,
    s_limit: float,
    u: int,
    target: Point3D,
    p0: Point3D,
    nw_hint: Point3D,
) -> tuple[Point3D, Point3D, bool]:
    """Walk exact 3D arc length along the leading-edge rail and return ``(pt, normal, False)``."""
    m = int(wing_pts.shape[1])
    leg = math.dist(target, p0)
    lo, hi = s0, s_limit
    if math.dist(_eval_wing_point(wing_pts, s_coords, hi, u), p0) <= leg:
        s_hit = hi
    else:
        for _ in range(14):
            mid = 0.5 * (lo + hi)
            if math.dist(_eval_wing_point(wing_pts, s_coords, mid, u), p0) < leg:
                lo = mid
            else:
                hi = mid
        s_hit = 0.5 * (lo + hi)
    pt = _eval_wing_point(wing_pts, s_coords, s_hit, u)
    pa = _eval_wing_point(wing_pts, s_coords, max(s0, s_hit - 0.5), u)
    pb = _eval_wing_point(wing_pts, s_coords, min(s_limit, s_hit + 0.5), u)
    tw = _normalize(_sub(pb, pa))
    sec = _eval_wing_section(wing_pts, s_coords, s_hit)
    u_prev = (u - 1) % m
    u_next = (u + 1) % m
    tu = _normalize(
        (
            float(sec[u_next, 0] - sec[u_prev, 0]),
            float(sec[u_next, 1] - sec[u_prev, 1]),
            float(sec[u_next, 2] - sec[u_prev, 2]),
        )
    )
    nw = _normalize(_cross(tw, tu))
    if _dot(nw, nw_hint) < 0.0:
        nw = (-nw[0], -nw[1], -nw[2])
    if _dot(nw, nw) <= 1e-6:
        nw = nw_hint
    return pt, nw, False


def _project_wing_same_side(
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    *,
    s0: float,
    s_limit: float,
    u: int,
    u_le: int,
    is_upper: bool,
    target: Point3D,
    p0: Point3D,
    nw_hint: Point3D,
) -> tuple[Point3D, Point3D, bool]:
    """Project ``target`` onto the outboard wing skin staying on the same airfoil side."""
    if u == u_le:
        return _project_le_rail(
            wing_pts, s_coords, s0=s0, s_limit=s_limit, u=u, target=target, p0=p0, nw_hint=nw_hint
        )

    m = int(wing_pts.shape[1])
    if is_upper:
        u_min = max(0, u - 10)
        u_max = min(u_le - 1, u + 10)
        if u_max <= u_min:
            u_min = max(0, u_le - 2)
            u_max = max(u_min + 1, u_le - 1)
    else:
        u_min = max(u_le + 1, u - 10)
        u_max = min(m - 1, u + 10)
        if u_max <= u_min:
            u_min = min(u_le + 1, m - 2)
            u_max = min(m - 1, u_min + 1)
    u_indices = list(range(u_min, u_max + 1))

    s_lo_idx = max(0, int(np.searchsorted(s_coords, s0, side="right")) - 1)
    s_end = min(s_limit, s0 + max(math.dist(target, p0) * 2.5, 25.0))
    if s_end <= s0 + 1e-4:
        return p0, nw_hint, False
    s_hi_idx = min(len(s_coords) - 1, int(np.searchsorted(s_coords, s_end, side="left")) + 1)
    mid_slices = [
        si for si in range(s_lo_idx + 1, s_hi_idx + 1) if s0 < float(s_coords[si]) <= s_end
    ]
    rows: list[NDArray[np.float64]] = [_eval_wing_section(wing_pts, s_coords, s0)[u_indices][None]]
    if mid_slices:
        rows.append(wing_pts[mid_slices][:, u_indices, :])
    if not mid_slices or float(s_coords[mid_slices[-1]]) < s_end - 1e-3:
        rows.append(_eval_wing_section(wing_pts, s_coords, s_end)[u_indices][None])
    grid = np.concatenate(rows, axis=0)

    tgt = np.array(target, dtype=np.float64)
    p00 = grid[:-1, :-1].reshape(-1, 3)
    p10 = grid[1:, :-1].reshape(-1, 3)
    p01 = grid[:-1, 1:].reshape(-1, 3)
    p11 = grid[1:, 1:].reshape(-1, 3)
    n_u_seg = len(u_indices) - 1

    best_d2 = float("inf")
    best_pt = np.array(p0, dtype=np.float64)
    best_n = np.array(nw_hint, dtype=np.float64)
    best_u_seg = 0
    for a, b, c in ((p00, p10, p11), (p00, p11, p01)):
        ab = b - a
        ac = c - a
        ap = tgt - a
        d00 = np.einsum("ij,ij->i", ab, ab)
        d01 = np.einsum("ij,ij->i", ab, ac)
        d11 = np.einsum("ij,ij->i", ac, ac)
        r0 = np.einsum("ij,ij->i", ap, ab)
        r1 = np.einsum("ij,ij->i", ap, ac)
        det = d00 * d11 - d01 * d01
        valid = det > 1e-12
        safe = np.where(valid, det, 1.0)
        bu = np.maximum(np.where(valid, (d11 * r0 - d01 * r1) / safe, 0.0), 0.0)
        bv = np.maximum(np.where(valid, (d00 * r1 - d01 * r0) / safe, 0.0), 0.0)
        s_uv = bu + bv
        over = s_uv > 1.0
        scale = np.where(over, s_uv, 1.0)
        bu = np.where(over, bu / scale, bu)
        bv = np.where(over, bv / scale, bv)
        pts = a + bu[:, None] * ab + bv[:, None] * ac
        d2 = np.sum((pts - tgt) ** 2, axis=1)
        idx = int(np.argmin(d2))
        if float(d2[idx]) < best_d2:
            best_d2 = float(d2[idx])
            best_pt = pts[idx]
            best_u_seg = idx % n_u_seg
            n_tri = np.cross(ab[idx], ac[idx])
            n_len = float(np.linalg.norm(n_tri))
            if n_len > 1e-12:
                best_n = n_tri / n_len

    nw_out = (float(best_n[0]), float(best_n[1]), float(best_n[2]))
    if _dot(nw_out, nw_hint) < 0.0:
        nw_out = (-nw_out[0], -nw_out[1], -nw_out[2])
    hit_le = (is_upper and u_indices[-1] == u_le - 1 and best_u_seg == n_u_seg - 1) or (
        not is_upper and u_indices[0] == u_le + 1 and best_u_seg == 0
    )
    return (float(best_pt[0]), float(best_pt[1]), float(best_pt[2])), nw_out, hit_le


def _solve_single_fillet_station(
    *,
    u: int,
    u_le: int,
    is_upper: bool,
    r_target: float,
    s0: float,
    s_limit: float,
    p0: Point3D,
    tw: Point3D,
    nw: Point3D,
    y_side_sign: float,
    wing_pts: NDArray[np.float64],
    s_coords: NDArray[np.float64],
    fuselage: FuselageSurface,
) -> _SolvedFilletStation:
    qf, nf = fuselage.project_and_normal(p0, y_side_sign=y_side_sign)
    dot_nn = _dot(nw, nf)
    if r_target <= 1e-4 or dot_nn > 0.985 or s0 >= s_limit - 1e-3:
        return _SolvedFilletStation(qf, nf, qf, qf, nw, p0, 0.7071, False)

    tf = _normalize((nw[0] - dot_nn * nf[0], nw[1] - dot_nn * nf[1], nw[2] - dot_nn * nf[2]))
    tw_perp = _normalize((nf[0] - dot_nn * nw[0], nf[1] - dot_nn * nw[1], nf[2] - dot_nn * nw[2]))
    if _dot(tw_perp, tw) < 0.0:
        tw_perp = tw
    if _dot(tf, tf) <= 1e-6 or _dot(tw_perp, tw_perp) <= 1e-6:
        return _SolvedFilletStation(qf, nf, qf, qf, nw, p0, 0.7071, False)

    cos_theta = max(-0.985, min(0.88, _dot(tf, tw_perp)))
    half_theta = 0.5 * math.acos(cos_theta)
    tan_half = max(math.tan(half_theta), 0.45)
    leg_d = min(r_target / tan_half, r_target * 2.0, max(s_limit - s0, 0.0) * 0.95)
    if leg_d <= 1e-4:
        return _SolvedFilletStation(qf, nf, qf, qf, nw, p0, 0.7071, False)

    p_w, n_w, hit_le = _project_wing_same_side(
        wing_pts,
        s_coords,
        s0=s0,
        s_limit=s_limit,
        u=u,
        u_le=u_le,
        is_upper=is_upper,
        target=_add_scaled(p0, tw_perp, leg_d),
        p0=p0,
        nw_hint=nw,
    )
    d_pw = math.dist(p0, p_w)
    if d_pw <= 1e-4:
        return _SolvedFilletStation(qf, nf, qf, qf, nw, p0, 0.7071, False)

    leg_f = min(leg_d, d_pw) if hit_le else leg_d
    p_mid, nf_mid = fuselage.project_and_normal(
        _add_scaled(qf, tf, leg_f * 0.5), y_side_sign=y_side_sign
    )
    dot_mid = _dot(tf, nf_mid)
    tf_mid = _normalize(
        (
            tf[0] - dot_mid * nf_mid[0],
            tf[1] - dot_mid * nf_mid[1],
            tf[2] - dot_mid * nf_mid[2],
        )
    )
    if _dot(tf_mid, tf_mid) <= 1e-6:
        tf_mid = tf
    p_f, n_f = fuselage.project_and_normal(
        _add_scaled(p_mid, tf_mid, leg_f * 0.5), y_side_sign=y_side_sign
    )
    q_ctrl = _tangent_plane_corner(p_f, n_f, p_w, n_w, qf)
    weight = max(0.35, min(0.96, math.sin(half_theta)))
    return _SolvedFilletStation(p_f, n_f, q_ctrl, p_w, n_w, p0, weight, True)


def _solve_root_fillet_stations(
    *,
    inboard_lofts: Sequence[LoftGeometry],
    fuselage: FuselageSurface,
    radius: float,
    max_span_y: float | None = None,
    half_samples: int = 32,
) -> tuple[list[_SolvedFilletStation], list[float], list[bool]] | None:
    """Solve G1 wing-fuselage fillet stations around the airfoil without LE collapse."""
    if radius <= 1e-6 or not fuselage.valid or not inboard_lofts:
        return None
    prepared = _stitch_and_resample_wing(inboard_lofts, half_samples=half_samples)
    if prepared is None:
        return None
    wing_pts, _station_flags, chord_fracs, is_upper = prepared
    centroids = wing_pts.mean(axis=1)
    s_coords = np.concatenate(
        ([0.0], np.cumsum(np.linalg.norm(np.diff(centroids, axis=0), axis=1)))
    )
    s_bay_end = float(s_coords[-1])
    if s_bay_end <= 1e-4:
        return None

    m = int(wing_pts.shape[1])
    u_le = min(range(m), key=lambda idx: chord_fracs[idx])
    s_hits: list[float | None] = [
        _find_intersection_span(wing_pts, s_coords, u, fuselage) for u in range(m)
    ]
    if sum(hit is not None for hit in s_hits) < max(8, m // 4):
        return None

    filled_s = _smooth_cyclic_scalars(_fill_missing_hits(s_hits), passes=2)
    p0_list, tw_list, nw_list = _wing_intersection_frame(wing_pts, s_coords, filled_s)
    mean_local_y = sum(fuselage.local_y(p) for p in p0_list) / m
    y_side_sign = 1.0 if mean_local_y > 1.0 else (-1.0 if mean_local_y < -1.0 else 0.0)

    s_limit = s_bay_end
    if max_span_y is not None:
        for idx_s, c_pt in enumerate(centroids):
            if abs(float(c_pt[1])) >= max_span_y - 0.5:
                s_limit = min(s_limit, float(s_coords[idx_s]))
                break

    stations = [
        _solve_single_fillet_station(
            u=u,
            u_le=u_le,
            is_upper=is_upper[u],
            r_target=(
                _radius_for_station(chord_fracs[u], is_upper[u], radius, radius)
                if s_hits[u] is not None
                else 0.0
            ),
            s0=filled_s[u],
            s_limit=s_limit,
            p0=p0_list[u],
            tw=tw_list[u],
            nw=nw_list[u],
            y_side_sign=y_side_sign,
            wing_pts=wing_pts,
            s_coords=s_coords,
            fuselage=fuselage,
        )
        for u in range(m)
    ]
    if not any(st.active for st in stations):
        return None
    return stations, chord_fracs, is_upper


def _eval_fillet_arc_point(st: _SolvedFilletStation, tau: float) -> Point3D:
    om = 1.0 - tau
    b0 = om * om
    b1 = 2.0 * tau * om * st.weight
    b2 = tau * tau
    denom = b0 + b1 + b2
    return (
        (b0 * st.p_f[0] + b1 * st.q_ctrl[0] + b2 * st.p_w[0]) / denom,
        (b0 * st.p_f[1] + b1 * st.q_ctrl[1] + b2 * st.p_w[1]) / denom,
        (b0 * st.p_f[2] + b1 * st.q_ctrl[2] + b2 * st.p_w[2]) / denom,
    )


def compute_root_fillet_overlay_curves(
    *,
    inboard_lofts: Sequence[LoftGeometry],
    fuselage: FuselageSurface,
    radius: float,
    max_span_y: float | None = None,
    rib_stride: int = 4,
    arc_segments: int = 6,
    offset_mm: float = 0.15,
) -> dict[str, Any] | None:
    """Return 3D contact boundary loops and arc ribs for lightweight viewport overlay rendering."""
    solved = _solve_root_fillet_stations(
        inboard_lofts=inboard_lofts,
        fuselage=fuselage,
        radius=radius,
        max_span_y=max_span_y,
        half_samples=32,
    )
    if solved is None:
        return None
    stations, _chord_fracs, _is_upper = solved
    fuselage_loop = [_add_scaled(st.p_f, st.n_f, offset_mm) for st in stations]
    wing_loop = [_add_scaled(st.p_w, st.n_w, offset_mm) for st in stations]
    arc_ribs: list[list[Point3D]] = []
    stride = max(1, int(rib_stride))
    n_arc = max(3, int(arc_segments))
    for u, st in enumerate(stations):
        if not st.active or (u % stride != 0):
            continue
        if math.dist(st.p_f, st.p_w) < 0.5:
            continue
        rib: list[Point3D] = []
        for k in range(n_arc + 1):
            tau = k / n_arc
            om = 1.0 - tau
            n_blend = _normalize(
                (
                    om * st.n_f[0] + tau * st.n_w[0],
                    om * st.n_f[1] + tau * st.n_w[1],
                    om * st.n_f[2] + tau * st.n_w[2],
                )
            )
            rib.append(_add_scaled(_eval_fillet_arc_point(st, tau), n_blend, offset_mm))
        arc_ribs.append(rib)
    return {
        "fuselage_loop": fuselage_loop,
        "wing_loop": wing_loop,
        "arc_ribs": arc_ribs,
    }


__all__ = [
    "ROOT_FILLET_DEFAULT_RADIUS",
    "FuselageFilletHole",
    "FuselageSurface",
    "RootFilletParameters",
    "StitchedWingFillet",
    "build_stitched_wing_fillet",
    "build_wing_fuselage_fillet_loft",
    "compute_root_fillet_overlay_curves",
    "new_root_fillet",
    "root_fillet_parameters",
]
