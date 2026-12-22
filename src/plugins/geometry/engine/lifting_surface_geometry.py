"""Geometry builder for lifting surfaces and deflected 3D control surfaces."""

from __future__ import annotations

import math
from typing import Any, Literal

from setuav_studio.scene.kept import kept_shape

from .airfoil import apply_airfoil_shaping, sample_airfoil_points
from .data import LoftGeometry, Section
from .lifting_surface_cuts import (
    build_lifting_surface_with_control_surfaces,
    is_original_station,
)
from .lifting_surface_math import (
    STRUCTURED_AIRFOIL_FEATURE_RAILS,
    sample_structured_airfoil_round,
)
from .lifting_surface_root_fairing import prepare_root_fairing
from .lifting_surface_tips import (
    build_raked_tip_loft,
    build_tip_cap_loft,
    build_winglet_loft,
    build_winglet_tip_cap_loft,
    raked_tip_parameters,
    tip_cap_parameters,
    tip_cap_type,
    winglet_parameters,
)
from .transforms import Matrix4, section_transform, transform_point


@kept_shape("id", "type", "attach_to", "transform", "parameters")
def build_lifting_surface_geometry(
    component: dict[str, Any],
    control_surfaces: list[dict[str, Any]] | None = None,
    *,
    root_fairing: dict[str, Any] | None = None,
    tip_cap: dict[str, Any] | None = None,
    parent_body: dict[str, Any] | None = None,
    wing_world_matrix: Matrix4 | None = None,
    symmetric: bool = False,
) -> tuple[LoftGeometry, ...]:
    """Generate loft geometries for a lifting surface and its attached subparts; the
    root extension of a ``symmetric`` one, mirrored across XZ, meets its mirrored
    half there."""
    parameters = component.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    geometry = parameters.get("geometry")
    geometry = geometry if isinstance(geometry, dict) else {}
    profiles = geometry.get("profiles")
    if not isinstance(profiles, list) or len(profiles) < 2:
        return ()

    comp_id = str(component["id"])
    interpolation: Literal["linear", "smooth"] = "smooth" if len(profiles) > 2 else "linear"

    twist_location = float(geometry.get("twist_location", 0.25))

    # Airfoil Shaping parameters
    shaping = geometry.get("airfoil_shaping")
    shaping = shaping if isinstance(shaping, dict) else {}
    te_thickness = float(shaping.get("te_thickness", 0.0))
    thickness_scale = float(shaping.get("thickness_scale", 1.0))
    camber_scale = float(shaping.get("camber_scale", 1.0))

    inward_loft: LoftGeometry | None = None
    active_profiles = profiles
    interpolate_fn = _interpolate_station_props
    active_interp: Literal["linear", "smooth"] = interpolation
    extra_station_spans: tuple[float, ...] = ()

    if isinstance(root_fairing, dict):
        prepared = prepare_root_fairing(
            component,
            profiles,
            root_fairing,
            mirror=symmetric,
            parent_body=parent_body,
            wing_world_matrix=wing_world_matrix,
            twist_location=twist_location,
            te_thickness=te_thickness,
            thickness_scale=thickness_scale,
            camber_scale=camber_scale,
            base_interpolate_fn=_interpolate_station_props,
            apply_shaping_fn=_apply_shaping,
            station_section_fn=_station_section,
        )
        inward_loft = prepared.inward_loft
        active_profiles = prepared.effective_profiles
        interpolate_fn = prepared.interpolate_station
        if prepared.use_linear_interpolation:
            active_interp = "linear"
        if prepared.blend_end_y is not None:
            extra_station_spans = (prepared.blend_end_y,)

    station_span_values = [
        *(float(p.get("position", {}).get("y", 0.0)) for p in profiles),
        *extra_station_spans,
    ]

    if not isinstance(control_surfaces, list) or not control_surfaces:
        sections_list: list[Section] = []
        for value in active_profiles:
            py = float(value.get("position", {}).get("y", 0.0))
            chord, prof_y, coords = interpolate_fn(py, active_profiles)
            if chord <= 0.0:
                continue
            coords = _apply_shaping(coords, te_thickness, thickness_scale, camber_scale)
            matrix = section_transform(prof_y, chord=chord, twist_location=twist_location)
            main_2d, _ = sample_structured_airfoil_round(coords, x_h=1.0, is_flap=False)
            sections_list.append(
                _station_section(
                    matrix,
                    chord,
                    main_2d,
                    is_station=is_original_station(py, station_span_values),
                )
            )
        if len(sections_list) < 2:
            return ()
        lofts_list = [
            LoftGeometry(
                component_id=comp_id,
                owner_id=comp_id,
                sections=tuple(sections_list),
                feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
                interpolation=active_interp,
                station_spacing=15.0,
                closed_ends=True,
            )
        ]
    else:
        lofts_list = list(
            _build_lifting_surface_with_control_surfaces(
                comp_id=comp_id,
                profiles=active_profiles,
                control_surfaces=control_surfaces,
                interpolation=active_interp,
                twist_location=twist_location,
                te_thickness=te_thickness,
                thickness_scale=thickness_scale,
                camber_scale=camber_scale,
                span_reference_profiles=profiles,
                interpolate_station_fn=interpolate_fn,
                hinge_interpolate_fn=_interpolate_station_props,
                extra_station_spans=extra_station_spans,
            )
        )

    if inward_loft is not None:
        lofts_list.insert(0, inward_loft)

    tip_lofts = _build_tip_lofts(
        comp_id=comp_id,
        profiles=profiles,
        tip_cap=tip_cap,
        twist_location=twist_location,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
    )
    lofts_list.extend(tip_lofts)

    return tuple(lofts_list)


