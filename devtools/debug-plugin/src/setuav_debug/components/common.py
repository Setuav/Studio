"""Shared utilities, transforms, color parsing, and base editor for debug components."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from setuav_studio.scene import SceneObject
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
    "debug_envelope_types",
    "debug_scene_objects",
    "generate_unique_identity",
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


Renderer = Callable[
    [
        str,
        str,
        dict[str, Any],
        float,
        float,
        float,
        tuple[float, float, float],
        dict[str, Any] | None,
    ],
    SceneObject,
]
_RENDERERS: dict[str, Renderer] = {}


def register_renderer(component_type: str, fn: Renderer) -> None:
    """Register the function drawing a debug component type as a scene object."""
    _RENDERERS[component_type] = fn


EnvelopeFunction = Callable[[dict[str, Any]], dict[str, Any] | None]

_ENVELOPES: dict[str, EnvelopeFunction] = {}


def register_envelope(component_type: str, fn: EnvelopeFunction) -> None:
    """Register the function deriving a debug component's envelope from its parameters.

    The envelope is expressed in the component's own frame.
    """
    _ENVELOPES[component_type] = fn


def no_envelope(_params: dict[str, Any]) -> None:
    """Envelope function of a primitive that has no volume, and therefore no envelope."""
    return None


def compute_debug_envelope(component: dict[str, Any]) -> dict[str, Any] | None:
    """Return the exact envelope of a debug primitive, or None when it has no volume."""
    ctype = str(component.get("type") or "")
    fn = _ENVELOPES.get(ctype)
    if fn is None:
        raise ValueError(f"No envelope function registered for component type {ctype!r}")
    params = component.get("parameters")
    return fn(dict(params) if isinstance(params, dict) else {})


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


def debug_envelope_types() -> tuple[str, ...]:
    """Component types whose envelope derives from their parameters."""
    return tuple(_ENVELOPES)


def debug_scene_objects(project: Any) -> list[SceneObject]:
    """The scene objects of the project's debug primitives, at their world placement."""
    components = [c for c in project.data.get("components", []) if isinstance(c, dict)]
    by_id = {str(c["id"]): c for c in components if c.get("id")}
    objects: list[SceneObject] = []
    for component in components:
        renderer = _RENDERERS.get(str(component.get("type", "")))
        if renderer is None or not component.get("id"):
            continue
        comp_id = str(component["id"])
        raw_params = component.get("parameters")
        params = dict(raw_params) if isinstance(raw_params, dict) else {}
        (px, py, pz), rotation = resolve_world_transform(comp_id, by_id)
        name = str(component.get("name") or comp_id)
        objects.append(
            renderer(comp_id, name, params, px, py, pz, rotation, component.get("envelope"))
        )
    return objects


def generate_unique_identity(api: StudioAPI, base_id: str, base_name: str) -> tuple[str, str]:
    """Generate a collision-free ID and human-friendly display name."""
    project = api.project
    if project is None or not isinstance(project.data.get("components"), list):
        return f"{base_id}-1", f"{base_name} 1"
    existing_ids = {str(c.get("id")) for c in project.data["components"] if isinstance(c, dict)}
    existing_names = {str(c.get("name")) for c in project.data["components"] if isinstance(c, dict)}
    idx = 1
    while f"{base_id}-{idx}" in existing_ids or f"{base_name} {idx}" in existing_names:
        idx += 1
    return f"{base_id}-{idx}", f"{base_name} {idx}"


def add_debug_component(
    api: StudioAPI,
    factory_fn: Callable[[str, str], Any],
    base_id: str,
    base_name: str,
) -> Any | None:
    """Create and append a debug component into the active project with undo support."""
    project = api.project
    if project is None or project.read_only:
        api.show_status("Cannot add component to read-only project", "warning")
        return None

    comp_id, name = generate_unique_identity(api, base_id, base_name)
    comp = factory_fn(comp_id, name)
    raw = comp.raw_data if hasattr(comp, "raw_data") and isinstance(comp.raw_data, dict) else comp
    sync_debug_envelope(raw)

    def change() -> None:
        comps = project.data.setdefault("components", [])
        if isinstance(comps, list):
            comps.append(raw)

    api.edit_project(f"Add {name}", change)
    created = next(
        (
            item
            for item in project.data.get("components", [])
            if isinstance(item, dict) and item.get("id") == comp_id
        ),
        raw,
    )
    api.set_selection(created)
    api.show_status(f"Added {name}", "success", 3000)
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
        c.get("id")
        for c in comps
        if isinstance(c, dict) and str(c.get("type", "")).startswith("org.setuav.debug:")
    }
    if not debug_ids:
        api.show_status("No debug components to clear", "info", 2000)
        return

    def change() -> None:
        project.data["components"] = [
            c
            for c in comps
            if isinstance(c, dict) and not str(c.get("type", "")).startswith("org.setuav.debug:")
        ]

    count = len(debug_ids)
    api.edit_project("Clear Debug Primitives", change)
    api.set_selection(None)
    api.show_status(f"Removed {count} debug component(s)", "info", 3000)
