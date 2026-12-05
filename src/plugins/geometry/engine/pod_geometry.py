"""Single-segment, free cross-section pod geometry builder."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any, Final

from .data import LoftGeometry
from .fuselage_geometry import (
    build_fuselage_geometry,
    create_default_section,
    sample_profile,
)

POD_LOFT_METHODS: Final = ("smooth", "ruled")
POD_SYMMETRY_MODES: Final = ("auto", "bilateral", "single")

_DEFAULT_STATIONS: Final = (
    (0.0, 24.0),
    (55.0, 56.0),
    (205.0, 56.0),
    (280.0, 16.0),
)


def default_pod_sections() -> list[dict[str, Any]]:
    """Return a clean 4-section starter pod (editable like a single-segment fuselage)."""
    sections: list[dict[str, Any]] = []
    for x_mm, diameter in _DEFAULT_STATIONS:
        sec = create_default_section(x_mm, "circle")
        sec["profile"]["diameter"] = diameter
        sections.append(sec)
    return sections


def new_pod_geometry(
    *,
    symmetry: str = "auto",
    mirror: bool = True,
    loft_method: str = "smooth",
    sections: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return a canonical single-segment ``parameters.geometry`` payload for ``org.setuav.core:pod``."""
    if symmetry not in POD_SYMMETRY_MODES:
        raise ValueError(f"Pod 'symmetry' must be one of {POD_SYMMETRY_MODES}, got {symmetry!r}")
    if not isinstance(mirror, bool):
        raise ValueError(f"Pod 'mirror' must be true or false, got {mirror!r}")
    if loft_method not in POD_LOFT_METHODS:
        raise ValueError(
            f"Pod 'loft' method must be one of {POD_LOFT_METHODS}, got {loft_method!r}"
        )

    secs = deepcopy(sections) if sections is not None else default_pod_sections()
    if len(secs) < 2:
        raise ValueError(f"Pod requires at least 2 sections, got {len(secs)}")

    return {
        "symmetry": symmetry,
        "mirror": mirror,
        "segments": [
            {
                "tag": "pod",
                "loft": {"method": loft_method},
                "sections": secs,
            }
        ],
    }


def pod_segment(geometry: Mapping[str, Any]) -> dict[str, Any]:
    """Return the validated single segment dict of a pod geometry payload."""
    if not isinstance(geometry, Mapping):
        raise ValueError(f"Pod geometry must be an object, got {geometry!r}")

    raw_mirror = geometry.get("mirror", False)
    if not isinstance(raw_mirror, bool):
        raise ValueError(f"Pod 'mirror' must be true or false, got {raw_mirror!r}")

    raw_sym = geometry.get("symmetry")
    symmetry = ("bilateral" if raw_mirror else "single") if raw_sym is None else str(raw_sym)
    if symmetry not in POD_SYMMETRY_MODES:
        raise ValueError(f"Pod 'symmetry' must be one of {POD_SYMMETRY_MODES}, got {symmetry!r}")

    segments = geometry.get("segments")
    if isinstance(segments, list) and segments and isinstance(segments[0], dict):
        seg = segments[0]
    elif isinstance(geometry.get("sections"), list):
        loft = geometry.get("loft")
        seg = {
            "tag": "pod",
            "loft": loft if isinstance(loft, dict) else {"method": "smooth"},
            "sections": geometry["sections"],
        }
    else:
        raise ValueError("Pod geometry must contain a segment with at least 2 sections")

    sections = seg.get("sections")
    if not isinstance(sections, list) or len(sections) < 2:
        raise ValueError("Pod segment must contain at least 2 sections")

    loft_cfg = seg.get("loft")
    method = str(loft_cfg.get("method") or "smooth") if isinstance(loft_cfg, Mapping) else "smooth"
    if method not in POD_LOFT_METHODS:
        raise ValueError(f"Pod 'loft' method must be one of {POD_LOFT_METHODS}, got {method!r}")

    return seg


def pod_to_fuselage_segments(geometry: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return the single segment list consumed by loft and envelope builders."""
    return [pod_segment(geometry)]


def build_pod_geometry(
    component: dict[str, Any],
    _controls: list[dict[str, Any]] | None = None,
) -> tuple[LoftGeometry, ...]:
    """Generate loft geometry for a single-segment ``org.setuav.core:pod`` component."""
    parameters = component.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    geometry = parameters.get("geometry")
    if not isinstance(geometry, dict):
        return ()

    seg = pod_segment(geometry)
    proxy = {
        "id": str(component["id"]),
        "parameters": {"geometry": {"segments": [seg]}},
    }
    return build_fuselage_geometry(proxy)


def pod_half_height_z(geometry: Mapping[str, Any]) -> float:
    """Maximum vertical half-height across all pod sections for skin-tangent wing anchoring."""
    seg = pod_segment(geometry)
    max_half_z = 0.0
    for sec in seg["sections"]:
        if not isinstance(sec, Mapping):
            continue
        profile = sec.get("profile")
        if not isinstance(profile, Mapping):
            continue
        pts = sample_profile(dict(profile))
        if not pts:
            continue
        zs = [p[1] for p in pts]
        half_z = 0.5 * (max(zs) - min(zs))
        if half_z > max_half_z:
            max_half_z = half_z
    return max_half_z


def pod_extent_mm(geometry: Mapping[str, Any]) -> tuple[float, float, float, float]:
    """Return ``(length_x, width_y, height_z, center_x)`` bounding extent across pod sections."""
    seg = pod_segment(geometry)
    xs: list[float] = []
    max_w = 0.0
    max_h = 0.0
    for sec in seg["sections"]:
        if not isinstance(sec, Mapping):
            continue
        pos = sec.get("position")
        if isinstance(pos, Mapping):
            xs.append(float(pos.get("x", 0.0)))
        profile = sec.get("profile")
        if isinstance(profile, Mapping):
            pts = sample_profile(dict(profile))
            if pts:
                ys = [p[0] for p in pts]
                zs = [p[1] for p in pts]
                max_w = max(max_w, max(ys) - min(ys))
                max_h = max(max_h, max(zs) - min(zs))
    if not xs:
        return (0.0, max_w, max_h, 0.0)
    x_min, x_max = min(xs), max(xs)
    return (x_max - x_min, max_w, max_h, 0.5 * (x_min + x_max))


__all__ = [
    "POD_LOFT_METHODS",
    "POD_SYMMETRY_MODES",
    "build_pod_geometry",
    "default_pod_sections",
    "new_pod_geometry",
    "pod_extent_mm",
    "pod_half_height_z",
    "pod_segment",
    "pod_to_fuselage_segments",
]
