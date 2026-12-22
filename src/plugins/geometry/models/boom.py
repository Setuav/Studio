"""Boom domain entity model."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from setuav_studio.model import Component

from ..engine.boom_geometry import boom_parameters


class BoomModel(Component):
    """Domain model for ``org.setuav.core:boom`` (constant-section tube or lofted boom)."""

    QUANTITIES: ClassVar[Mapping[str, str]] = {
        "root_diameter": "length",
        "tip_diameter": "length",
    }

    @property
    def geometry(self) -> dict[str, Any]:
        return self.parameters.get("geometry", {})

    @property
    def construction(self) -> str:
        return boom_parameters(self.geometry).construction

    @property
    def cross_section(self) -> str:
        return boom_parameters(self.geometry).cross_section

    @property
    def length(self) -> float:
        return boom_parameters(self.geometry).length

    @property
    def forward_extension(self) -> float:
        return boom_parameters(self.geometry).forward_extension

    @property
    def aft_length(self) -> float:
        return boom_parameters(self.geometry).aft_length

    @property
    def diameter(self) -> float:
        return boom_parameters(self.geometry).diameter

    @property
    def inner_diameter(self) -> float:
        return boom_parameters(self.geometry).inner_diameter

    @property
    def root_diameter(self) -> float:
        return boom_parameters(self.geometry).root_diameter

    @property
    def tip_diameter(self) -> float:
        return boom_parameters(self.geometry).tip_diameter

    @property
    def aspect_ratio(self) -> float:
        return boom_parameters(self.geometry).aspect_ratio

    def get_exposed_properties(self) -> dict[str, Any]:
        props = super().get_exposed_properties()
        try:
            params = boom_parameters(self.geometry)
        except ValueError:
            return props
        props.update(
            {
                "length": params.length,
                "forward_extension": params.forward_extension,
                "aft_length": params.aft_length,
                "diameter": params.diameter,
                "inner_diameter": params.inner_diameter,
                "root_diameter": params.root_diameter,
                "tip_diameter": params.tip_diameter,
                "aspect_ratio": params.aspect_ratio,
            }
        )
        return props
