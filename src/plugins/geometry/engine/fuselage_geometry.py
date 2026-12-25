import functools
import json
import math
from typing import Any

import numpy as np
from numpy.typing import NDArray

from setuav_studio.scene.kept import kept_shape

from .body_loft import BodyRows, loft_body, point_tangent_weight
from .data import LoftGeometry, Section
from .end_fillet import round_ends
from .polygon_profile import new_polygon_profile, sync_polygon_vertices


@kept_shape("id", "parameters")
def build_fuselage_geometry(
    component: dict[str, Any],
    _controls: list[dict[str, Any]] | None = None,
) -> tuple[LoftGeometry, ...]:
    parameters = component.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    geometry = parameters.get("geometry")
    geometry = geometry if isinstance(geometry, dict) else {}
    segments = geometry.get("segments")
    if not isinstance(segments, list) or not segments:
        return ()

    component_id = str(component["id"])
    return tuple(
        LoftGeometry(
            component_id=component_id,
            owner_id=component_id,
            sections=tuple(
                Section(tuple(map(tuple, row)), is_station=index in rows.stations)
                for index, row in enumerate(rows.points.tolist())
            ),
            interpolation="linear",
            station_spacing=10.0 if rows.straight else 0.0,
        )
        for segment in segments
        if isinstance(segment, dict) and (rows := _segment_rows(segment)) is not None
    )


def _segment_rows(segment: dict[str, Any]) -> BodyRows | None:
    """The skin of a segment with its ends rounded; None with fewer than two sections."""
    sections = _profiled_sections(segment)
    if len(sections) < 2:
        return None
    rows = loft_body(sections, _loft_settings(segment))
    front, rear = (_section_fillet_radius(section) for section in (sections[0], sections[-1]))
    return round_ends(rows, front, rear) if front > 0.0 or rear > 0.0 else rows


def _profiled_sections(segment: dict[str, Any]) -> list[dict[str, Any]]:
    sections = segment.get("sections")
    if not isinstance(sections, list):
        return []
    return [
        section
        for section in sections
        if isinstance(section, dict) and isinstance(section.get("profile"), dict)
    ]


def _loft_settings(segment: dict[str, Any]) -> dict[str, Any]:
    loft = segment.get("loft")
    return loft if isinstance(loft, dict) else {}


def sample_fuselage_segment_loft(
    segment: dict[str, Any],
) -> tuple[NDArray[np.float64], tuple[int, ...], bool, bool] | None:
    """The rows of points along a fuselage or pod segment that curves between its sections.

    Returns ``(rows_mm, station_indices, has_front_curve, has_rear_curve)``, or None for a
    segment straight from section to section.
    """
    rows = _segment_rows(segment)
    if rows is None:
        return None
    sections = _profiled_sections(segment)
    loft = _loft_settings(segment)
    smooth = loft.get("method") != "ruled"

    def curves(section: dict[str, Any], condition: str) -> bool:
        domed = smooth and point_tangent_weight(loft.get(condition)) is not None
        return domed or _section_fillet_radius(section) > 0.0

    front_curve = curves(sections[0], "start_condition")
    rear_curve = curves(sections[-1], "end_condition")
    if not (front_curve or rear_curve or (smooth and len(sections) > 2)):
        return None
    return rows.points, rows.stations, front_curve, rear_curve


def _section_fillet_radius(section: dict[str, Any]) -> float:
    raw = section.get("fillet_radius")
    if raw is None:
        return 0.0
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 0.0
    return val if math.isfinite(val) and val > 0.0 else 0.0


FUSELAGE_PROFILE_TYPES: tuple[str, ...] = (
    "point",
    "circle",
    "ellipse",
    "super_ellipse",
    "rectangle",
    "trapezoid",
    "triangle",
    "polygon",
)

