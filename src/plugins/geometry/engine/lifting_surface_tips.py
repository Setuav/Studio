"""Tip cap and winglet 3D loft generation for lifting surfaces."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from typing import Any, Final

from .airfoil import apply_airfoil_shaping, sample_airfoil_points
from .data import LoftGeometry, Point3D, Section
from .lifting_surface_math import (
    STRUCTURED_AIRFOIL_FEATURE_RAILS,
    interp_branch_z,
    split_airfoil_upper_lower,
)
from .transforms import section_transform, transform_point


@dataclass(frozen=True, slots=True)
class TipCapParameters:
    """Parameters of a round or sharp tip cap, keyed as stored in its geometry."""

    length: float
    offset_x: float


@dataclass(frozen=True, slots=True)
class RakedTipParameters:
    """Parameters of a raked (curved-LE, straight-TE) tip cap."""

    length: float
    tip_chord_ratio: float
    le_curvature: float


WINGLET_TIP_CAP_STYLES: Final = ("none", "round", "sharp")


@dataclass(frozen=True, slots=True)
class WingletParameters:
    """Parameters of a winglet tip cap, keyed as stored in its geometry.

    With ``match_wing_tangent`` the winglet root continues the wing's leading and trailing
    edge sweep, and ``le_sweep_root`` and ``te_sweep_root`` are not used.
    """

    winglet_height: float
    match_wing_tangent: bool
    cant_root: float
    cant_tip: float
    blend_radius: float
    le_sweep_root: float
    le_sweep_tip: float
    le_curvature: float
    te_sweep_root: float
    te_sweep_tip: float
    te_curvature: float
    toe_root: float
    toe_tip: float
    root_chord_scale: float
    tip_chord_scale: float
    tip_thickness_scale: float
    tip_cap: str = "none"
    tip_cap_length: float = 0.0


TIP_CAP_DEFAULTS: Final = TipCapParameters(length=20.0, offset_x=0.0)

RAKED_TIP_DEFAULTS: Final = RakedTipParameters(
    length=30.0,
    tip_chord_ratio=0.15,
    le_curvature=0.75,
)

WINGLET_DEFAULTS: Final = WingletParameters(
    winglet_height=130.0,
    match_wing_tangent=True,
    cant_root=0.0,
    cant_tip=80.0,
    blend_radius=0.0,
    le_sweep_root=20.0,
    le_sweep_tip=48.0,
    le_curvature=0.0,
    te_sweep_root=14.0,
    te_sweep_tip=24.0,
    te_curvature=0.0,
    toe_root=0.0,
    toe_tip=-1.5,
    root_chord_scale=1.0,
    tip_chord_scale=0.45,
    tip_thickness_scale=0.7,
    tip_cap="none",
    tip_cap_length=0.0,
)

TIP_CAP_TYPES: Final = ("round", "sharp", "raked", "winglet")

_TIP_CAP_DEFAULTS: Final[dict[str, TipCapParameters | RakedTipParameters | WingletParameters]] = {
    "round": TIP_CAP_DEFAULTS,
    "sharp": TIP_CAP_DEFAULTS,
    "raked": RAKED_TIP_DEFAULTS,
    "winglet": WINGLET_DEFAULTS,
}

# Optional keys with defaults for backwards compatibility with older saved projects.
_OPTIONAL_KEYS: Final[dict[str, frozenset[str]]] = {
    "winglet": frozenset({"tip_cap", "tip_cap_length"}),
}

# Keys of a tip cap geometry that are not parameters of its type.
_TIP_CAP_KEYS: Final = ("anchor", "type")


def new_tip_cap_geometry(
    tip_type: str = "round", current: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Return a complete ``parameters.geometry`` of a tip cap of ``tip_type``.

    Switching between tip types that share their parameters (round and sharp) keeps the
    values and formulas of ``current``; any other switch writes the new type's defaults.
    """
    defaults = _type_defaults(tip_type)
    result: dict[str, Any] = {"anchor": "wing_tip", "type": tip_type, **asdict(defaults)}
    if (
        isinstance(current, Mapping)
        and current.get("type") in _TIP_CAP_DEFAULTS
        and _type_defaults(current["type"]) is defaults
    ):
        for key in asdict(defaults):
            if key in current:
                result[key] = current[key]
        exprs = current.get("_expressions")
        if isinstance(exprs, Mapping) and exprs:
            result["_expressions"] = {k: v for k, v in exprs.items() if k in asdict(defaults)}
    return result


def tip_cap_type(geometry: Mapping[str, Any]) -> str:
    """Return the validated type of a tip cap geometry.

    The geometry must hold exactly the parameters of its type, each of the right kind.
    """
    if not isinstance(geometry, Mapping):
        raise ValueError(f"Tip cap geometry must be an object, got {geometry!r}")
    anchor = geometry.get("anchor")
    if anchor is not None and anchor != "wing_tip":
        raise ValueError(f"Tip cap anchor must be 'wing_tip', got {anchor!r}")
    if "type" not in geometry:
        raise ValueError("Tip cap is missing 'type'")
    tip_type = geometry["type"]
    defaults = _type_defaults(tip_type)
    expected = set(asdict(defaults))
    required = expected - _OPTIONAL_KEYS.get(tip_type, frozenset())
    present = {
        str(key) for key in geometry if key not in _TIP_CAP_KEYS and not str(key).startswith("_")
    }
    missing = sorted(required - present)
    if missing:
        raise ValueError(f"{tip_type.capitalize()} tip cap is missing {_key_list(missing)}")
    unknown = sorted(present - expected)
    if unknown:
        raise ValueError(f"{tip_type.capitalize()} tip cap has unknown {_key_list(unknown)}")
    for field in fields(defaults):
        if field.name in geometry:
            _check_value_type(tip_type, field.name, geometry[field.name], defaults)
    return tip_type


