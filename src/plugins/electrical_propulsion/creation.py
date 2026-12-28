"""What a new propulsor and a new battery pack hold."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from plugins.electrical_propulsion.battery import battery_geometry, battery_pack
from plugins.electrical_propulsion.components import Battery, Propulsor
from plugins.electrical_propulsion.propulsor import propulsor_mass

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument


def new_propulsor(
    _project: ProjectDocument | None, _target: dict[str, Any] | None
) -> dict[str, Any]:
    """A propulsor with no motor or propeller picked yet: the ``create`` of its type."""
    params = Propulsor.default_parameters()
    return {
        "mass": propulsor_mass(params, 1),
        "transform": _origin_transform(),
        "parameters": params,
    }


def new_battery(_project: ProjectDocument | None, _target: dict[str, Any] | None) -> dict[str, Any]:
    """A battery pack with the default chemistry and cell: the ``create`` of its type."""
    params = Battery.default_parameters()
    geom = battery_geometry(params)
    return {
        "mass": battery_pack(params).mass_g,
        "transform": _origin_transform(),
        "envelope": {
            "shape": "box",
            "size_mm": {
                "x": geom.length_mm,
                "y": geom.width_mm,
                "z": geom.height_mm,
            },
            "offset_mm": {"x": 0.0, "y": 0.0, "z": 0.0},
        },
        "parameters": params,
    }


def _origin_transform() -> dict[str, Any]:
    return {
        "position": {"x": 0.0, "y": 0.0, "z": 0.0},
        "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
    }


__all__ = ["new_battery", "new_propulsor"]
