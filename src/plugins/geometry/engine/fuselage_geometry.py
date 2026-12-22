import functools
import itertools
import json
import math
from typing import Any

import numpy as np
from numpy.typing import NDArray

from setuav_studio.scene.kept import kept_shape

from .data import LoftGeometry, Section
from .end_fillet import apply_rolling_end_fillets, sample_segment_rings
from .polygon_profile import new_polygon_profile, sync_polygon_vertices
from .transforms import number_field, section_transform, transform_point

SECTION_SAMPLES = 128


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
    lofts: list[LoftGeometry] = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        values = segment.get("sections")
        if not isinstance(values, list):
            continue
        built = [
            (value, section)
            for value in values
            if isinstance(value, dict) and (section := _build_section(value)) is not None
        ]
        if len(built) < 2:
            continue
        sections = tuple(section for _val, section in built)
        loft = segment.get("loft")
        loft = loft if isinstance(loft, dict) else {}
        interp = "linear" if loft.get("method") == "ruled" else "smooth"
        front_r = _section_fillet_radius(built[0][0])
        rear_r = _section_fillet_radius(built[-1][0])
        start_cond = loft.get("start_condition")
        end_cond = loft.get("end_condition")
        final_sections, final_interp, final_spacing = apply_rolling_end_fillets(
            sections,
            interp,
            front_radius=front_r,
            rear_radius=rear_r,
            start_condition=start_cond if isinstance(start_cond, dict) else None,
            end_condition=end_cond if isinstance(end_cond, dict) else None,
            station_spacing=10.0,
        )
        lofts.append(
            LoftGeometry(
                component_id=component_id,
                owner_id=component_id,
                sections=final_sections,
                interpolation=final_interp,
                station_spacing=final_spacing,
            )
        )
    return tuple(lofts)


def sample_fuselage_segment_loft(
    segment: dict[str, Any],
    *,
    station_spacing: float = 10.0,
) -> tuple[NDArray[np.float64], list[int], bool, bool] | None:
    """Evaluate smooth/filleted intermediate 3D rings for one fuselage/pod segment.

    Returns ``(rings_mm, station_indices, has_front_curve, has_rear_curve)`` when smooth
    lofting, ``point_tangent`` end conditions, or rolling end fillets curve the segment,
    or ``None`` for linear/ruled segments that need no intermediate stations.
    """
    values = segment.get("sections")
    if not isinstance(values, list):
        return None
    built = [
        (value, section)
        for value in values
        if isinstance(value, dict) and (section := _build_section(value)) is not None
    ]
    if len(built) < 2:
        return None

    sections = tuple(section for _val, section in built)
    loft = segment.get("loft")
    loft = loft if isinstance(loft, dict) else {}
    interp = "linear" if loft.get("method") == "ruled" else "smooth"
    front_r = _section_fillet_radius(built[0][0])
    rear_r = _section_fillet_radius(built[-1][0])
    start_cond = loft.get("start_condition")
    end_cond = loft.get("end_condition")
    start_cond_d = start_cond if isinstance(start_cond, dict) else None
    end_cond_d = end_cond if isinstance(end_cond, dict) else None

    has_start_pt = (
        interp == "smooth"
        and start_cond_d is not None
        and str(start_cond_d.get("type") or "").lower() == "point_tangent"
    )
    has_end_pt = (
        interp == "smooth"
        and end_cond_d is not None
        and str(end_cond_d.get("type") or "").lower() == "point_tangent"
    )
    has_front_curve = front_r > 1e-4 or has_start_pt
    has_rear_curve = rear_r > 1e-4 or has_end_pt

    if not ((interp == "smooth" and len(built) > 2) or has_front_curve or has_rear_curve):
        return None

    final_sections, final_interp, final_spacing = apply_rolling_end_fillets(
        sections,
        interp,
        front_radius=front_r,
        rear_radius=rear_r,
        start_condition=start_cond_d,
        end_condition=end_cond_d,
        station_spacing=station_spacing,
    )
    if final_spacing <= 0.0:
        rings = np.asarray([sec.points for sec in final_sections], dtype=np.float64)
        station_indices = [idx for idx, sec in enumerate(final_sections) if sec.is_station]
        return rings, station_indices, has_front_curve, has_rear_curve

    if final_interp != "smooth" or len(final_sections) <= 2:
        return None

    rings, _s, _st_s, _ctrl, _params, _sigma, station_indices = sample_segment_rings(
        final_sections,
        "smooth",
        final_spacing,
    )
    return rings, station_indices, has_front_curve, has_rear_curve


