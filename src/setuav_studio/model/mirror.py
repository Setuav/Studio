"""The mirror rule: a component mirrors across a principal plane of the vehicle.

A component sets ``mirror`` to ``"XZ"`` (left and right), ``"XY"`` (top and
bottom) or ``"YZ"`` (front and back), a plane through the vehicle's origin; one
that does not set it is single. What attaches to a mirrored component mirrors
with it, across the same plane: the outermost component of an attach chain that
sets a plane gives it to the whole chain.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: The planes a component can mirror across, each with the axis normal to it.
PLANES: dict[str, int] = {"XZ": 1, "XY": 2, "YZ": 0}

#: The choices of a component's Symmetry: single, or one of the planes.
PLANE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("", "Single"),
    ("XZ", "Mirror XZ (left and right)"),
    ("XY", "Mirror XY (top and bottom)"),
    ("YZ", "Mirror YZ (front and back)"),
)


def own_plane(component: Mapping[str, Any]) -> str | None:
    """The plane ``component`` sets itself; None when it sets none. Raises
    ValueError for a ``mirror`` that is no plane."""
    plane = component.get("mirror")
    if plane is None:
        return None
    if not isinstance(plane, str) or plane not in PLANES:
        name = component.get("name") or component.get("id")
        raise ValueError(f"{name} mirrors across {plane!r}, not one of {', '.join(PLANES)}")
    return plane


def _ancestors(
    component: Mapping[str, Any], components: Mapping[str, Mapping[str, Any]]
) -> list[Mapping[str, Any]]:
    """The components ``component`` attaches to, nearest first."""
    chain: list[Mapping[str, Any]] = []
    seen = {str(component.get("id") or "")}
    current = component
    while True:
        parent_id = str(current.get("attach_to") or "")
        parent = components.get(parent_id)
        if parent is None or parent_id in seen:
            return chain
        seen.add(parent_id)
        chain.append(parent)
        current = parent


def mirror_owner(
    component: Mapping[str, Any], components: Mapping[str, Mapping[str, Any]]
) -> Mapping[str, Any] | None:
    """The outermost of ``component`` and what it attaches to that sets a plane:
    the one whose plane it mirrors across; None when it is single."""
    owner = None
    for item in (component, *_ancestors(component, components)):
        if own_plane(item) is not None:
            owner = item
    return owner


def inherited_owner(
    component: Mapping[str, Any], components: Mapping[str, Mapping[str, Any]]
) -> Mapping[str, Any] | None:
    """The outermost component ``component`` attaches to that sets a plane, which
    it mirrors with; None when nothing it attaches to is mirrored."""
    owner = None
    for item in _ancestors(component, components):
        if own_plane(item) is not None:
            owner = item
    return owner


def mirror_plane(
    component: Mapping[str, Any], components: Mapping[str, Mapping[str, Any]]
) -> str | None:
    """The plane ``component`` mirrors across, its own or the one it inherits;
    None when it is single."""
    owner = mirror_owner(component, components)
    return own_plane(owner) if owner is not None else None


def plane_conflict(
    component: Mapping[str, Any],
    plane: str | None,
    components: Mapping[str, Mapping[str, Any]],
) -> str | None:
    """Why ``component`` cannot set ``plane``; None when it can. It cannot take a
    plane other than one a component attached to it sets: a chain mirrors across
    one plane. (One that mirrors with what it attaches to sets none: its Symmetry
    is read-only.)"""
    if plane is None:
        return None
    name = component.get("name") or component.get("id")
    component_id = str(component.get("id") or "")
    for other in components.values():
        other_plane = own_plane(other)
        if other_plane is None or other_plane == plane:
            continue
        if any(str(a.get("id") or "") == component_id for a in _ancestors(other, components)):
            return (
                f"{other.get('name') or other.get('id')}, attached to {name}, mirrors "
                f"across {other_plane}; a chain mirrors across one plane"
            )
    return None


def reflect_point(point: tuple[float, float, float], plane: str) -> tuple[float, float, float]:
    """``point`` reflected across ``plane``."""
    axis = PLANES[plane]
    return (
        -point[0] if axis == 0 else point[0],
        -point[1] if axis == 1 else point[1],
        -point[2] if axis == 2 else point[2],
    )
