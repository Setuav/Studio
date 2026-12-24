"""Markers: records on the primitives, picked from a catalog, that need no user interface.

A marker is a ring on a post above a primitive. It shows what a plugin's records can do:
fields that formulas and scripts read and set, one that is optional, a catalog to pick them
from, a node in the project tree and a place in the 3D Viewer.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from setuav_studio.api import (
    CatalogContribution,
    ComponentMenuItemContribution,
    ComponentTreeNodeContribution,
    OperationContribution,
    ParameterField,
    RecordTypeContribution,
)
from setuav_studio.operations import INVALID_VALUE, OperationError
from setuav_studio.scene import LineSegmentsPrimitive, RingPrimitive, SceneObject

from .components import DEBUG_LAYER
from .components.common import parse_color_rgba, resolve_world_transform, rotate_vector

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.operations import Session
    from setuav_studio.project import ProjectDocument

MARKER_TYPE = "org.setuav.studio.debug:marker"
MARKER_KIND = "debug.marker"
_HEIGHT = 100.0


def _size(record: Mapping[str, Any], _components: Any = None) -> float:
    """The diameter of a marker's ring: a quarter of its height until it is set."""
    parameters = record["parameters"]
    size = parameters.get("size")
    return float(parameters.get("height", _HEIGHT)) / 4 if size is None else float(size)


def _set_size(record: dict[str, Any], size: Any, _components: Any) -> None:
    record["parameters"]["size"] = size


FIELDS = (
    ParameterField(
        key="height",
        label="Height",
        unit="mm",
        quantity="length",
        default=_HEIGHT,
        min_value=1.0,
        max_value=10000.0,
        decimals=1,
        tooltip="How far the ring is above the primitive's origin.",
    ),
    ParameterField(
        key="size",
        label="Size",
        unit="mm",
        quantity="length",
        default=None,
        optional=True,
        min_value=0.0,
        exclusive_min=True,
        max_value=10000.0,
        decimals=1,
        measure=_size,
        apply=_set_size,
        tooltip="Diameter of the ring; empty, a quarter of the height.",
    ),
    ParameterField(
        key="direction",
        label="Direction",
        field_type=str,
        default="up",
        options=(("up", "Up"), ("down", "Down")),
        tooltip="On which side of the primitive the marker is.",
    ),
    ParameterField(
        key="color",
        label="Color",
        field_type=str,
        default="#DA1E28",
        widget_type="color",
        tooltip="Color of the marker.",
    ),
)

# The catalog's markers: title, height, size and color by id.
_ENTRIES: dict[str, tuple[str, float, float, str]] = {
    "red_small": ("Small red marker", 80.0, 20.0, "#DA1E28"),
    "blue_large": ("Large blue marker", 200.0, 60.0, "#0F62FE"),
    "green_wide": ("Wide green marker", 120.0, 90.0, "#24A148"),
}


def marker_type(targets: tuple[str, ...]) -> RecordTypeContribution:
    """The type of the markers, which go on the primitives ``targets``."""
    return RecordTypeContribution(
        id=MARKER_TYPE, name="Marker", fields=FIELDS, targets=targets, icon="location--current"
    )


def _values(entry: str) -> dict[str, Any]:
    if entry not in _ENTRIES:
        raise OperationError(INVALID_VALUE, f"No marker {entry!r}", closest=list(_ENTRIES))
    _title, height, size, color = _ENTRIES[entry]
    return {"height": height, "size": size, "color": color}


def _pick(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    item = session.names.item(inputs["record"])
    record = session.require_project().get_record(item.id)
    if record is None or record.get("type") != MARKER_TYPE:
        raise OperationError(INVALID_VALUE, f"{item.name} is not a marker")
    values = _values(inputs["entry"])
    for key, value in values.items():
        session.api.set_field(record, key, value)
    return values


def _text(key: str, label: str, default: str = "") -> ParameterField:
    return ParameterField(
        key=key, label=label, field_type=str, default=default, allow_formula=False
    )


PICK_MARKER = OperationContribution(
    "debug.pick_marker",
    "Pick Marker",
    "Give the marker `record` the height, size and color of the catalog's `entry`. Returns them.",
    _pick,
    inputs=(
        _text("record", "Record"),
        _text("path", "Path", "preset"),
        _text("entry", "Entry"),
    ),
    mutates=True,
)

MARKERS = CatalogContribution(
    "markers",
    lambda: {entry: title for entry, (title, *_values) in _ENTRIES.items()},
    PICK_MARKER.id,
    fields=tuple(field for field in FIELDS if field.key in ("height", "color")),
    values=_values,
    sets=(MARKER_TYPE, "preset"),
)


def add_marker(api: StudioAPI, component_id: str) -> None:
    """Add a marker to the primitive ``component_id`` and select it."""
    record = api.add_record(MARKER_TYPE, component_id)
    api.set_selection({"kind": MARKER_KIND, "id": record["id"]})


def marker_menu_item(api: StudioAPI, component_id: str) -> ComponentMenuItemContribution:
    """The command that adds a marker to a primitive, in the menu's Add submenu."""
    return ComponentMenuItemContribution(
        title="Marker",
        icon="location--current",
        callback=lambda: add_marker(api, component_id),
        enabled=not api.cannot_add_record(MARKER_TYPE, component_id),
        adds=True,
    )


def marker_nodes(api: StudioAPI, component_id: str) -> tuple[ComponentTreeNodeContribution, ...]:
    """The markers of a primitive in the project tree."""
    return tuple(
        ComponentTreeNodeContribution(
            id=f"{MARKER_KIND}:{record['id']}",
            title=str(record.get("name") or "Marker"),
            selection={"kind": MARKER_KIND, "id": record["id"]},
            icon="location--current",
            delete=lambda record_id=record["id"]: api.remove_record(record_id),
        )
        for record in api.records(target=component_id, type_id=MARKER_TYPE)
    )


def marker_scene_objects(project: ProjectDocument) -> list[SceneObject]:
    """The markers, each a ring on a post from the origin of its primitive."""
    by_id = {str(c["id"]): c for c in project.data.get("components", [])}
    defaults = {field.key: field.default for field in FIELDS}
    objects: list[SceneObject] = []
    for record in project.records:
        if record.get("type") != MARKER_TYPE:
            continue
        values = {**defaults, **record.get("parameters", {})}
        start, rotation = resolve_world_transform(record["target"], by_id)
        height = float(values["height"]) * (1 if values["direction"] == "up" else -1)
        dx, dy, dz = rotate_vector((0.0, 0.0, height), rotation)
        end = (start[0] + dx, start[1] + dy, start[2] + dz)
        color = parse_color_rgba(values["color"])
        objects.append(
            SceneObject(
                object_id=record["id"],
                component_id=None,
                layer=DEBUG_LAYER,
                name=str(record.get("name") or "Marker"),
                primitives=[
                    LineSegmentsPrimitive(lines=((start, end),), color=color),
                    RingPrimitive(
                        center=end,
                        normal=rotate_vector((0.0, 0.0, 1.0), rotation),
                        radius=_size(record) / 2,
                        color=color,
                    ),
                ],
                own_colors=True,
            )
        )
    return objects
