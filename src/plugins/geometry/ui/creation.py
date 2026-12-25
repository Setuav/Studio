"""The Geometry plugin's commands that add components: the toolbar and the menus.

What a new component holds comes from its type's ``create`` (``creators``);
these commands only pick where it goes from the selection and tell the user.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QCoreApplication

from setuav_studio.api import ComponentMenuItemContribution, StudioAPI, ToolbarContribution
from setuav_studio.ui.language import edit_refusal

from ..creators import (
    BOOM_TYPE as _BOOM_TYPE,
)
from ..creators import (
    CONTROL_SURFACE_TYPE as _CONTROL_SURFACE_TYPE,
)
from ..creators import (
    FUSELAGE_TYPE as _FUSELAGE_TYPE,
)
from ..creators import (
    LIFTING_SURFACE_TYPE as _LIFTING_SURFACE_TYPE,
)
from ..creators import (
    POD_TYPE as _POD_TYPE,
)
from ..creators import (
    ROOT_FAIRING_TYPE as _ROOT_FAIRING_TYPE,
)
from ..creators import (
    TIP_CAP_TYPE as _TIP_CAP_TYPE,
)

translate = QCoreApplication.translate


class AirframeCreationController:
    """Create valid starter geometry and publish it through the Studio API."""

    toolbar_ids = (
        "airframe.create-fuselage",
        "airframe.create-lifting-surface",
        "airframe.create-control-surface",
        "airframe.create-pod",
        "airframe.create-boom",
    )

    def __init__(self, api: StudioAPI) -> None:
        self._api = api

    def contributions(self) -> tuple[ToolbarContribution, ...]:
        return (
            ToolbarContribution(
                id=self.toolbar_ids[0],
                title="Add Fuselage",
                callback=self.add_fuselage,
                icon="geometry_add_fuselage",
                enabled_when=self._can_edit_project,
                group="model",
                order=100,
            ),
            ToolbarContribution(
                id=self.toolbar_ids[1],
                title="Add Lifting Surface",
                callback=self.add_lifting_surface,
                icon="geometry_add_lifting_surface",
                enabled_when=self._can_edit_project,
                group="model",
                order=110,
            ),
            ToolbarContribution(
                id=self.toolbar_ids[2],
                title="Add Control Surface",
                callback=self.add_control_surface,
                icon="geometry_add_control_surface",
                enabled_when=self._can_add_control_surface,
                group="model",
                order=120,
            ),
            ToolbarContribution(
                id=self.toolbar_ids[3],
                title="Add Pod",
                callback=self.add_pod,
                icon="geometry_add_pod",
                enabled_when=self._can_edit_project,
                group="model",
                order=130,
            ),
            ToolbarContribution(
                id=self.toolbar_ids[4],
                title="Add Boom",
                callback=self.add_boom,
                icon="geometry_add_boom",
                enabled_when=self._can_edit_project,
                group="model",
                order=140,
            ),
        )

    def component_menu_items(
        self,
        component: dict[str, Any],
    ) -> tuple[ComponentMenuItemContribution, ...]:
        if component.get("kind") == "instance":
            return ()
        comp_id = str(component.get("id") or "")
        if not comp_id:
            return ()
        comp_type = component.get("type")
        if comp_type == _LIFTING_SURFACE_TYPE:
            from ..engine.lifting_surface_root_fairing import is_attached_to_body

            editable = self._can_edit_project()
            has_fairing = self._has_child_subpart(comp_id, _ROOT_FAIRING_TYPE)
            has_tip_cap = self._has_child_subpart(comp_id, _TIP_CAP_TYPE)
            on_body = is_attached_to_body(component, self._components())
            return (
                ComponentMenuItemContribution(
                    title="Control Surface",
                    icon="geometry_add_control_surface",
                    callback=lambda: self.add_control_surface(comp_id),
                    enabled=editable,
                    adds=True,
                ),
                ComponentMenuItemContribution(
                    title="Root Extension",
                    icon="geometry_add_root_fairing",
                    callback=lambda: self.add_root_fairing(comp_id),
                    enabled=editable and on_body and not has_fairing,
                    adds=True,
                ),
                ComponentMenuItemContribution(
                    title="Tip Cap",
                    icon="geometry_add_winglet",
                    callback=lambda: self.add_tip_cap(comp_id),
                    enabled=editable and not has_tip_cap,
                    adds=True,
                ),
            )
        if comp_type == _FUSELAGE_TYPE:
            return (
                ComponentMenuItemContribution(
                    title="Scale…",
                    icon="maximize",
                    callback=lambda: self.scale_fuselage(comp_id),
                    enabled=self._can_edit_project(),
                ),
            )
        return ()

    def scale_fuselage(self, fuselage_id: str) -> None:
        """Open the fuselage scaling dialog for the given fuselage component."""
        component = self._find_component(fuselage_id)
        if component is None or component.get("type") != _FUSELAGE_TYPE:
            return
        from .editors.fuselage.scale_dialog import open_scale_fuselage_dialog

        open_scale_fuselage_dialog(self._api, component)

    def add_fuselage(self) -> None:
        self._add(_FUSELAGE_TYPE)

    def add_lifting_surface(self) -> None:
        """Add a mirrored wing attached to the first fuselage, to be customized."""
        self._add(_LIFTING_SURFACE_TYPE)

    def add_boom(self) -> None:
        """Add a boom anchored to the first lifting surface (twin) or fuselage tail (single)."""
        self._add(_BOOM_TYPE)

    def add_pod(self) -> None:
        """Add an axial pod / nacelle anchored to the first wing, boom, or free at origin."""
        self._add(_POD_TYPE)

    def add_control_surface(self, surface_id: str | None = None) -> None:
        """Add an aileron to the given or selected lifting surface, to be customized."""
        self._add_to_surface(
            _CONTROL_SURFACE_TYPE,
            surface_id,
            translate("AirframeCreationController", "control surface"),
        )

    def add_root_fairing(self, surface_id: str | None = None) -> None:
        """Add a Root Extension subpart attached to the given or selected lifting surface."""
        self._add_to_surface(
            _ROOT_FAIRING_TYPE,
            surface_id,
            translate("AirframeCreationController", "root extension"),
        )

    def add_tip_cap(self, surface_id: str | None = None) -> None:
        """Add a Tip Cap subpart attached to the given or selected lifting surface."""
        self._add_to_surface(
            _TIP_CAP_TYPE, surface_id, translate("AirframeCreationController", "tip cap")
        )

    def _add_to_surface(self, type_id: str, surface_id: str | None, part: str) -> None:
        surface = (
            self._lifting_surface_by_id(surface_id)
            if isinstance(surface_id, str)
            else self._selected_lifting_surface()
        )
        if surface is None:
            self._api.show_status(
                translate(
                    "AirframeCreationController", "Select a lifting surface before adding a {part}"
                ).format(part=part),
                "warning",
                4000,
            )
            return
        self._add(type_id, str(surface["id"]))

    def _add(self, type_id: str, attach_to: str | None = None) -> None:
        """Add a component of ``type_id``, select it and tell the user; a component that
        cannot go there is told too."""
        if not self._require_editable_project():
            return
        try:
            created = self._api.add_component(type_id, attach_to)
        except ValueError as error:
            self._api.show_status(str(error), "warning", 4000)
            return
        self._api.set_selection(created)
        self._api.show_status(
            translate("AirframeCreationController", "Created {name}").format(name=created["name"]),
            "success",
            3000,
        )

    def _has_child_subpart(self, surface_id: str, subpart_type: str) -> bool:
        return any(
            item.get("type") == subpart_type and item.get("attach_to") == surface_id
            for item in self._components()
        )

    def _can_edit_project(self) -> bool:
        return self._api.can_edit_project

    def _can_add_control_surface(self) -> bool:
        return self._can_edit_project() and self._selected_lifting_surface() is not None

    def _require_editable_project(self) -> bool:
        project = self._api.project
        if project is None:
            self._api.show_status(
                translate("AirframeCreationController", "Open a project before adding geometry"),
                "warning",
            )
            return False
        if not self._api.can_edit_project:
            self._api.show_status(edit_refusal(self._api), "warning")
            return False
        components = project.data.get("components")
        if not isinstance(components, list):
            self._api.show_status(
                translate("AirframeCreationController", "Project components are invalid"), "error"
            )
            return False
        return True

    def _lifting_surface_by_id(self, surface_id: str) -> dict[str, Any] | None:
        component = self._find_component(surface_id)
        if component is not None and component.get("type") == _LIFTING_SURFACE_TYPE:
            return component
        return None

    def _selected_lifting_surface(self) -> dict[str, Any] | None:
        selection = self._api.current_selection
        if not isinstance(selection, dict) or selection.get("type") != _LIFTING_SURFACE_TYPE:
            return None
        selection_id = selection.get("id")
        for component in self._components():
            if component.get("id") == selection_id:
                return component
        return None

    def _find_component(self, component_id: str) -> dict[str, Any] | None:
        return next(
            (item for item in self._components() if item.get("id") == component_id),
            None,
        )

    def _components(self) -> list[dict[str, Any]]:
        project = self._api.project
        if project is None:
            return []
        components = project.data.get("components")
        if not isinstance(components, list):
            return []
        return [item for item in components if isinstance(item, dict)]


__all__ = [
    "AirframeCreationController",
]
