"""The cross-sections of a fuselage segment or a pod: a table whose rows are the
sections, each with its position, rotation and profile. A row's profile columns
are those of its profile type; one rule for the fuselage and the pod."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from typing import Any

from setuav_studio.api import ParameterField, TableParameterField

from ..engine.fuselage_geometry import get_default_profile
from ..engine.polygon_profile import (
    POLYGON_SIDES,
    diameter_from_edge_length,
    polygon_diameter,
    polygon_edge_length,
    regular_polygon_size,
    reshape_polygon,
    section_profiles,
    sync_polygon_vertices,
)
from .common import geometry_of

_POSITIONS = {"x": "Position X", "y": "Position Y", "z": "Position Z"}
_ROTATIONS = {"x": "Rotation X", "y": "Rotation Y", "z": "Rotation Z"}
_PROFILES = (
    ("point", "Point"),
    ("circle", "Circle"),
    ("ellipse", "Ellipse"),
    ("super_ellipse", "Super Ellipse"),
    ("rectangle", "Rectangle"),
    ("trapezoid", "Trapezoid"),
    ("triangle", "Triangle"),
    ("polygon", "Polygon"),
)


def _length(key: str, label: str, default: float = 0.0, **extra: Any) -> ParameterField:
    values: dict[str, Any] = {"min_value": 0.0, "max_value": 100_000.0, **extra}
    return ParameterField(
        key=key,
        label=label,
        quantity="length",
        default=default,
        decimals=2,
        path=f"profile.{key}",
        **values,
    )


def _exponent(key: str, label: str, *, optional: bool = False) -> ParameterField:
    return ParameterField(
        key=key,
        label=label,
        default=None if optional else 2.0,
        optional=optional,
        min_value=0.1,
        max_value=50.0,
        step=0.2,
        decimals=2,
        path=f"profile.{key}",
    )


POSITION = tuple(
    ParameterField(
        key=f"position_{axis}",
        label=_POSITIONS[axis],
        quantity="length",
        decimals=2,
        step=5.0,
        path=f"position.{axis}",
    )
    for axis in _POSITIONS
)
ROTATION = tuple(
    ParameterField(
        key=f"rotation_{axis}",
        label=_ROTATIONS[axis],
        quantity="angle",
        min_value=-360.0,
        max_value=360.0,
        decimals=2,
        path=f"rotation.{axis}",
    )
    for axis in _ROTATIONS
)


def _set_profile_type(row: dict[str, Any], value: Any, _components: Any) -> None:
    if row.get("profile", {}).get("type") != value:
        row["profile"] = get_default_profile(value)


PROFILE_TYPE = ParameterField(
    key="type",
    label="Profile",
    field_type=str,
    default="circle",
    options=_PROFILES,
    allow_formula=False,
    path="profile.type",
    apply=_set_profile_type,
)


def _reshape(key: str) -> Callable[[dict[str, Any], Any, Any], None]:
    def apply(row: dict[str, Any], value: Any, _components: Any) -> None:
        profile = row["profile"]
        sides = int(value) if key == "sides" else int(profile["sides"])
        orientation = str(value) if key == "orientation" else str(profile["orientation"])
        reshape_polygon(profile, sides, orientation)

    return apply


def _regular(key: str) -> Callable[[dict[str, Any], Any, Any], None]:
    """Make the polygon regular with the diameter or edge length ``value``."""

    def apply(row: dict[str, Any], value: Any, _components: Any) -> None:
        profile = row["profile"]
        sides = int(profile["sides"])
        diameter = value if key == "diameter" else diameter_from_edge_length(sides, value)
        width, height = regular_polygon_size(sides, str(profile["orientation"]), diameter)
        expressions = profile.get("_expressions")
        for size_key, size in (("width", width), ("height", height)):
            if isinstance(expressions, dict):
                expressions.pop(size_key, None)
            profile[size_key] = size
        sync_polygon_vertices(profile)

    return apply


def _measure(measure: Callable[[dict[str, Any]], float]) -> Callable[[Any, Any], float]:
    return lambda row, _components: measure(row["profile"])


_CORNER = _length("corner_radius", "Corner Radius")
_WIDTH = _length("width", "Width", 100.0)
_HEIGHT = _length("height", "Height", 100.0)
_POLYGON_SIZE = {"min_value": 0.0, "exclusive_min": True}

PROFILE_COLUMNS: dict[str, tuple[ParameterField, ...]] = {
    "point": (),
    "circle": (_length("diameter", "Diameter", 100.0),),
    "ellipse": (_WIDTH, _HEIGHT),
    "super_ellipse": (
        _WIDTH,
        _HEIGHT,
        _exponent("n", "Exponent"),
        _exponent("top_n", "Top Exponent", optional=True),
        _exponent("bottom_n", "Bottom Exponent", optional=True),
    ),
    "rectangle": (_WIDTH, _HEIGHT, _CORNER),
    "trapezoid": (
        _length("top_width", "Top Width", 80.0),
        _length("bottom_width", "Bottom Width", 100.0),
        _HEIGHT,
        _CORNER,
    ),
    "triangle": (
        _length("base_width", "Base Width", 100.0),
        _HEIGHT,
        ParameterField(
            key="orientation",
            label="Orientation",
            field_type=str,
            default="up",
            options=(("up", "Up"), ("down", "Down")),
            allow_formula=False,
            path="profile.orientation",
        ),
        _CORNER,
    ),
    "polygon": (
        ParameterField(
            key="sides",
            label="Sides",
            field_type=int,
            default=6,
            options=tuple((n, str(n)) for n in POLYGON_SIDES),
            allow_formula=False,
            path="profile.sides",
            apply=_reshape("sides"),
        ),
        ParameterField(
            key="orientation",
            label="Orientation",
            field_type=str,
            default="flat",
            options=(("vertex", "Vertex Up"), ("flat", "Flat Up")),
            allow_formula=False,
            path="profile.orientation",
            apply=_reshape("orientation"),
        ),
        _length(
            "diameter",
            "Diameter",
            allow_formula=False,
            measure=_measure(polygon_diameter),
            apply=_regular("diameter"),
            tooltip="Across the corners of the regular polygon; typing it makes the polygon regular.",
            **_POLYGON_SIZE,
        ),
        _length(
            "edge_length",
            "Edge Length",
            allow_formula=False,
            measure=_measure(polygon_edge_length),
            apply=_regular("edge_length"),
            tooltip="Of the regular polygon; typing it makes the polygon regular.",
            **_POLYGON_SIZE,
        ),
        _length("width", "Width", 100.0, **_POLYGON_SIZE),
        _length("height", "Height", 100.0, **_POLYGON_SIZE),
        _CORNER,
    ),
}

# The fillet of an end section's edge, where the body ends flat.
FILLET = ParameterField(
    key="fillet_radius",
    label="Edge Fillet",
    quantity="length",
    min_value=0.0,
    max_value=100_000.0,
    decimals=2,
    path="fillet_radius",
)


def profile_columns(row: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The profile type and the profile values of the section ``row``."""
    profile = row.get("profile")
    profile_type = str(profile.get("type") or "circle") if isinstance(profile, Mapping) else ""
    return (PROFILE_TYPE, *PROFILE_COLUMNS.get(profile_type, ()))


