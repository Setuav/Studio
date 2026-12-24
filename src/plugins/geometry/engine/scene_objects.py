"""The airframe's scene objects, the 3D Viewer layer Studio keeps in step with the project."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from setuav_studio.scene import (
    LoftGeometry,
    LoftPrimitive,
    SceneObject,
    SurfaceMeshGeometry,
    TrianglesPrimitive,
    VisualPrimitive,
)

if TYPE_CHECKING:
    from .scene import GeometryProvider

GEOMETRY_LAYER = "geometry"
GEOMETRY_LAYER_NAME = "Geometry"


def _collect_primitives(
    lofts: Iterable[LoftGeometry],
    meshes: Iterable[SurfaceMeshGeometry] = (),
) -> tuple[dict[str, list[VisualPrimitive]], dict[str, str]]:
    """The loft and trimmed-surface primitives of each scene object, and the component each draws."""
    primitives: dict[str, list[VisualPrimitive]] = {}
    owners: dict[str, str] = {}
    for loft in lofts:
        if len(loft.sections) < 2:
            continue
        primitives.setdefault(loft.component_id, []).append(
            LoftPrimitive(
                sections=tuple(section.points for section in loft.sections),
                interpolation=loft.interpolation,
                station_spacing=loft.station_spacing,
                closed_ends=loft.closed_ends,
                wireframe=loft.wireframe,
                solid=loft.solid,
                feature_wire=loft.feature_wire,
                feature_rails=loft.feature_rails,
                section_stations=tuple(section.is_station for section in loft.sections),
                start_normals=loft.start_normals,
                wire_start_section=loft.wire_start_section,
            )
        )
        owners[loft.component_id] = loft.owner_id
    for mesh in meshes:
        if not mesh.triangles:
            continue
        primitives.setdefault(mesh.component_id, []).append(
            TrianglesPrimitive(
                triangles=mesh.triangles,
                normals=mesh.normals,
                solid=True,
                wireframe=False,
            )
        )
        owners[mesh.component_id] = mesh.owner_id
    return primitives, owners


def airframe_scene_objects(
    project: Any, providers: dict[str, GeometryProvider]
) -> list[SceneObject]:
    """The scene objects of the airframe's components.

    @throws ValueError The project holds geometry data that cannot be drawn.
    """
    from .scene import build_project_geometry

    geom = build_project_geometry(project, providers)
    names = {str(c["id"]): str(c.get("name") or c["id"]) for c in project.data["components"]}
    primitives, owners = _collect_primitives(geom.lofts, geom.meshes)
    envelopes = {env.component_id: env for env in geom.envelopes if env.lines}
    # An envelope belongs to the scene object of its own component.
    owners.update({component_id: component_id for component_id in envelopes})
    return [
        SceneObject(
            object_id=object_id,
            component_id=component_id,
            layer=GEOMETRY_LAYER,
            name=names[component_id],
            primitives=primitives.get(object_id, []),
            envelope=envelopes.get(object_id),
        )
        for object_id, component_id in owners.items()
    ]
