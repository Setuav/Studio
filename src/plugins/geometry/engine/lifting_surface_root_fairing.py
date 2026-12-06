"""Parametric wing-body root fairing (root blend & carry-through) loft generation.

Matches ``setuav-geom``'s ``RootJunctionSpec`` model:
- ``blend``: continuous deformation of the wing's inner ``[0 .. blend_span]`` cross-sections
  with independent cubic-Bézier leading-edge (LE) and trailing-edge (TE) extensions,
  quintic smoothstep thickness cuff, and vertical saddle offset. Because the blend is part
  of the wing's own station field, control surfaces (flaps, ailerons) can overlap and cut
  cleanly through the blended region without suppressing or breaking the fairing.
- ``carry_through``: undistorted root-airfoil extension inward to ``Y = 0`` either
  horizontally or along the panel's own dihedral plane (e.g. offset V-tail).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, fields
from typing import Any, Final

from .data import LoftGeometry, Section
from .lifting_surface_cuts import profile_span_context
from .lifting_surface_math import (
    STRUCTURED_AIRFOIL_FEATURE_RAILS,
    sample_structured_airfoil_round,
)
from .transforms import (
    Matrix4,
    multiply_matrix,
    section_transform,
    transform_matrix,
    transform_point,
)

ROOT_FAIRING_TYPES: Final = ("blend", "carry_through")
CARRY_THROUGH_DIRECTIONS: Final = ("horizontal", "follow_dihedral")


@dataclass(frozen=True, slots=True)
class EdgeBlendCurve:
    """Cubic-Bézier planform blend curve for a single wing-root edge (LE or TE)."""

    extension: float
    angle_deg: float
    fullness: float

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
    """Parameters of a parametric wing-root blend / LERX / strake fairing."""

    blend_span: float
    le: EdgeBlendCurve
    te: EdgeBlendCurve
    thickness_scale: float
    z_offset: float


@dataclass(frozen=True, slots=True)
class CarryThroughParameters:
    """Parameters of an inward root carry-through fairing."""

    direction: str


ROOT_BLEND_DEFAULTS: Final = RootBlendParameters(
    blend_span=100.0,
    le=EdgeBlendCurve(extension=0.30, angle_deg=80.0, fullness=0.72),
    te=EdgeBlendCurve(extension=0.16, angle_deg=82.0, fullness=0.70),
    thickness_scale=1.0,
    z_offset=0.0,
)

CARRY_THROUGH_DEFAULTS: Final = CarryThroughParameters(direction="horizontal")


def new_root_fairing_geometry(
    fairing_type: str = "blend",
    current: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a complete ``parameters.geometry`` payload for a ``root-fairing`` component."""
    if fairing_type not in ROOT_FAIRING_TYPES:
        raise ValueError(
            f"Unknown root fairing type {fairing_type!r}; expected one of {ROOT_FAIRING_TYPES}"
        )
    if fairing_type == "carry_through":
        direction = CARRY_THROUGH_DEFAULTS.direction
        if isinstance(current, Mapping) and current.get("direction") in CARRY_THROUGH_DIRECTIONS:
            direction = str(current["direction"])
        return {
            "anchor": "wing_root",
            "type": "carry_through",
            "direction": direction,
        }

    base: dict[str, Any] = {
        "anchor": "wing_root",
        "type": "blend",
        "blend_span": ROOT_BLEND_DEFAULTS.blend_span,
        "le": asdict(ROOT_BLEND_DEFAULTS.le),
        "te": asdict(ROOT_BLEND_DEFAULTS.te),
        "thickness_scale": ROOT_BLEND_DEFAULTS.thickness_scale,
        "z_offset": ROOT_BLEND_DEFAULTS.z_offset,
    }
    if isinstance(current, Mapping) and current.get("type") == "blend":
        for key in ("blend_span", "thickness_scale", "z_offset"):
            if key in current and not isinstance(current[key], bool):
                base[key] = float(current[key])
        for edge_key in ("le", "te"):
            edge = current.get(edge_key)
            if isinstance(edge, Mapping):
                for sub_key in ("extension", "angle_deg", "fullness"):
                    if sub_key in edge and not isinstance(edge[sub_key], bool):
                        base[edge_key][sub_key] = float(edge[sub_key])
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
    expected = {f.name for f in fields(EdgeBlendCurve)}
    present = {str(k) for k in raw if not str(k).startswith("_")}
    missing = sorted(expected - present)
    if missing:
        raise ValueError(f"Root fairing {name!r} is missing {missing}")
    unknown = sorted(present - expected)
    if unknown:
        raise ValueError(f"Root fairing {name!r} has unknown keys {unknown}")
    extension = _check_finite_number(f"{name}.extension", raw["extension"])
    if extension < 0.0:
        raise ValueError(f"Root fairing {name}.extension must be >= 0, got {extension}")
    angle_deg = _check_finite_number(f"{name}.angle_deg", raw["angle_deg"])
    fullness = _check_finite_number(f"{name}.fullness", raw["fullness"])
    return EdgeBlendCurve(extension=extension, angle_deg=angle_deg, fullness=fullness)


