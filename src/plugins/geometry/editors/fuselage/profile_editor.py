"""Fuselage cross-section profile property configuration and formatting utilities."""

from __future__ import annotations

from typing import Any

from ...engine.fuselage_geometry import FUSELAGE_PROFILE_TYPES, get_default_profile

PROFILE_FIELDS: dict[str, list[tuple[str, str]]] = {
    "point": [],
    "circle": [("diameter", "Diameter")],
    "ellipse": [("width", "Width"), ("height", "Height")],
    "super_ellipse": [
        ("width", "Width"),
        ("height", "Height"),
        ("n", "Exponent (n)"),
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
    "polygon": [("vertices", "Vertices")],
}

SUPER_ELLIPSE_EXPONENT_KEYS: frozenset[str] = frozenset({"n", "top_n", "bottom_n"})
OPTIONAL_PROFILE_KEYS: frozenset[str] = frozenset({"top_n", "bottom_n"})
POINT_END_CONDITION_OPTIONS: list[tuple[str, str]] = [
    ("free", "Free (Sharp)"),
    ("point_tangent", "Point Tangent (Dome)"),
]


def format_profile_size(profile: dict[str, Any]) -> str:
    """Format human-readable profile dimensions with current unit system."""
    from setuav_studio.units import get_unit_manager

    um = get_unit_manager()
    profile_type = profile.get("type")
    length_sym = um.get_unit_symbol("length")

    def _fmt(val: Any) -> str:
        try:
            return um.format_number(float(val or 0.0), "length", 1)
        except (ValueError, TypeError):
            return str(val)

    def _fmt_exp(val: Any) -> str:
        try:
            return f"{float(val):g}"
        except (ValueError, TypeError):
            return str(val)

    if profile_type == "point":
        return "Point"
    if profile_type == "circle":
        return f"D {_fmt(profile.get('diameter', 0))} {length_sym}"
    if profile_type in {"ellipse", "rectangle"}:
        return f"{_fmt(profile.get('width', 0))} × {_fmt(profile.get('height', 0))} {length_sym}"
    if profile_type == "super_ellipse":
        n_val = profile.get("n", 2.0)
        top_n = profile.get("top_n")
        bot_n = profile.get("bottom_n")
        if top_n is not None or bot_n is not None:
            exp = f"n={_fmt_exp(n_val if top_n is None else top_n)}/{_fmt_exp(n_val if bot_n is None else bot_n)}"
        else:
            exp = f"n={_fmt_exp(n_val)}"
        return (
            f"{_fmt(profile.get('width', 0))} × {_fmt(profile.get('height', 0))} {length_sym} "
            f"({exp})"
        )
    if profile_type == "trapezoid":
        return f"{_fmt(profile.get('top_width', 0))} / {_fmt(profile.get('bottom_width', 0))} {length_sym}"
    if profile_type == "triangle":
        return (
            f"{_fmt(profile.get('base_width', 0))} × {_fmt(profile.get('height', 0))} {length_sym}"
        )
    if profile_type == "polygon":
        return f"{len(profile.get('vertices') or [])} vertices"
    return ""


__all__ = [
    "FUSELAGE_PROFILE_TYPES",
    "OPTIONAL_PROFILE_KEYS",
    "POINT_END_CONDITION_OPTIONS",
    "PROFILE_FIELDS",
    "SUPER_ELLIPSE_EXPONENT_KEYS",
    "format_profile_size",
    "get_default_profile",
]
