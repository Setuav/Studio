"""The component types Studio's core defines itself."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .contributions import ComponentTypeContribution

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument

    from .api import StudioAPI

POINT_MASS_TYPE = "org.setuav.core:point-mass"


def new_point_mass(_project: ProjectDocument, _target: dict[str, Any] | None) -> dict[str, Any]:
    """A 50 g point mass at the vehicle origin."""
    return {
        "transform": {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        },
        "mass": 50.0,
    }


def register_native_component_types(api: StudioAPI) -> None:
    """Register the component types the core itself defines."""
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


__all__ = ["POINT_MASS_TYPE", "register_native_component_types"]