def root_fairing_type(geometry: Mapping[str, Any]) -> str:
    """Return the validated root fairing type (``blend`` or ``carry_through``)."""
    if not isinstance(geometry, Mapping):
        raise ValueError(f"Root fairing geometry must be an object, got {geometry!r}")
    anchor = geometry.get("anchor")
    if anchor is not None and anchor != "wing_root":
        raise ValueError(f"Root fairing anchor must be 'wing_root', got {anchor!r}")
    ftype = geometry.get("type")
    if not isinstance(ftype, str) or ftype not in ROOT_FAIRING_TYPES:
        raise ValueError(
            f"Unknown root fairing type {ftype!r}; expected one of {ROOT_FAIRING_TYPES}"
        )
    return ftype


def root_blend_parameters(geometry: Mapping[str, Any]) -> RootBlendParameters:
    """Validate and return ``RootBlendParameters`` from a ``root-fairing`` geometry dict."""
    ftype = root_fairing_type(geometry)
    if ftype != "blend":
        raise ValueError(f"Root fairing type {ftype!r} is not 'blend'")
    expected = {"blend_span", "le", "te", "thickness_scale", "z_offset"}
    present = {
        str(k) for k in geometry if k not in ("type", "anchor") and not str(k).startswith("_")
    }
    missing = sorted(expected - present)
    if missing:
        raise ValueError(f"Blend root fairing is missing {missing}")
    unknown = sorted(present - expected)
    if unknown:
        raise ValueError(f"Blend root fairing has unknown keys {unknown}")

    blend_span = _check_finite_number("blend_span", geometry["blend_span"])
    if blend_span < 0.0:
        raise ValueError(f"Root fairing blend_span must be >= 0, got {blend_span}")
    thickness_scale = _check_finite_number("thickness_scale", geometry["thickness_scale"])
    if thickness_scale <= 0.05:
        raise ValueError(f"Root fairing thickness_scale must be > 0.05, got {thickness_scale}")
    z_offset = _check_finite_number("z_offset", geometry["z_offset"])
    le = _parse_edge_curve("le", geometry["le"])
    te = _parse_edge_curve("te", geometry["te"])
    return RootBlendParameters(
        blend_span=blend_span,
        le=le,
        te=te,
        thickness_scale=thickness_scale,
        z_offset=z_offset,
    )


def carry_through_parameters(geometry: Mapping[str, Any]) -> CarryThroughParameters:
    """Validate and return ``CarryThroughParameters`` from a ``root-fairing`` geometry dict."""
    ftype = root_fairing_type(geometry)
    if ftype != "carry_through":
        raise ValueError(f"Root fairing type {ftype!r} is not 'carry_through'")
    present = {
        str(k) for k in geometry if k not in ("type", "anchor") and not str(k).startswith("_")
    }
    unknown = sorted(present - {"direction"})
    if unknown:
        raise ValueError(f"Carry-through root fairing has unknown keys {unknown}")
    direction = geometry.get("direction", CARRY_THROUGH_DEFAULTS.direction)
    if not isinstance(direction, str) or direction not in CARRY_THROUGH_DIRECTIONS:
        raise ValueError(
            f"Carry-through direction must be one of {CARRY_THROUGH_DIRECTIONS}, got {direction!r}"
        )
    return CarryThroughParameters(direction=direction)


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
) -> tuple[float, float, float] | None:
    """Inward vector in wing-local frame reaching ``Y = 0`` along ``direction``."""
    comp_mat = transform_matrix(wing_component.get("transform"))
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


