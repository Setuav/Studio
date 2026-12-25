"""Toolbar commands for adding propulsors and battery packs."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from plugins.electrical_propulsion.battery import BATTERY_TYPE
from plugins.electrical_propulsion.propulsor import PROPULSOR_TYPE
from setuav_studio.api import StudioAPI, ToolbarContribution
from setuav_studio.ui.language import edit_refusal

translate = QCoreApplication.translate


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
        self._add(BATTERY_TYPE)

    def _add(self, type_id: str) -> None:
        if not self._require_editable_project():
            return
        created = self._api.add_component(type_id)
        self._api.set_selection(created)
        self._api.show_status(
            translate("PropulsionCreationController", "Added {name}").format(name=created["name"]),
            "success",
            3000,
        )

    def _can_edit_project(self) -> bool:
        return self._api.can_edit_project

    def _require_editable_project(self) -> bool:
        project = self._api.project
        if project is None:
            self._api.show_status(
                translate(
                    "PropulsionCreationController",
                    "Open a project before adding propulsion components",
                ),
                "warning",
            )
            return False
        if not self._api.can_edit_project:
            self._api.show_status(edit_refusal(self._api), "warning")
            return False
        return True


__all__ = ["PropulsionCreationController"]
