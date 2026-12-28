"""How the fuselage and pod section lists show a section."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QTableWidgetItem

from plugins.geometry.components.sections import PROFILE_TYPE
from plugins.geometry.ui.description import PLUGIN_ID
from setuav_studio.ui.language import shown

translate = QCoreApplication.translate


def profile_type_label(profile_type: str) -> str:
    """A profile type as the editors show it, e.g. "Super Ellipse"."""
    return shown(dict(PROFILE_TYPE.options or ())[profile_type], PLUGIN_ID)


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
    """The headers of a fuselage or pod sections list."""
    return [
        "#",
        translate("profile_editor", "Profile"),
        "X",
        translate("profile_editor", "Width"),
        translate("profile_editor", "Height"),
    ]


def section_list_row(index: int, section: dict[str, Any]) -> tuple[str, ...]:
    """The cells of a fuselage or pod sections list row; a point has no width or height."""
    from setuav_studio.units import get_unit_manager

    um = get_unit_manager()
    profile = section["profile"]
    size = profile_width_height(profile)
    width, height = (
        ("—", "—")
        if size is None
        else (um.format_value(size[0], "length", 1), um.format_value(size[1], "length", 1))
    )
    return (
        str(index + 1),
        profile_type_label(profile["type"]),
        um.format_value(float(section["position"]["x"]), "length", 1),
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
    "profile_type_label",
    "profile_width_height",
    "section_list_headers",
    "section_list_item",
    "section_list_row",
]