def _build_tip_lofts(
    *,
    comp_id: str,
    profiles: list[dict[str, Any]],
    tip_cap: dict[str, Any] | None,
    twist_location: float,
    te_thickness: float,
    thickness_scale: float,
    camber_scale: float,
) -> tuple[LoftGeometry, ...]:
    """Build the loft(s) of the tip cap attached to the wing tip, if there is one."""
    if not isinstance(tip_cap, dict):
        return ()
    cap_params = tip_cap.get("parameters")
    cap_geom = cap_params.get("geometry") if isinstance(cap_params, dict) else None
    if not isinstance(cap_geom, dict):
        raise ValueError(f"Tip cap '{tip_cap.get('id')}' is missing parameters.geometry")
    tip_type = tip_cap_type(cap_geom)
    tip_id = str(tip_cap["id"])
    loft_id = f"{comp_id}:{tip_id}"

    y0 = (
        float(profiles[0].get("position", {}).get("y", 0.0))
        if isinstance(profiles[0].get("position"), dict)
        else 0.0
    )
    y1 = (
        float(profiles[-1].get("position", {}).get("y", 0.0))
        if isinstance(profiles[-1].get("position"), dict)
        else 0.0
    )
    span_dir = 1.0 if y1 >= y0 else -1.0

    p_prev = profiles[-2] if len(profiles) >= 2 else profiles[-1]
    p_tip = profiles[-1]
    prev_pos = p_prev.get("position", {}) if isinstance(p_prev.get("position"), dict) else {}
    tip_pos = p_tip.get("position", {}) if isinstance(p_tip.get("position"), dict) else {}
    dy = float(tip_pos.get("y", 0.0)) - float(prev_pos.get("y", 0.0))
    has_span = abs(dy) > 1e-4
    if has_span:
        dx_le = float(tip_pos.get("x", 0.0)) - float(prev_pos.get("x", 0.0))
        dx_te = (float(tip_pos.get("x", 0.0)) + float(p_tip["chord"])) - (
            float(prev_pos.get("x", 0.0)) + float(p_prev["chord"])
        )
    else:
        dx_le = dx_te = 0.0

    if tip_type == "winglet":
        wl = winglet_parameters(cap_geom)
        in_le = math.degrees(math.atan2(dx_le, abs(dy))) if has_span else 0.0
        in_te = math.degrees(math.atan2(dx_te, abs(dy))) if has_span else 0.0
        wl_loft = build_winglet_loft(
            owner_id=tip_id,
            tip_profile=profiles[-1],
            winglet=wl,
            span_dir=span_dir,
            incoming_le_sweep_deg=in_le,
            incoming_te_sweep_deg=in_te,
            twist_location=twist_location,
            te_thickness=te_thickness,
            thickness_scale=thickness_scale,
            camber_scale=camber_scale,
            loft_id=loft_id,
        )
        if wl_loft is None:
            return ()
        wl_cap = build_winglet_tip_cap_loft(
            owner_id=tip_id,
            tip_profile=profiles[-1],
            winglet=wl,
            span_dir=span_dir,
            incoming_le_sweep_deg=in_le,
            incoming_te_sweep_deg=in_te,
            twist_location=twist_location,
            te_thickness=te_thickness,
            thickness_scale=thickness_scale,
            camber_scale=camber_scale,
            loft_id=f"{loft_id}:cap",
        )
        return (wl_loft, wl_cap) if wl_cap is not None else (wl_loft,)

    le_sweep_slope = dx_le / dy if has_span else 0.0
    te_sweep_slope = dx_te / dy if has_span else 0.0
    if tip_type == "raked":
        raked_loft = build_raked_tip_loft(
            owner_id=tip_id,
            loft_id=loft_id,
            tip_profile=profiles[-1],
            raked=raked_tip_parameters(cap_geom),
            span_dir=span_dir,
            le_sweep_slope=le_sweep_slope,
            te_sweep_slope=te_sweep_slope,
            twist_location=twist_location,
            te_thickness=te_thickness,
            thickness_scale=thickness_scale,
            camber_scale=camber_scale,
        )
        return (raked_loft,) if raked_loft is not None else ()

    cap_loft = build_tip_cap_loft(
        owner_id=tip_id,
        loft_id=loft_id,
        tip_profile=profiles[-1],
        tip_type=tip_type,
        cap=tip_cap_parameters(cap_geom),
        span_dir=span_dir,
        le_sweep_slope=le_sweep_slope,
        te_sweep_slope=te_sweep_slope,
        twist_location=twist_location,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
    )
    return (cap_loft,) if cap_loft is not None else ()


