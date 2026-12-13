"""Regular polygon fuselage and pod profiles.

A polygon profile is a regular polygon of 3 to 12 sides with a vertex or a flat
edge at the top, stretched to its width (along Y) and height (along Z) and
centred on its bounding box. Its corners share one radius. The vertices the
geometry and the CAD engine read are always built from these values.
"""

from __future__ import annotations

import math
from typing import Any

POLYGON_SIDES = tuple(range(3, 13))
POLYGON_ORIENTATIONS = ("vertex", "flat")
POLYGON_KEYS = ("type", "sides", "orientation", "width", "height", "corner_radius", "vertices")


def _unit_points(sides: int, orientation: str) -> list[tuple[float, float]]:
    """The vertices of the polygon with circumradius 1, counter-clockwise from the top."""
    if sides not in POLYGON_SIDES:
        raise ValueError(f"A polygon profile has 3 to 12 sides, got {sides!r}")
    if orientation not in POLYGON_ORIENTATIONS:
        raise ValueError(
            f"Polygon orientation must be one of {', '.join(POLYGON_ORIENTATIONS)}, "
            f"got {orientation!r}"
        )
    start = math.pi / 2.0 + (0.0 if orientation == "vertex" else math.pi / sides)
    return [
        (math.cos(start + 2.0 * math.pi * k / sides), math.sin(start + 2.0 * math.pi * k / sides))
        for k in range(sides)
    ]


def _unit_box(sides: int, orientation: str) -> tuple[float, float, float, float]:
    """Width, height and bounding-box centre (y, z) of the polygon with circumradius 1."""
    points = _unit_points(sides, orientation)
    ys = [y for y, _z in points]
    zs = [z for _y, z in points]
    return (
        max(ys) - min(ys),
        max(zs) - min(zs),
        (max(ys) + min(ys)) / 2.0,
        (max(zs) + min(zs)) / 2.0,
    )


def regular_polygon_size(sides: int, orientation: str, diameter: float) -> tuple[float, float]:
    """Width and height of the regular polygon with circumscribed ``diameter``."""
    if diameter <= 0.0:
        raise ValueError(f"Polygon diameter must be positive, got {diameter}")
    unit_width, unit_height, _cy, _cz = _unit_box(sides, orientation)
    return unit_width * diameter / 2.0, unit_height * diameter / 2.0


def polygon_diameter(profile: dict[str, Any]) -> float:
    """Circumscribed diameter of the regular polygon with the profile's width."""
    unit_width, _h, _cy, _cz = _unit_box(int(profile["sides"]), str(profile["orientation"]))
    return 2.0 * float(profile["width"]) / unit_width


def polygon_edge_length(profile: dict[str, Any]) -> float:
    """Edge length of the regular polygon with the profile's width."""
    return polygon_diameter(profile) * math.sin(math.pi / int(profile["sides"]))


def diameter_from_edge_length(sides: int, edge_length: float) -> float:
    """Circumscribed diameter of the regular polygon with ``edge_length``."""
    return edge_length / math.sin(math.pi / sides)


def polygon_vertices(profile: dict[str, Any]) -> list[dict[str, float]]:
    """The profile's vertices: the regular polygon stretched to its width and height."""
    sides = int(profile["sides"])
    orientation = str(profile["orientation"])
    width = float(profile["width"])
    height = float(profile["height"])
    radius = float(profile["corner_radius"])
    if width <= 0.0 or height <= 0.0:
        raise ValueError(f"Polygon width and height must be positive, got {width} × {height}")
    if radius < 0.0:
        raise ValueError(f"Polygon corner radius must not be negative, got {radius}")
    unit_width, unit_height, cy, cz = _unit_box(sides, orientation)
    scale_y = width / unit_width
    scale_z = height / unit_height
    return [
        {
            "y": round((y - cy) * scale_y, 6) + 0.0,
            "z": round((z - cz) * scale_z, 6) + 0.0,
            "radius": radius,
        }
        for y, z in _unit_points(sides, orientation)
    ]


def sync_polygon_vertices(profile: dict[str, Any]) -> None:
    """Rebuild a polygon profile's vertices from its sides, orientation and size."""
    if profile.get("type") == "polygon":
        profile["vertices"] = polygon_vertices(profile)


def section_profiles(geometry: dict[str, Any]) -> list[dict[str, Any]]:
    """The section profiles of a fuselage or pod geometry, over all its segments; a pod
    may hold its sections without a segment."""
    segments = geometry.get("segments", [geometry])
    return [
        section["profile"]
        for segment in segments
        for section in segment.get("sections", [])
        if isinstance(section, dict) and isinstance(section.get("profile"), dict)
    ]


def reshape_polygon(profile: dict[str, Any], sides: int, orientation: str) -> None:
    """Give the profile new ``sides`` and ``orientation``, keeping its diameter and its
    stretch from the regular shape."""
    diameter = polygon_diameter(profile)
    regular_width, regular_height = regular_polygon_size(
        int(profile["sides"]), str(profile["orientation"]), diameter
    )
    stretch = (float(profile["height"]) / regular_height) / (
        float(profile["width"]) / regular_width
    )
    width, height = regular_polygon_size(sides, orientation, diameter)
    profile["sides"] = sides
    profile["orientation"] = orientation
    profile["width"] = width
    profile["height"] = height * stretch
    sync_polygon_vertices(profile)


def new_polygon_profile() -> dict[str, Any]:
    """A regular hexagon with a flat top, 100 mm across its corners."""
    width, height = regular_polygon_size(6, "flat", 100.0)
    profile: dict[str, Any] = {
        "type": "polygon",
        "sides": 6,
        "orientation": "flat",
        "width": width,
        "height": height,
        "corner_radius": 0.0,
    }
    sync_polygon_vertices(profile)
    return profile


def upgrade_polygon_profile(profile: dict[str, Any]) -> bool:
    """Turn a polygon given only by its vertices into a regular polygon with as many
    sides (3 to 12) and the same bounding box. Returns whether it changed."""
    if profile.get("type") != "polygon" or "sides" in profile:
        return False
    vertices = profile["vertices"]
    ys = [float(vertex["y"]) for vertex in vertices]
    zs = [float(vertex["z"]) for vertex in vertices]
    top = max(zs)
    tolerance = 1e-6 * max(max(zs) - min(zs), 1.0)
    at_top = sum(1 for z in zs if abs(z - top) <= tolerance)
    profile.clear()
    profile.update(
        {
            "type": "polygon",
            "sides": min(max(len(vertices), POLYGON_SIDES[0]), POLYGON_SIDES[-1]),
            "orientation": "vertex" if at_top == 1 else "flat",
            "width": max(ys) - min(ys),
            "height": max(zs) - min(zs),
            "corner_radius": max(float(vertex.get("radius", 0.0)) for vertex in vertices),
        }
    )
    sync_polygon_vertices(profile)
    return True


__all__ = [
    "POLYGON_KEYS",
    "POLYGON_ORIENTATIONS",
    "POLYGON_SIDES",
    "diameter_from_edge_length",
    "new_polygon_profile",
    "polygon_diameter",
    "polygon_edge_length",
    "polygon_vertices",
    "regular_polygon_size",
    "reshape_polygon",
    "section_profiles",
    "sync_polygon_vertices",
    "upgrade_polygon_profile",
]