def tip_cap_parameters(geometry: Mapping[str, Any]) -> TipCapParameters:
    """Return the parameters of a round or sharp tip cap geometry."""
    tip_type = tip_cap_type(geometry)
    if tip_type not in ("round", "sharp"):
        raise ValueError(f"Tip cap {tip_type!r} is not a round or sharp tip cap")
    return TipCapParameters(
        **{field.name: float(geometry[field.name]) for field in fields(TipCapParameters)}
    )


def raked_tip_parameters(geometry: Mapping[str, Any]) -> RakedTipParameters:
    """Return the parameters of a raked tip cap geometry."""
    tip_type = tip_cap_type(geometry)
    if tip_type != "raked":
        raise ValueError(f"Tip cap {tip_type!r} is not a raked tip cap")
    return RakedTipParameters(
        **{field.name: float(geometry[field.name]) for field in fields(RakedTipParameters)}
    )


def winglet_parameters(geometry: Mapping[str, Any]) -> WingletParameters:
    """Return the parameters of a winglet tip cap geometry."""
    tip_type = tip_cap_type(geometry)
    if tip_type != "winglet":
        raise ValueError(f"Tip cap {tip_type!r} is not a winglet")
    values: dict[str, Any] = {}
    for field in fields(WingletParameters):
        if field.name not in geometry:
            values[field.name] = getattr(WINGLET_DEFAULTS, field.name)
            continue
        value = geometry[field.name]
        if isinstance(getattr(WINGLET_DEFAULTS, field.name), bool):
            values[field.name] = value
        elif isinstance(getattr(WINGLET_DEFAULTS, field.name), str):
            values[field.name] = str(value)
        else:
            values[field.name] = float(value)
    return WingletParameters(**values)


def _type_defaults(
    tip_type: object,
) -> TipCapParameters | RakedTipParameters | WingletParameters:
    if not isinstance(tip_type, str) or tip_type not in _TIP_CAP_DEFAULTS:
        raise ValueError(f"Unknown tip cap type {tip_type!r}; expected one of {TIP_CAP_TYPES}")
    return _TIP_CAP_DEFAULTS[tip_type]


def _key_list(keys: list[str]) -> str:
    noun = "key" if len(keys) == 1 else "keys"
    return f"{noun} " + ", ".join(repr(key) for key in keys)


def _check_value_type(
    tip_type: str,
    key: str,
    value: object,
    defaults: TipCapParameters | RakedTipParameters | WingletParameters,
) -> None:
    default_val = getattr(defaults, key)
    if isinstance(default_val, bool):
        if not isinstance(value, bool):
            raise ValueError(
                f"{tip_type.capitalize()} tip cap {key!r} must be true or false, got {value!r}"
            )
    elif isinstance(default_val, str):
        if key == "tip_cap":
            if not isinstance(value, str) or value not in WINGLET_TIP_CAP_STYLES:
                raise ValueError(
                    f"{tip_type.capitalize()} tip cap {key!r} must be one of "
                    f"{WINGLET_TIP_CAP_STYLES}, got {value!r}"
                )
        elif not isinstance(value, str):
            raise ValueError(
                f"{tip_type.capitalize()} tip cap {key!r} must be a string, got {value!r}"
            )
    elif isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{tip_type.capitalize()} tip cap {key!r} must be a number, got {value!r}")


def build_tip_cap_loft(
    owner_id: str,
    loft_id: str,
    tip_profile: dict[str, Any],
    *,
    tip_type: str,
    cap: TipCapParameters,
    span_dir: float,
    le_sweep_slope: float,
    te_sweep_slope: float,
    twist_location: float,
    te_thickness: float = 0.0,
    thickness_scale: float = 1.0,
    camber_scale: float = 1.0,
) -> LoftGeometry | None:
    """Generate a smooth, aerodynamic G1-conformal bullnose or beveled edge cap mesh."""
    if tip_type not in ("round", "sharp") or cap.length <= 0.0:
        return None
    tip_length = cap.length
    offset_x = cap.offset_x

    chord = float(tip_profile["chord"])
    if chord <= 0:
        return None

    coords = sample_airfoil_points(tip_profile.get("airfoil"))
    coords = apply_airfoil_shaping(
        coords,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
    )
    upper_b, lower_b = split_airfoil_upper_lower(coords)
    matrix = section_transform(tip_profile, chord=chord, twist_location=twist_location)

    num_x = 33
    x_stations = [0.5 * (1.0 - math.cos(math.pi * i / (num_x - 1))) for i in range(num_x)]
    max_h = max(
        (interp_branch_z(upper_b, x) - interp_branch_z(lower_b, x)) * 0.5 for x in x_stations
    )
    if max_h < 1e-6:
        return None

    num_theta = 17 if tip_type == "round" else 3
    cap_sections: list[Section] = []

    for k in range(num_theta):
        theta = math.pi * 0.5 - (k / (num_theta - 1)) * math.pi
        cos_t = math.cos(theta)
        sin_t = math.sin(theta)

        pts: list[Point3D] = []
        for x_rel in x_stations:
            z_u = interp_branch_z(upper_b, x_rel)
            z_l = interp_branch_z(lower_b, x_rel)
            z_c = (z_u + z_l) * 0.5
            h = (z_u - z_l) * 0.5
            h_ratio = h / max_h

            delta_y = span_dir * tip_length * h_ratio * cos_t
            sweep_slope = le_sweep_slope + (te_sweep_slope - le_sweep_slope) * x_rel
            delta_x = (offset_x * h_ratio * cos_t) + (delta_y * sweep_slope)
            z_val = z_c + h * sin_t

            p_local = (x_rel * chord + delta_x, delta_y, z_val * chord)
            p_world = transform_point(matrix, p_local)
            pts.append(p_world)

        cap_sections.append(Section(tuple(pts)))

    return LoftGeometry(
        component_id=loft_id,
        owner_id=owner_id,
        feature_wire="chords",
        sections=tuple(cap_sections),
        interpolation="linear",
        station_spacing=10.0,
        closed_ends=False,
    )


