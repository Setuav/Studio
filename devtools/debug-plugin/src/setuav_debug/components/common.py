"""Shared utilities, transforms and color parsing for debug components."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from setuav_studio.api import Component
from setuav_studio.scene import Point3D, SceneObject
from setuav_studio.utilities.transform import (
    resolve_world_transform,
    rotate_vector,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

__all__ = [
    "DEBUG_LAYER",
    "add_debug_component",
    "clear_debug_components",
    "compute_debug_envelope",
    "debug_scene_objects",
    "new_primitive",
    "no_envelope",
    "parse_color_rgba",
    "register_envelope",
    "register_renderer",
    "resolve_world_transform",
    "rotate_vector",
    "sync_debug_envelope",
]

DEBUG_LAYER = "debug"


def parse_color_rgba(text: str) -> tuple[float, float, float, float]:
    """Parse a ``#RRGGBB`` color into an opaque (r, g, b, a) tuple in the 0-1 range."""
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", text):
        raise ValueError(f"Color {text!r} is not a #RRGGBB hex color.")
    return (
        int(text[1:3], 16) / 255.0,
        int(text[3:5], 16) / 255.0,
        int(text[5:7], 16) / 255.0,
        1.0,
    )


# By component type, the model of a debug primitive and the function drawing one at its
# position and rotation in the world, or deriving its envelope in its own frame.
_RENDERERS: dict[str, tuple[type[Component], Callable[..., SceneObject]]] = {}
_ENVELOPES: dict[str, tuple[type[Component], Callable[..., dict[str, Any] | None]]] = {}


def register_renderer[C: Component](
    model: type[C], draw: Callable[[C, Point3D, Point3D], SceneObject]
) -> None:
    """Register the function drawing the primitives of ``model`` as scene objects."""
    _RENDERERS[model.COMPONENT_TYPE] = (model, draw)


def register_envelope[C: Component](
    model: type[C], envelope: Callable[[C], dict[str, Any] | None]
) -> None:
    """Register the function deriving the envelope of the primitives of ``model``."""
    _ENVELOPES[model.COMPONENT_TYPE] = (model, envelope)


def no_envelope(_component: Component) -> None:
    """Envelope function of a primitive that has no volume, and therefore no envelope."""
    return None


def compute_debug_envelope(component: dict[str, Any]) -> dict[str, Any] | None:
    """Return the exact envelope of a debug primitive, or None when it has no volume."""
    ctype = str(component.get("type") or "")
    if ctype not in _ENVELOPES:
        raise ValueError(f"No envelope function registered for component type {ctype!r}")
    model, envelope = _ENVELOPES[ctype]
    return envelope(model(component))


def sync_debug_envelope(component: dict[str, Any]) -> bool:
    """Store the exact envelope on a debug primitive.

    Returns True if the stored envelope changed. A primitive without volume keeps
    whatever envelope it has.
    """
    envelope = compute_debug_envelope(component)
    if envelope is None or component.get("envelope") == envelope:
        return False
    component["envelope"] = envelope
    return True


def debug_scene_objects(project: Any) -> list[SceneObject]:
    """The scene objects of the project's debug primitives, at their world placement."""
    components = [c for c in project.data.get("components", []) if isinstance(c, dict)]
    by_id = {str(c["id"]): c for c in components if c.get("id")}
    objects: list[SceneObject] = []
    for component in components:
        registered = _RENDERERS.get(str(component.get("type", "")))
        if registered is None or not component.get("id"):
            continue
        model, draw = registered
        position, rotation = resolve_world_transform(str(component["id"]), by_id)
        objects.append(draw(model(component), position, rotation))
    return objects


def new_primitive(model: type[Component], mass: float) -> dict[str, Any]:
    """A new primitive of ``model``; Studio gives it its id and name."""
    component = {
        "type": model.COMPONENT_TYPE,
        "mass": mass,
        "transform": {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        },
        "parameters": model.default_parameters(),
    }
    sync_debug_envelope(component)
    return component


def add_debug_component(api: StudioAPI, type_id: str) -> dict[str, Any] | None:
    """Add a primitive of ``type_id`` to the active project as one undo step and select it."""
    project = api.project
    if project is None or project.read_only:
        api.show_status("Cannot add component to read-only project", "warning")
        return None
    created = api.add_component(type_id)
    api.set_selection(created)
    api.show_status(f"Added {created['name']}", "success", 3000)
    return created


def clear_debug_components(api: StudioAPI) -> None:
    """Remove all debug primitive components from the active project."""
    project = api.project
    if project is None or project.read_only:
        return
    comps = project.data.get("components", [])
    if not isinstance(comps, list):
        return
    debug_ids = {
        str(c["id"])
        for c in comps
        if isinstance(c, dict) and str(c.get("type", "")).startswith("org.setuav.debug:")
    }
    if not debug_ids:
        api.show_status("No debug components to clear", "info", 2000)
        return

    count = len(debug_ids)
    api.delete_components(debug_ids, "Clear Debug Primitives")
    api.set_selection(None)
    api.show_status(f"Removed {count} debug component(s)", "info", 3000)
