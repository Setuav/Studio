"""Root Fairing (inboard wing-body root transition) domain entity model."""

from __future__ import annotations

from typing import Any

from setuav_studio.model import Component

from ..engine.lifting_surface_root_fairing import (
    CARRY_THROUGH_DEFAULTS,
    ROOT_BLEND_DEFAULTS,
    root_fairing_type,
)


class RootFairingModel(Component):
    """Domain model for ``org.setuav.core:root-fairing`` attached to a lifting surface."""

    @property
    def geometry(self) -> dict[str, Any]:
        return self.parameters.setdefault("geometry", {})

    @property
    def fairing_type(self) -> str:
        return root_fairing_type(self.geometry)

    @property
    def direction(self) -> str:
        return str(self.geometry.get("direction", CARRY_THROUGH_DEFAULTS.direction))

    @property
    def blend_span(self) -> float:
        return float(self.geometry.get("blend_span", ROOT_BLEND_DEFAULTS.blend_span))

    @property
    def thickness_scale(self) -> float:
        return float(self.geometry.get("thickness_scale", ROOT_BLEND_DEFAULTS.thickness_scale))

    @property
    def z_offset(self) -> float:
        if "z_offset" in self.geometry:
            return float(self.geometry["z_offset"])
        return 0.5 * (self.le_z_offset + self.te_z_offset)

    def _edge(self, key: str) -> dict[str, Any]:
        raw = self.geometry.get(key)
        return raw if isinstance(raw, dict) else {}

    @property
    def le_extension(self) -> float:
        return float(self._edge("le").get("extension", ROOT_BLEND_DEFAULTS.le.extension))

    @property
    def le_angle_deg(self) -> float:
        return float(self._edge("le").get("angle_deg", ROOT_BLEND_DEFAULTS.le.angle_deg))

    @property
    def le_fullness(self) -> float:
        return float(self._edge("le").get("fullness", ROOT_BLEND_DEFAULTS.le.fullness))

    @property
    def le_z_offset(self) -> float:
        edge = self._edge("le")
        if "z_offset" in edge:
            return float(edge["z_offset"])
        return float(self.geometry.get("z_offset", ROOT_BLEND_DEFAULTS.le.z_offset))

    @property
    def te_extension(self) -> float:
        return float(self._edge("te").get("extension", ROOT_BLEND_DEFAULTS.te.extension))

    @property
    def te_angle_deg(self) -> float:
        return float(self._edge("te").get("angle_deg", ROOT_BLEND_DEFAULTS.te.angle_deg))

    @property
    def te_fullness(self) -> float:
        return float(self._edge("te").get("fullness", ROOT_BLEND_DEFAULTS.te.fullness))

    @property
    def te_z_offset(self) -> float:
        edge = self._edge("te")
        if "z_offset" in edge:
            return float(edge["z_offset"])
        return float(self.geometry.get("z_offset", ROOT_BLEND_DEFAULTS.te.z_offset))

    def get_exposed_properties(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.type,
        }
        try:
            ftype = self.fairing_type
        except ValueError:
            return props
        props["fairing_type"] = ftype
        if ftype == "straight":
            props["direction"] = self.direction
        elif ftype == "fairing":
            props.update(
                {
                    "blend_span": self.blend_span,
                    "thickness_scale": self.thickness_scale,
                    "z_offset": self.z_offset,
                    "le_extension": self.le_extension,
                    "le_angle_deg": self.le_angle_deg,
                    "le_fullness": self.le_fullness,
                    "le_z_offset": self.le_z_offset,
                    "te_extension": self.te_extension,
                    "te_angle_deg": self.te_angle_deg,
                    "te_fullness": self.te_fullness,
                    "te_z_offset": self.te_z_offset,
                }
            )
        return props
