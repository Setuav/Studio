"""Toolbar commands for adding propulsors and battery packs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from plugins.electrical_propulsion.models.battery import (
    BatteryModel,
    battery_geometry,
    battery_pack,
)
from plugins.electrical_propulsion.models.propulsor import (
    PROPULSOR_TYPE,
    PropulsorModel,
    propulsor_mass,
)
from setuav_studio.api import StudioAPI, ToolbarContribution

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument

_BATTERY_TYPE = "org.setuav.core:battery"


class PropulsionCreationController:
    """Add propulsors and battery packs to the vehicle."""

    toolbar_ids = ("propulsion.add-propulsor", "propulsion.add-battery")

    def __init__(self, api: StudioAPI) -> None:
        self._api = api

    def contributions(self) -> tuple[ToolbarContribution, ...]:
        return (
            ToolbarContribution(
                id=self.toolbar_ids[0],
                title="Add Propulsor",
                callback=self.add_propulsor,
                icon="propulsion_propulsor",
                enabled_when=self._can_edit_project,
                group="model",
                order=150,
            ),
            ToolbarContribution(
                id=self.toolbar_ids[1],
                title="Add Battery",
                callback=self.add_battery,
                icon="propulsion_battery",
                enabled_when=self._can_edit_project,
                group="model",
                order=160,
            ),
        )

    def add_propulsor(self) -> None:
        """Add a propulsor; its motor and propeller are picked on their own pages."""
        self._add(PROPULSOR_TYPE)

    def add_battery(self) -> None:
        """Add a battery pack with the default chemistry and cell."""
        self._add(_BATTERY_TYPE)

    def _add(self, type_id: str) -> None:
        if not self._require_editable_project():
            return
        created = self._api.add_component(type_id)
        self._api.set_selection(created)
        self._api.show_status(f"Added {created['name']}", "success", 3000)

    def _can_edit_project(self) -> bool:
        project = self._api.project
        return project is not None and not project.read_only

    def _require_editable_project(self) -> bool:
        project = self._api.project
        if project is None:
            self._api.show_status("Open a project before adding propulsion components", "warning")
            return False
        if project.read_only:
            self._api.show_status("The project is read-only", "warning")
            return False
        return True


def new_propulsor(
    _project: ProjectDocument | None, _target: dict[str, Any] | None
) -> dict[str, Any]:
    """A propulsor with no motor or propeller picked yet: the ``create`` of its type."""
    params = PropulsorModel.default_parameters()
    return {
        "mass": propulsor_mass(params, 1),
        "transform": _origin_transform(),
        "parameters": params,
    }


def new_battery(_project: ProjectDocument | None, _target: dict[str, Any] | None) -> dict[str, Any]:
    """A battery pack with the default chemistry and cell: the ``create`` of its type."""
    params = BatteryModel.default_parameters()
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


__all__ = ["PropulsionCreationController", "new_battery", "new_propulsor"]
