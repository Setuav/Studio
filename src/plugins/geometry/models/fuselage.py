"""Fuselage domain entity model."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from setuav_studio.model import Component

from ..engine.fuselage_geometry import compute_section_metrics, fuselage_size
from ..engine.section_outline import sample_profile


class FuselageSectionModel:
    """Domain model for a single Fuselage cross-section."""

    QUANTITIES: ClassVar[Mapping[str, str]] = {
        "x": "length",
        "y": "length",
        "z": "length",
        "width": "length",
        "height": "length",
    }

    def __init__(self, data: dict[str, Any], index: int = 0) -> None:
        self._data = data
        self._index = index

    @property
    def position(self) -> dict[str, float]:
        return self._data.setdefault("position", {})

    @property
    def x(self) -> float:
        return float(self.position.get("x", 0.0))

    @property
    def y(self) -> float:
        return float(self.position.get("y", 0.0))

    @property
    def z(self) -> float:
        return float(self.position.get("z", 0.0))

    @property
    def profile(self) -> dict[str, Any]:
        return self._data.setdefault("profile", {})

    @property
    def width(self) -> float:
        """Width of the profile outline in mm; raises ``ValueError`` for an invalid profile."""
        return compute_section_metrics(sample_profile(self.profile))["width"]

    @property
    def height(self) -> float:
        """Height of the profile outline in mm; raises ``ValueError`` for an invalid profile."""
        return compute_section_metrics(sample_profile(self.profile))["height"]

    @property
    def shape(self) -> str:
        return str(self.profile.get("type", "circle"))

    def get_exposed_properties(self) -> dict[str, Any]:
        props: dict[str, Any] = {"x": self.x, "y": self.y, "z": self.z, "shape": self.shape}
        # An invalid profile has no outline: formulas that use its size get an error.
        try:
            metrics = compute_section_metrics(sample_profile(self.profile))
        except ValueError:
            return props
        props["width"] = metrics["width"]
        props["height"] = metrics["height"]
        return props

    def __getattr__(self, name: str) -> Any:
        if name in self._data:
            return self._data[name]
        raise AttributeError(f"'FuselageSectionModel' object has no attribute '{name}'")


class FuselageModel(Component):
    """Domain model for Fuselage with live length, dimensions, and shape metrics."""

    QUANTITIES: ClassVar[Mapping[str, str]] = {
        "max_width": "length",
        "max_height": "length",
    }

    @property
    def geometry(self) -> dict[str, Any]:
        return self.parameters.get("geometry", {})

    @property
    def segments(self) -> list[dict[str, Any]]:
        return self.geometry.get("segments") or []

    @property
    def sections(self) -> list[FuselageSectionModel]:
        """List of typed domain models for each fuselage section across all segments."""
        all_sections: list[FuselageSectionModel] = []
        idx = 0
        for seg in self.segments:
            if isinstance(seg, dict):
                secs = seg.get("sections", [])
                if isinstance(secs, list):
                    for s in secs:
                        if isinstance(s, dict):
                            all_sections.append(FuselageSectionModel(s, idx))
                            idx += 1
        return all_sections

    @property
    def length(self) -> float:
        """The length of the fuselage's loft."""
        return fuselage_size(self.raw_data)[0]

    @property
    def width(self) -> float:
        """The width of the fuselage's loft."""
        return fuselage_size(self.raw_data)[1]

    @property
    def height(self) -> float:
        """The height of the fuselage's loft."""
        return fuselage_size(self.raw_data)[2]

    @property
    def max_width(self) -> float:
        return self.width

    @property
    def max_height(self) -> float:
        return self.height

    def get_exposed_properties(self) -> dict[str, Any]:
        props = super().get_exposed_properties()
        length, width, height = fuselage_size(self.raw_data)
        props.update(
            {
                "length": length,
                "width": width,
                "height": height,
                "max_width": width,
                "max_height": height,
            }
        )
        for i, section in enumerate(self.sections):
            for key, value in section.get_exposed_properties().items():
                props[f"section_{i}_{key}"] = value
        return props

    def __getattr__(self, name: str) -> Any:
        # Dynamic section access: section_0, section_1, etc.
        if name.startswith("section_"):
            try:
                idx = int(name.split("_", 1)[1])
                secs = self.sections
                if 0 <= idx < len(secs):
                    return secs[idx]
            except ValueError:
                pass
        return super().__getattr__(name)
