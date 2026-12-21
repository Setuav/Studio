"""Inboard wing-body root transition (straight, continue wing, parametric fairing).

Every mode bridges strictly *inboard* from where the extension closes to the lifting
surface's nominal root profile ``profiles[0]``: the XZ plane for a surface mirrored
across it, where it meets its mirrored half; inside the body it is attached to for
any other (see :class:`RootExtensionReach`). ``profiles[0..N]`` on the lifting surface
are never mutated, keeping wing spars, control surfaces, wing joints, and wing
splitting anchored to the clean wing root:

- ``straight`` (legacy ``carry_through``): extrudes ``profiles[0]`` straight inward
  (for a mirrored surface horizontally or along the panel dihedral plane).
- ``continue_wing``: linearly extrapolates the root panel slope (sweep, dihedral, taper, twist)
  inward.
- ``fairing`` (legacy ``blend``): parametric transition over its blend span with
  cubic-Bézier LE/TE flare, quintic smoothstep thickness cuff, and vertical saddle
  offset, meeting ``profiles[0]`` with G1 tangent continuity.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, fields
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from .airfoil import sample_airfoil_points
from .boom_geometry import build_boom_geometry
from .data import LoftGeometry, Section
from .fuselage_geometry import build_fuselage_geometry
from .lifting_surface_cuts import profile_span_context
from .lifting_surface_math import (
    STRUCTURED_AIRFOIL_FEATURE_RAILS,
    sample_structured_airfoil_round,
)
from .pod_geometry import build_pod_geometry
from .transforms import (
    Matrix4,
    invert_matrix,
    multiply_matrix,
    section_transform,
    transform_matrix,
    transform_point,
)

Vec3 = tuple[float, float, float]

ROOT_FAIRING_TYPES: Final = ("straight", "continue_wing", "fairing")
CARRY_THROUGH_DIRECTIONS: Final = ("horizontal", "follow_dihedral")

BODY_COMPONENT_TYPES: Final = frozenset(
    {
        "org.setuav.core:fuselage",
        "org.setuav.core:boom",
        "org.setuav.core:pod",
    }
)


@dataclass(frozen=True, slots=True)
class EdgeBlendCurve:
    """Cubic-Bézier planform blend curve for a single wing-root edge (LE or TE)."""

    extension: float
    angle_deg: float
    fullness: float
    z_offset: float = 0.0

    def eval_weight(self, t: float) -> float:
        """Evaluate monotonic blend weight ``w(t) in [0, 1]`` at span fraction ``t in [0, 1]``."""
        t_clamped = max(0.0, min(1.0, float(t)))
        if t_clamped <= 0.0:
            return 1.0
        if t_clamped >= 1.0:
            return 0.0
        fullness = max(0.0, min(1.0, float(self.fullness)))
        if fullness <= 1e-6:
            return 1.0 - t_clamped

        alpha = math.radians(max(0.0, min(90.0, float(self.angle_deg))))
        sin_a = math.sin(alpha)
        cos_a = math.cos(alpha)
        p1_t = 0.55 * fullness * cos_a
        p1_w = 1.0 - 0.85 * fullness * sin_a
        p2_t = 1.0 - 0.65 * fullness

        lo = 0.0
        hi = 1.0
        for _ in range(32):
            s = 0.5 * (lo + hi)
            om = 1.0 - s
            ts = 3.0 * om * om * s * p1_t + 3.0 * om * s * s * p2_t + s * s * s
            if ts < t_clamped:
                lo = s
            else:
                hi = s
        s = 0.5 * (lo + hi)
        om = 1.0 - s
        return max(0.0, min(1.0, om * om * om + 3.0 * om * om * s * p1_w))

    def eval_extension(self, t: float) -> float:
        """Evaluate chordwise extension fraction ``extension * eval_weight(t)``."""
        return max(0.0, float(self.extension)) * self.eval_weight(t)


@dataclass(frozen=True, slots=True)
class RootBlendParameters:
    """Parameters of a parametric inboard wing-root fairing."""

    le: EdgeBlendCurve
    te: EdgeBlendCurve
    thickness_scale: float
    z_offset: float
    blend_span: float = 0.0


@dataclass(frozen=True, slots=True)
class CarryThroughParameters:
    """Parameters of a straight inward root transition."""

    direction: str


ROOT_BLEND_DEFAULTS: Final = RootBlendParameters(
    le=EdgeBlendCurve(extension=0.30, angle_deg=80.0, fullness=0.72),
    te=EdgeBlendCurve(extension=0.16, angle_deg=82.0, fullness=0.70),
    thickness_scale=1.0,
    z_offset=0.0,
    blend_span=50.0,
)

CARRY_THROUGH_DEFAULTS: Final = CarryThroughParameters(direction="horizontal")


def _check_root_fairing_type(raw_type: object) -> str:
    """``raw_type`` when it is ``straight``, ``continue_wing`` or ``fairing``."""
    if not isinstance(raw_type, str) or raw_type not in ROOT_FAIRING_TYPES:
        raise ValueError(
            f"Unknown root fairing type {raw_type!r}; expected one of {ROOT_FAIRING_TYPES}"
        )
    return raw_type


def _merge_fairing_geometry(base: dict[str, Any], current: Mapping[str, Any]) -> None:
    """Copy existing fairing fields and expressions from ``current`` into ``base``."""
    for key in ("blend_span", "thickness_scale"):
        if key in current and not isinstance(current[key], bool):
            base[key] = float(current[key])
    cur_exprs = current.get("_expressions")
    if isinstance(cur_exprs, Mapping):
        kept = {k: v for k, v in cur_exprs.items() if k in ("blend_span", "thickness_scale")}
        if kept:
            base["_expressions"] = kept

    for edge_key in ("le", "te"):
        edge = current.get(edge_key)
        if not isinstance(edge, Mapping):
            continue
        for sub_key in ("extension", "angle_deg", "fullness", "z_offset"):
            if sub_key in edge and not isinstance(edge[sub_key], bool):
                base[edge_key][sub_key] = float(edge[sub_key])
        edge_exprs = edge.get("_expressions")
        if isinstance(edge_exprs, Mapping) and edge_exprs:
            base[edge_key]["_expressions"] = dict(edge_exprs)


def new_root_fairing_geometry(
    fairing_type: str = "fairing",
    current: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a complete ``parameters.geometry`` payload for a ``root-fairing`` component."""
    canonical = _check_root_fairing_type(fairing_type)
    if canonical == "straight":
        direction = CARRY_THROUGH_DEFAULTS.direction
        if isinstance(current, Mapping) and current.get("direction") in CARRY_THROUGH_DIRECTIONS:
            direction = str(current["direction"])
        return {
            "anchor": "wing_root",
            "type": "straight",
            "direction": direction,
        }
    if canonical == "continue_wing":
        return {
            "anchor": "wing_root",
            "type": "continue_wing",
        }

    base: dict[str, Any] = {
        "anchor": "wing_root",
        "type": "fairing",
        "blend_span": ROOT_BLEND_DEFAULTS.blend_span,
        "le": asdict(ROOT_BLEND_DEFAULTS.le),
        "te": asdict(ROOT_BLEND_DEFAULTS.te),
        "thickness_scale": ROOT_BLEND_DEFAULTS.thickness_scale,
    }
    if isinstance(current, Mapping) and current.get("type") == "fairing":
        _merge_fairing_geometry(base, current)
    return base