DEFAULT_PROFILES: dict[str, dict[str, Any]] = {
    "point": {"type": "point"},
    "circle": {"type": "circle", "diameter": 100.0},
    "ellipse": {"type": "ellipse", "width": 100.0, "height": 100.0},
    "super_ellipse": {
        "type": "super_ellipse",
        "width": 100.0,
        "height": 100.0,
        "n": 2.0,
    },
    "rectangle": {
        "type": "rectangle",
        "width": 100.0,
        "height": 100.0,
        "corner_radius": 0.0,
    },
    "trapezoid": {
        "type": "trapezoid",
        "top_width": 80.0,
        "bottom_width": 100.0,
        "height": 100.0,
        "corner_radius": 0.0,
    },
    "triangle": {
        "type": "triangle",
        "base_width": 100.0,
        "height": 100.0,
        "orientation": "up",
        "corner_radius": 0.0,
    },
    "polygon": new_polygon_profile(),
}


def get_default_profile(profile_type: str) -> dict[str, Any]:
    """Return a deepcopy of the default profile configuration dictionary."""
    template = DEFAULT_PROFILES.get(profile_type, DEFAULT_PROFILES["circle"])
    return {
        key: [v.copy() if isinstance(v, dict) else v for v in val] if isinstance(val, list) else val
        for key, val in template.items()
    }


def create_default_section(x: float = 0.0, profile_type: str = "circle") -> dict[str, Any]:
    """Create a standard default fuselage cross-section data structure."""
    return {
        "position": {"x": x, "y": 0.0, "z": 0.0},
        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
        "profile": get_default_profile(profile_type),
    }


def create_default_segment(
    tag: str = "main",
    x_start: float = 0.0,
    x_end: float = 500.0,
) -> dict[str, Any]:
    """Create a standard fuselage segment with start and end sections."""
    return {
        "tag": tag,
        "loft": {"method": "smooth"},
        "sections": [
            create_default_section(x_start),
            create_default_section(x_end),
        ],
    }


def format_profile_size(profile: dict[str, Any]) -> str:
    """Format human-readable profile dimensions."""
    profile_type = profile.get("type")
    if profile_type == "point":
        return "Point"
    if profile_type == "circle":
        return f"D {profile.get('diameter', 0)}"
    if profile_type in {"ellipse", "rectangle"}:
        return f"{profile.get('width', 0)} × {profile.get('height', 0)}"
    if profile_type == "super_ellipse":
        n = profile.get("n", 2.0)
        top_n = profile.get("top_n")
        bot_n = profile.get("bottom_n")
        exp = (
            f"n={top_n if top_n is not None else n}/{bot_n if bot_n is not None else n}"
            if (top_n is not None or bot_n is not None)
            else f"n={n}"
        )
        return f"{profile.get('width', 0)} × {profile.get('height', 0)} ({exp})"
    if profile_type == "trapezoid":
        return f"{profile.get('top_width', 0)} / {profile.get('bottom_width', 0)}"
    if profile_type == "triangle":
        return f"{profile.get('base_width', 0)} × {profile.get('height', 0)}"
    if profile_type == "polygon":
        return f"{len(profile.get('vertices') or [])} vertices"
    return ""


def compute_section_metrics(points: tuple[tuple[float, float], ...]) -> dict[str, float]:
    """Compute geometric and engineering metrics from a 2D closed polygon outline."""
    if len(points) < 3:
        return {
            "area": 0.0,
            "perimeter": 0.0,
            "width": 0.0,
            "height": 0.0,
            "y_cg": 0.0,
            "z_cg": 0.0,
            "aspect_ratio": 0.0,
            "hydraulic_diam": 0.0,
        }

    n = len(points)
    area2 = 0.0
    perimeter = 0.0
    y_sum = 0.0
    z_sum = 0.0

    ys = [p[0] for p in points]
    zs = [p[1] for p in points]

    for i in range(n):
        y0, z0 = points[i]
        y1, z1 = points[(i + 1) % n]
        cross = y0 * z1 - y1 * z0
        area2 += cross
        perimeter += math.hypot(y1 - y0, z1 - z0)
        y_sum += (y0 + y1) * cross
        z_sum += (z0 + z1) * cross

    area = abs(area2) * 0.5
    if abs(area2) > 1e-9:
        y_cg = y_sum / (3.0 * area2)
        z_cg = z_sum / (3.0 * area2)
    else:
        y_cg = sum(ys) / n
        z_cg = sum(zs) / n

    width = max(ys) - min(ys)
    height = max(zs) - min(zs)
    aspect_ratio = width / max(height, 1e-6)
    dh = (4.0 * area / perimeter) if perimeter > 1e-9 else 0.0

    return {
        "area": area,
        "perimeter": perimeter,
        "width": width,
        "height": height,
        "y_cg": y_cg,
        "z_cg": z_cg,
        "aspect_ratio": aspect_ratio,
        "hydraulic_diam": dh,
    }