def build_raked_tip_loft(
    owner_id: str,
    loft_id: str,
    tip_profile: dict[str, Any],
    *,
    raked: RakedTipParameters,
    span_dir: float,
    le_sweep_slope: float,
    te_sweep_slope: float,
    twist_location: float,
    te_thickness: float = 0.0,
    thickness_scale: float = 1.0,
    camber_scale: float = 1.0,
    n_stations: int = 17,
) -> LoftGeometry | None:
    """Generate a curved-LE, straight-TE raked tip cap matching ``setuav-cad`` identically."""
    tip_length = raked.length
    if tip_length <= 0.0:
        return None
    chord = float(tip_profile["chord"])
    if chord <= 0.0:
        return None

    ratio = max(0.0, min(1.0, raked.tip_chord_ratio))
    curvature = max(0.0, min(1.0, raked.le_curvature))
    handle_k = 0.72 * curvature

    coords = sample_airfoil_points(tip_profile.get("airfoil"))
    coords = apply_airfoil_shaping(
        coords,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
    )
    matrix = section_transform(tip_profile, chord=chord, twist_location=twist_location)

    delta_y_end = span_dir * tip_length
    x_te_end = chord + delta_y_end * te_sweep_slope
    x_q = delta_y_end * le_sweep_slope
    min_chord = max(0.02 * chord, 0.5)
    c_avail = max(x_te_end - x_q, 0.2 * chord)
    c_tip = max(ratio * c_avail, min_chord)
    x_le_end = x_te_end - c_tip

    sections: list[Section] = []
    for i in range(n_stations):
        t = i / (n_stations - 1)
        if handle_k <= 1e-4:
            x_le = t * x_le_end
            s_span = t * tip_length
        else:
            u = 1.0 - t
            p1_x = handle_k * x_q
            p1_s = handle_k * tip_length
            p2_x = x_le_end + handle_k * (x_q - x_le_end)
            p2_s = tip_length
            x_le = 3.0 * (u * u) * t * p1_x + 3.0 * u * (t * t) * p2_x + (t * t * t) * x_le_end
            s_span = 3.0 * (u * u) * t * p1_s + 3.0 * u * (t * t) * p2_s + (t * t * t) * tip_length

        y_local = span_dir * s_span
        x_te = chord + y_local * te_sweep_slope
        local_chord = max(x_te - x_le, min_chord)
        x_le_safe = x_te - local_chord

        pts = tuple(
            transform_point(
                matrix,
                (x_le_safe + ax * local_chord, y_local, az * local_chord),
            )
            for ax, az in coords
        )
        sections.append(Section(pts, is_station=(i in (0, n_stations - 1))))

    return LoftGeometry(
        component_id=loft_id,
        owner_id=owner_id,
        feature_wire="ends",
        sections=tuple(sections),
        interpolation="linear",
        station_spacing=0.0,
        closed_ends=True,
    )


def compute_winglet_projected_dimensions(
    winglet: WingletParameters,
    n_pts: int = 50,
) -> tuple[float, float]:
    """Compute projected vertical height (delta Z) and span extension (delta Y) in mm.

    Returns:
        tuple[float, float]: (delta_z_height_mm, delta_y_span_mm)
    """
    winglet_height = winglet.winglet_height
    if winglet_height <= 0.0:
        return 0.0, 0.0

    u_vals = [0.5 * (1.0 - math.cos(math.pi * i / (n_pts - 1))) for i in range(n_pts)]
    cant_angles_rad = winglet_cant_angles(
        u_vals, winglet.cant_root, winglet.cant_tip, winglet.blend_radius, winglet_height
    )

    delta_y = 0.0
    delta_z = 0.0
    for i in range(1, n_pts):
        du = u_vals[i] - u_vals[i - 1]
        ds = winglet_height * du
        avg_cos = 0.5 * (math.cos(cant_angles_rad[i - 1]) + math.cos(cant_angles_rad[i]))
        avg_sin = 0.5 * (math.sin(cant_angles_rad[i - 1]) + math.sin(cant_angles_rad[i]))
        delta_y += ds * avg_cos
        delta_z += ds * avg_sin

    return delta_z, delta_y