def _build_inward_blended_section(
    profile: dict[str, Any],
    coords: tuple[tuple[float, float], ...],
    *,
    twist_location: float,
    blend: RootBlendParameters,
    t: float,
    delta_local: tuple[float, float, float],
    is_station: bool = False,
) -> Section:
    chord = float(profile["chord"])
    le_ext = blend.le.eval_extension(t)
    te_ext = blend.te.eval_extension(t)
    om = max(0.0, min(1.0, 1.0 - t))
    w_body = om * om * om * (1.0 + 3.0 * t + 6.0 * t * t)

    x_scale = chord * (1.0 + le_ext + te_ext)
    x_shift = -le_ext * chord
    z_scale = chord * (1.0 + (blend.thickness_scale - 1.0) * w_body)
    z_shift = blend.z_offset * w_body

    shape_mat: Matrix4 = (
        (x_scale, 0.0, 0.0, x_shift),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, z_scale, z_shift),
        (0.0, 0.0, 0.0, 1.0),
    )
    sec_mat = section_transform(profile, chord=chord, twist_location=twist_location)
    total = multiply_matrix(sec_mat, shape_mat)

    main_2d, _ = sample_structured_airfoil_round(coords, x_h=1.0, is_flap=False)
    dx, dy, dz = delta_local
    pts = tuple(
        (p[0] + dx, p[1] + dy, p[2] + dz)
        for p in (transform_point(total, (x, 0.0, z)) for x, z in main_2d)
    )
    return Section(pts, is_station=is_station)


