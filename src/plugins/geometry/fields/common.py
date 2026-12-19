"""Fields shared by several geometry component types."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from setuav_studio.api import ParameterField


def geometry_of(component: Mapping[str, Any]) -> Mapping[str, Any]:
    """The ``parameters.geometry`` of a component; empty when it has none."""
    parameters = component.get("parameters")
    geometry = parameters.get("geometry") if isinstance(parameters, Mapping) else None
    return geometry if isinstance(geometry, Mapping) else {}


def _symmetry(component: Mapping[str, Any], _components: Any) -> str:
    geometry = geometry_of(component)
    symmetry = geometry.get("symmetry")
    if symmetry is None:
        return "bilateral" if geometry.get("mirror") is True else "single"
    return str(symmetry)


def _set_symmetry(component: dict[str, Any], value: Any, _components: Any) -> None:
    geometry = component.setdefault("parameters", {}).setdefault("geometry", {})
    geometry["symmetry"] = value
    if value in ("bilateral", "single"):
        geometry["mirror"] = value == "bilateral"


# Whether a boom or pod is mirrored: as its parent, or set; a set one mirrors or not.
SYMMETRY = ParameterField(
    key="symmetry",
    label="Symmetry",
    field_type=str,
    default="auto",
    options=(("auto", "Follow Parent"), ("bilateral", "Bilateral"), ("single", "Single")),
    allow_formula=False,
    path="geometry.symmetry",
    measure=_symmetry,
    apply=_set_symmetry,
)
