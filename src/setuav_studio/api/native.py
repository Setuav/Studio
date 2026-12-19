"""What Studio's core contributes itself: its component types and project upgraders."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .contributions import ComponentTypeContribution

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument

    from .api import StudioAPI

POINT_MASS_TYPE = "org.setuav.core:point-mass"
# Early development projects kept parameter relations and driver groups that nothing reads.
_UNUSED_RELATIONS_UPGRADE = "org.setuav.core:drop-unused-relations"
_UNUSED_RELATION_KEYS = ("parameter_relations", "driver_groups")


def new_point_mass(_project: ProjectDocument, _target: dict[str, Any] | None) -> dict[str, Any]:
    """A 50 g point mass at the vehicle origin."""
    return {
        "transform": {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        },
        "mass": 50.0,
    }


def drop_unused_relations(data: dict[str, Any]) -> bool:
    """Remove the parameter relations and driver groups no Studio reads; return whether any were."""
    removed = [key for key in _UNUSED_RELATION_KEYS if data.pop(key, None) is not None]
    return bool(removed)


def register_native(api: StudioAPI) -> None:
    """Register the component types and project upgraders the core itself defines."""
    api.register_project_upgrader(_UNUSED_RELATIONS_UPGRADE, drop_unused_relations)
    api.register_component_type(
        ComponentTypeContribution(
            id=POINT_MASS_TYPE,
            name="Point Mass",
            icon="point_mass",
            category="Structure",
            can_be_attach_target=False,
            create=new_point_mass,
        )
    )


__all__ = ["POINT_MASS_TYPE", "drop_unused_relations", "register_native"]