@dataclass(frozen=True, slots=True)
class PreparedRootFairing:
    """Result of applying a root fairing to a lifting surface.

    - ``inward_loft``: optional loft bridging an offset wing root inward to ``Y = 0``
      (for ``carry_through``, or the inward half of a ``blend`` on an offset wing).
    - ``effective_profiles``: profile station list (with cosine-clustered blend stations
      inserted when ``blend`` is active) that feeds directly into the wing + control-surface
      builder so flaps and ailerons can overlap and cut right into the blended region.
    - ``interpolate_station``: station interpolator returning blended chord/position/airfoil
      inside ``[y_root .. y_blend]`` and nominal wing properties outside.
    - ``use_linear_interpolation``: True when dense blend stations are inserted so piecewise
      linear lofting preserves steep concave fillets without cubic spline overshoot.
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
    """Prepare root-fairing continuous wing deformation and any inward centerline bridge."""
    if len(profiles) < 2:
        return PreparedRootFairing(None, profiles, base_interpolate_fn, False)

    wing_id = str(wing_component["id"])
    fairing_id = str(fairing_component["id"])
    f_params = fairing_component.get("parameters")
    f_geom = f_params.get("geometry") if isinstance(f_params, Mapping) else None
    if not isinstance(f_geom, Mapping):
        raise ValueError(f"Root fairing '{fairing_id}' is missing parameters.geometry")

    wing_params = wing_component.get("parameters")
    wing_geom = wing_params.get("geometry") if isinstance(wing_params, Mapping) else {}
    mirror = bool(wing_geom.get("mirror", False)) if isinstance(wing_geom, Mapping) else False

    _values, y_root, semi_span, span_dir = profile_span_context(profiles)
    ftype = root_fairing_type(f_geom)

    if ftype == "carry_through":
        ct = carry_through_parameters(f_geom)
        delta_local = _compute_centerline_delta_local(
            wing_component, profiles, span_dir, ct.direction
        )
        if delta_local is None:
            return PreparedRootFairing(None, profiles, base_interpolate_fn, False)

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
            owner_id=wing_id,
            sections=(inner_sec, outer_sec),
            interpolation="linear",
            station_spacing=10.0,
            closed_ends=not flush_mirror_center,
            feature_wire="ends",
            feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
        )
        return PreparedRootFairing(loft, profiles, base_interpolate_fn, False)

    # Blend mode: continuous deformation over [y_root .. y_root + span_dir * blend_span].
    # Never clamped to control surfaces so flaps/ailerons cut cleanly into the blended wing.
    blend = root_blend_parameters(f_geom)
    span_eps = max(semi_span * 1e-6, 1e-9)
    blend_span = max(0.0, min(blend.blend_span, semi_span))
    if blend_span <= span_eps:
        return PreparedRootFairing(None, profiles, base_interpolate_fn, False)

    inward_delta = _compute_centerline_delta_local(wing_component, profiles, span_dir, "horizontal")
    l_in = _vec_norm(inward_delta) if inward_delta is not None else 0.0
    l_tot = l_in + blend_span
    planar_xz = _root_planar_in_xz(wing_component, profiles[0])
    flush_mirror_center = mirror and planar_xz

    # Optional inward horizontal bridge for offset wings (y > 0) reaching Y = 0 smoothly.
    inward_loft: LoftGeometry | None = None
    if inward_delta is not None and l_in > 1e-9:
        n_in = 8
        _c0, root_prof, root_coords = base_interpolate_fn(y_root, profiles)
        root_coords_shaped = apply_shaping_fn(
            root_coords, te_thickness, thickness_scale, camber_scale
        )
        in_sections: list[Section] = []
        for i in range(n_in + 1):
            frac = i / n_in
            t_in = (l_in * frac) / l_tot
            rem = 1.0 - frac
            shift = (inward_delta[0] * rem, inward_delta[1] * rem, inward_delta[2] * rem)
            in_sections.append(
                _build_inward_blended_section(
                    root_prof,
                    root_coords_shaped,
                    twist_location=twist_location,
                    blend=blend,
                    t=t_in,
                    delta_local=shift,
                    is_station=i in (0, n_in),
                )
            )
        inward_loft = LoftGeometry(
            component_id=f"{wing_id}:{fairing_id}",
            owner_id=wing_id,
            sections=tuple(in_sections),
            interpolation="linear",
            station_spacing=10.0,
            closed_ends=not flush_mirror_center,
            feature_wire="ends",
            feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
        )

    def _blended_interpolate(
        y: float,
        _unused_profiles: list[dict[str, Any]],
    ) -> tuple[float, dict[str, Any], tuple[tuple[float, float], ...]]:
        chord_nom, prof_nom, coords_nom = base_interpolate_fn(y, profiles)
        dist = (y - y_root) * span_dir
        if dist >= blend_span - span_eps:
            return chord_nom, prof_nom, coords_nom

        s = max(0.0, min(blend_span, dist))
        t_phys = max(0.0, min(1.0, (l_in + s) / l_tot))
        le_ext = blend.le.eval_extension(t_phys)
        te_ext = blend.te.eval_extension(t_phys)
        om = max(0.0, min(1.0, 1.0 - t_phys))
        w_body = om * om * om * (1.0 + 3.0 * t_phys + 6.0 * t_phys * t_phys)

        chord_scale = 1.0 + le_ext + te_ext
        blend_chord = chord_nom * chord_scale
        rel_z_scale = (1.0 + (blend.thickness_scale - 1.0) * w_body) / chord_scale

        # Match exact `sec_mat * shape_mat` transform under arbitrary twist/roll/yaw.
        sec_mat = section_transform(prof_nom, chord=chord_nom, twist_location=twist_location)
        le_world = transform_point(sec_mat, (-le_ext * chord_nom, 0.0, blend.z_offset * w_body))
        x_pivot_new = twist_location * blend_chord
        px_new = le_world[0] - x_pivot_new * (1.0 - sec_mat[0][0])
        py_new = le_world[1] + x_pivot_new * sec_mat[1][0]
        pz_new = le_world[2] + x_pivot_new * sec_mat[2][0]

        prof_blended = {
            "chord": blend_chord,
            "position": {"x": px_new, "y": py_new, "z": pz_new},
            "rotation": dict(prof_nom.get("rotation") or {}),
            "airfoil": prof_nom.get("airfoil"),
        }
        coords_blended = tuple((x, z * rel_z_scale) for x, z in coords_nom)
        return blend_chord, prof_blended, coords_blended

    # Build dense cosine-clustered stations across [y_root .. y_blend] merged with wing stations.
    n_blend = 16
    candidate_ys: list[float] = [
        y_root + span_dir * blend_span * 0.5 * (1.0 - math.cos(math.pi * i / n_blend))
        for i in range(n_blend + 1)
    ]
    for prof in profiles:
        candidate_ys.append(float(prof.get("position", {}).get("y", 0.0)))

    candidate_ys.sort(reverse=(span_dir < 0.0))
    dedup_ys: list[float] = []
    for y in candidate_ys:
        if not dedup_ys or abs(y - dedup_ys[-1]) > span_eps * 10.0:
            dedup_ys.append(y)

    effective_profiles: list[dict[str, Any]] = []
    for y in dedup_ys:
        _c, prof_y, _coords = _blended_interpolate(y, profiles)
        effective_profiles.append(prof_y)

    return PreparedRootFairing(
        inward_loft=inward_loft,
        effective_profiles=effective_profiles,
        interpolate_station=_blended_interpolate,
        use_linear_interpolation=True,
        blend_end_y=y_root + span_dir * blend_span,
    )


__all__ = [
    "CARRY_THROUGH_DEFAULTS",
    "CARRY_THROUGH_DIRECTIONS",
    "ROOT_BLEND_DEFAULTS",
    "ROOT_FAIRING_TYPES",
    "CarryThroughParameters",
    "EdgeBlendCurve",
    "PreparedRootFairing",
    "RootBlendParameters",
    "carry_through_parameters",
    "new_root_fairing_geometry",
    "prepare_root_fairing",
    "root_blend_parameters",
    "root_fairing_type",
]