def compute_winglet_aero_stations(
    profiles: list[dict[str, Any]],
    winglet: WingletParameters,
    *,
    twist_location: float = 0.25,
    n_segments: int | None = None,
) -> list[dict[str, Any]]:
    """Return evenly spaced wing-local station dicts along a winglet (excluding the wing tip).

    Follows ``build_winglet_loft``'s exact cant, sweep, blend-radius and toe-out geometry,
    downsampled to ``2..5`` clean panels for aerodynamic solvers.
    """
    winglet_height = winglet.winglet_height
    if winglet_height <= 0.0 or not profiles:
        return []
    tip_profile = profiles[-1]
    tip_chord = float(tip_profile.get("chord", 0.0))
    if tip_chord <= 0.0:
        return []

    pos0 = profiles[0].get("position")
    y0 = float(pos0.get("y", 0.0)) if isinstance(pos0, dict) else 0.0
    tip_pos = tip_profile.get("position")
    tip_pos_d = tip_pos if isinstance(tip_pos, dict) else {}
    y1 = float(tip_pos_d.get("y", 0.0))
    span_dir = 1.0 if y1 >= y0 else -1.0

    p_prev = profiles[-2] if len(profiles) >= 2 else tip_profile
    prev_pos = p_prev.get("position")
    prev_pos_d = prev_pos if isinstance(prev_pos, dict) else {}
    dy = y1 - float(prev_pos_d.get("y", 0.0))
    if abs(dy) > 1e-4:
        dx_le = float(tip_pos_d.get("x", 0.0)) - float(prev_pos_d.get("x", 0.0))
        dx_te = (float(tip_pos_d.get("x", 0.0)) + tip_chord) - (
            float(prev_pos_d.get("x", 0.0)) + float(p_prev.get("chord", tip_chord))
        )
        in_le = math.degrees(math.atan2(dx_le, abs(dy)))
        in_te = math.degrees(math.atan2(dx_te, abs(dy)))
    else:
        in_le = in_te = 0.0

    coords = sample_airfoil_points(tip_profile.get("airfoil"))
    upper_b, lower_b = split_airfoil_upper_lower(coords)
    global_x_upper = [0.5 * (1.0 + math.cos(math.pi * i / 27)) for i in range(28)]
    global_x_lower = [0.5 * (1.0 - math.cos(math.pi * i / 27)) for i in range(28)]
    h_upper = max(interp_branch_z(upper_b, x) for x in global_x_upper) * tip_chord
    h_lower = abs(min(interp_branch_z(lower_b, x) for x in global_x_lower)) * tip_chord
    h_in_total = h_upper if winglet.cant_tip >= 0.0 else h_lower
    min_blend_arc = 1.2 * h_in_total * abs(math.radians(winglet.cant_tip)) * (math.pi * 0.5)
    effective_blend = (
        max(winglet.blend_radius, min_blend_arc) if winglet.blend_radius > 0.0 else 0.0
    )

    n_pts = 24
    u_vals = [0.5 * (1.0 - math.cos(math.pi * i / (n_pts - 1))) for i in range(n_pts)]
    cant_angles_rad = winglet_cant_angles(
        u_vals, winglet.cant_root, winglet.cant_tip, effective_blend, winglet_height
    )

    y_offsets: list[float] = [0.0]
    z_offsets: list[float] = [0.0]
    for i in range(1, n_pts):
        du = u_vals[i] - u_vals[i - 1]
        d_cant = cant_angles_rad[i] - cant_angles_rad[i - 1]
        h_in = h_upper if (cant_angles_rad[i] + cant_angles_rad[i - 1]) >= 0.0 else h_lower
        ds = max(winglet_height * du, 1.15 * h_in * abs(d_cant))
        avg_cos = 0.5 * (math.cos(cant_angles_rad[i - 1]) + math.cos(cant_angles_rad[i]))
        avg_sin = 0.5 * (math.sin(cant_angles_rad[i - 1]) + math.sin(cant_angles_rad[i]))
        y_offsets.append(y_offsets[-1] + ds * avg_cos * span_dir)
        z_offsets.append(z_offsets[-1] + ds * avg_sin)

    le_s_root, le_s_tip, te_s_root, te_s_tip = winglet_sweep_angles(winglet, in_le, in_te)
    m0_le = winglet_height * math.tan(math.radians(le_s_root))
    m1_le = winglet_height * math.tan(math.radians(le_s_tip))
    x_le_tip = 0.5 * (m0_le + m1_le)
    c0 = tip_chord * winglet.root_chord_scale
    c1 = tip_chord * winglet.tip_chord_scale
    k0_te = winglet_height * math.tan(math.radians(te_s_root))
    k1_te = winglet_height * math.tan(math.radians(te_s_tip))
    x_te_tip = x_le_tip + c1
    min_chord = max(0.01 * tip_chord, 2.0)

    dense: list[tuple[float, float, float, float, float]] = []
    for idx, u in enumerate(u_vals):
        if idx == 0:
            dense.append((0.0, 0.0, 0.0, tip_chord, 0.0))
            continue
        h00 = 2.0 * u**3 - 3.0 * u**2 + 1.0
        h10 = u**3 - 2.0 * u**2 + u
        h01 = -2.0 * u**3 + 3.0 * u**2
        h11 = u**3 - u**2
        bow = 16.0 * (u**2) * ((1.0 - u) ** 2)
        x_le_u = x_le_tip * h01 + m0_le * h10 + m1_le * h11 + winglet.le_curvature * bow
        x_te_u = c0 * h00 + x_te_tip * h01 + k0_te * h10 + k1_te * h11 + winglet.te_curvature * bow
        chord_wl = max(x_te_u - x_le_u, max(0.05 * c1, min_chord))
        toe_deg = (
            2.0 * (1.0 - u) * u * winglet.toe_root + (u**2) * winglet.toe_tip
            if abs(winglet.toe_root) > 1e-6
            else winglet.toe_tip * u
        )
        dense.append((x_le_u, y_offsets[idx], z_offsets[idx], chord_wl, toe_deg))

    cum_s: list[float] = [0.0]
    for i in range(1, len(dense)):
        prev = dense[i - 1]
        curr = dense[i]
        cum_s.append(
            cum_s[-1]
            + math.sqrt(
                (curr[0] - prev[0]) ** 2 + (curr[1] - prev[1]) ** 2 + (curr[2] - prev[2]) ** 2
            )
        )
    total_s = cum_s[-1]
    if total_s <= 1e-4:
        return []

    seg_count = (
        max(1, int(n_segments))
        if n_segments is not None
        else max(2, min(5, round(winglet_height / 18.0)))
    )
    matrix = section_transform(tip_profile, chord=tip_chord, twist_location=twist_location)
    p_le_0 = transform_point(matrix, (0.0, 0.0, 0.0))
    tip_x = float(tip_pos_d.get("x", 0.0))
    tip_y = float(tip_pos_d.get("y", 0.0))
    tip_z = float(tip_pos_d.get("z", 0.0))
    tip_rot = tip_profile.get("rotation")
    tip_rot_d = tip_rot if isinstance(tip_rot, dict) else {}
    tip_rx = float(tip_rot_d.get("x", 0.0))
    tip_ry = float(tip_rot_d.get("y", 0.0))
    tip_rz = float(tip_rot_d.get("z", 0.0))

    def _interp_dense(s_target: float) -> tuple[float, float, float, float, float]:
        for i in range(len(dense) - 1):
            s0, s1 = cum_s[i], cum_s[i + 1]
            if s0 - 1e-6 <= s_target <= s1 + 1e-6:
                t = (s_target - s0) / (s1 - s0) if (s1 - s0) > 1e-9 else 0.0
                t = max(0.0, min(1.0, t))
                a, b = dense[i], dense[i + 1]
                return (
                    (1.0 - t) * a[0] + t * b[0],
                    (1.0 - t) * a[1] + t * b[1],
                    (1.0 - t) * a[2] + t * b[2],
                    (1.0 - t) * a[3] + t * b[3],
                    (1.0 - t) * a[4] + t * b[4],
                )
        return dense[-1]

    out: list[dict[str, Any]] = []
    for k in range(1, seg_count + 1):
        s_target = (k / seg_count) * total_s
        x_le_k, ds_y_k, ds_z_k, chord_k, toe_k = _interp_dense(s_target)
        p_le_k = transform_point(matrix, (x_le_k, ds_y_k, ds_z_k))
        out.append(
            {
                "position": {
                    "x": tip_x + (p_le_k[0] - p_le_0[0]),
                    "y": tip_y + (p_le_k[1] - p_le_0[1]),
                    "z": tip_z + (p_le_k[2] - p_le_0[2]),
                },
                "chord": max(chord_k, min_chord),
                "rotation": {
                    "x": tip_rx,
                    "y": tip_ry - toe_k,
                    "z": tip_rz,
                },
                "airfoil": tip_profile.get("airfoil"),
            }
        )
    return out


