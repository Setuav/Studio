"""The component types Studio's core defines itself."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .contributions import ComponentTypeContribution

if TYPE_CHECKING:
    from .api import StudioAPI

POINT_MASS_TYPE = "org.setuav.core:point-mass"


def register_native_component_types(api: StudioAPI) -> None:
    """Register the component types the core itself defines."""
    api.register_component_type(
        ComponentTypeContribution(
            id=POINT_MASS_TYPE,
            name="Point Mass",
            icon="point_mass",
            category="Structure",
            can_be_attach_target=False,
        )
    )


__all__ = ["POINT_MASS_TYPE", "register_native_component_types"]
