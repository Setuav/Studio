"""The display color of project components.

A component may carry ``"color": "#RRGGBB"``. Without one, a subpart (a control
surface, a tip cap, ...) is drawn in the color of the component it is part of,
and any other component in :data:`DEFAULT_COMPONENT_COLOR`.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Any

DEFAULT_COMPONENT_COLOR = "#B4B9C0"

_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


def is_hex_color(value: object) -> bool:
    """Whether ``value`` is a ``#RRGGBB`` color string."""
    return isinstance(value, str) and _HEX_COLOR.fullmatch(value) is not None


def hex_to_rgb(color: str) -> tuple[float, float, float]:
    """``#RRGGBB`` as red, green and blue from 0 to 1."""
    if not is_hex_color(color):
        raise ValueError(f"Expected a #RRGGBB color, got {color!r}")
    return (int(color[1:3], 16) / 255.0, int(color[3:5], 16) / 255.0, int(color[5:7], 16) / 255.0)


def component_color(
    component: Mapping[str, Any],
    components: Mapping[str, Mapping[str, Any]] | None = None,
    subpart_types: Collection[str] = (),
) -> str:
    """The ``#RRGGBB`` color ``component`` is drawn in.

    ``components`` maps each project component's id to it; a component of one
    of ``subpart_types`` without a color of its own takes the color of the
    component it attaches to there.
    """
    color = component.get("color")
    if color is None:
        owner = (components or {}).get(str(component.get("attach_to")))
        if component.get("type") in subpart_types and owner is not None:
            return component_color(owner, components, subpart_types)
        return DEFAULT_COMPONENT_COLOR
    if not is_hex_color(color):
        raise ValueError(f"Component {component.get('id')!r} has an invalid color {color!r}")
    return str(color).upper()


__all__ = [
    "DEFAULT_COMPONENT_COLOR",
    "component_color",
    "hex_to_rgb",
    "is_hex_color",
]