def _apply_shaping(
    coords: tuple[tuple[float, float], ...],
    te_thickness: float,
    thickness_scale: float,
    camber_scale: float,
) -> tuple[tuple[float, float], ...]:
    """Apply airfoil shaping transforms (TE blunting, t/c scale, camber scale)."""
    return apply_airfoil_shaping(
        coords,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
    )


def _station_section(
    matrix: Matrix4,
    chord: float,
    main_2d: tuple[tuple[float, float], ...],
    is_station: bool = True,
) -> Section:
    """The airfoil ``main_2d`` scaled to ``chord`` and placed by its station's ``matrix``,
    which also rolls, twists and yaws it with the station."""
    return Section(
        tuple(transform_point(matrix, (x * chord, 0.0, z * chord)) for x, z in main_2d),
        is_station=is_station,
    )


def _build_profile_section(
    value: object,
    twist_location: float = 0.25,
    te_thickness: float = 0.0,
    thickness_scale: float = 1.0,
    camber_scale: float = 1.0,
) -> Section | None:
    profile = value if isinstance(value, dict) else None
    if profile is None:
        return None
    chord = float(profile["chord"])
    if chord <= 0:
        return None
    coords = sample_airfoil_points(profile.get("airfoil"))
    coords = _apply_shaping(coords, te_thickness, thickness_scale, camber_scale)
    matrix = section_transform(profile, chord=chord, twist_location=twist_location)
    main_2d, _ = sample_structured_airfoil_round(coords, x_h=1.0, is_flap=False)
    return _station_section(matrix, chord, main_2d)


def _build_lifting_surface_with_control_surfaces(
    comp_id: str,
    profiles: list[dict[str, Any]],
    control_surfaces: list[dict[str, Any]],
    interpolation: Literal["linear", "smooth"],
    twist_location: float = 0.25,
    te_thickness: float = 0.0,
    thickness_scale: float = 1.0,
    camber_scale: float = 1.0,
    span_reference_profiles: list[dict[str, Any]] | None = None,
    interpolate_station_fn: Any = None,
    hinge_interpolate_fn: Any = None,
    extra_station_spans: tuple[float, ...] = (),
) -> tuple[LoftGeometry, ...]:
    interp_fn = (
        interpolate_station_fn if interpolate_station_fn is not None else _interpolate_station_props
    )

    def _plain_with_interp(
        cid: str,
        profs: list[dict[str, Any]],
        interp: Literal["linear", "smooth"],
        twist_loc: float,
        te_th: float,
        th_scale: float,
        cb_scale: float,
    ) -> tuple[LoftGeometry, ...]:
        ref_ys = [
            *(
                float(p.get("position", {}).get("y", 0.0))
                for p in (span_reference_profiles if span_reference_profiles is not None else profs)
            ),
            *extra_station_spans,
        ]
        secs: list[Section] = []
        for prof in profs:
            py = float(prof.get("position", {}).get("y", 0.0))
            chord, prof_y, coords = interp_fn(py, profs)
            if chord <= 0.0:
                continue
            coords = _apply_shaping(coords, te_th, th_scale, cb_scale)
            mat = section_transform(prof_y, chord=chord, twist_location=twist_loc)
            main_2d, _ = sample_structured_airfoil_round(coords, x_h=1.0, is_flap=False)
            secs.append(
                _station_section(
                    mat,
                    chord,
                    main_2d,
                    is_station=is_original_station(py, ref_ys),
                )
            )
        return (
            LoftGeometry(
                component_id=cid,
                owner_id=cid,
                sections=tuple(secs),
                feature_rails=STRUCTURED_AIRFOIL_FEATURE_RAILS,
                interpolation=interp,
                station_spacing=15.0,
                closed_ends=True,
            ),
        )

    return build_lifting_surface_with_control_surfaces(
        comp_id=comp_id,
        profiles=profiles,
        control_surfaces=control_surfaces,
        interpolation=interpolation,
        twist_location=twist_location,
        te_thickness=te_thickness,
        thickness_scale=thickness_scale,
        camber_scale=camber_scale,
        plain_surface_builder=_plain_with_interp,
        interpolate_station_fn=interp_fn,
        apply_shaping_fn=_apply_shaping,
        station_section_fn=_station_section,
        span_reference_profiles=span_reference_profiles,
        hinge_interpolate_fn=hinge_interpolate_fn,
        extra_station_spans=extra_station_spans,
    )


