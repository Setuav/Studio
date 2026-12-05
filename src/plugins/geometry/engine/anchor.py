"""Parametric attachment anchor definitions and resolution for Airframe Design components.

Contributes three ``AttachmentAnchorContribution`` types to core's Transform editor:
- ``wing_surface`` on ``org.setuav.core:lifting-surface``
- ``fuselage_tail`` on ``org.setuav.core:fuselage``
- ``boom_station`` on ``org.setuav.core:boom``

Each resolver returns the anchor base point ``(x, y, z)`` in the target component's local
frame. Core adds ``anchor.offset`` (edited in Transform's Offset X/Y/Z row) and writes the
sum into ``component['transform']['position']``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Final

from setuav_studio.api import AttachmentAnchorContribution, ParameterField
from setuav_studio.model.expression import get_expression, set_expression

from .boom_geometry import boom_parameters
from .lifting_surface_cuts import profile_span_context
from .lifting_surface_geometry import _apply_shaping, _interpolate_station_props
from .lifting_surface_math import interp_branch_z, split_airfoil_upper_lower
from .pod_geometry import pod_half_height_z
from .transforms import section_transform, transform_point

_LIFTING_SURFACE_TYPE: Final = "org.setuav.core:lifting-surface"
_FUSELAGE_TYPE: Final = "org.setuav.core:fuselage"
_BOOM_TYPE: Final = "org.setuav.core:boom"
_POD_TYPE: Final = "org.setuav.core:pod"

WING_ANCHOR_SIDES: Final = ("upper", "mid", "lower")
WING_CHORD_REFS: Final = ("leading_edge", "chord_fraction", "trailing_edge")
WING_SPAN_MODES: Final = ("fraction", "length")

_SPAN_MODE_OPTIONS: Final = (
    ("fraction", "Fraction"),
    ("length", "Length"),
)

_CHORD_REF_OPTIONS: Final = (
    ("leading_edge", "Leading Edge"),
    ("chord_fraction", "Chord Fraction"),
    ("trailing_edge", "Trailing Edge"),
)

_WING_SIDE_OPTIONS: Final = (
    ("upper", "Upper"),
    ("mid", "Mid"),
    ("lower", "Lower"),
)

_SPAN_FIT_OPTIONS: Final = (
    ("auto", "Auto"),
    ("manual", "Manual"),
)


def _finite(label: str, value: object, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Anchor {label!r} must be a number, got {value!r}")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"Anchor {label!r} must be finite, got {value!r}")
    return num


def _offset_dict(offset: tuple[float, float, float] | Mapping[str, Any] | None) -> dict[str, float]:
    if offset is None:
        return {"x": 0.0, "y": 0.0, "z": 0.0}
    if isinstance(offset, Mapping):
        return {
            "x": float(offset.get("x", 0.0)),
            "y": float(offset.get("y", 0.0)),
            "z": float(offset.get("z", 0.0)),
        }
    return {"x": float(offset[0]), "y": float(offset[1]), "z": float(offset[2])}


def new_wing_surface_anchor(
    *,
    span_mode: str = "fraction",
    eta: float = 0.35,
    span_position: float | None = None,
    chord_ref: str = "chord_fraction",
    chord_fraction: float = 0.5,
    side: str = "lower",
    offset: tuple[float, float, float] | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a canonical ``wing_surface`` anchor payload."""
    mode = span_mode if span_mode in WING_SPAN_MODES else "fraction"
    ref = chord_ref if chord_ref in WING_CHORD_REFS else "chord_fraction"
    cf = (
        0.0
        if ref == "leading_edge"
        else (1.0 if ref == "trailing_edge" else max(0.0, min(1.0, float(chord_fraction))))
    )
    resolved_side = side if side in WING_ANCHOR_SIDES else "lower"
    payload: dict[str, Any] = {
        "type": "wing_surface",
        "span_mode": mode,
        "eta": max(0.0, min(1.0, float(eta))),
        "chord_ref": ref,
        "chord_fraction": cf,
        "side": resolved_side,
        "offset": _offset_dict(offset),
    }
    if span_position is not None:
        payload["span_position"] = max(0.0, float(span_position))
    return payload


