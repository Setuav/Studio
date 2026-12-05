"""Pod domain entity model (single-segment, section-based nacelle/pod)."""

from __future__ import annotations

from typing import Any

from setuav_studio.model import Component

from ..engine.pod_geometry import pod_extent_mm, pod_segment


class PodModel(Component):
    """Domain model for ``org.setuav.core:pod``."""

    @property
    def geometry(self) -> dict[str, Any]:
        return self.parameters.setdefault("geometry", {})

    @property
    def symmetry(self) -> str:
        raw = self.geometry.get("symmetry")
        if raw is None:
            return "bilateral" if self.mirror else "single"
        return str(raw)

    @property
    def mirror(self) -> bool:
        return bool(self.geometry.get("mirror", False))

    @property
    def loft_method(self) -> str:
        seg = pod_segment(self.geometry)
        loft = seg.get("loft")
        return str(loft.get("method") or "smooth") if isinstance(loft, dict) else "smooth"

    @property
    def sections(self) -> list[dict[str, Any]]:
        return list(pod_segment(self.geometry)["sections"])

    @property
    def length(self) -> float:
        return pod_extent_mm(self.geometry)[0]

    @property
    def max_width(self) -> float:
        return pod_extent_mm(self.geometry)[1]

    @property
    def max_height(self) -> float:
        return pod_extent_mm(self.geometry)[2]

    def get_exposed_properties(self) -> dict[str, Any]:
        props = super().get_exposed_properties()
        length, width, height, _cx = pod_extent_mm(self.geometry)
        props.update(
            {
                "length": length,
                "max_width": width,
                "max_height": height,
                "section_count": len(self.sections),
            }
        )
        return props