def build_winglet_loft(
    owner_id: str,
    tip_profile: dict[str, Any],
    winglet: WingletParameters,
    *,
    span_dir: float,
    incoming_le_sweep_deg: float,
    incoming_te_sweep_deg: float,
    twist_location: float,
    te_thickness: float,
    thickness_scale: float,
    camber_scale: float,
    loft_id: str,
    n_stations: int = 24,
) -> LoftGeometry | None:
    """Generate a parametric curved winglet loft with G1 tangency and independent LE/TE curves."""
    winglet_height = winglet.winglet_height
    if winglet_height <= 0.0:
        return None

    tip_chord = float(tip_profile["chord"])
    if tip_chord <= 0.0:
        return None

    matrix = section_transform(tip_profile, chord=tip_chord, twist_location=twist_location)
    coords = sample_airfoil_points(tip_profile.get("airfoil"))
    coords = apply_airfoil_shaping(
        coords,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
    )
    upper_b, lower_b = split_airfoil_upper_lower(coords)

    le_s_root, le_s_tip, te_s_root, te_s_tip = winglet_sweep_angles(
        winglet, incoming_le_sweep_deg, incoming_te_sweep_deg
    )

    le_curv_val = winglet.le_curvature
    te_curv_val = winglet.te_curvature
    t_root = winglet.toe_root
    t_tip = winglet.toe_tip
    root_chord_scale = winglet.root_chord_scale
    tip_chord_scale = winglet.tip_chord_scale
    tip_thickness_scale = winglet.tip_thickness_scale

    n_upper, n_lower, n_wall = 28, 28, 7
    global_x_upper = [0.5 * (1.0 + math.cos(math.pi * i / (n_upper - 1))) for i in range(n_upper)]
    global_x_lower = [0.5 * (1.0 - math.cos(math.pi * i / (n_lower - 1))) for i in range(n_lower)]
    global_z_upper = [interp_branch_z(upper_b, x_rel) for x_rel in global_x_upper]
    global_z_lower = [interp_branch_z(lower_b, x_rel) for x_rel in global_x_lower]
    z_le = interp_branch_z(upper_b, 0.0)
    z_te_u = interp_branch_z(upper_b, 1.0)
    z_te_l = interp_branch_z(lower_b, 1.0)

    h_upper = max(global_z_upper) * tip_chord
    h_lower = abs(min(global_z_lower)) * tip_chord
    h_in_total = h_upper if winglet.cant_tip >= 0.0 else h_lower
    min_blend_arc = 1.2 * h_in_total * abs(math.radians(winglet.cant_tip)) * (math.pi * 0.5)
    effective_blend = (
        max(winglet.blend_radius, min_blend_arc) if winglet.blend_radius > 0.0 else 0.0
    )

    n_pts = max(n_stations, 20)
    u_vals = [0.5 * (1.0 - math.cos(math.pi * i / (n_pts - 1))) for i in range(n_pts)]
    cant_angles_rad = winglet_cant_angles(
        u_vals, winglet.cant_root, winglet.cant_tip, effective_blend, winglet_height
    )

    y_offsets: list[float] = [0.0]
    z_offsets: list[float] = [0.0]

    for i in range(1, n_pts):
        du = u_vals[i] - u_vals[i - 1]
        d_cant = cant_angles_rad[i] - cant_angles_rad[i - 1]
        h_in = h_upper if (cant_angles_rad[i] + cant_angles_rad[i - 1]) >= 0.0 else h_lower
        ds = max(winglet_height * du, 1.15 * h_in * abs(d_cant))
        avg_cos = 0.5 * (math.cos(cant_angles_rad[i - 1]) + math.cos(cant_angles_rad[i]))
        avg_sin = 0.5 * (math.sin(cant_angles_rad[i - 1]) + math.sin(cant_angles_rad[i]))
        y_offsets.append(y_offsets[-1] + ds * avg_cos * span_dir)
        z_offsets.append(z_offsets[-1] + ds * avg_sin)

    m0_le = winglet_height * math.tan(math.radians(le_s_root))
    m1_le = winglet_height * math.tan(math.radians(le_s_tip))
    x_le_tip = 0.5 * (m0_le + m1_le)

    c0 = tip_chord * root_chord_scale
    c1 = tip_chord * tip_chord_scale
    k0_te = winglet_height * math.tan(math.radians(te_s_root))
    k1_te = winglet_height * math.tan(math.radians(te_s_tip))
    x_te_tip = x_le_tip + c1

    sections: list[Section] = []

    for idx, u in enumerate(u_vals):
        if idx == 0:
            x_le_u = 0.0
            chord_wl = tip_chord
            ds_y = 0.0
            ds_z = 0.0
            cant_rad = 0.0
            cos_cant = 1.0
            sin_cant = 0.0
            cos_toe = 1.0
            sin_toe = 0.0
            t_scale = 1.0
            x_pivot = twist_location * tip_chord
        else:
            h00 = 2.0 * u**3 - 3.0 * u**2 + 1.0
            h10 = u**3 - 2.0 * u**2 + u
            h01 = -2.0 * u**3 + 3.0 * u**2
            h11 = u**3 - u**2
            bow = 16.0 * (u**2) * ((1.0 - u) ** 2)

            x_le_u = x_le_tip * h01 + m0_le * h10 + m1_le * h11 + le_curv_val * bow
            x_te_u = c0 * h00 + x_te_tip * h01 + k0_te * h10 + k1_te * h11 + te_curv_val * bow
            chord_wl = max(x_te_u - x_le_u, 0.05 * c1)

            ds_y = y_offsets[idx]
            ds_z = z_offsets[idx]

            cant_rad = cant_angles_rad[idx]
            cos_cant = math.cos(cant_rad)
            sin_cant = math.sin(cant_rad)

            toe_deg = (
                2.0 * (1.0 - u) * u * t_root + (u**2) * t_tip if abs(t_root) > 1e-6 else t_tip * u
            )
            toe_rad = math.radians(toe_deg)
            cos_toe = math.cos(toe_rad)
            sin_toe = math.sin(toe_rad)

            t_scale = 1.0 + (tip_thickness_scale - 1.0) * u
            x_pivot = x_le_u + twist_location * chord_wl

        def _calc_pt(
            x_rel: float,
            z_rel: float,
            *,
            x_le_u: float = x_le_u,
            chord_wl: float = chord_wl,
            t_scale: float = t_scale,
            x_pivot: float = x_pivot,
            cos_toe: float = cos_toe,
            sin_toe: float = sin_toe,
            sin_cant: float = sin_cant,
            cos_cant: float = cos_cant,
            ds_y: float = ds_y,
            ds_z: float = ds_z,
        ) -> Point3D:
            x_local = x_le_u + x_rel * chord_wl
            z_local = z_rel * chord_wl * t_scale
            dx_p = x_local - x_pivot
            x_toe = dx_p * cos_toe - z_local * sin_toe + x_pivot
            z_toe = dx_p * sin_toe + z_local * cos_toe
            dy_sec = -z_toe * sin_cant * span_dir
            dz_sec = z_toe * cos_cant
            p_local = (x_toe, ds_y + dy_sec, ds_z + dz_sec)
            return transform_point(matrix, p_local)

        pts: list[Point3D] = []

        # Upper surface (TE -> LE)
        for x_rel, z_val in zip(global_x_upper, global_z_upper, strict=True):
            pts.append(_calc_pt(x_rel, z_val))

        # LE point
        pts.append(_calc_pt(0.0, z_le))

        # Lower surface (LE -> TE)
        for x_rel, z_val in zip(global_x_lower, global_z_lower, strict=True):
            pts.append(_calc_pt(x_rel, z_val))

        # TE closure (lower TE -> upper TE, closing cleanly back to pts[0])
        for j in range(1, n_wall + 1):
            fj = j / n_wall
            z_wall = z_te_l + fj * (z_te_u - z_te_l)
            pts.append(_calc_pt(1.0, z_wall))

        sections.append(Section(tuple(pts)))

    return LoftGeometry(
        component_id=loft_id,
        owner_id=owner_id,
        feature_wire="ends",
        feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
        sections=tuple(sections),
        interpolation="smooth" if len(sections) > 2 else "linear",
        station_spacing=10.0,
        closed_ends=winglet.tip_cap == "none",
    )


