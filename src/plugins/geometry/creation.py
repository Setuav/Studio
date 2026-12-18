"""Geometry component creation commands exposed by the Geometry plugin."""

from __future__ import annotations

import math
from typing import Any

from setuav_studio.api import ComponentMenuItemContribution, StudioAPI, ToolbarContribution

from .engine.anchor import (
    new_boom_station_anchor,
    new_fuselage_tail_anchor,
    new_wing_surface_anchor,
)
from .engine.boom_geometry import BOOM_DEFAULTS, new_boom_geometry
from .engine.fuselage_geometry import create_default_section
from .engine.lifting_surface_layout import DEFAULT_ACTIVE_DRIVERS, build_profiles
from .engine.lifting_surface_root_fairing import new_root_fairing_geometry
from .engine.lifting_surface_tips import new_tip_cap_geometry
from .engine.pod_geometry import new_pod_geometry, pod_extent_mm

_FUSELAGE_TYPE = "org.setuav.core:fuselage"
_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_CONTROL_SURFACE_TYPE = "org.setuav.core:control-surface"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"
_TIP_CAP_TYPE = "org.setuav.core:tip-cap"
_BOOM_TYPE = "org.setuav.core:boom"
_POD_TYPE = "org.setuav.core:pod"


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
            from .engine.lifting_surface_root_fairing import is_attached_to_body

            editable = self._can_edit_project()
            has_fairing = self._has_child_subpart(comp_id, _ROOT_FAIRING_TYPE)
            has_tip_cap = self._has_child_subpart(comp_id, _TIP_CAP_TYPE)
            on_body = is_attached_to_body(component, self._components())
            return (
                ComponentMenuItemContribution(
                    title="Add",
                    icon="add",
                    enabled=editable,
                    children=(
                        ComponentMenuItemContribution(
                            title="Control Surface",
                            icon="geometry_add_control_surface",
                            callback=lambda: self.add_control_surface(comp_id),
                            enabled=editable,
                        ),
                        ComponentMenuItemContribution(
                            title="Root Extension",
                            icon="geometry_add_root_fairing",
                            callback=lambda: self.add_root_fairing(comp_id),
                            enabled=editable and on_body and not has_fairing,
                        ),
                        ComponentMenuItemContribution(
                            title="Tip Cap",
                            icon="geometry_add_winglet",
                            callback=lambda: self.add_tip_cap(comp_id),
                            enabled=editable and not has_tip_cap,
                        ),
                    ),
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
        from .ui.editors.fuselage.scale_dialog import open_scale_fuselage_dialog

        open_scale_fuselage_dialog(self._api, component)

    def add_fuselage(self) -> None:
        if not self._require_editable_project():
            return
        project = self._api.project
        if project is None:
            return
        component_id, name = self._unique_identity("fuselage", "Fuselage")
        sections = [
            create_default_section(0.0, "circle"),
            create_default_section(140.0, "circle"),
            create_default_section(600.0, "circle"),
        ]
        for section, diameter in zip(sections, (25.0, 120.0, 35.0), strict=True):
            section["profile"]["diameter"] = diameter
        component = {
            "kind": "component",
            "id": component_id,
            "name": name,
            "type": _FUSELAGE_TYPE,
            "mass": 350.0,
            "transform": {
                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "envelope": {
                "shape": "trapezoid",
                "size_mm": {"x": 600.0, "y": 120.0, "z": 120.0},
                "offset_mm": {"x": 300.0, "y": 0.0, "z": 0.0},
            },
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "loft": {"method": "smooth"},
                            "sections": sections,
                        }
                    ]
                }
            },
        }
        self._append_component(component, "Add fuselage")

    def add_lifting_surface(self) -> None:
        """Add a mirrored wing attached to the first fuselage, to be customized."""
        if not self._require_editable_project():
            return
        project = self._api.project
        if project is None:
            return
        span, root_chord, tip_chord, airfoil, mass, thickness = (
            500.0,
            220.0,
            110.0,
            "2412",
            250.0,
            26.0,
        )
        component_id, name = self._unique_identity("lifting-surface", "Lifting Surface")
        attach_to = self._first_component_id(_FUSELAGE_TYPE)
        component = {
            "kind": "component",
            "id": component_id,
            "name": name,
            "type": _LIFTING_SURFACE_TYPE,
            **({"attach_to": attach_to} if attach_to else {}),
            "mass": mass,
            "transform": {
                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "envelope": {
                "shape": "box",
                "size_mm": {"x": root_chord, "y": span * 2.0, "z": thickness},
                "offset_mm": {"x": root_chord / 2.0, "y": 0.0, "z": 0.0},
            },
            "parameters": {
                "geometry": self._wing_geometry(True, span, root_chord, tip_chord, airfoil)
            },
        }
        self._append_component(component, "Add lifting surface")

    def add_boom(self) -> None:
        """Add a boom anchored to the first lifting surface (twin) or fuselage tail (single)."""
        if not self._require_editable_project():
            return
        project = self._api.project
        if project is None:
            return
        component_id, name = self._unique_identity("boom", "Boom")
        wing_id = self._first_component_id(_LIFTING_SURFACE_TYPE)
        fuselage_id = self._first_component_id(_FUSELAGE_TYPE)

        attach_to: str | None = None
        anchor: dict[str, Any] | None = None
        symmetry = "bilateral"
        mirror = True
        pos_init = {"x": 200.0, "y": 220.0, "z": 0.0}
        if wing_id is not None:
            attach_to = wing_id
            anchor = new_wing_surface_anchor(
                eta=0.35,
                chord_ref="chord_fraction",
                chord_fraction=0.5,
                side="lower",
            )
            symmetry = "auto"
            mirror = True
        elif fuselage_id is not None:
            attach_to = fuselage_id
            anchor = new_fuselage_tail_anchor(offset=(-50.0, 0.0, 0.0))
            symmetry = "auto"
            mirror = False
            pos_init = {"x": 0.0, "y": 0.0, "z": 0.0}

        boom_geom = new_boom_geometry(symmetry=symmetry, mirror=mirror)
        component = {
            "kind": "component",
            "id": component_id,
            "name": name,
            "type": _BOOM_TYPE,
            **({"attach_to": attach_to} if attach_to else {}),
            **({"anchor": anchor} if anchor else {}),
            "mass": 80.0,
            "transform": {
                "position": pos_init,
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "envelope": {
                "shape": "trapezoid",
                "size_mm": {
                    "x": BOOM_DEFAULTS.length,
                    "y": BOOM_DEFAULTS.diameter,
                    "z": BOOM_DEFAULTS.diameter,
                },
                "offset_mm": {
                    "x": BOOM_DEFAULTS.length * 0.5 - BOOM_DEFAULTS.forward_extension,
                    "y": 0.0,
                    "z": 0.0,
                },
            },
            "parameters": {"geometry": boom_geom},
        }
        self._append_component(component, "Add boom")

    def add_pod(self) -> None:
        """Add an axial pod / nacelle anchored to the first wing, boom, or free at origin."""
        if not self._require_editable_project():
            return
        project = self._api.project
        if project is None:
            return
        component_id, name = self._unique_identity("pod", "Pod")
        wing_id = self._first_component_id(_LIFTING_SURFACE_TYPE)
        boom_id = self._first_component_id(_BOOM_TYPE)

        attach_to: str | None = None
        anchor: dict[str, Any] | None = None
        symmetry = "single"
        mirror = False
        pos_init = {"x": 0.0, "y": 0.0, "z": 0.0}
        if wing_id is not None:
            attach_to = wing_id
            anchor = new_wing_surface_anchor(
                eta=0.35,
                chord_ref="leading_edge",
                side="lower",
                offset=(-40.0, 0.0, 0.0),
            )
            symmetry = "auto"
            mirror = True
        elif boom_id is not None:
            attach_to = boom_id
            anchor = new_boom_station_anchor(fraction=1.0)
            symmetry = "auto"
            boom = self._find_component(boom_id)
            boom_geom = (
                boom.get("parameters", {}).get("geometry", {}) if isinstance(boom, dict) else {}
            )
            mirror = bool(boom_geom.get("mirror", False))

        pod_geom = new_pod_geometry(symmetry=symmetry, mirror=mirror)
        length_x, width_y, height_z, center_x = pod_extent_mm(pod_geom)
        component = {
            "kind": "component",
            "id": component_id,
            "name": name,
            "type": _POD_TYPE,
            **({"attach_to": attach_to} if attach_to else {}),
            **({"anchor": anchor} if anchor else {}),
            "mass": 90.0,
            "transform": {
                "position": pos_init,
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "envelope": {
                "shape": "trapezoid",
                "size_mm": {
                    "x": round(length_x, 1),
                    "y": round(width_y, 1),
                    "z": round(height_z, 1),
                },
                "offset_mm": {
                    "x": round(center_x, 1),
                    "y": 0.0,
                    "z": 0.0,
                },
            },
            "parameters": {"geometry": pod_geom},
        }
        self._append_component(component, "Add pod")

    def add_control_surface(self, surface_id: str | None = None) -> None:
        """Add an aileron to the given or selected lifting surface, to be customized."""
        if not self._require_editable_project():
            return
        surface = (
            self._lifting_surface_by_id(surface_id)
            if isinstance(surface_id, str)
            else self._selected_lifting_surface()
        )
        if surface is None:
            self._api.show_status(
                "Select a lifting surface before adding a control surface",
                "warning",
                4000,
            )
            return

        surface_id = str(surface["id"])
        component_id, name = self._unique_identity(
            f"{surface_id}-control-surface",
            "Control Surface",
        )
        semi_span, root_chord = self._lifting_surface_size(surface)
        eta_start = 0.4
        eta_end = 0.85
        chord_fraction = 0.25
        component = {
            "kind": "component",
            "id": component_id,
            "name": name,
            "type": _CONTROL_SURFACE_TYPE,
            "attach_to": surface_id,
            "mass": 25.0,
            "transform": {
                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "envelope": {
                "shape": "box",
                "size_mm": {
                    "x": round(max(root_chord * chord_fraction, 10.0), 1),
                    "y": round(max(semi_span * (eta_end - eta_start), 20.0), 1),
                    "z": 15.0,
                },
                "offset_mm": {
                    "x": round(root_chord * (1.0 - chord_fraction / 2.0), 1),
                    "y": round(semi_span * (eta_start + eta_end) / 2.0, 1),
                    "z": 0.0,
                },
            },
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "span_start": round(semi_span * eta_start, 1),
                    "span_end": round(semi_span * eta_end, 1),
                    "eta_start": eta_start,
                    "eta_end": eta_end,
                    "chord_fraction": chord_fraction,
                    "chord": round(root_chord * chord_fraction, 1),
                    "hinge_mode": "constant_ratio",
                    "hinge_sweep": 0.0,
                    "deflection": 0.0,
                    "symmetry_mode": "auto",
                }
            },
        }
        self._append_component(component, "Add control surface")

    def add_root_fairing(
        self,
        surface_id: str | None = None,
        fairing_type: str = "fairing",
    ) -> None:
        """Add a Root Extension subpart attached to the given or selected lifting surface."""
        from .engine.lifting_surface_root_fairing import is_attached_to_body

        if not self._require_editable_project():
            return
        surface = (
            self._lifting_surface_by_id(surface_id)
            if isinstance(surface_id, str)
            else self._selected_lifting_surface()
        )
        if surface is None:
            self._api.show_status(
                "Select a lifting surface before adding a root extension",
                "warning",
                4000,
            )
            return
        if not is_attached_to_body(surface, self._components()):
            self._api.show_status(
                "Attach the lifting surface to a fuselage before adding a root extension",
                "warning",
                4000,
            )
            return

        target_id = str(surface["id"])
        if self._has_child_subpart(target_id, _ROOT_FAIRING_TYPE):
            self._api.show_status(
                "This lifting surface already has a root extension",
                "warning",
                4000,
            )
            return

        component_id, name = self._unique_identity(
            f"{target_id}-root-extension",
            "Root Extension",
        )
        component = {
            "kind": "component",
            "id": component_id,
            "name": name,
            "type": _ROOT_FAIRING_TYPE,
            "attach_to": target_id,
            "parameters": {
                "geometry": new_root_fairing_geometry(fairing_type),
            },
        }
        self._append_component(component, "Add root extension")

    def add_tip_cap(self, surface_id: str | None = None) -> None:
        """Add a Tip Cap subpart attached to the given or selected lifting surface."""
        if not self._require_editable_project():
            return
        surface = (
            self._lifting_surface_by_id(surface_id)
            if isinstance(surface_id, str)
            else self._selected_lifting_surface()
        )
        if surface is None:
            self._api.show_status(
                "Select a lifting surface before adding a tip cap",
                "warning",
                4000,
            )
            return

        target_id = str(surface["id"])
        if self._has_child_subpart(target_id, _TIP_CAP_TYPE):
            self._api.show_status(
                "This lifting surface already has a tip cap",
                "warning",
                4000,
            )
            return

        component_id, name = self._unique_identity(
            f"{target_id}-tip-cap",
            "Tip Cap",
        )
        component = {
            "kind": "component",
            "id": component_id,
            "name": name,
            "type": _TIP_CAP_TYPE,
            "attach_to": target_id,
            "parameters": {
                "geometry": new_tip_cap_geometry(),
            },
        }
        self._append_component(component, "Add tip cap")

    def _has_child_subpart(self, surface_id: str, subpart_type: str) -> bool:
        return any(
            item.get("type") == subpart_type and item.get("attach_to") == surface_id
            for item in self._components()
        )

    def _can_edit_project(self) -> bool:
        project = self._api.project
        return project is not None and not project.read_only

    def _can_add_control_surface(self) -> bool:
        return self._can_edit_project() and self._selected_lifting_surface() is not None

    def _require_editable_project(self) -> bool:
        project = self._api.project
        if project is None:
            self._api.show_status("Open a project before adding geometry", "warning")
            return False
        if project.read_only:
            self._api.show_status("The project is read-only", "warning")
            return False
        components = project.data.get("components")
        if not isinstance(components, list):
            self._api.show_status("Project components are invalid", "error")
            return False
        return True

    def _append_component(
        self,
        component: dict[str, Any],
        description: str,
    ) -> None:
        project = self._api.project
        if project is None:
            return

        def change() -> None:
            components = project.data.get("components")
            if isinstance(components, list):
                components.append(component)

        self._api.edit_project(description, change)
        created = self._find_component(str(component["id"]))
        if created is not None:
            self._api.set_selection(created)
            self._api.show_status(f"Created {component['name']}", "success", 3000)

    def _unique_identity(
        self,
        base_id: str,
        base_name: str,
    ) -> tuple[str, str]:
        elements = self._components()
        ids = {str(item["id"]) for item in elements}
        names = {str(item.get("name") or "") for item in elements}
        if base_id not in ids and base_name not in names:
            return base_id, base_name
        suffix = 2
        while f"{base_id}-{suffix}" in ids or f"{base_name} {suffix}" in names:
            suffix += 1
        return f"{base_id}-{suffix}", f"{base_name} {suffix}"

    def _first_component_id(self, component_type: str) -> str | None:
        for component in self._components():
            if component.get("type") == component_type:
                component_id = component.get("id")
                if isinstance(component_id, str) and component_id:
                    return component_id
        return None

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

    @staticmethod
    def _wing_geometry(
        mirrored: bool, span: float, root_chord: float, tip_chord: float, airfoil: str
    ) -> dict[str, Any]:
        """One straight-leading-edge section from the root to the tip."""
        sweep_location = 0.25
        # The leading edge stays straight, so the sweep-location line follows the taper.
        sweep = math.degrees(math.atan(sweep_location * (tip_chord - root_chord) / span))
        root = {"chord": root_chord, "airfoil": airfoil}
        sections = [
            {
                "span": span,
                "sweep": sweep,
                "dihedral": 0.0,
                "twist": 0.0,
                "tip": {"chord": tip_chord, "airfoil": airfoil},
            }
        ]
        return {
            "mirror": mirrored,
            "sweep_location": sweep_location,
            "twist_location": 0.25,
            "section_align": "xz",
            "planform": {"active_drivers": list(DEFAULT_ACTIVE_DRIVERS)},
            "root": root,
            "sections": sections,
            "profiles": build_profiles(root, sections, sweep_location, "xz"),
        }

    @staticmethod
    def _lifting_surface_size(component: dict[str, Any]) -> tuple[float, float]:
        """Return the semi-span and root chord of a lifting surface's profile stations."""
        profiles = component["parameters"]["geometry"]["profiles"]
        if len(profiles) < 2:
            raise ValueError(
                f"Lifting surface '{component['id']}' needs two profile stations, "
                f"got {len(profiles)}."
            )
        spans = [float(profile["position"]["y"]) for profile in profiles]
        return max(spans) - min(spans), float(profiles[0]["chord"])


__all__ = [
    "AirframeCreationController",
]