def section_columns(row: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every column of the section ``row`` as it is now."""
    return (*POSITION, *ROTATION, *profile_columns(row), FILLET)


def section_table(
    key: str, path: str, new_row: Callable[[Sequence[Mapping[str, Any]], int], dict[str, Any]]
) -> TableParameterField:
    """The sections kept at ``path``, at least two; ``new_row`` makes the one added."""
    return TableParameterField(
        key=key,
        label="Sections",
        path=path,
        min_rows=2,
        new_row=new_row,
        row_columns=section_columns,
        columns=(*POSITION, *ROTATION, PROFILE_TYPE, FILLET),
    )


def new_section_x(sections: Sequence[Mapping[str, Any]], index: int, spacing: float) -> float:
    """The x of a section added at ``index``: between its neighbours, or ``spacing``
    beyond the end it is added at."""

    def x_at(i: int) -> float:
        position = sections[i].get("position")
        return float(position.get("x") or 0.0) if isinstance(position, Mapping) else 0.0

    if 0 < index < len(sections):
        return (x_at(index - 1) + x_at(index)) / 2.0
    if index > 0:
        return x_at(index - 1) + spacing
    if sections:
        return x_at(0) - spacing
    return 0.0


def _condition_type(key: str) -> Callable[[dict[str, Any], Any, Any], None]:
    def apply(loft: dict[str, Any], value: Any, _components: Any) -> None:
        current = loft.get(key)
        if value == "point_tangent":
            weight = current.get("weight", 1.0) if isinstance(current, Mapping) else 1.0
            loft[key] = {"type": "point_tangent", "weight": weight}
        else:
            loft.pop(key, None)

    return apply


_CONDITIONS = {"start_condition": "Start Condition", "end_condition": "End Condition"}


def end_condition_fields(
    loft_path: str, *, in_parameters: bool = True
) -> tuple[ParameterField, ...]:
    """How the loft kept at ``loft_path`` ends at a point section, first or last: sharp,
    or a dome of a tangent weight. The path leads from the component's parameters, or
    from a row when the fields are columns, not ``in_parameters``."""
    fields: list[ParameterField] = []
    for key in _CONDITIONS:
        fields.append(
            ParameterField(
                key=key,
                label=_CONDITIONS[key],
                field_type=str,
                default="free",
                options=(("free", "Sharp"), ("point_tangent", "Dome")),
                allow_formula=False,
                path=f"{loft_path}.{key}.type",
                apply=_loft_apply(loft_path, _condition_type(key), in_parameters),
            )
        )
        fields.append(
            ParameterField(
                key=f"{key}_weight",
                label="Tangent Weight",
                default=1.0,
                min_value=0.05,
                max_value=10.0,
                step=0.1,
                decimals=2,
                path=f"{loft_path}.{key}.weight",
            )
        )
    return tuple(fields)


def _loft_apply(
    loft_path: str, apply: Callable[[dict[str, Any], Any, Any], None], in_parameters: bool
) -> Callable[[dict[str, Any], Any, Any], None]:
    """``apply`` on the loft kept at ``loft_path`` of a component's parameters, or of
    a row when not ``in_parameters``."""
    steps = loft_path.split(".")

    def on_item(item: dict[str, Any], value: Any, components: Any) -> None:
        node: Any = item.setdefault("parameters", {}) if in_parameters else item
        for step in steps:
            node = node[int(step)] if isinstance(node, list) else node.setdefault(step, {})
        apply(node, value, components)

    return on_item


def check_section_profiles(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a fuselage or pod with a profile that cannot be built, such as a polygon
    whose corners are rounded past its edges."""
    for profile in section_profiles(deepcopy(dict(geometry_of(component)))):
        sync_polygon_vertices(profile)