def build_winglet_tip_cap_loft(
    owner_id: str,
    tip_profile: dict[str, Any],
    winglet: WingletParameters,
    *,
    span_dir: float,
    incoming_le_sweep_deg: float,
    incoming_te_sweep_deg: float,
    twist_location: float,
    te_thickness: float,
    thickness_scale: float,
    camber_scale: float,
    loft_id: str,
    n_stations: int = 24,
) -> LoftGeometry | None:
    """Build a G1-conformal bullnose (round) or beveled (sharp) cap on a winglet's outer tip."""
    if winglet.tip_cap not in ("round", "sharp") or winglet.winglet_height <= 0.0:
        return None
    tip_chord = float(tip_profile["chord"])
    if tip_chord <= 0.0:
        return None

    matrix = section_transform(tip_profile, chord=tip_chord, twist_location=twist_location)
    coords = sample_airfoil_points(tip_profile.get("airfoil"))
    coords = apply_airfoil_shaping(
        coords,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
    )
    upper_b, lower_b = split_airfoil_upper_lower(coords)

    le_s_root, le_s_tip, _te_s_root, te_s_tip = winglet_sweep_angles(
        winglet, incoming_le_sweep_deg, incoming_te_sweep_deg
    )
    le_slope_top = math.tan(math.radians(le_s_tip))
    te_slope_top = math.tan(math.radians(te_s_tip))
    c1 = tip_chord * winglet.tip_chord_scale
    if c1 <= 1e-3:
        return None

    num_x = 33
    x_stations = [0.5 * (1.0 - math.cos(math.pi * i / (num_x - 1))) for i in range(num_x)]
    max_h = max(
        (interp_branch_z(upper_b, x) - interp_branch_z(lower_b, x)) * 0.5 for x in x_stations
    )
    if max_h < 1e-6:
        return None

    # Compute the exact outer tip position & cant matching build_winglet_loft.
    global_x_upper = [0.5 * (1.0 + math.cos(math.pi * i / 27)) for i in range(28)]
    global_x_lower = [0.5 * (1.0 - math.cos(math.pi * i / 27)) for i in range(28)]
    h_upper = max(interp_branch_z(upper_b, x) for x in global_x_upper) * tip_chord
    h_lower = abs(min(interp_branch_z(lower_b, x) for x in global_x_lower)) * tip_chord
    h_in_total = h_upper if winglet.cant_tip >= 0.0 else h_lower
    min_blend_arc = 1.2 * h_in_total * abs(math.radians(winglet.cant_tip)) * (math.pi * 0.5)
    effective_blend = (
        max(winglet.blend_radius, min_blend_arc) if winglet.blend_radius > 0.0 else 0.0
    )

    n_pts = max(n_stations, 20)
    u_vals = [0.5 * (1.0 - math.cos(math.pi * i / (n_pts - 1))) for i in range(n_pts)]
    cant_angles_rad = winglet_cant_angles(
        u_vals, winglet.cant_root, winglet.cant_tip, effective_blend, winglet.winglet_height
    )
    base_y = 0.0
    base_z = 0.0
    for i in range(1, n_pts):
        du = u_vals[i] - u_vals[i - 1]
        d_cant = cant_angles_rad[i] - cant_angles_rad[i - 1]
        h_in = h_upper if (cant_angles_rad[i] + cant_angles_rad[i - 1]) >= 0.0 else h_lower
        ds = max(winglet.winglet_height * du, 1.15 * h_in * abs(d_cant))
        avg_cos = 0.5 * (math.cos(cant_angles_rad[i - 1]) + math.cos(cant_angles_rad[i]))
        avg_sin = 0.5 * (math.sin(cant_angles_rad[i - 1]) + math.sin(cant_angles_rad[i]))
        base_y += ds * avg_cos * span_dir
        base_z += ds * avg_sin

    m0_le = winglet.winglet_height * math.tan(math.radians(le_s_root))
    m1_le = winglet.winglet_height * math.tan(math.radians(le_s_tip))
    x_le_tip = 0.5 * (m0_le + m1_le)
    x_pivot = x_le_tip + twist_location * c1

    cant_tip_rad = cant_angles_rad[-1]
    cos_cant = math.cos(cant_tip_rad)
    sin_cant = math.sin(cant_tip_rad)
    toe_tip_rad = math.radians(winglet.toe_tip)
    cos_toe = math.cos(toe_tip_rad)
    sin_toe = math.sin(toe_tip_rad)
    ty = cos_cant * span_dir
    tz = sin_cant
    t_scale = winglet.tip_thickness_scale

    half_thick = max_h * c1 * t_scale
    cap_len = winglet.tip_cap_length if winglet.tip_cap_length > 1e-3 else max(1.0, half_thick)
    if le_slope_top - te_slope_top > 1e-4:
        ds_apex = c1 / (le_slope_top - te_slope_top)
        cap_len = min(cap_len, 0.85 * ds_apex)

    num_theta = 17 if winglet.tip_cap == "round" else 3
    cap_sections: list[Section] = []
    for k in range(num_theta):
        theta = math.pi * 0.5 - (k / (num_theta - 1)) * math.pi
        cos_t = math.cos(theta)
        sin_t = math.sin(theta)
        pts: list[Point3D] = []
        for x_rel in x_stations:
            z_u = interp_branch_z(upper_b, x_rel)
            z_l = interp_branch_z(lower_b, x_rel)
            z_c = 0.5 * (z_u + z_l)
            h = 0.5 * (z_u - z_l)
            h_ratio = h / max_h
            ds_cap = cap_len * h_ratio * cos_t
            sweep_slope = le_slope_top + (te_slope_top - le_slope_top) * x_rel
            x_local = x_le_tip + x_rel * c1 + ds_cap * sweep_slope
            z_local = (z_c + h * sin_t) * c1 * t_scale
            dx_p = x_local - x_pivot
            x_toe = dx_p * cos_toe - z_local * sin_toe + x_pivot
            z_toe = dx_p * sin_toe + z_local * cos_toe
            dy_sec = -z_toe * sin_cant * span_dir
            dz_sec = z_toe * cos_cant
            pts.append(
                transform_point(
                    matrix,
                    (x_toe, base_y + dy_sec + ds_cap * ty, base_z + dz_sec + ds_cap * tz),
                )
            )
        cap_sections.append(Section(tuple(pts)))

    return LoftGeometry(
        component_id=loft_id,
        owner_id=owner_id,
        feature_wire="chords",
        sections=tuple(cap_sections),
        interpolation="linear",
        station_spacing=10.0,
        closed_ends=False,
    )