def fuselage_extents(component: dict[str, Any]) -> tuple[float, float, float, float]:
    """Return ``(length_mm, width_mm, height_mm, min_x_mm)`` across all fuselage segments."""
    lofts = build_fuselage_geometry(component)
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for loft in lofts:
        for section in loft.sections:
            for x, y, z in section.points:
                xs.append(x)
                ys.append(y)
                zs.append(z)
    if xs:
        min_x = min(xs)
        return (max(xs) - min_x, max(ys) - min(ys), max(zs) - min(zs), min_x)
    return (0.0, 0.0, 0.0, 0.0)


def fuselage_size(component: dict[str, Any]) -> tuple[float, float, float]:
    """The fuselage's length, width and height: those of its loft, as
    ``fuselage_extents`` measures them; kept for a geometry measured before."""
    parameters = component.get("parameters")
    geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
    return _loft_size(json.dumps(geometry if isinstance(geometry, dict) else {}, sort_keys=True))


@functools.lru_cache(maxsize=64)
def _loft_size(geometry: str) -> tuple[float, float, float]:
    length, width, height, _min_x = fuselage_extents(
        {"id": "fuselage", "parameters": {"geometry": json.loads(geometry)}}
    )
    return length, width, height


def _format_scale_factor(factor: float) -> str:
    return f"{factor:.12g}"


def _scale_numeric_field(
    node: dict[str, Any],
    key: str,
    factor: float,
    *,
    offset: float = 0.0,
    min_value: float | None = None,
    max_value: float | None = None,
) -> float:
    from setuav_studio.model.expression import (
        ExpressionEvaluator,
        get_expression,
        set_expression,
    )

    old_val = float(node.get(key) or 0.0)
    scaled = offset + (old_val - offset) * factor
    if min_value is not None:
        scaled = max(min_value, scaled)
    if max_value is not None:
        scaled = min(max_value, scaled)
    rounded = round(scaled, 4)
    node[key] = rounded

    expr = get_expression(node, key)
    if expr is not None and abs(factor - 1.0) > 1e-9:
        inner = ExpressionEvaluator.strip_prefix(expr)
        f_str = _format_scale_factor(factor)
        if abs(offset) > 1e-9:
            o_str = _format_scale_factor(offset)
            set_expression(node, key, f"={o_str} + (({inner}) - {o_str}) * {f_str}")
        else:
            set_expression(node, key, f"=({inner}) * {f_str}")
    return rounded