def new_fuselage_tail_anchor(
    *,
    offset: tuple[float, float, float] | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a canonical ``fuselage_tail`` anchor payload."""
    return {
        "type": "fuselage_tail",
        "offset": _offset_dict(offset),
    }


def new_boom_station_anchor(
    *,
    fraction: float = 1.0,
    offset: tuple[float, float, float] | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a canonical ``boom_station`` anchor payload."""
    return {
        "type": "boom_station",
        "fraction": max(0.0, min(1.0, float(fraction))),
        "offset": _offset_dict(offset),
    }


def new_between_booms_anchor(
    *,
    fraction: float = 1.0,
    fit_span: str = "auto",
    overhang: float = 0.0,
    offset: tuple[float, float, float] | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a canonical ``between_booms`` anchor payload (bridges twin booms at y = 0)."""
    return {
        "type": "between_booms",
        "fraction": max(0.0, min(1.0, float(fraction))),
        "fit_span": "auto" if fit_span == "auto" else "manual",
        "overhang": float(overhang),
        "offset": _offset_dict(offset),
    }


def component_half_height_z(component: Mapping[str, Any]) -> float:
    """Return vertical half-height ``r_z`` of ``component`` for skin-tangent wing anchoring."""
    ctype = str(component.get("type") or "")
    params = component.get("parameters")
    geom = params.get("geometry") if isinstance(params, Mapping) else None
    if ctype == _BOOM_TYPE and isinstance(geom, Mapping):
        return boom_parameters(geom).half_height_z
    if ctype == _POD_TYPE and isinstance(geom, Mapping):
        return pod_half_height_z(geom)
    envelope = component.get("envelope")
    size = envelope.get("size_mm") if isinstance(envelope, Mapping) else None
    if isinstance(size, Mapping):
        raw_z = size.get("z")
        if isinstance(raw_z, (int, float)) and not isinstance(raw_z, bool) and raw_z > 0.0:
            return 0.5 * float(raw_z)
    return 0.0


def resolve_wing_surface_base(
    component: Mapping[str, Any],
    wing: Mapping[str, Any],
    anchor: Mapping[str, Any],
) -> tuple[float, float, float] | None:
    """Resolve the base ``(x, y, z)`` point on a wing station in the wing's local frame."""
    params = wing.get("parameters")
    geom = params.get("geometry") if isinstance(params, Mapping) else None
    if not isinstance(geom, Mapping):
        return None
    profiles = geom.get("profiles")
    if not isinstance(profiles, list) or len(profiles) < 2:
        return None

    _ys, y_root, semi_span, span_dir = profile_span_context(profiles)
    span_mode = str(anchor.get("span_mode") or "fraction")
    if span_mode == "length":
        raw_pos = anchor.get("span_position")
        default_pos = max(0.0, min(1.0, _finite("eta", anchor.get("eta"), 0.35))) * semi_span
        span_pos = max(0.0, min(semi_span, _finite("span_position", raw_pos, default_pos)))
        y_station = y_root + span_dir * span_pos
        if isinstance(anchor, dict) and semi_span > 1e-6 and get_expression(anchor, "eta") is None:
            anchor["eta"] = round(span_pos / semi_span, 4)
    else:
        eta = max(0.0, min(1.0, _finite("eta", anchor.get("eta"), 0.35)))
        y_station = y_root + span_dir * eta * semi_span
        if isinstance(anchor, dict) and get_expression(anchor, "span_position") is None:
            anchor["span_position"] = round(eta * semi_span, 2)

    chord_ref = str(anchor.get("chord_ref") or "chord_fraction")
    if chord_ref == "leading_edge":
        chord_frac = 0.0
    elif chord_ref == "trailing_edge":
        chord_frac = 1.0
    else:
        chord_frac = max(
            0.0, min(1.0, _finite("chord_fraction", anchor.get("chord_fraction"), 0.5))
        )

    side = str(anchor.get("side") or "mid")
    if side not in WING_ANCHOR_SIDES:
        side = "mid"

    chord, profile, coords = _interpolate_station_props(y_station, profiles)
    shaping = geom.get("airfoil_shaping")
    shaping = shaping if isinstance(shaping, Mapping) else {}
    coords = _apply_shaping(
        coords,
        te_thickness=float(shaping.get("te_thickness", 0.0)),
        thickness_scale=float(shaping.get("thickness_scale", 1.0)),
        camber_scale=float(shaping.get("camber_scale", 1.0)),
    )
    upper_branch, lower_branch = split_airfoil_upper_lower(coords)
    z_upper_c = interp_branch_z(upper_branch, chord_frac)
    z_lower_c = interp_branch_z(lower_branch, chord_frac)
    z_mid_c = 0.5 * (z_upper_c + z_lower_c)

    twist_location = float(geom.get("twist_location", 0.25))
    mat = section_transform(profile, chord=chord, twist_location=twist_location)
    x_local = chord_frac * chord
    pt_upper = transform_point(mat, (x_local, 0.0, z_upper_c * chord))
    pt_lower = transform_point(mat, (x_local, 0.0, z_lower_c * chord))
    pt_mid = transform_point(mat, (x_local, 0.0, z_mid_c * chord))

    rz = max(0.0, component_half_height_z(component))
    if side == "upper":
        return (round(pt_upper[0], 3), round(pt_upper[1], 3), round(pt_upper[2] + rz, 3))
    if side == "lower":
        return (round(pt_lower[0], 3), round(pt_lower[1], 3), round(pt_lower[2] - rz, 3))
    return (round(pt_mid[0], 3), round(pt_mid[1], 3), round(pt_mid[2], 3))


def resolve_fuselage_tail_base(
    _component: Mapping[str, Any],
    fuselage: Mapping[str, Any],
    _anchor: Mapping[str, Any],
) -> tuple[float, float, float] | None:
    """Resolve the aftmost fuselage cross-section center in the fuselage's local frame."""
    params = fuselage.get("parameters")
    geom = params.get("geometry") if isinstance(params, Mapping) else None
    if not isinstance(geom, Mapping):
        return None
    segments = geom.get("segments")
    if not isinstance(segments, list) or not segments:
        return None

    aft_pos: tuple[float, float, float] | None = None
    for seg in segments:
        if not isinstance(seg, Mapping):
            continue
        sections = seg.get("sections")
        if not isinstance(sections, list):
            continue
        for sec in sections:
            if not isinstance(sec, Mapping):
                continue
            pos = sec.get("position")
            if not isinstance(pos, Mapping):
                continue
            px = float(pos.get("x", 0.0))
            py = float(pos.get("y", 0.0))
            pz = float(pos.get("z", 0.0))
            if aft_pos is None or px > aft_pos[0]:
                aft_pos = (px, py, pz)

    if aft_pos is None:
        return None
    return (round(aft_pos[0], 3), round(aft_pos[1], 3), round(aft_pos[2], 3))


def resolve_boom_station_base(
    _component: Mapping[str, Any],
    boom: Mapping[str, Any],
    anchor: Mapping[str, Any],
) -> tuple[float, float, float] | None:
    """Resolve a point along a boom's axis in the boom's local frame."""
    params = boom.get("parameters")
    geom = params.get("geometry") if isinstance(params, Mapping) else None
    if not isinstance(geom, Mapping):
        return None
    bp = boom_parameters(geom)
    fraction = max(0.0, min(1.0, _finite("fraction", anchor.get("fraction"), 1.0)))
    x_pos = -bp.forward_extension + fraction * bp.length
    return (round(x_pos, 3), 0.0, 0.0)


def _fit_wing_semi_span(wing_geom: dict[str, Any], target_semi_span: float) -> None:
    sections = wing_geom.get("sections")
    if not isinstance(sections, list) or not sections:
        return
    planform = wing_geom.get("planform")
    if isinstance(planform, dict) and get_expression(planform, "span") is not None:
        return
    if any(isinstance(sec, dict) and get_expression(sec, "span") is not None for sec in sections):
        return
    current = sum(float(sec.get("span", 0.0)) for sec in sections if isinstance(sec, dict))
    if current <= 1e-6 or abs(current - target_semi_span) <= 1e-4:
        return
    scale = target_semi_span / current
    for sec in sections:
        if isinstance(sec, dict):
            sec["span"] = round(float(sec.get("span", 0.0)) * scale, 3)
    if isinstance(planform, dict):
        factor = 2.0 if wing_geom.get("mirror") is True else 1.0
        planform["span"] = round(target_semi_span * factor, 3)


def _wing_le_xz_at_y(wing_geom: Mapping[str, Any], target_y: float) -> tuple[float, float]:
    """Return leading-edge ``(x, z)`` of a lifting surface at span distance ``target_y >= 0``."""
    sections = wing_geom.get("sections")
    root = wing_geom.get("root")
    if not isinstance(sections, list) or not sections or not isinstance(root, Mapping):
        return (0.0, 0.0)
    sweep_loc = float(wing_geom.get("sweep_location", 0.25))
    chord = float(root.get("chord", 0.0))
    x = 0.0
    y = 0.0
    z = 0.0
    for sec in sections:
        if not isinstance(sec, Mapping):
            continue
        span = float(sec.get("span", 0.0))
        if span <= 1e-9:
            continue
        tip = sec.get("tip")
        tip_chord = float(tip.get("chord", chord)) if isinstance(tip, Mapping) else chord
        dx = span * math.tan(math.radians(float(sec.get("sweep", 0.0)))) - sweep_loc * (
            tip_chord - chord
        )
        dz = span * math.tan(math.radians(float(sec.get("dihedral", 0.0))))
        if y + span >= target_y - 1e-6:
            frac = max(0.0, min(1.0, (target_y - y) / span))
            return (x + dx * frac, z + dz * frac)
        x += dx
        y += span
        z += dz
        chord = tip_chord
    return (x, z)


def resolve_between_booms_base(
    component: Mapping[str, Any],
    boom: Mapping[str, Any],
    anchor: Mapping[str, Any],
) -> tuple[float, float, float] | None:
    """Resolve centerline bridge position between twin booms, fitting H-tail / inverted V-tail."""
    params = boom.get("parameters")
    geom = params.get("geometry") if isinstance(params, Mapping) else None
    if not isinstance(geom, Mapping):
        return None
    bp = boom_parameters(geom)
    fraction = max(0.0, min(1.0, _finite("fraction", anchor.get("fraction"), 1.0)))
    x_station = -bp.forward_extension + fraction * bp.length

    tf = boom.get("transform")
    pos = tf.get("position") if isinstance(tf, Mapping) else None
    boom_y = float(pos.get("y", 0.0)) if isinstance(pos, Mapping) else 0.0
    half_spacing = abs(boom_y)

    x_comp = 0.0
    z_comp = 0.0
    if component.get("type") == _LIFTING_SURFACE_TYPE:
        c_params = component.get("parameters")
        wing_geom = c_params.get("geometry") if isinstance(c_params, Mapping) else None
        if isinstance(wing_geom, dict):
            fit_span = str(anchor.get("fit_span") or "auto")
            overhang = _finite("overhang", anchor.get("overhang"), 0.0)
            if fit_span == "auto" and half_spacing > 1e-3:
                target_semi = max(10.0, half_spacing + overhang)
                _fit_wing_semi_span(wing_geom, target_semi)
            if half_spacing > 1e-3:
                x_comp, z_comp = _wing_le_xz_at_y(wing_geom, half_spacing)

    return (round(x_station - x_comp, 3), round(-boom_y, 3), round(-z_comp, 3))


def _between_booms_fields(anchor: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    fit_span = str(anchor.get("fit_span") or "auto")
    fields: list[ParameterField] = [
        ParameterField(
            key="fraction",
            label="Boom Fraction",
            default=1.0,
            min_value=0.0,
            max_value=1.0,
            step=0.05,
            decimals=2,
        ),
        ParameterField(
            key="fit_span",
            label="Span Fit",
            field_type=str,
            default="auto",
            options=_SPAN_FIT_OPTIONS,
        ),
    ]
    if fit_span == "auto":
        fields.append(
            ParameterField(
                key="overhang",
                label="Overhang",
                unit="mm",
                quantity="length",
                default=0.0,
                min_value=-5000.0,
                max_value=10000.0,
                step=5.0,
                decimals=1,
            )
        )
    return tuple(fields)


def _wing_surface_fields(anchor: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    span_mode = str(anchor.get("span_mode") or "fraction")
    chord_ref = str(anchor.get("chord_ref") or "chord_fraction")
    fields: list[ParameterField] = [
        ParameterField(
            key="span_mode",
            label="Span Mode",
            field_type=str,
            default="fraction",
            options=_SPAN_MODE_OPTIONS,
        ),
    ]
    if span_mode == "length":
        fields.append(
            ParameterField(
                key="span_position",
                label="Span Position",
                unit="mm",
                quantity="length",
                default=0.0,
                min_value=0.0,
                max_value=50000.0,
                step=10.0,
                decimals=1,
            )
        )
    else:
        fields.append(
            ParameterField(
                key="eta",
                label="Span Fraction",
                default=0.35,
                min_value=0.0,
                max_value=1.0,
                step=0.05,
                decimals=2,
            )
        )
    fields.append(
        ParameterField(
            key="chord_ref",
            label="Chord Anchor",
            field_type=str,
            default="chord_fraction",
            options=_CHORD_REF_OPTIONS,
        )
    )
    if chord_ref == "chord_fraction":
        fields.append(
            ParameterField(
                key="chord_fraction",
                label="Chord Fraction",
                unit="c",
                default=0.5,
                min_value=0.0,
                max_value=1.0,
                step=0.05,
                decimals=2,
            )
        )
    fields.append(
        ParameterField(
            key="side",
            label="Vertical Side",
            field_type=str,
            default="lower",
            options=_WING_SIDE_OPTIONS,
        )
    )
    return tuple(fields)


def _on_wing_surface_field_changed(anchor: dict[str, Any], key: str, value: Any) -> None:
    if key != "chord_ref":
        return
    if value == "leading_edge":
        anchor["chord_fraction"] = 0.0
        set_expression(anchor, "chord_fraction", None)
    elif value == "trailing_edge":
        anchor["chord_fraction"] = 1.0
        set_expression(anchor, "chord_fraction", None)


def airframe_anchor_contributions() -> tuple[AttachmentAnchorContribution, ...]:
    """Return the core ``AttachmentAnchorContribution`` descriptors for Airframe Design."""
    return (
        AttachmentAnchorContribution(
            id="wing_surface",
            name="Wing Surface",
            target_type=_LIFTING_SURFACE_TYPE,
            fields=_wing_surface_fields,
            create_default=new_wing_surface_anchor,
            resolve=resolve_wing_surface_base,
            on_field_changed=_on_wing_surface_field_changed,
        ),
        AttachmentAnchorContribution(
            id="fuselage_tail",
            name="Fuselage Tail",
            target_type=_FUSELAGE_TYPE,
            fields=(),
            create_default=new_fuselage_tail_anchor,
            resolve=resolve_fuselage_tail_base,
        ),
        AttachmentAnchorContribution(
            id="boom_station",
            name="Boom Station",
            target_type=_BOOM_TYPE,
            fields=(
                ParameterField(
                    key="fraction",
                    label="Boom Fraction",
                    default=1.0,
                    min_value=0.0,
                    max_value=1.0,
                    step=0.05,
                    decimals=2,
                ),
            ),
            create_default=new_boom_station_anchor,
            resolve=resolve_boom_station_base,
        ),
        AttachmentAnchorContribution(
            id="between_booms",
            name="Between Booms",
            target_type=_BOOM_TYPE,
            fields=_between_booms_fields,
            create_default=new_between_booms_anchor,
            resolve=resolve_between_booms_base,
        ),
    )


def resolve_symmetry(
    component: dict[str, Any],
    components: Mapping[str, dict[str, Any]],
) -> bool:
    """Sync ``parameters.geometry['mirror']`` from ``symmetry`` (``auto``/``bilateral``/``single``)."""
    params = component.get("parameters")
    geom = params.get("geometry") if isinstance(params, dict) else None
    if not isinstance(geom, dict):
        return False

    sym = geom.get("symmetry")
    if sym == "bilateral":
        mirror = True
    elif sym == "single":
        mirror = False
    elif sym == "auto":
        parent_id = str(component.get("attach_to") or "")
        parent = components.get(parent_id) if parent_id else None
        parent_params = parent.get("parameters") if isinstance(parent, Mapping) else None
        parent_geom = parent_params.get("geometry") if isinstance(parent_params, Mapping) else None
        mirror = bool(isinstance(parent_geom, Mapping) and parent_geom.get("mirror") is True)
    else:
        return bool(geom.get("mirror", False))

    geom["mirror"] = mirror
    return mirror


__all__ = [
    "WING_ANCHOR_SIDES",
    "WING_CHORD_REFS",
    "WING_SPAN_MODES",
    "airframe_anchor_contributions",
    "component_half_height_z",
    "new_between_booms_anchor",
    "new_boom_station_anchor",
    "new_fuselage_tail_anchor",
    "new_wing_surface_anchor",
    "resolve_between_booms_base",
    "resolve_boom_station_base",
    "resolve_fuselage_tail_base",
    "resolve_symmetry",
    "resolve_wing_surface_base",
]
