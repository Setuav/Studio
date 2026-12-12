"""Fuselage cross-section profile property configuration and formatting utilities."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem

from ...engine.fuselage_geometry import FUSELAGE_PROFILE_TYPES, get_default_profile

PROFILE_FIELDS: dict[str, list[tuple[str, str]]] = {
    "point": [],
    "circle": [("diameter", "Diameter")],
    "ellipse": [("width", "Width"), ("height", "Height")],
    "super_ellipse": [
        ("width", "Width"),
        ("height", "Height"),
        ("n", "Exponent"),
        ("top_n", "Top exponent"),
        ("bottom_n", "Bottom exponent"),
    ],
    "rectangle": [
        ("width", "Width"),
        ("height", "Height"),
        ("corner_radius", "Corner radius"),
    ],
    "trapezoid": [
        ("top_width", "Top width"),
        ("bottom_width", "Bottom width"),
        ("height", "Height"),
        ("corner_radius", "Corner radius"),
    ],
    "triangle": [
        ("base_width", "Base width"),
        ("height", "Height"),
        ("orientation", "Orientation"),
        ("corner_radius", "Corner radius"),
    ],
    "polygon": [
        ("sides", "Sides"),
        ("orientation", "Orientation"),
        ("diameter", "Diameter"),
        ("edge_length", "Edge Length"),
        ("width", "Width"),
        ("height", "Height"),
        ("corner_radius", "Corner Radius"),
    ],
}

SUPER_ELLIPSE_EXPONENT_KEYS: frozenset[str] = frozenset({"n", "top_n", "bottom_n"})
OPTIONAL_PROFILE_KEYS: frozenset[str] = frozenset({"top_n", "bottom_n"})
POINT_END_CONDITION_OPTIONS: list[tuple[str, str]] = [
    ("free", "Sharp"),
    ("point_tangent", "Dome"),
]


def profile_type_label(profile_type: str) -> str:
    """A profile type as the editors show it, e.g. "Super Ellipse"."""
    return profile_type.replace("_", " ").title()


def profile_width_height(profile: dict[str, Any]) -> tuple[float, float] | None:
    """The width (along Y) and height (along Z) of a profile; None for a point."""
    profile_type = profile["type"]
    if profile_type == "point":
        return None
    if profile_type == "circle":
        diameter = float(profile["diameter"])
        return diameter, diameter
    if profile_type in {"ellipse", "super_ellipse", "rectangle"}:
        return float(profile["width"]), float(profile["height"])
    if profile_type == "trapezoid":
        width = max(float(profile["top_width"]), float(profile["bottom_width"]))
        return width, float(profile["height"])
    if profile_type == "triangle":
        return float(profile["base_width"]), float(profile["height"])
    if profile_type == "polygon":
        ys = [float(vertex["y"]) for vertex in profile["vertices"]]
        zs = [float(vertex["z"]) for vertex in profile["vertices"]]
        return max(ys) - min(ys), max(zs) - min(zs)
    raise ValueError(f"Unknown profile type {profile_type!r}")


def section_list_headers() -> list[str]:
    """The headers of a fuselage or pod sections list, lengths in the display unit."""
    from setuav_studio.units import get_unit_manager

    unit = get_unit_manager().get_unit_symbol("length")
    return ["#", "Profile", f"X [{unit}]", f"Width [{unit}]", f"Height [{unit}]"]


def section_list_row(index: int, section: dict[str, Any]) -> tuple[str, ...]:
    """The cells of a fuselage or pod sections list row; a point has no width or height."""
    from setuav_studio.units import get_unit_manager

    um = get_unit_manager()
    profile = section["profile"]
    size = profile_width_height(profile)
    width, height = (
        ("—", "—")
        if size is None
        else (um.format_number(size[0], "length", 1), um.format_number(size[1], "length", 1))
    )
    return (
        str(index + 1),
        profile_type_label(profile["type"]),
        um.format_number(float(section["position"]["x"]), "length", 1),
        width,
        height,
    )


def section_list_item(column: int, text: str) -> QTableWidgetItem:
    """A read-only sections list cell; the numbers are right-aligned."""
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if column == 0:
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    elif column >= 2:
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


__all__ = [
    "FUSELAGE_PROFILE_TYPES",
    "OPTIONAL_PROFILE_KEYS",
    "POINT_END_CONDITION_OPTIONS",
    "PROFILE_FIELDS",
    "SUPER_ELLIPSE_EXPONENT_KEYS",
    "get_default_profile",
    "profile_type_label",
    "profile_width_height",
    "section_list_headers",
    "section_list_item",
    "section_list_row",
]
