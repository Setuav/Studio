"""PropulsionSceneController — Synchronizes electrical propulsion entities with StudioViewport."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from plugins.electrical_propulsion.models.propulsor import PROPULSOR_TYPE, has_propeller
from plugins.electrical_propulsion.shapes import Shape, propulsor_shapes
from setuav_studio.model.appearance import hex_to_rgb, is_hex_color
from setuav_studio.ui.viewport import LoftPrimitive, RingPrimitive, SceneObject, VisualPrimitive
from setuav_studio.utilities.mass_balance import resolve_mirror_frame
from setuav_studio.utilities.transform import (
    Point3D,
    Rotation3D,
    components_by_id,
    euler_to_matrix,
    inverse_rotate_vector,
    resolve_world_transform,
    rotate_vector,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

PROPULSION_LAYER = "electrical_propulsion"
PROPULSION_LAYER_NAME = "Electrical Propulsion"


class _Placement:
    """Takes points and directions from a propulsor's frame to the world."""

    def __init__(self, position: Point3D, rotation: Rotation3D) -> None:
        self._position = position
        self._rotation = euler_to_matrix(*rotation)

    def point(self, point: Point3D) -> Point3D:
        turned = rotate_vector(point, self._rotation)
        return (
            turned[0] + self._position[0],
            turned[1] + self._position[1],
            turned[2] + self._position[2],
        )

    def direction(self, direction: Point3D) -> Point3D:
        return rotate_vector(direction, self._rotation)


class _MirroredPlacement(_Placement):
    """A placement reflected in the XZ plane of the frame at ``frame``."""

    def __init__(self, placement: _Placement, frame: tuple[Point3D, Rotation3D]) -> None:
        super().__init__(*frame)
        self._placement = placement

    def point(self, point: Point3D) -> Point3D:
        x, y, z = self._placement.point(point)
        px, py, pz = self._position
        local = inverse_rotate_vector((x - px, y - py, z - pz), self._rotation)
        return super().point((local[0], -local[1], local[2]))

    def direction(self, direction: Point3D) -> Point3D:
        local = inverse_rotate_vector(self._placement.direction(direction), self._rotation)
        return rotate_vector((local[0], -local[1], local[2]), self._rotation)


def _propulsor_primitives(
    component: dict[str, Any], by_id: dict[str, dict[str, Any]]
) -> list[VisualPrimitive]:
    """The propeller disk, propeller and motor of each unit, in world coordinates."""
    parameters = component["parameters"]
    placements = [_Placement(*resolve_world_transform(str(component["id"]), by_id))]
    # Thrust points forward (-X); with the propeller behind its motor that is toward the motor.
    pusher = placements[0].direction((1.0, 0.0, 0.0))[0] < 0.0
    frame = resolve_mirror_frame(component, by_id)
    if frame is not None:
        placements.append(_MirroredPlacement(placements[0], frame))

    primitives: list[VisualPrimitive] = []
    if has_propeller(parameters):
        raw_ring_color = component.get("color")
        ring_color = (
            (*hex_to_rgb(str(raw_ring_color)), 1.0)
            if is_hex_color(raw_ring_color)
            else (1.0, 1.0, 1.0, 1.0)
        )
        primitives.extend(
            RingPrimitive(
                center=placement.point((0.0, 0.0, 0.0)),
                normal=placement.direction((1.0, 0.0, 0.0)),
                radius=float(parameters["propeller_diameter"]) / 2.0,
                color=ring_color,
                segments=48,
            )
            for placement in placements
        )
    shapes = propulsor_shapes(parameters, pusher=pusher)
    primitives.extend(_placed(shape, placement) for placement in placements for shape in shapes)
    return primitives


def _placed(shape: Shape, placement: _Placement) -> Shape:
    if isinstance(shape, LoftPrimitive):
        return replace(
            shape,
            sections=tuple(
                tuple(placement.point(point) for point in section) for section in shape.sections
            ),
        )
    assert shape.normals is not None
    return replace(
        shape,
        triangles=tuple(
            (placement.point(a), placement.point(b), placement.point(c))
            for a, b, c in shape.triangles
        ),
        normals=tuple(
            (placement.direction(a), placement.direction(b), placement.direction(c))
            for a, b, c in shape.normals
        ),
    )


class PropulsionSceneController:
    """Draws every propulsor's motor, propeller and propeller disk in the StudioViewport."""

    def __init__(self, api: StudioAPI) -> None:
        self._api = api

    def sync(self, project: Any = None) -> None:
        """Rebuild the propulsors in the central viewport."""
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
            if ctype != PROPULSOR_TYPE:
                continue

            comp_id = str(comp["id"])
            primitives = _propulsor_primitives(comp, comps_by_id)
            # Without a propeller and a motor geometry there is nothing to draw.
            if not primitives:
                continue

            active_ids.add(comp_id)
            viewport.add_object(
                SceneObject(
                    object_id=comp_id,
                    component_id=comp_id,
                    layer=PROPULSION_LAYER,
                    name=str(comp.get("name") or comp_id),
                    primitives=primitives,
                    # Motor and propeller always keep their own part colors; component
                    # color applies exclusively to the propeller disk ring above.
                    own_colors=True,
                )
            )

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