def _section_fillet_radius(section: dict[str, Any]) -> float:
    raw = section.get("fillet_radius")
    if raw is None:
        return 0.0
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 0.0
    return val if math.isfinite(val) and val > 0.0 else 0.0


def _build_section(value: object) -> Section | None:
    section = value if isinstance(value, dict) else None
    if section is None:
        return None
    profile = section.get("profile")
    if not isinstance(profile, dict):
        return None
    points_2d = sample_profile(profile)
    matrix = section_transform(section)
    return Section(tuple(transform_point(matrix, (0.0, y, z)) for y, z in points_2d))


def sample_profile(profile: dict[str, Any]) -> tuple[tuple[float, float], ...]:
    """Sample a fuselage profile outline in the section's (y, z) plane.

    Raises ``ValueError`` for an unknown profile type or a polygon with fewer than
    three vertices.
    """
    profile_type = profile.get("type")
    if profile_type == "point":
        return ((0.0, 0.0),) * SECTION_SAMPLES
    if profile_type == "circle":
        radius = number_field(profile, "diameter") * 0.5
        return _ellipse(radius, radius)
    if profile_type == "ellipse":
        return _ellipse(
            number_field(profile, "width") * 0.5,
            number_field(profile, "height") * 0.5,
        )
    if profile_type == "super_ellipse":
        half_width = number_field(profile, "width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        top_n, bottom_n = _super_ellipse_exponents(profile)
        return _super_ellipse(half_width, half_height, top_n, bottom_n)

    vertices: list[tuple[float, float, float]]
    if profile_type == "rectangle":
        half_width = number_field(profile, "width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        radius = number_field(profile, "corner_radius")
        vertices = [
            (half_width, -half_height, radius),
            (half_width, half_height, radius),
            (-half_width, half_height, radius),
            (-half_width, -half_height, radius),
        ]
    elif profile_type == "trapezoid":
        top = number_field(profile, "top_width") * 0.5
        bottom = number_field(profile, "bottom_width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        radius = number_field(profile, "corner_radius")
        vertices = [
            (bottom, -half_height, radius),
            (top, half_height, radius),
            (-top, half_height, radius),
            (-bottom, -half_height, radius),
        ]
    elif profile_type == "triangle":
        half_width = number_field(profile, "base_width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        radius = number_field(profile, "corner_radius")
        if profile.get("orientation") == "down":
            vertices = [
                (half_width, half_height, radius),
                (-half_width, half_height, radius),
                (0.0, -half_height, radius),
            ]
        else:
            vertices = [
                (half_width, -half_height, radius),
                (0.0, half_height, radius),
                (-half_width, -half_height, radius),
            ]
    elif profile_type == "polygon":
        raw_vertices = profile.get("vertices")
        if not isinstance(raw_vertices, list) or not all(
            isinstance(vertex, dict) for vertex in raw_vertices
        ):
            raise ValueError("Polygon profile 'vertices' must be a list of vertex objects")
        if len(raw_vertices) < 3:
            raise ValueError(f"Polygon profile needs at least 3 vertices, got {len(raw_vertices)}")
        vertices = [
            (
                number_field(vertex, "y"),
                number_field(vertex, "z"),
                max(0.0, number_field(vertex, "radius")),
            )
            for vertex in raw_vertices
        ]
    else:
        raise ValueError(f"Unknown fuselage profile type {profile_type!r}")

    outline = _rounded_outline(vertices)
    return _perimeter_samples(outline)


def _ellipse(radius_y: float, radius_z: float) -> tuple[tuple[float, float], ...]:
    return tuple(
        (
            radius_y * math.cos(2.0 * math.pi * index / SECTION_SAMPLES),
            radius_z * math.sin(2.0 * math.pi * index / SECTION_SAMPLES),
        )
        for index in range(SECTION_SAMPLES)
    )


def _super_ellipse_exponents(profile: dict[str, Any]) -> tuple[float, float]:
    """Resolve ``(top_n, bottom_n)`` super-ellipse exponents, validating positivity."""
    raw_n = profile.get("n")
    n = 2.0 if raw_n is None else number_field(profile, "n")
    raw_top = profile.get("top_n")
    raw_bot = profile.get("bottom_n")
    top_n = n if raw_top is None else number_field(profile, "top_n")
    bottom_n = n if raw_bot is None else number_field(profile, "bottom_n")
    if top_n <= 0.0 or bottom_n <= 0.0:
        raise ValueError(
            f"Super-ellipse exponents must be positive, got top_n={top_n!r}, bottom_n={bottom_n!r}"
        )
    return top_n, bottom_n


def _sample_super_ellipse_quadrant(
    radius_y: float,
    radius_z: float,
    exponent: float,
    segments: int,
) -> list[tuple[float, float]]:
    """Sample positive first-quadrant ``(y/a)^n + (z/b)^n = 1`` arc-length uniformly."""
    half_dense = 64
    inv_n = 1.0 / exponent
    diag = 0.5**inv_n

    dense: list[tuple[float, float]] = []
    for i in range(half_dense + 1):
        u = diag * (i / half_dense)
        y = radius_y * (max(1.0 - (u**exponent), 0.0) ** inv_n)
        z = radius_z * u
        dense.append((y, z))
    for i in range(1, half_dense + 1):
        u = diag * (1.0 - i / half_dense)
        y = radius_y * u
        z = radius_z * (max(1.0 - (u**exponent), 0.0) ** inv_n)
        dense.append((y, z))
    dense[0] = (radius_y, 0.0)
    dense[-1] = (0.0, radius_z)

    cum = [0.0]
    for prev, curr in itertools.pairwise(dense):
        cum.append(cum[-1] + math.hypot(curr[0] - prev[0], curr[1] - prev[1]))
    total_len = cum[-1]
    if total_len <= 1e-12:
        return [(0.0, 0.0)] * (segments + 1)

    out: list[tuple[float, float]] = [(radius_y, 0.0)]
    cursor = 0
    last_idx = len(dense) - 1
    for k in range(1, segments):
        target = total_len * (k / segments)
        while cursor + 1 < last_idx and cum[cursor + 1] < target:
            cursor += 1
        seg_len = max(cum[cursor + 1] - cum[cursor], 1e-15)
        t = max(0.0, min(1.0, (target - cum[cursor]) / seg_len))
        p0, p1 = dense[cursor], dense[cursor + 1]
        out.append((p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1])))
    out.append((0.0, radius_z))
    return out


def _super_ellipse(
    radius_y: float,
    radius_z: float,
    top_n: float,
    bottom_n: float,
) -> tuple[tuple[float, float], ...]:
    """Sample a symmetric or top/bottom asymmetric super-ellipse CCW from ``(+a, 0)``."""
    if radius_y <= 0.0 and radius_z <= 0.0:
        return ((0.0, 0.0),) * SECTION_SAMPLES
    if abs(top_n - 2.0) <= 1e-9 and abs(bottom_n - 2.0) <= 1e-9:
        return _ellipse(radius_y, radius_z)

    q_segs = SECTION_SAMPLES // 4
    q_top = _sample_super_ellipse_quadrant(radius_y, radius_z, top_n, q_segs)
    q_bot = _sample_super_ellipse_quadrant(radius_y, radius_z, bottom_n, q_segs)
    points: list[tuple[float, float]] = []
    # Quadrant 1: +Y -> +Z (top_n)
    points.extend(q_top[:-1])
    # Quadrant 2: +Z -> -Y (top_n)
    points.extend((-y, z) for y, z in reversed(q_top[1:]))
    # Quadrant 3: -Y -> -Z (bottom_n)
    points.extend((-y, -z) for y, z in q_bot[:-1])
    # Quadrant 4: -Z -> +Y (bottom_n)
    points.extend((y, -z) for y, z in reversed(q_bot[1:]))
    return tuple(points)


def _rounded_outline(
    vertices: list[tuple[float, float, float]],
) -> list[tuple[float, float]]:
    if _signed_area(vertices) < 0:
        vertices = list(reversed(vertices))
    outline: list[tuple[float, float]] = []
    count = len(vertices)
    for index, (y, z, requested_radius) in enumerate(vertices):
        previous = vertices[index - 1]
        following = vertices[(index + 1) % count]
        incoming = _unit(previous[0] - y, previous[1] - z)
        outgoing = _unit(following[0] - y, following[1] - z)
        edge_in = math.hypot(previous[0] - y, previous[1] - z)
        edge_out = math.hypot(following[0] - y, following[1] - z)
        dot = max(-1.0, min(1.0, incoming[0] * outgoing[0] + incoming[1] * outgoing[1]))
        angle = math.acos(dot)
        cross = incoming[0] * outgoing[1] - incoming[1] * outgoing[0]
        if requested_radius <= 0 or angle < 1e-6 or cross >= 0:
            outline.append((y, z))
            continue
        tangent = min(
            requested_radius / max(math.tan(angle * 0.5), 1e-9),
            edge_in * 0.49,
            edge_out * 0.49,
        )
        radius = tangent * math.tan(angle * 0.5)
        bisector = _unit(incoming[0] + outgoing[0], incoming[1] + outgoing[1])
        centre_distance = radius / max(math.sin(angle * 0.5), 1e-9)
        centre = (y + bisector[0] * centre_distance, z + bisector[1] * centre_distance)
        tangent_in = (y + incoming[0] * tangent, z + incoming[1] * tangent)
        tangent_out = (y + outgoing[0] * tangent, z + outgoing[1] * tangent)
        start = math.atan2(tangent_in[1] - centre[1], tangent_in[0] - centre[0])
        end = math.atan2(tangent_out[1] - centre[1], tangent_out[0] - centre[0])
        while end <= start:
            end += 2.0 * math.pi
        for step in range(9):
            angle_at_step = start + (end - start) * step / 8
            outline.append(
                (
                    centre[0] + radius * math.cos(angle_at_step),
                    centre[1] + radius * math.sin(angle_at_step),
                )
            )
    return outline


def _perimeter_samples(outline: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Sample a counter-clockwise outline at equal arc lengths.

    Sampling starts where the ray from the outline's centroid along +y meets the
    outline, so every section type starts at the same side as the ellipse samples.
    """
    centre = _centroid(outline)
    perimeter = sum(
        math.dist(start, end) for start, end in zip(outline, outline[1:] + outline[:1], strict=True)
    )
    if perimeter < 1e-9:
        return (centre,) * SECTION_SAMPLES

    start_index, start_point = _ray_hit(outline, centre)
    loop = [start_point, *outline[start_index + 1 :], *outline[: start_index + 1], start_point]
    lengths = [0.0]
    for first, second in itertools.pairwise(loop):
        lengths.append(lengths[-1] + math.dist(first, second))

    result: list[tuple[float, float]] = []
    segment = 0
    for index in range(SECTION_SAMPLES):
        target = perimeter * index / SECTION_SAMPLES
        while lengths[segment + 1] < target:
            segment += 1
        span = lengths[segment + 1] - lengths[segment]
        fraction = 0.0 if span < 1e-12 else (target - lengths[segment]) / span
        first, second = loop[segment], loop[segment + 1]
        result.append(
            (
                first[0] + (second[0] - first[0]) * fraction,
                first[1] + (second[1] - first[1]) * fraction,
            )
        )
    return tuple(result)


def _centroid(outline: list[tuple[float, float]]) -> tuple[float, float]:
    """Area centroid of a closed outline, or its vertex mean when it encloses no area."""
    area = 0.0
    sum_y = 0.0
    sum_z = 0.0
    for start, end in zip(outline, outline[1:] + outline[:1], strict=True):
        cross = _cross2(start, end)
        area += cross
        sum_y += (start[0] + end[0]) * cross
        sum_z += (start[1] + end[1]) * cross
    if abs(area) < 1e-12:
        count = len(outline)
        return (sum(y for y, _ in outline) / count, sum(z for _, z in outline) / count)
    return (sum_y / (3.0 * area), sum_z / (3.0 * area))


def _ray_hit(
    outline: list[tuple[float, float]], centre: tuple[float, float]
) -> tuple[int, tuple[float, float]]:
    """Return the edge index and point where the +y ray from ``centre`` leaves the outline."""
    best: tuple[float, int, tuple[float, float]] | None = None
    for index, (start, end) in enumerate(zip(outline, outline[1:] + outline[:1], strict=True)):
        relative = (start[0] - centre[0], start[1] - centre[1])
        segment = (end[0] - start[0], end[1] - start[1])
        denominator = segment[1]
        if abs(denominator) < 1e-12:
            continue
        fraction = -relative[1] / denominator
        if not -1e-9 <= fraction <= 1.0 + 1e-9:
            continue
        distance = relative[0] + segment[0] * fraction
        if distance >= -1e-9 and (best is None or distance < best[0]):
            point = (start[0] + segment[0] * fraction, start[1] + segment[1] * fraction)
            best = (distance, index, point)
    if best is None:
        return len(outline) - 1, outline[-1]
    return best[1], best[2]


def _signed_area(vertices: list[tuple[float, float, float]]) -> float:
    return 0.5 * sum(
        start[0] * end[1] - end[0] * start[1]
        for start, end in zip(vertices, vertices[1:] + vertices[:1], strict=True)
    )


def _unit(y: float, z: float) -> tuple[float, float]:
    length = math.hypot(y, z)
    return (y / length, z / length) if length > 1e-9 else (0.0, 0.0)


def _cross2(left: tuple[float, float], right: tuple[float, float]) -> float:
    return left[0] * right[1] - left[1] * right[0]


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
    return f"{factor:.6g}"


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
