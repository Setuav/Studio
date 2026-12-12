"""Tip cap domain entity model."""

from __future__ import annotations

from typing import Any

from setuav_studio.model import Component

from ..engine.lifting_surface_tips import (
    compute_winglet_projected_dimensions,
    tip_cap_type,
    winglet_parameters,
)


class TipCapModel(Component):
    """Domain model for ``org.setuav.core:tip-cap`` closing a lifting surface tip.

    Its ``type`` geometry key is the tip shape (round, sharp, raked or winglet); the
    other keys are the parameters of that shape.
    """

    @property
    def geometry(self) -> dict[str, Any]:
        return self.parameters.setdefault("geometry", {})

    @property
    def tip_type(self) -> str:
        return str(self.geometry.get("type", ""))

    def get_exposed_properties(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "tip_type": self.tip_type,
        }
        props.update(
            (key, value)
            for key, value in self.geometry.items()
            if key not in ("anchor", "type")
            and not str(key).startswith("_")
            and isinstance(value, (int, float))
        )
        try:
            if tip_cap_type(self.geometry) == "winglet":
                height, span = compute_winglet_projected_dimensions(
                    winglet_parameters(self.geometry)
                )
                props["projected_height"] = float(height)
                props["projected_span"] = float(span)
        except ValueError:
            pass
        return props