def winglet_sweep_angles(
    winglet: WingletParameters,
    incoming_leading: float,
    incoming_trailing: float,
) -> tuple[float, float, float, float]:
    """Return the winglet's (LE root, LE tip, TE root, TE tip) sweep angles in degrees.

    A winglet matching the wing tangent continues the incoming wing edge sweeps at its root.
    """
    if winglet.match_wing_tangent:
        leading_root, trailing_root = incoming_leading, incoming_trailing
    else:
        leading_root, trailing_root = winglet.le_sweep_root, winglet.te_sweep_root
    return leading_root, winglet.le_sweep_tip, trailing_root, winglet.te_sweep_tip


def winglet_cant_angles(
    stations: list[float],
    root_angle: float,
    tip_angle: float,
    blend_radius: float,
    height: float,
) -> list[float]:
    blend_end = min(1.0, max(0.01, blend_radius / height)) if blend_radius > 0.0 else 0.0
    angles: list[float] = []
    for i, station in enumerate(stations):
        if i == 0 or station == 0.0:
            angles.append(0.0)
            continue
        if blend_radius <= 0.0:
            t = station
        elif station >= blend_end:
            t = 1.0
        else:
            ratio = station / blend_end
            t = 0.5 * (1.0 - math.cos(math.pi * ratio))
        if abs(root_angle) > 1e-6 and abs(tip_angle) > 1e-6:
            angle = 2.0 * (1.0 - t) * t * root_angle + (t * t) * tip_angle
        else:
            angle = tip_angle * t
        angles.append(math.radians(angle))
    return angles


__all__ = [
    "RAKED_TIP_DEFAULTS",
    "TIP_CAP_DEFAULTS",
    "TIP_CAP_TYPES",
    "WINGLET_DEFAULTS",
    "WINGLET_TIP_CAP_STYLES",
    "RakedTipParameters",
    "TipCapParameters",
    "WingletParameters",
    "build_raked_tip_loft",
    "build_tip_cap_loft",
    "build_winglet_loft",
    "build_winglet_tip_cap_loft",
    "compute_winglet_aero_stations",
    "compute_winglet_projected_dimensions",
    "new_tip_cap_geometry",
    "raked_tip_parameters",
    "tip_cap_parameters",
    "tip_cap_type",
    "winglet_cant_angles",
    "winglet_parameters",
    "winglet_sweep_angles",
]