def _interpolate_station_props(
    y: float,
    profiles: list[dict[str, Any]],
) -> tuple[float, dict[str, Any], tuple[tuple[float, float], ...]]:
    """Interpolate chord, section dict (for transform), and airfoil coords at span y."""
    sorted_profs = sorted(
        profiles,
        key=lambda p: (
            float(p.get("position", {}).get("y", 0.0))
            if isinstance(p.get("position"), dict)
            else 0.0
        ),
    )
    y_coords = [
        float(p.get("position", {}).get("y", 0.0)) if isinstance(p.get("position"), dict) else 0.0
        for p in sorted_profs
    ]

    if y <= y_coords[0]:
        p = sorted_profs[0]
        chord = float(p["chord"])
        coords = sample_airfoil_points(p.get("airfoil"))
        return chord, p, coords
    if y >= y_coords[-1]:
        p = sorted_profs[-1]
        chord = float(p["chord"])
        coords = sample_airfoil_points(p.get("airfoil"))
        return chord, p, coords

    idx = 0
    while idx < len(y_coords) - 1 and y_coords[idx + 1] < y:
        idx += 1

    p0, p1 = sorted_profs[idx], sorted_profs[idx + 1]
    y0, y1 = y_coords[idx], y_coords[idx + 1]
    t = (y - y0) / max(y1 - y0, 1e-6)

    c0 = float(p0["chord"])
    c1 = float(p1["chord"])
    chord_interp = c0 + (c1 - c0) * t

    pos0 = p0.get("position", {}) if isinstance(p0.get("position"), dict) else {}
    pos1 = p1.get("position", {}) if isinstance(p1.get("position"), dict) else {}
    rot0 = p0.get("rotation", {}) if isinstance(p0.get("rotation"), dict) else {}
    rot1 = p1.get("rotation", {}) if isinstance(p1.get("rotation"), dict) else {}

    pos_interp = {
        "x": float(pos0.get("x", 0.0))
        + (float(pos1.get("x", 0.0)) - float(pos0.get("x", 0.0))) * t,
        "y": y,
        "z": float(pos0.get("z", 0.0))
        + (float(pos1.get("z", 0.0)) - float(pos0.get("z", 0.0))) * t,
    }
    rot_interp = {
        "x": float(rot0.get("x", 0.0))
        + (float(rot1.get("x", 0.0)) - float(rot0.get("x", 0.0))) * t,
        "y": float(rot0.get("y", 0.0))
        + (float(rot1.get("y", 0.0)) - float(rot0.get("y", 0.0))) * t,
        "z": float(rot0.get("z", 0.0))
        + (float(rot1.get("z", 0.0)) - float(rot0.get("z", 0.0))) * t,
    }

    af = p0.get("airfoil") if t < 0.5 else p1.get("airfoil")
    coords = sample_airfoil_points(af)

    prof_interp = {
        "chord": chord_interp,
        "position": pos_interp,
        "rotation": rot_interp,
        "airfoil": af,
    }
    return chord_interp, prof_interp, coords


__all__ = [
    "build_lifting_surface_geometry",
]
