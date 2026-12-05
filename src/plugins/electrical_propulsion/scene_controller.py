"""PropulsionSceneController — Synchronizes electrical propulsion entities with StudioViewport."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from plugins.electrical_propulsion.models.propulsor import PROPULSOR_TYPE, has_propeller
from setuav_studio.ui.viewport import RingPrimitive, SceneObject, VisualPrimitive
from setuav_studio.utilities.mass_balance import resolve_mirror_frame
from setuav_studio.utilities.transform import (
    components_by_id,
    inverse_rotate_vector,
    resolve_world_transform,
    rotate_vector,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

PROPULSION_LAYER = "electrical_propulsion"
PROPULSION_LAYER_NAME = "Electrical Propulsion"


class PropulsionSceneController:
    """Draws every propulsor's propeller disk in the central StudioViewport."""

    def __init__(self, api: StudioAPI) -> None:
        self._api = api

    def sync(self, project: Any = None) -> None:
        """Rebuild propeller disk wire loop visualization in the central viewport."""
        viewport = self._api.viewport
        if viewport is None:
            return

        # Ensure the layer is registered and visible
        if not viewport.has_layer(PROPULSION_LAYER):
            viewport.add_layer(PROPULSION_LAYER, name=PROPULSION_LAYER_NAME, visible=True)

        doc = project if project is not None else self._api.project
        if doc is None:
            viewport.clear(layer=PROPULSION_LAYER)
            return

        comps = doc.data["components"]
        comps_by_id = components_by_id(comps)

        active_ids: set[str] = set()

        for comp in comps:
            if not isinstance(comp, dict):
                continue
            ctype = str(comp.get("type") or "")
            # A propulsor without a propeller yet has no disk to draw.
            if ctype != PROPULSOR_TYPE or not has_propeller(comp["parameters"]):
                continue

            comp_id = str(comp["id"])
            if not comp_id:
                continue

            active_ids.add(comp_id)
            comp_name = str(comp.get("name") or comp_id)

            world_pos, world_rot = resolve_world_transform(comp_id, comps_by_id)
            radius = float(comp["parameters"]["propeller_diameter"]) / 2.0

            # Propeller disk normal vector: local axis (1.0, 0.0, 0.0) rotated by world rotation
            normal = rotate_vector((1.0, 0.0, 0.0), world_rot)

            primitives: list[VisualPrimitive] = [
                RingPrimitive(
                    center=world_pos,
                    normal=normal,
                    radius=radius,
                    color=(1.0, 1.0, 1.0, 1.0),
                    segments=48,
                )
            ]

            mirror_frame = resolve_mirror_frame(comp, comps_by_id)
            if mirror_frame is not None:
                frame_pos, frame_rot = mirror_frame
                rel_pos = (
                    world_pos[0] - frame_pos[0],
                    world_pos[1] - frame_pos[1],
                    world_pos[2] - frame_pos[2],
                )
                local_pos = inverse_rotate_vector(rel_pos, frame_rot)
                mirrored_rel = rotate_vector((local_pos[0], -local_pos[1], local_pos[2]), frame_rot)
                mirrored_pos = (
                    frame_pos[0] + mirrored_rel[0],
                    frame_pos[1] + mirrored_rel[1],
                    frame_pos[2] + mirrored_rel[2],
                )
                local_normal = inverse_rotate_vector(normal, frame_rot)
                mirrored_normal = rotate_vector(
                    (local_normal[0], -local_normal[1], local_normal[2]), frame_rot
                )
                primitives.append(
                    RingPrimitive(
                        center=mirrored_pos,
                        normal=mirrored_normal,
                        radius=radius,
                        color=(1.0, 1.0, 1.0, 1.0),
                        segments=48,
                    )
                )

            obj = SceneObject(
                object_id=comp_id,
                component_id=comp_id,
                layer=PROPULSION_LAYER,
                name=comp_name,
                primitives=primitives,
            )
            viewport.add_object(obj)

        existing_ids = set(viewport.object_ids(layer=PROPULSION_LAYER))
        for removed_id in existing_ids - active_ids:
            viewport.remove(removed_id)

    def on_project_changed(self, project: Any) -> None:
        self.sync(project)

    def on_project_content_changed(self, project: Any) -> None:
        self.sync(project)

    def dispose(self) -> None:
        """Clean up propulsion objects from viewport."""
        viewport = self._api.viewport
        if viewport is not None:
            viewport.clear(layer=PROPULSION_LAYER)
