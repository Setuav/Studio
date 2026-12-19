"""Fields shared by several geometry component types."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def geometry_of(component: Mapping[str, Any]) -> Mapping[str, Any]:
    """The ``parameters.geometry`` of a component; empty when it has none."""
    parameters = component.get("parameters")
    geometry = parameters.get("geometry") if isinstance(parameters, Mapping) else None
    return geometry if isinstance(geometry, Mapping) else {}