def _scale_profile(
    profile: dict[str, Any],
    scale_y: float,
    scale_z: float,
    scale_radius: float,
) -> None:
    from setuav_studio.model.expression import (
        ExpressionEvaluator,
        get_expression,
        set_expression,
    )

    ptype = profile.get("type")
    if ptype == "circle":
        if abs(scale_y - scale_z) <= 1e-9:
            _scale_numeric_field(profile, "diameter", scale_y, min_value=1e-3)
            return
        old_d = float(profile.get("diameter") or 0.0)
        old_expr = get_expression(profile, "diameter")
        profile["type"] = "ellipse"
        profile.pop("diameter", None)
        set_expression(profile, "diameter", None)
        profile["width"] = round(max(1e-3, old_d * scale_y), 4)
        profile["height"] = round(max(1e-3, old_d * scale_z), 4)
        if old_expr is not None:
            inner = ExpressionEvaluator.strip_prefix(old_expr)
            for key, factor in (("width", scale_y), ("height", scale_z)):
                expr = (
                    f"=({inner}) * {_format_scale_factor(factor)}"
                    if abs(factor - 1.0) > 1e-9
                    else f"={inner}"
                )
                set_expression(profile, key, expr)
    elif ptype in ("ellipse", "super_ellipse"):
        _scale_numeric_field(profile, "width", scale_y, min_value=1e-3)
        _scale_numeric_field(profile, "height", scale_z, min_value=1e-3)
    elif ptype == "point":
        return
    elif ptype == "rectangle":
        new_w = _scale_numeric_field(profile, "width", scale_y, min_value=1e-3)
        new_h = _scale_numeric_field(profile, "height", scale_z, min_value=1e-3)
        _scale_numeric_field(
            profile,
            "corner_radius",
            scale_radius,
            min_value=0.0,
            max_value=0.5 * min(new_w, new_h),
        )
    elif ptype == "trapezoid":
        new_top = _scale_numeric_field(profile, "top_width", scale_y, min_value=1e-3)
        new_bot = _scale_numeric_field(profile, "bottom_width", scale_y, min_value=1e-3)
        new_h = _scale_numeric_field(profile, "height", scale_z, min_value=1e-3)
        _scale_numeric_field(
            profile,
            "corner_radius",
            scale_radius,
            min_value=0.0,
            max_value=0.5 * min(max(new_top, new_bot), new_h),
        )
    elif ptype == "triangle":
        new_base = _scale_numeric_field(profile, "base_width", scale_y, min_value=1e-3)
        new_h = _scale_numeric_field(profile, "height", scale_z, min_value=1e-3)
        _scale_numeric_field(
            profile,
            "corner_radius",
            scale_radius,
            min_value=0.0,
            max_value=0.5 * min(new_base, new_h),
        )
    elif ptype == "polygon":
        new_w = _scale_numeric_field(profile, "width", scale_y, min_value=1e-3)
        new_h = _scale_numeric_field(profile, "height", scale_z, min_value=1e-3)
        _scale_numeric_field(
            profile,
            "corner_radius",
            scale_radius,
            min_value=0.0,
            max_value=0.5 * min(new_w, new_h),
        )
        sync_polygon_vertices(profile)


def scale_fuselage_geometry(
    component: dict[str, Any],
    *,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    scale_z: float = 1.0,
    scale_radius: float | None = None,
    anchor_x: float | None = None,
) -> bool:
    """Scale all segments, sections, positions, profiles, and radii of a fuselage in place.

    Circles scaled non-uniformly (``scale_y != scale_z``) are converted to ellipses so
    the requested width and height scaling is preserved exactly. An end fillet, which
    rounds the end along the length and across the section, scales by the cube root
    of the three factors, so that scaling along each axis in turn scales it as much
    as scaling them together. Existing expressions on scaled fields are wrapped with
    the scale factor.
    """
    eff_radius = min(scale_y, scale_z) if scale_radius is None else scale_radius
    for label, factor in (("scale_x", scale_x), ("scale_y", scale_y), ("scale_z", scale_z)):
        if not math.isfinite(factor) or factor <= 0.0:
            raise ValueError(f"{label} must be a positive finite number, got {factor!r}")
    if not math.isfinite(eff_radius) or eff_radius < 0.0:
        raise ValueError(f"scale_radius must be a non-negative finite number, got {eff_radius!r}")

    if all(abs(f - 1.0) <= 1e-9 for f in (scale_x, scale_y, scale_z, eff_radius)):
        return False

    parameters = component.get("parameters")
    geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
    segments = geometry.get("segments") if isinstance(geometry, dict) else None
    if not isinstance(segments, list) or not segments:
        return False

    all_sections = [
        section
        for segment in segments
        if isinstance(segment, dict) and isinstance(sections := segment.get("sections"), list)
        for section in sections
        if isinstance(section, dict)
    ]
    if not all_sections:
        return False

    fillet_scale = (scale_x * scale_y * scale_z) ** (1.0 / 3.0)
    if anchor_x is None:
        xs = [
            float(pos.get("x") or 0.0)
            for section in all_sections
            if isinstance(pos := section.get("position"), dict)
        ]
        anchor_x = min(xs) if xs else 0.0

    for section in all_sections:
        pos = section.get("position")
        if isinstance(pos, dict):
            _scale_numeric_field(pos, "x", scale_x, offset=anchor_x)
            _scale_numeric_field(pos, "y", scale_y)
            _scale_numeric_field(pos, "z", scale_z)

        profile = section.get("profile")
        if isinstance(profile, dict):
            _scale_profile(profile, scale_y, scale_z, eff_radius)

        if "fillet_radius" in section:
            _scale_numeric_field(section, "fillet_radius", fillet_scale)

    return True