def _check_finite_number(label: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Root fairing {label!r} must be a number, got {value!r}")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"Root fairing {label!r} must be finite, got {value!r}")
    return num


def _parse_edge_curve(name: str, raw: object) -> EdgeBlendCurve:
    if not isinstance(raw, Mapping):
        raise ValueError(f"Root fairing {name!r} must be an object, got {raw!r}")
    allowed = {f.name for f in fields(EdgeBlendCurve)}
    required = allowed - {"z_offset"}
    present = {str(k) for k in raw if not str(k).startswith("_")}
    missing = sorted(required - present)
    if missing:
        raise ValueError(f"Root fairing {name!r} is missing {missing}")
    unknown = sorted(present - allowed)
    if unknown:
        raise ValueError(f"Root fairing {name!r} has unknown keys {unknown}")
    extension = _check_finite_number(f"{name}.extension", raw["extension"])
    if extension < 0.0:
        raise ValueError(f"Root fairing {name}.extension must be >= 0, got {extension}")
    angle_deg = _check_finite_number(f"{name}.angle_deg", raw["angle_deg"])
    fullness = _check_finite_number(f"{name}.fullness", raw["fullness"])
    z_offset = (
        _check_finite_number(f"{name}.z_offset", raw["z_offset"]) if "z_offset" in raw else 0.0
    )
    return EdgeBlendCurve(
        extension=extension,
        angle_deg=angle_deg,
        fullness=fullness,
        z_offset=z_offset,
    )


def root_fairing_type(geometry: Mapping[str, Any]) -> str:
    """Return the validated canonical root fairing type (``straight``, ``continue_wing``, ``fairing``)."""
    if not isinstance(geometry, Mapping):
        raise ValueError(f"Root fairing geometry must be an object, got {geometry!r}")
    anchor = geometry.get("anchor")
    if anchor is not None and anchor != "wing_root":
        raise ValueError(f"Root fairing anchor must be 'wing_root', got {anchor!r}")
    return _check_root_fairing_type(geometry.get("type"))


def root_blend_parameters(geometry: Mapping[str, Any]) -> RootBlendParameters:
    """Validate and return ``RootBlendParameters`` from a ``fairing`` geometry."""
    ftype = root_fairing_type(geometry)
    if ftype != "fairing":
        raise ValueError(f"Root fairing type {ftype!r} is not 'fairing'")
    required = {"le", "te", "thickness_scale"}
    allowed = required | {"blend_span"}
    present = {
        str(k) for k in geometry if k not in ("type", "anchor") and not str(k).startswith("_")
    }
    missing = sorted(required - present)
    if missing:
        raise ValueError(f"Parametric root fairing is missing {missing}")
    unknown = sorted(present - allowed)
    if unknown:
        raise ValueError(f"Parametric root fairing has unknown keys {unknown}")

    blend_span = (
        _check_finite_number("blend_span", geometry["blend_span"])
        if "blend_span" in geometry
        else 0.0
    )
    if blend_span < 0.0:
        raise ValueError(f"Root fairing blend_span must be >= 0, got {blend_span}")
    thickness_scale = _check_finite_number("thickness_scale", geometry["thickness_scale"])
    if thickness_scale <= 0.05:
        raise ValueError(f"Root fairing thickness_scale must be > 0.05, got {thickness_scale}")
    le = _parse_edge_curve("le", geometry["le"])
    te = _parse_edge_curve("te", geometry["te"])
    return RootBlendParameters(
        blend_span=blend_span,
        le=le,
        te=te,
        thickness_scale=thickness_scale,
        z_offset=0.5 * (le.z_offset + te.z_offset),
    )


def carry_through_parameters(geometry: Mapping[str, Any]) -> CarryThroughParameters:
    """Validate and return ``CarryThroughParameters`` from a ``straight`` geometry."""
    ftype = root_fairing_type(geometry)
    if ftype != "straight":
        raise ValueError(f"Root fairing type {ftype!r} is not 'straight'")
    present = {
        str(k) for k in geometry if k not in ("type", "anchor") and not str(k).startswith("_")
    }
    unknown = sorted(present - {"direction"})
    if unknown:
        raise ValueError(f"Straight root transition has unknown keys {unknown}")
    direction = geometry.get("direction", CARRY_THROUGH_DEFAULTS.direction)
    if not isinstance(direction, str) or direction not in CARRY_THROUGH_DIRECTIONS:
        raise ValueError(
            f"Straight transition direction must be one of {CARRY_THROUGH_DIRECTIONS}, got {direction!r}"
        )
    return CarryThroughParameters(direction=direction)


def is_attached_to_body(
    wing_component: Mapping[str, Any] | None,
    components: Mapping[str, Mapping[str, Any]] | list[dict[str, Any]] | None,
) -> bool:
    """True when ``wing_component`` attaches directly to a fuselage, boom, or pod."""
    return resolve_parent_body(wing_component, components) is not None


def resolve_parent_body(
    wing_component: Mapping[str, Any] | None,
    components: Mapping[str, Mapping[str, Any]] | list[dict[str, Any]] | None,
) -> Mapping[str, Any] | None:
    """Return the parent fuselage/boom/pod dict of ``wing_component``, or ``None``."""
    if wing_component is None or components is None:
        return None
    attach_to = wing_component.get("attach_to")
    if not isinstance(attach_to, str) or not attach_to:
        return None
    if isinstance(components, Mapping):
        parent = components.get(attach_to)
    else:
        parent = next(
            (
                c
                for c in components
                if isinstance(c, Mapping) and str(c.get("id") or "") == attach_to
            ),
            None,
        )
    if isinstance(parent, Mapping) and str(parent.get("type") or "") in BODY_COMPONENT_TYPES:
        return parent
    return None


class _BodySegmentSlice:
    """Smooth/ruled cross-section evaluator for one body loft segment."""

    __slots__ = ("_flat", "_h", "_is_smooth", "_sigma", "_src_x", "valid", "x_max", "x_min")

    def __init__(self, loft: LoftGeometry) -> None:
        raw = np.array([sec.points for sec in loft.sections], dtype=np.float64)
        if raw.ndim != 3 or raw.shape[0] < 2 or raw.shape[1] < 3:
            self.valid = False
            self.x_min = 0.0
            self.x_max = 0.0
            return
        centroids_x = raw[:, :, 0].mean(axis=1)
        if centroids_x[-1] < centroids_x[0]:
            raw = raw[::-1].copy()
            centroids_x = centroids_x[::-1].copy()

        keep = [0]
        for i in range(1, len(centroids_x)):
            if centroids_x[i] - centroids_x[keep[-1]] > 1e-5:
                keep.append(i)
        if len(keep) < 2:
            self.valid = False
            self.x_min = 0.0
            self.x_max = 0.0
            return

        src_x = centroids_x[keep]
        src_yz = raw[keep, :, 1:3]
        count = len(src_x)
        flat = src_yz.reshape(count, -1)
        h = np.maximum(np.diff(src_x), 1e-9)
        is_smooth = loft.interpolation == "smooth" and count >= 3
        sigma = np.zeros_like(flat)
        if is_smooth:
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
            sigma[count - 2] = rhs[-1] / diag[-1]
            for i in range(n_inner - 2, -1, -1):
                sigma[i + 1] = (rhs[i] - h[i + 1] * sigma[i + 2]) / diag[i]

        self.valid = True
        self.x_min = float(src_x[0])
        self.x_max = float(src_x[-1])
        self._src_x: NDArray[np.float64] = src_x
        self._flat: NDArray[np.float64] = flat
        self._h: NDArray[np.float64] = h
        self._sigma: NDArray[np.float64] = sigma
        self._is_smooth = is_smooth

    def outline(self, qx: float) -> NDArray[np.float64] | None:
        """The ``(y, z)`` cross-section outline at ``qx``; None outside the segment."""
        if not self.valid or qx < self.x_min - 1e-4 or qx > self.x_max + 1e-4:
            return None
        xc = min(max(qx, self.x_min), self.x_max)
        count = len(self._src_x)
        idx = int(np.clip(np.searchsorted(self._src_x, xc, side="right") - 1, 0, count - 2))
        h_seg = float(self._h[idx])
        a = (float(self._src_x[idx + 1]) - xc) / h_seg
        b = (xc - float(self._src_x[idx])) / h_seg
        if self._is_smooth:
            a3 = (a * a * a - a) * (h_seg * h_seg) / 6.0
            b3 = (b * b * b - b) * (h_seg * h_seg) / 6.0
            row = (
                a * self._flat[idx]
                + b * self._flat[idx + 1]
                + a3 * self._sigma[idx]
                + b3 * self._sigma[idx + 1]
            )
        else:
            row = a * self._flat[idx] + b * self._flat[idx + 1]
        return row.reshape(-1, 2)

    def entry_distance(self, origin: Vec3, direction: Vec3) -> float | None:
        """Distance along the ray from ``origin`` in ``direction`` to where it enters
        the segment: 0 when ``origin`` is inside, None when the ray misses it.

        The ray is crossed with the outline at the x it is at, again at the x of
        the crossing, until that x settles."""
        if math.hypot(direction[1], direction[2]) <= 1e-9:
            return None
        t = 0.0
        for _ in range(6):
            outline = self.outline(origin[0] + t * direction[0])
            if outline is None:
                return None
            hit = _ray_entry_2d((origin[1], origin[2]), (direction[1], direction[2]), outline)
            if hit is None:
                return None
            if abs(hit - t) <= 1e-3:
                return hit
            t = hit
        return t


def _ray_entry_2d(
    point: tuple[float, float],
    direction: tuple[float, float],
    outline: NDArray[np.float64],
) -> float | None:
    """Ray parameter where ``point + s * direction`` first is inside the closed
    ``outline``: 0 when ``point`` is, None when it never is."""
    y0 = outline[:, 0]
    z0 = outline[:, 1]
    y1 = np.roll(y0, -1)
    z1 = np.roll(z0, -1)
    py, pz = point
    crosses = (z0 <= pz) != (z1 <= pz)
    if np.any(crosses):
        y_at = y0[crosses] + (pz - z0[crosses]) * (y1[crosses] - y0[crosses]) / (
            z1[crosses] - z0[crosses]
        )
        if int(np.count_nonzero(y_at > py)) % 2 == 1:
            return 0.0
    dy, dz = direction
    ey = y1 - y0
    ez = z1 - z0
    denom = dy * ez - dz * ey
    ok = np.abs(denom) > 1e-12
    if not np.any(ok):
        return None
    wy = y0[ok] - py
    wz = z0[ok] - pz
    s_ray = (wy * ez[ok] - wz * ey[ok]) / denom[ok]
    u_edge = (wy * dz - wz * dy) / denom[ok]
    valid = (s_ray >= 0.0) & (u_edge >= -1e-9) & (u_edge <= 1.0 + 1e-9)
    if not np.any(valid):
        return None
    return float(np.min(s_ray[valid]))


class _BodySurfaceQuery:
    """Rays against a fuselage, pod, or boom, placed by ``body_matrix``."""

    __slots__ = ("_inv_mat", "_segments")

    def __init__(self, parent_body: Mapping[str, Any], body_matrix: Matrix4) -> None:
        self._segments: tuple[_BodySegmentSlice, ...] = ()
        self._inv_mat = invert_matrix(body_matrix)
        body_type = str(parent_body.get("type") or "")
        body_dict = dict(parent_body)
        body_dict.setdefault("id", "_body")
        lofts: tuple[LoftGeometry, ...] = ()
        if body_type == "org.setuav.core:fuselage":
            lofts = build_fuselage_geometry(body_dict)
        elif body_type == "org.setuav.core:pod":
            lofts = build_pod_geometry(body_dict)
        elif body_type == "org.setuav.core:boom":
            lofts = build_boom_geometry(body_dict)
        slices = [_BodySegmentSlice(loft) for loft in lofts]
        self._segments = tuple(s for s in slices if s.valid)

    def entry_distance(self, origin: Vec3, direction: Vec3) -> float | None:
        """Distance along the ray from ``origin`` in the unit ``direction`` to where it
        enters the body: 0 when ``origin`` is inside, None when the ray misses it."""
        local_origin = transform_point(self._inv_mat, origin)
        local_direction = _mat_transform_vec(self._inv_mat, direction)
        hits = [
            hit
            for segment in self._segments
            if (hit := segment.entry_distance(local_origin, local_direction)) is not None
        ]
        return min(hits) if hits else None


def _wing_root_edge_slopes(
    profiles: list[dict[str, Any]],
    comp_mat: Matrix4,
    twist_location: float,
    inward_world: Vec3,
) -> tuple[float, float]:
    """Return wing root panel ``(dx_le/ds, dx_te/ds)`` slopes along the root chord axis,
    per unit of distance ``s`` along the root extension's unit ``inward_world``."""
    if len(profiles) < 2:
        return 0.0, 0.0
    p0, p1 = profiles[0], profiles[1]
    c0 = float(p0.get("chord", 100.0))
    c1 = float(p1.get("chord", c0))
    m0 = section_transform(p0, chord=c0, twist_location=twist_location)
    m1 = section_transform(p1, chord=c1, twist_location=twist_location)
    le0 = transform_point(m0, (0.0, 0.0, 0.0))
    te0 = transform_point(m0, (c0, 0.0, 0.0))
    le1 = transform_point(m1, (0.0, 0.0, 0.0))
    te1 = transform_point(m1, (c1, 0.0, 0.0))

    le0_w = transform_point(comp_mat, le0)
    le1_w = transform_point(comp_mat, le1)
    dy_panel = abs(
        (le1_w[0] - le0_w[0]) * inward_world[0]
        + (le1_w[1] - le0_w[1]) * inward_world[1]
        + (le1_w[2] - le0_w[2]) * inward_world[2]
    )
    if dy_panel <= 1e-4:
        return 0.0, 0.0

    ux = _vec_normalize((te0[0] - le0[0], te0[1] - le0[1], te0[2] - le0[2]), (1.0, 0.0, 0.0))
    d_le = (le1[0] - le0[0], le1[1] - le0[1], le1[2] - le0[2])
    d_te = (te1[0] - te0[0], te1[1] - te0[1], te1[2] - te0[2])
    le_slope = (d_le[0] * ux[0] + d_le[1] * ux[1] + d_le[2] * ux[2]) / dy_panel
    te_slope = (d_te[0] * ux[0] + d_te[1] * ux[1] + d_te[2] * ux[2]) / dy_panel
    return le_slope, te_slope


@dataclass(frozen=True, slots=True)
class _ResolvedEdgePlanform:
    """Monotonic cubic-Bézier edge ``(x(s), y(s))`` from ``y_wall`` to ``y_root``."""

    active: bool
    x_wing: float
    y_wall: float
    y_root: float
    x0: float
    x1: float
    x2: float
    x3: float
    y0: float
    y1: float
    y2: float
    y3: float

    def _eval_bezier(self, s: float) -> tuple[float, float]:
        om = 1.0 - s
        x = (
            om * om * om * self.x0
            + 3.0 * om * om * s * self.x1
            + 3.0 * om * s * s * self.x2
            + s * s * s * self.x3
        )
        y = (
            om * om * om * self.y0
            + 3.0 * om * om * s * self.y1
            + 3.0 * om * s * s * self.y2
            + s * s * s * self.y3
        )
        return x, y

    def eval_x(self, y: float) -> float:
        """Evaluate chordwise edge coordinate ``x`` (mm relative to root LE) at span ``y``."""
        if not self.active or y >= self.y3 - 1e-6:
            return self.x_wing
        if y <= self.y0 + 1e-6:
            return self.x0
        lo = 0.0
        hi = 1.0
        for _ in range(32):
            s = 0.5 * (lo + hi)
            _, ys = self._eval_bezier(s)
            if ys < y:
                lo = s
            else:
                hi = s
        return self._eval_bezier(0.5 * (lo + hi))[0]


def _solve_edge_planform(
    *,
    curve: EdgeBlendCurve,
    x_wing: float,
    chord0: float,
    y_root: float,
    y_wall: float,
    wing_slope_dxdy: float,
    side: float,
) -> _ResolvedEdgePlanform:
    """Construct a monotonic cubic-Bézier edge planform with wing-end G1 tangent continuity."""
    dx_dir = -side  # +1 for LE (moving aft), -1 for TE (moving forward)
    y0 = max(0.0, min(y_root, y_wall))
    if curve.extension <= 1e-6 or y0 >= y_root - 1e-3:
        y_start = y0 if y0 < y_root - 1e-3 else y_root
        return _ResolvedEdgePlanform(
            active=False,
            x_wing=x_wing,
            y_wall=y_start,
            y_root=y_root,
            x0=x_wing,
            x1=x_wing,
            x2=x_wing,
            x3=x_wing,
            y0=y_start,
            y1=y_start,
            y2=y_root,
            y3=y_root,
        )

    x0 = x_wing + side * curve.extension * chord0
    x3 = x_wing
    y3 = y_root
    dx = x3 - x0
    dy = y3 - y0

    # Angle convention: 90° = flush tangent parallel to X, 0° = straight along +Y.
    alpha = math.radians(max(0.0, min(90.0, float(curve.angle_deg))))
    d0x = math.sin(alpha) * dx_dir
    d0y = math.cos(alpha)

    # Wing-end arrival tangent matching wing's real LE/TE sweep & taper slope.
    n1 = math.hypot(wing_slope_dxdy, 1.0)
    d1x = wing_slope_dxdy / n1
    d1y = 1.0 / n1

    fullness = max(0.0, min(1.0, float(curve.fullness)))
    if fullness <= 1e-6:
        l0 = 0.0
        l1 = 0.0
    else:
        det = d0x * d1y - d0y * d1x
        used_corner = False
        l0 = 0.0
        l1 = 0.0
        if abs(det) > 1e-6:
            u = (dx * d1y - dy * d1x) / det
            v = (d0x * dy - d0y * dx) / det
            y_q = y0 + u * d0y
            if u > 1e-4 and v > 1e-4 and y0 - 1e-5 <= y_q <= y3 + 1e-5:
                scale = 0.88 * fullness
                l0 = scale * u
                l1 = scale * v
                used_corner = True
        if not used_corner:
            dist = math.hypot(dx, dy)
            l0 = 0.45 * fullness * dist
            l1 = 0.45 * fullness * dist

        # Guarantee strict Y-monotonicity (y'(s) > 0 on (0, 1)) unconditionally.
        if d0y > 1e-9:
            l0 = min(l0, 0.95 * dy / d0y)
        l1 = min(l1, 0.95 * dy / d1y)
        y1_try = y0 + l0 * d0y
        y2_try = y3 - l1 * d1y
        if y1_try > y2_try:
            a_span = max(0.0, y1_try - y0)
            c_span = max(0.0, y3 - y2_try)
            if y1_try - y2_try > 0.95 * math.sqrt(a_span * c_span):
                denom = l0 * d0y + l1 * d1y
                if denom > 1e-9:
                    shrink = dy / denom
                    l0 *= shrink
                    l1 *= shrink

    return _ResolvedEdgePlanform(
        active=True,
        x_wing=x_wing,
        y_wall=y0,
        y_root=y3,
        x0=x0,
        x1=x0 + l0 * d0x,
        x2=x3 - l1 * d1x,
        x3=x3,
        y0=y0,
        y1=y0 + l0 * d0y,
        y2=y3 - l1 * d1y,
        y3=y3,
    )


@dataclass(frozen=True, slots=True)
class _ResolvedFairingPlanform:
    """Complete dual-G1 3D-body-aware planform for LE and TE across ``[0 .. y_root]``."""

    y_root: float
    f_start: float
    f_le_wall: float
    f_te_wall: float
    le: _ResolvedEdgePlanform
    te: _ResolvedEdgePlanform
    chord0: float

    def eval_le_te(self, frac: float) -> tuple[float, float]:
        """Return ``(x_le_local, x_te_local)`` in mm relative to ``profiles[0]`` LE."""
        y_abs = max(0.0, min(self.y_root, frac * self.y_root))
        x_le = self.le.eval_x(y_abs)
        x_te = self.te.eval_x(y_abs)
        min_chord = max(0.1 * self.chord0, 5.0)
        if x_te - x_le < min_chord:
            mid = 0.5 * (x_le + x_te)
            x_le = mid - 0.5 * min_chord
            x_te = mid + 0.5 * min_chord
        return x_le, x_te


def _resolve_fairing_planform(
    profiles: list[dict[str, Any]],
    blend: RootBlendParameters,
    comp_mat: Matrix4,
    twist_location: float,
    reach: float,
    inward_world: Vec3,
) -> _ResolvedFairingPlanform:
    """Resolve explicit-span dual-G1 LE/TE curves over ``[y_start .. y_root]``, where
    ``y`` is the distance from where the extension closes, ``reach`` from the root
    along the unit ``inward_world``."""
    chord0 = float(profiles[0].get("chord", 100.0))
    le_slope, te_slope = _wing_root_edge_slopes(profiles, comp_mat, twist_location, inward_world)

    # Explicit inboard blend span: blend runs over [y_start .. y_root]; 0 = all the way in.
    y_start = max(0.0, reach - blend.blend_span) if blend.blend_span > 1e-4 else 0.0
    le_plan = _solve_edge_planform(
        curve=blend.le,
        x_wing=0.0,
        chord0=chord0,
        y_root=reach,
        y_wall=y_start,
        wing_slope_dxdy=le_slope,
        side=-1.0,
    )
    te_plan = _solve_edge_planform(
        curve=blend.te,
        x_wing=chord0,
        chord0=chord0,
        y_root=reach,
        y_wall=y_start,
        wing_slope_dxdy=te_slope,
        side=1.0,
    )

    f_start = max(0.0, min(1.0, y_start / reach))
    return _ResolvedFairingPlanform(
        y_root=reach,
        f_start=f_start,
        f_le_wall=f_start,
        f_te_wall=f_start,
        le=le_plan,
        te=te_plan,
        chord0=chord0,
    )


def _vec_norm(v: tuple[float, float, float]) -> float:
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _vec_normalize(
    v: tuple[float, float, float],
    fallback: tuple[float, float, float],
) -> tuple[float, float, float]:
    n = _vec_norm(v)
    if n <= 1e-12:
        return fallback
    return (v[0] / n, v[1] / n, v[2] / n)


def _mat_transform_vec(mat: Matrix4, v: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        mat[0][0] * v[0] + mat[0][1] * v[1] + mat[0][2] * v[2],
        mat[1][0] * v[0] + mat[1][1] * v[1] + mat[1][2] * v[2],
        mat[2][0] * v[0] + mat[2][1] * v[1] + mat[2][2] * v[2],
    )


def _mat_transpose_vec(mat: Matrix4, v: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        mat[0][0] * v[0] + mat[1][0] * v[1] + mat[2][0] * v[2],
        mat[0][1] * v[0] + mat[1][1] * v[1] + mat[2][1] * v[2],
        mat[0][2] * v[0] + mat[1][2] * v[1] + mat[2][2] * v[2],
    )


def _compute_centerline_delta_local(
    wing_component: Mapping[str, Any],
    profiles: list[dict[str, Any]],
    span_dir: float,
    direction: str,
    wing_world_matrix: Matrix4 | None = None,
) -> tuple[float, float, float] | None:
    """Inward vector in wing-local frame reaching ``Y = 0`` along ``direction``."""
    comp_mat = (
        wing_world_matrix
        if wing_world_matrix is not None
        else transform_matrix(wing_component.get("transform"))
    )
    pos0 = profiles[0].get("position")
    pos0 = pos0 if isinstance(pos0, dict) else {}
    root_p_local = (
        float(pos0.get("x", 0.0)),
        float(pos0.get("y", 0.0)),
        float(pos0.get("z", 0.0)),
    )
    root_p_world = transform_point(comp_mat, root_p_local)
    y_world = root_p_world[1]
    if abs(y_world) <= 1e-4:
        return None

    if direction == "follow_dihedral":
        inward_local = (0.0, -span_dir, 0.0)
        inward_world = _vec_normalize(_mat_transform_vec(comp_mat, inward_local), inward_local)
    else:
        sign_y = 1.0 if y_world >= 0.0 else -1.0
        inward_world = (0.0, -sign_y, 0.0)
        inward_local = _vec_normalize(
            _mat_transpose_vec(comp_mat, inward_world),
            (0.0, -span_dir, 0.0),
        )

    if abs(inward_world[1]) <= 1e-5:
        return None
    dist = -y_world / inward_world[1]
    if dist <= 1e-4:
        return None
    return (inward_local[0] * dist, inward_local[1] * dist, inward_local[2] * dist)


# How far past all inside its body a single surface's root extension reaches.
ROOT_SEAT_DEPTH_MM = 2.0


@dataclass(frozen=True, slots=True)
class RootExtensionReach:
    """How far a root extension reaches inward from the root profile ``profiles[0]``.

    A surface mirrored across XZ closes on that plane, where it meets its mirrored
    half; any other closes inside the body it is attached to, moved along its span
    until its closing section is all inside, so it meets a sloped or curved body
    without a gap. ``delta`` is that move in the surface's frame; ``exposed`` the
    distance along it from the root to the body, the share of the extension
    outside it: all of it without a body.
    """

    delta: Vec3
    exposed: float

    @property
    def length(self) -> float:
        return _vec_norm(self.delta)


def _body_query(
    wing_component: Mapping[str, Any],
    parent_body: Mapping[str, Any] | None,
    comp_mat: Matrix4,
) -> _BodySurfaceQuery | None:
    """``parent_body``, which ``wing_component`` attaches to, placed in the frame
    ``comp_mat`` places the wing in."""
    if parent_body is None:
        return None
    local = transform_matrix(wing_component.get("transform"))
    return _BodySurfaceQuery(parent_body, multiply_matrix(comp_mat, invert_matrix(local)))


def _profile_outline(
    profile: Mapping[str, Any],
    coords: tuple[tuple[float, float], ...],
    twist_location: float,
) -> list[Vec3]:
    """The airfoil ``coords`` of ``profile`` in the surface's frame."""
    chord = float(profile.get("chord", 100.0))
    mat = section_transform(profile, chord=chord, twist_location=twist_location)
    return [transform_point(mat, (x * chord, 0.0, z * chord)) for x, z in coords]


def _closing_depth(
    closing: Callable[[float], list[Vec3]],
    comp_mat: Matrix4,
    inward_local: Vec3,
    body: _BodySurfaceQuery,
) -> float | None:
    """How far along ``inward_local`` the closing section ``closing(depth)`` must move
    for all of it to be inside ``body``; None when none of it ever gets there."""
    inward_world = _vec_normalize(_mat_transform_vec(comp_mat, inward_local), inward_local)
    depth = 0.0
    for _ in range(4):
        hits = [
            hit
            for point in closing(depth)
            if (hit := body.entry_distance(transform_point(comp_mat, point), inward_world))
            is not None
        ]
        if not hits:
            return None
        step = max(hits)
        depth += step
        if step <= 0.05:
            break
    return depth


def root_extension_reach(
    wing_component: Mapping[str, Any],
    profiles: list[dict[str, Any]],
    fairing_geometry: Mapping[str, Any],
    *,
    mirror: bool,
    parent_body: Mapping[str, Any] | None = None,
    wing_world_matrix: Matrix4 | None = None,
    twist_location: float = 0.25,
) -> RootExtensionReach | None:
    """Where the root extension ``fairing_geometry`` of ``wing_component`` closes, one
    of a surface that ``mirror``s across XZ or not (see :class:`RootExtensionReach`);
    None when there is nothing to bridge: a mirrored root already on its plane, a
    single surface attached to no body or with its root already inside it."""
    if len(profiles) < 2:
        return None
    ftype = root_fairing_type(fairing_geometry)
    comp_mat = (
        wing_world_matrix
        if wing_world_matrix is not None
        else transform_matrix(wing_component.get("transform"))
    )
    _values, _y_root, _semi_span, span_dir = profile_span_context(profiles)
    body = _body_query(wing_component, parent_body, comp_mat)
    p0 = profiles[0]
    chord0 = float(p0.get("chord", 100.0))

    if mirror:
        if ftype == "straight":
            direction = carry_through_parameters(fairing_geometry).direction
        elif ftype == "continue_wing":
            direction = "follow_dihedral"
        else:
            direction = "horizontal"
        delta = _compute_centerline_delta_local(
            wing_component, profiles, span_dir, direction, comp_mat
        )
    else:
        if body is None:
            return None
        inward_local: Vec3 = (0.0, -span_dir, 0.0)
        coords = sample_airfoil_points(p0.get("airfoil"))
        coords = coords[:: max(1, len(coords) // 48)]
        root_outline = _profile_outline(p0, coords, twist_location)

        def closing(depth: float) -> list[Vec3]:
            move: Vec3 = (0.0, -span_dir * depth, 0.0)
            if depth <= 0.0 or ftype == "straight":
                return [(p[0], p[1] + move[1], p[2]) for p in root_outline]
            if ftype == "continue_wing":
                return _profile_outline(
                    _extrapolated_root_profile(profiles, move), coords, twist_location
                )
            blend = root_blend_parameters(fairing_geometry)
            inward_world = _vec_normalize(_mat_transform_vec(comp_mat, move), move)
            planform = _resolve_fairing_planform(
                profiles, blend, comp_mat, twist_location, depth, inward_world
            )
            station, z_height_scale, _is_station = _build_paired_blend_stations(
                p0, blend, planform, move, twist_location=twist_location, n_blend=2
            )[0]
            return list(
                _build_section_from_paired_station(
                    station, z_height_scale, coords, twist_location=twist_location
                ).points
            )

        depth = _closing_depth(closing, comp_mat, inward_local, body)
        # And a little deeper, so it joins the body cleanly, as the engine builds it.
        delta = (
            None
            if depth is None or depth <= 1e-4
            else (0.0, -span_dir * (depth + ROOT_SEAT_DEPTH_MM), 0.0)
        )
    if delta is None:
        return None

    length = _vec_norm(delta)
    exposed = length
    if body is not None:
        pos0 = _as_mapping(p0.get("position"))
        root_mid = transform_point(
            comp_mat,
            (
                float(pos0.get("x", 0.0)) + 0.5 * chord0,
                float(pos0.get("y", 0.0)),
                float(pos0.get("z", 0.0)),
            ),
        )
        inward_world = _vec_normalize(_mat_transform_vec(comp_mat, delta), delta)
        hit = body.entry_distance(root_mid, inward_world)
        if hit is not None:
            exposed = min(hit, length)
    return RootExtensionReach(delta, exposed)


def _root_planar_in_xz(wing_component: Mapping[str, Any], root_profile: Mapping[str, Any]) -> bool:
    transform = wing_component.get("transform")
    rot = transform.get("rotation") if isinstance(transform, Mapping) else None
    roll = float(rot.get("roll", 0.0)) if isinstance(rot, Mapping) else 0.0
    yaw = float(rot.get("yaw", 0.0)) if isinstance(rot, Mapping) else 0.0
    prof_rot = root_profile.get("rotation")
    rx = float(prof_rot.get("x", 0.0)) if isinstance(prof_rot, Mapping) else 0.0
    rz = float(prof_rot.get("z", 0.0)) if isinstance(prof_rot, Mapping) else 0.0
    return abs(roll) <= 1e-4 and abs(yaw) <= 1e-4 and abs(rx) <= 1e-4 and abs(rz) <= 1e-4


def _translate_section(section: Section, delta: tuple[float, float, float]) -> Section:
    dx, dy, dz = delta
    return Section(
        tuple((p[0] + dx, p[1] + dy, p[2] + dz) for p in section.points),
        is_station=section.is_station,
    )


def _quintic_fade(u: float) -> float:
    """C2 smoothstep from ``1.0`` at ``u = 0`` to ``0.0`` at ``u = 1``."""
    uc = max(0.0, min(1.0, u))
    om = 1.0 - uc
    return om * om * om * (1.0 + 3.0 * uc + 6.0 * uc * uc)


def _build_paired_blend_stations(
    p0: dict[str, Any],
    blend: RootBlendParameters,
    planform: _ResolvedFairingPlanform,
    inward_delta: tuple[float, float, float],
    *,
    twist_location: float,
    n_blend: int,
) -> list[tuple[dict[str, Any], float, bool]]:
    """Build ordered ``(station_dict, z_height_scale, is_station)`` along paired ``P_le(u) -> P_te(u)``."""
    chord0 = float(p0.get("chord", 100.0))
    min_chord = max(0.1 * chord0, 5.0)
    rot0 = _as_mapping(p0.get("rotation"))
    roll0 = float(rot0.get("x", 0.0))
    y_root = planform.y_root
    sec_mat0 = section_transform(p0, chord=chord0, twist_location=twist_location)
    le0 = transform_point(sec_mat0, (0.0, 0.0, 0.0))
    te0 = transform_point(sec_mat0, (chord0, 0.0, 0.0))
    ux = _vec_normalize((te0[0] - le0[0], te0[1] - le0[1], te0[2] - le0[2]), (1.0, 0.0, 0.0))
    uz = (sec_mat0[0][2], sec_mat0[1][2], sec_mat0[2][2])

    def _pt3(x_rel: float, y_abs: float, z_rel: float) -> tuple[float, float, float]:
        rem = max(0.0, min(1.0, 1.0 - y_abs / y_root)) if y_root > 1e-6 else 0.0
        return (
            le0[0] + x_rel * ux[0] + z_rel * uz[0] + rem * inward_delta[0],
            le0[1] + x_rel * ux[1] + z_rel * uz[1] + rem * inward_delta[1],
            le0[2] + x_rel * ux[2] + z_rel * uz[2] + rem * inward_delta[2],
        )

    def _make_station(
        x_le: float,
        y_le: float,
        z_le: float,
        x_te: float,
        y_te: float,
        z_te: float,
        w_body: float,
        is_station: bool,
    ) -> tuple[dict[str, Any], float, bool, tuple[float, float, float], tuple[float, float, float]]:
        p_le = _pt3(x_le, y_le, z_le)
        p_te = _pt3(x_te, y_te, z_te)
        c_vec = (p_te[0] - p_le[0], p_te[1] - p_le[1], p_te[2] - p_le[2])
        raw_chord = _vec_norm(c_vec)
        if raw_chord < min_chord:
            ex, ey, ez = ux
            mid = (
                0.5 * (p_le[0] + p_te[0]),
                0.5 * (p_le[1] + p_te[1]),
                0.5 * (p_le[2] + p_te[2]),
            )
            half = 0.5 * min_chord
            p_le = (mid[0] - half * ex, mid[1] - half * ey, mid[2] - half * ez)
            p_te = (mid[0] + half * ex, mid[1] + half * ey, mid[2] + half * ez)
            chord = min_chord
        else:
            chord = raw_chord
            ex, ey, ez = c_vec[0] / chord, c_vec[1] / chord, c_vec[2] / chord

        pitch_deg = math.degrees(math.asin(-max(-1.0, min(1.0, ez))))
        yaw_deg = math.degrees(math.atan2(ey, ex))
        x_pivot = twist_location * chord
        px = p_le[0] - x_pivot * (1.0 - ex)
        py = p_le[1] + x_pivot * ey
        pz = p_le[2] + x_pivot * ez
        z_height_scale = chord0 * (1.0 + (blend.thickness_scale - 1.0) * w_body)
        station: dict[str, Any] = {
            "position": {"x": px, "y": py, "z": pz},
            "chord": chord,
            "rotation": {"x": roll0, "y": pitch_deg, "z": yaw_deg},
            "airfoil": p0.get("airfoil"),
            "z_scale": z_height_scale / chord,
        }
        return station, z_height_scale, is_station, p_le, p_te

    raw_items: list[
        tuple[dict[str, Any], float, bool, tuple[float, float, float], tuple[float, float, float]]
    ] = []

    y_start = planform.f_start * y_root
    # 1. Flush centerline closure at Y = 0 when blend starts outboard of Y = 0.
    if y_start > 1e-3:
        x_le_0 = planform.le.eval_x(y_start)
        x_te_0 = planform.te.eval_x(y_start)
        raw_items.append(
            _make_station(
                x_le_0,
                0.0,
                blend.le.z_offset,
                x_te_0,
                0.0,
                blend.te.z_offset,
                1.0,
                True,
            )
        )

    # 2. Un-yawed cosine-clustered blend over [y_start .. y_root] (shared Y for LE & TE).
    for i in range(n_blend + 1):
        t = 0.5 * (1.0 - math.cos(math.pi * i / n_blend))
        y_val = y_start + t * (y_root - y_start)
        w_body = _quintic_fade(t)
        x_le_t = planform.le.eval_x(y_val)
        x_te_t = planform.te.eval_x(y_val)
        raw_items.append(
            _make_station(
                x_le_t,
                y_val,
                blend.le.z_offset * w_body,
                x_te_t,
                y_val,
                blend.te.z_offset * w_body,
                w_body,
                i in (0, n_blend),
            )
        )

    # Deduplicate near-coincident consecutive stations while always preserving start and exact root end.
    out: list[tuple[dict[str, Any], float, bool]] = []
    prev_le: tuple[float, float, float] | None = None
    prev_te: tuple[float, float, float] | None = None
    last_idx = len(raw_items) - 1
    for idx, (station, z_scale, is_st, p_le, p_te) in enumerate(raw_items):
        if prev_le is not None and prev_te is not None and idx < last_idx:
            d_le = math.dist(p_le, prev_le)
            d_te = math.dist(p_te, prev_te)
            if max(d_le, d_te) < 1e-2:
                continue
        out.append((station, z_scale, is_st))
        prev_le = p_le
        prev_te = p_te
    return out


def _build_section_from_paired_station(
    station: dict[str, Any],
    z_height_scale: float,
    coords: tuple[tuple[float, float], ...],
    *,
    twist_location: float,
    is_station: bool = False,
) -> Section:
    chord = float(station["chord"])
    shape_mat: Matrix4 = (
        (chord, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, z_height_scale, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )
    sec_mat = section_transform(station, chord=chord, twist_location=twist_location)
    total = multiply_matrix(sec_mat, shape_mat)
    main_2d, _ = sample_structured_airfoil_round(coords, x_h=1.0, is_flap=False)
    pts = tuple(transform_point(total, (x, 0.0, z)) for x, z in main_2d)
    return Section(pts, is_station=is_station)


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _extrapolated_root_profile(
    profiles: list[dict[str, Any]],
    delta_local: tuple[float, float, float],
) -> dict[str, Any]:
    """Linearly extrapolate the root panel slope ``profiles[0] -> profiles[1]`` inward."""
    p0 = profiles[0]
    p1 = profiles[1]
    pos0 = _as_mapping(p0.get("position"))
    pos1 = _as_mapping(p1.get("position"))
    rot0 = _as_mapping(p0.get("rotation"))
    rot1 = _as_mapping(p1.get("rotation"))

    x0, y0, z0 = float(pos0.get("x", 0.0)), float(pos0.get("y", 0.0)), float(pos0.get("z", 0.0))
    x1, y1, z1 = float(pos1.get("x", 0.0)), float(pos1.get("y", 0.0)), float(pos1.get("z", 0.0))
    c0 = float(p0.get("chord", 100.0))
    c1 = float(p1.get("chord", c0))
    dy01 = y1 - y0
    if abs(dy01) <= 1e-6:
        return {
            "position": {
                "x": x0 + delta_local[0],
                "y": y0 + delta_local[1],
                "z": z0 + delta_local[2],
            },
            "chord": c0,
            "rotation": dict(rot0),
            "airfoil": p0.get("airfoil"),
        }

    s = delta_local[1]
    slope = s / dy01
    rx0, ry0, rz0 = float(rot0.get("x", 0.0)), float(rot0.get("y", 0.0)), float(rot0.get("z", 0.0))
    rx1, ry1, rz1 = float(rot1.get("x", 0.0)), float(rot1.get("y", 0.0)), float(rot1.get("z", 0.0))
    min_chord = max(0.1 * c0, 5.0)
    chord_in = max(c0 + (c1 - c0) * slope, min_chord)
    return {
        "position": {
            "x": x0 + (x1 - x0) * slope,
            "y": y0 + s,
            "z": z0 + (z1 - z0) * slope,
        },
        "chord": chord_in,
        "rotation": {
            "x": rx0 + (rx1 - rx0) * slope,
            "y": ry0 + (ry1 - ry0) * slope,
            "z": rz0 + (rz1 - rz0) * slope,
        },
        "airfoil": p0.get("airfoil"),
    }


def compute_root_transition_stations(
    wing_component: Mapping[str, Any],
    profiles: list[dict[str, Any]],
    fairing_component: Mapping[str, Any],
    *,
    mirror: bool,
    parent_body: Mapping[str, Any] | None = None,
    wing_world_matrix: Matrix4 | None = None,
    twist_location: float = 0.25,
) -> list[dict[str, Any]]:
    """Return ordered wing-local station dicts from where the extension closes to
    ``profiles[0]``: the XZ plane for a surface that ``mirror``s across it, inside
    ``parent_body`` for any other (see :class:`RootExtensionReach`).

    Used by both CAD translation (fusing the inboard transition into the fuselage) and
    aerodynamic modeling. Returns an empty list when there is nothing to bridge.
    """
    if len(profiles) < 2:
        return []
    f_params = fairing_component.get("parameters")
    f_geom = f_params.get("geometry") if isinstance(f_params, Mapping) else None
    if not isinstance(f_geom, Mapping):
        return []
    reach = root_extension_reach(
        wing_component,
        profiles,
        f_geom,
        mirror=mirror,
        parent_body=parent_body,
        wing_world_matrix=wing_world_matrix,
        twist_location=twist_location,
    )
    if reach is None:
        return []

    ftype = root_fairing_type(f_geom)
    p0 = profiles[0]
    pos0 = _as_mapping(p0.get("position"))
    delta = reach.delta

    if ftype == "straight":
        inner = {
            "position": {
                "x": float(pos0.get("x", 0.0)) + delta[0],
                "y": float(pos0.get("y", 0.0)) + delta[1],
                "z": float(pos0.get("z", 0.0)) + delta[2],
            },
            "chord": float(p0.get("chord", 100.0)),
            "rotation": dict(_as_mapping(p0.get("rotation"))),
            "airfoil": p0.get("airfoil"),
        }
        return [inner, dict(p0)]

    if ftype == "continue_wing":
        return [_extrapolated_root_profile(profiles, delta), dict(p0)]

    # Parametric fairing: from where it closes, past the body surface, to the root.
    blend = root_blend_parameters(f_geom)
    comp_mat = (
        wing_world_matrix
        if wing_world_matrix is not None
        else transform_matrix(wing_component.get("transform"))
    )
    inward_world = _vec_normalize(_mat_transform_vec(comp_mat, delta), delta)
    planform = _resolve_fairing_planform(
        profiles, blend, comp_mat, twist_location, reach.length, inward_world
    )
    if planform.y_root * (1.0 - planform.f_start) <= 1e-3:
        return []

    paired = _build_paired_blend_stations(
        p0,
        blend,
        planform,
        delta,
        twist_location=twist_location,
        n_blend=14,
    )
    return [station for station, _z_scale, _is_st in paired]


@dataclass(frozen=True, slots=True)
class PreparedRootFairing:
    """Result of preparing an inboard root transition for a lifting surface.

    ``effective_profiles`` is always the untouched nominal wing ``profiles`` so wing
    geometry, spars, control surfaces, and wing joints stay anchored to ``profiles[0]``.
    """

    inward_loft: LoftGeometry | None
    effective_profiles: list[dict[str, Any]]
    interpolate_station: Callable[
        [float, list[dict[str, Any]]],
        tuple[float, dict[str, Any], tuple[tuple[float, float], ...]],
    ]
    use_linear_interpolation: bool
    blend_end_y: float | None = None


def prepare_root_fairing(
    wing_component: Mapping[str, Any],
    profiles: list[dict[str, Any]],
    fairing_component: Mapping[str, Any],
    *,
    mirror: bool,
    parent_body: Mapping[str, Any] | None = None,
    wing_world_matrix: Matrix4 | None = None,
    twist_location: float = 0.25,
    te_thickness: float = 0.0,
    thickness_scale: float = 1.0,
    camber_scale: float = 1.0,
    base_interpolate_fn: Callable[
        [float, list[dict[str, Any]]],
        tuple[float, dict[str, Any], tuple[tuple[float, float], ...]],
    ],
    apply_shaping_fn: Callable[
        [tuple[tuple[float, float], ...], float, float, float],
        tuple[tuple[float, float], ...],
    ],
    station_section_fn: Callable[..., Section],
) -> PreparedRootFairing:
    """Build the inboard root transition loft without mutating ``profiles[0..N]``; one
    of a wing that ``mirror``s across XZ meets its mirrored half there open."""
    if len(profiles) < 2:
        return PreparedRootFairing(None, profiles, base_interpolate_fn, False)

    wing_id = str(wing_component["id"])
    fairing_id = str(fairing_component["id"])
    f_params = fairing_component.get("parameters")
    f_geom = f_params.get("geometry") if isinstance(f_params, Mapping) else None
    if not isinstance(f_geom, Mapping):
        raise ValueError(f"Root fairing '{fairing_id}' is missing parameters.geometry")

    _values, y_root, _semi_span, _span_dir = profile_span_context(profiles)
    ftype = root_fairing_type(f_geom)
    comp_mat = (
        wing_world_matrix
        if wing_world_matrix is not None
        else transform_matrix(wing_component.get("transform"))
    )
    reach = root_extension_reach(
        wing_component,
        profiles,
        f_geom,
        mirror=mirror,
        parent_body=parent_body,
        wing_world_matrix=comp_mat,
        twist_location=twist_location,
    )
    if reach is None:
        return PreparedRootFairing(None, profiles, base_interpolate_fn, False)
    delta_local = reach.delta

    if ftype == "straight":
        ct = carry_through_parameters(f_geom)
        chord, root_prof, coords = base_interpolate_fn(y_root, profiles)
        coords = apply_shaping_fn(coords, te_thickness, thickness_scale, camber_scale)
        sec_mat = section_transform(root_prof, chord=chord, twist_location=twist_location)
        main_2d, _ = sample_structured_airfoil_round(coords, x_h=1.0, is_flap=False)
        outer_sec = station_section_fn(sec_mat, chord, main_2d, is_station=True)
        inner_sec = _translate_section(outer_sec, delta_local)

        flush_mirror_center = (
            mirror
            and _root_planar_in_xz(wing_component, profiles[0])
            and ct.direction == "horizontal"
        )
        loft = LoftGeometry(
            component_id=f"{wing_id}:{fairing_id}",
            owner_id=fairing_id,
            sections=(inner_sec, outer_sec),
            interpolation="linear",
            station_spacing=10.0,
            closed_ends=not flush_mirror_center,
            feature_wire="ends",
            feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
        )
        return PreparedRootFairing(loft, profiles, base_interpolate_fn, False)

    if ftype == "continue_wing":
        chord, root_prof, coords = base_interpolate_fn(y_root, profiles)
        coords = apply_shaping_fn(coords, te_thickness, thickness_scale, camber_scale)
        main_2d, _ = sample_structured_airfoil_round(coords, x_h=1.0, is_flap=False)
        outer_mat = section_transform(root_prof, chord=chord, twist_location=twist_location)
        outer_sec = station_section_fn(outer_mat, chord, main_2d, is_station=True)

        inner_prof = _extrapolated_root_profile(profiles, delta_local)
        inner_chord = float(inner_prof["chord"])
        inner_mat = section_transform(inner_prof, chord=inner_chord, twist_location=twist_location)
        inner_sec = station_section_fn(inner_mat, inner_chord, main_2d, is_station=True)

        flush_mirror_center = mirror and _root_planar_in_xz(wing_component, profiles[0])
        loft = LoftGeometry(
            component_id=f"{wing_id}:{fairing_id}",
            owner_id=fairing_id,
            sections=(inner_sec, outer_sec),
            interpolation="linear",
            station_spacing=10.0,
            closed_ends=not flush_mirror_center,
            feature_wire="ends",
            feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
        )
        return PreparedRootFairing(loft, profiles, base_interpolate_fn, False)

    # Parametric fairing: from where it closes, past the body surface, to the root.
    blend = root_blend_parameters(f_geom)
    _c0, root_prof, root_coords = base_interpolate_fn(y_root, profiles)
    root_coords_shaped = apply_shaping_fn(root_coords, te_thickness, thickness_scale, camber_scale)

    inward_world = _vec_normalize(_mat_transform_vec(comp_mat, delta_local), delta_local)
    planform = _resolve_fairing_planform(
        profiles, blend, comp_mat, twist_location, reach.length, inward_world
    )
    if planform.y_root * (1.0 - planform.f_start) <= 1e-3:
        return PreparedRootFairing(None, profiles, base_interpolate_fn, False)

    paired = _build_paired_blend_stations(
        root_prof,
        blend,
        planform,
        delta_local,
        twist_location=twist_location,
        n_blend=20,
    )
    in_sections = [
        _build_section_from_paired_station(
            station,
            z_height_scale,
            root_coords_shaped,
            twist_location=twist_location,
            is_station=is_st,
        )
        for station, z_height_scale, is_st in paired
    ]

    flush_mirror_center = mirror and _root_planar_in_xz(wing_component, profiles[0])
    inward_loft = LoftGeometry(
        component_id=f"{wing_id}:{fairing_id}",
        owner_id=fairing_id,
        sections=tuple(in_sections),
        interpolation="linear",
        station_spacing=10.0,
        closed_ends=not flush_mirror_center,
        feature_wire="ends",
        feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
    )
    return PreparedRootFairing(
        inward_loft=inward_loft,
        effective_profiles=profiles,
        interpolate_station=base_interpolate_fn,
        use_linear_interpolation=False,
        blend_end_y=None,
    )


__all__ = [
    "BODY_COMPONENT_TYPES",
    "CARRY_THROUGH_DEFAULTS",
    "CARRY_THROUGH_DIRECTIONS",
    "ROOT_BLEND_DEFAULTS",
    "ROOT_FAIRING_TYPES",
    "CarryThroughParameters",
    "EdgeBlendCurve",
    "PreparedRootFairing",
    "RootBlendParameters",
    "RootExtensionReach",
    "carry_through_parameters",
    "compute_root_transition_stations",
    "is_attached_to_body",
    "new_root_fairing_geometry",
    "prepare_root_fairing",
    "resolve_parent_body",
    "root_blend_parameters",
    "root_extension_reach",
    "root_fairing_type",
]
