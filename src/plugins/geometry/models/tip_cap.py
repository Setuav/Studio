"""Winglet domain entity model."""

from __future__ import annotations

from typing import Any

from setuav_studio.model import Component

from ..engine.lifting_surface_tips import (
    WINGLET_DEFAULTS,
    compute_winglet_projected_dimensions,
    winglet_parameters,
)


class WingletModel(Component):
    """Domain model for ``org.setuav.core:winglet`` attached to a lifting surface tip."""

    @property
    def geometry(self) -> dict[str, Any]:
        return self.parameters.setdefault("geometry", {})

    @property
    def winglet_height(self) -> float:
        return float(self.geometry.get("winglet_height", WINGLET_DEFAULTS.winglet_height))

    @property
    def match_wing_tangent(self) -> bool:
        return bool(self.geometry.get("match_wing_tangent", WINGLET_DEFAULTS.match_wing_tangent))

    @property
    def cant_root(self) -> float:
        return float(self.geometry.get("cant_root", WINGLET_DEFAULTS.cant_root))

    @property
    def cant_tip(self) -> float:
        return float(self.geometry.get("cant_tip", WINGLET_DEFAULTS.cant_tip))

    @property
    def blend_radius(self) -> float:
        return float(self.geometry.get("blend_radius", WINGLET_DEFAULTS.blend_radius))

    @property
    def le_sweep_root(self) -> float:
        return float(self.geometry.get("le_sweep_root", WINGLET_DEFAULTS.le_sweep_root))

    @property
    def le_sweep_tip(self) -> float:
        return float(self.geometry.get("le_sweep_tip", WINGLET_DEFAULTS.le_sweep_tip))

    @property
    def le_curvature(self) -> float:
        return float(self.geometry.get("le_curvature", WINGLET_DEFAULTS.le_curvature))

    @property
    def te_sweep_root(self) -> float:
        return float(self.geometry.get("te_sweep_root", WINGLET_DEFAULTS.te_sweep_root))

    @property
    def te_sweep_tip(self) -> float:
        return float(self.geometry.get("te_sweep_tip", WINGLET_DEFAULTS.te_sweep_tip))

    @property
    def te_curvature(self) -> float:
        return float(self.geometry.get("te_curvature", WINGLET_DEFAULTS.te_curvature))

    @property
    def toe_root(self) -> float:
        return float(self.geometry.get("toe_root", WINGLET_DEFAULTS.toe_root))

    @property
    def toe_tip(self) -> float:
        return float(self.geometry.get("toe_tip", WINGLET_DEFAULTS.toe_tip))

    @property
    def root_chord_scale(self) -> float:
        return float(self.geometry.get("root_chord_scale", WINGLET_DEFAULTS.root_chord_scale))

    @property
    def tip_chord_scale(self) -> float:
        return float(self.geometry.get("tip_chord_scale", WINGLET_DEFAULTS.tip_chord_scale))

    @property
    def tip_thickness_scale(self) -> float:
        return float(self.geometry.get("tip_thickness_scale", WINGLET_DEFAULTS.tip_thickness_scale))

    @property
    def projected_height(self) -> float:
        height, _span = compute_winglet_projected_dimensions(winglet_parameters(self.geometry))
        return float(height)

    @property
    def projected_span(self) -> float:
        _height, span = compute_winglet_projected_dimensions(winglet_parameters(self.geometry))
        return float(span)

    def get_exposed_properties(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "match_wing_tangent": self.match_wing_tangent,
            "winglet_height": self.winglet_height,
            "cant_root": self.cant_root,
            "cant_tip": self.cant_tip,
            "blend_radius": self.blend_radius,
            "le_sweep_root": self.le_sweep_root,
            "le_sweep_tip": self.le_sweep_tip,
            "le_curvature": self.le_curvature,
            "te_sweep_root": self.te_sweep_root,
            "te_sweep_tip": self.te_sweep_tip,
            "te_curvature": self.te_curvature,
            "toe_root": self.toe_root,
            "toe_tip": self.toe_tip,
            "root_chord_scale": self.root_chord_scale,
            "tip_chord_scale": self.tip_chord_scale,
            "tip_thickness_scale": self.tip_thickness_scale,
        }
        try:
            height, span = compute_winglet_projected_dimensions(winglet_parameters(self.geometry))
            props["projected_height"] = float(height)
            props["projected_span"] = float(span)
        except ValueError:
            pass
        return props
