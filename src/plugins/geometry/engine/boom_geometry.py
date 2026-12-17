"""Parametric structural boom geometry builder (Tube / Lofted)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from .data import LoftGeometry
from .fuselage_geometry import build_fuselage_geometry

BOOM_CONSTRUCTIONS: Final = ("tube", "lofted")
BOOM_CROSS_SECTIONS: Final = ("circle", "square")
BOOM_SYMMETRY_MODES: Final = ("auto", "bilateral", "single")


@dataclass(frozen=True, slots=True)
class BoomParameters:
    """Validated parameters for a structural boom (constant-section tube or lofted shell)."""

    construction: str
    cross_section: str
    length: float
    forward_extension: float
    diameter: float
    # Bore of a tube; 0 for a solid rod.
    inner_diameter: float
    root_diameter: float
    tip_diameter: float
    aspect_ratio: float
    symmetry: str
    mirror: bool

    @property
    def aft_length(self) -> float:
        return self.length - self.forward_extension

    @property
    def half_height_z(self) -> float:
        if self.construction == "tube":
            return 0.5 * self.diameter
        return 0.5 * self.root_diameter * self.aspect_ratio


BOOM_DEFAULTS: Final = BoomParameters(
    construction="tube",
    cross_section="circle",
    length=500.0,
    forward_extension=0.0,
    diameter=12.0,
    inner_diameter=10.0,
    root_diameter=16.0,
    tip_diameter=12.0,
    aspect_ratio=1.0,
    symmetry="auto",
    mirror=True,
)


def _check_finite(label: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Boom {label!r} must be a number, got {value!r}")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"Boom {label!r} must be finite, got {value!r}")
    return num


def new_boom_geometry(
    *,
    construction: str = BOOM_DEFAULTS.construction,
    cross_section: str = BOOM_DEFAULTS.cross_section,
    length: float = BOOM_DEFAULTS.length,
    forward_extension: float = BOOM_DEFAULTS.forward_extension,
    diameter: float = BOOM_DEFAULTS.diameter,
    inner_diameter: float | None = None,
    root_diameter: float = BOOM_DEFAULTS.root_diameter,
    tip_diameter: float = BOOM_DEFAULTS.tip_diameter,
    aspect_ratio: float = BOOM_DEFAULTS.aspect_ratio,
    symmetry: str = BOOM_DEFAULTS.symmetry,
    mirror: bool = BOOM_DEFAULTS.mirror,
) -> dict[str, Any]:
    """Return a canonical ``parameters.geometry`` payload for a ``boom`` component.

    Without ``inner_diameter`` a tube gets the default tube's wall."""
    if inner_diameter is None:
        wall = BOOM_DEFAULTS.diameter - BOOM_DEFAULTS.inner_diameter
        inner_diameter = max(0.0, diameter - wall)
    params = boom_parameters(
        {
            "construction": construction,
            "cross_section": cross_section,
            "length": length,
            "forward_extension": forward_extension,
            "diameter": diameter,
            "inner_diameter": inner_diameter,
            "root_diameter": root_diameter,
            "tip_diameter": tip_diameter,
            "aspect_ratio": aspect_ratio,
            "symmetry": symmetry,
            "mirror": mirror,
        }
    )
    return {
        "construction": params.construction,
        "cross_section": params.cross_section,
        "length": params.length,
        "forward_extension": params.forward_extension,
        "diameter": params.diameter,
        "inner_diameter": params.inner_diameter,
        "root_diameter": params.root_diameter,
        "tip_diameter": params.tip_diameter,
        "aspect_ratio": params.aspect_ratio,
        "symmetry": params.symmetry,
        "mirror": params.mirror,
    }


def _resolve_construction(geometry: Mapping[str, Any]) -> str:
    raw = geometry.get("construction")
    if raw is not None:
        construction = str(raw)
    else:
        has_taper = (
            "root_diameter" in geometry
            and "diameter" not in geometry
            and (
                abs(
                    float(geometry.get("tip_diameter", geometry["root_diameter"]))
                    - float(geometry["root_diameter"])
                )
                > 1e-6
                or abs(float(geometry.get("aspect_ratio", 1.0)) - 1.0) > 1e-6
            )
        )
        construction = "lofted" if has_taper else BOOM_DEFAULTS.construction
    if construction not in BOOM_CONSTRUCTIONS:
        raise ValueError(
            f"Boom 'construction' must be one of {BOOM_CONSTRUCTIONS}, got {construction!r}"
        )
    return construction


def _resolve_lengths(geometry: Mapping[str, Any]) -> tuple[float, float]:
    if "forward_extension" not in geometry and "forward_length" in geometry:
        fwd_raw = _check_finite("forward_length", geometry["forward_length"])
        aft_raw = _check_finite("length", geometry.get("length", BOOM_DEFAULTS.length))
        if aft_raw < 0.0 or fwd_raw < 0.0:
            raise ValueError("Boom 'length' and 'forward_length' must be >= 0")
        length = aft_raw + fwd_raw
        forward_extension = fwd_raw
    else:
        length = _check_finite("length", geometry.get("length", BOOM_DEFAULTS.length))
        forward_extension = _check_finite(
            "forward_extension",
            geometry.get("forward_extension", BOOM_DEFAULTS.forward_extension),
        )
    if length <= 1e-6:
        raise ValueError(f"Boom 'length' must be > 0, got {length}")
    if forward_extension < 0.0 or forward_extension > length + 1e-6:
        raise ValueError(
            f"Boom 'forward_extension' must be in [0, length], got {forward_extension}"
        )
    return length, min(forward_extension, length)


def boom_parameters(geometry: Mapping[str, Any]) -> BoomParameters:
    """Validate and return ``BoomParameters`` from a boom component's ``geometry`` dict."""
    if not isinstance(geometry, Mapping):
        raise ValueError(f"Boom geometry must be an object, got {geometry!r}")

    construction = _resolve_construction(geometry)
    cross_section = str(geometry.get("cross_section") or BOOM_DEFAULTS.cross_section)
    if cross_section not in BOOM_CROSS_SECTIONS:
        raise ValueError(
            f"Boom 'cross_section' must be one of {BOOM_CROSS_SECTIONS}, got {cross_section!r}"
        )

    length, forward_extension = _resolve_lengths(geometry)

    fallback_d = geometry.get("root_diameter", BOOM_DEFAULTS.diameter)
    diameter = _check_finite("diameter", geometry.get("diameter", fallback_d))
    if diameter <= 1e-6:
        raise ValueError(f"Boom 'diameter' must be > 0, got {diameter}")

    inner_diameter = _check_finite("inner_diameter", geometry.get("inner_diameter", 0.0))
    if inner_diameter < 0.0:
        raise ValueError(f"Boom 'inner_diameter' must be >= 0, got {inner_diameter}")
    if construction == "tube" and inner_diameter >= diameter:
        raise ValueError(
            f"Boom 'inner_diameter' ({inner_diameter}) must be smaller than its "
            f"'diameter' ({diameter})"
        )

    root_diameter = _check_finite(
        "root_diameter", geometry.get("root_diameter", BOOM_DEFAULTS.root_diameter)
    )
    if root_diameter <= 1e-6:
        raise ValueError(f"Boom 'root_diameter' must be > 0, got {root_diameter}")

    raw_tip = geometry.get("tip_diameter")
    tip_diameter = root_diameter if raw_tip is None else _check_finite("tip_diameter", raw_tip)
    if tip_diameter <= 1e-6:
        raise ValueError(f"Boom 'tip_diameter' must be > 0, got {tip_diameter}")

    aspect_ratio = _check_finite(
        "aspect_ratio", geometry.get("aspect_ratio", BOOM_DEFAULTS.aspect_ratio)
    )
    if aspect_ratio <= 1e-3:
        raise ValueError(f"Boom 'aspect_ratio' must be > 0, got {aspect_ratio}")

    raw_mirror = geometry.get("mirror", False)
    if not isinstance(raw_mirror, bool):
        raise ValueError(f"Boom 'mirror' must be true or false, got {raw_mirror!r}")

    raw_sym = geometry.get("symmetry")
    symmetry = ("bilateral" if raw_mirror else "single") if raw_sym is None else str(raw_sym)
    if symmetry not in BOOM_SYMMETRY_MODES:
        raise ValueError(f"Boom 'symmetry' must be one of {BOOM_SYMMETRY_MODES}, got {symmetry!r}")

    return BoomParameters(
        construction=construction,
        cross_section=cross_section,
        length=length,
        forward_extension=forward_extension,
        diameter=diameter,
        inner_diameter=inner_diameter,
        root_diameter=root_diameter,
        tip_diameter=tip_diameter,
        aspect_ratio=aspect_ratio,
        symmetry=symmetry,
        mirror=raw_mirror,
    )


def _tube_profile(diameter: float, cross_section: str) -> dict[str, Any]:
    if cross_section == "square":
        corner = round(min(1.5, 0.12 * diameter), 3)
        return {
            "type": "rectangle",
            "width": diameter,
            "height": diameter,
            "corner_radius": corner,
        }
    return {"type": "circle", "diameter": diameter}


def _lofted_profile(diameter: float, aspect_ratio: float) -> dict[str, Any]:
    if abs(aspect_ratio - 1.0) <= 1e-6:
        return {"type": "circle", "diameter": diameter}
    return {
        "type": "ellipse",
        "width": diameter,
        "height": diameter * aspect_ratio,
    }


def boom_to_fuselage_segments(params: BoomParameters) -> list[dict[str, Any]]:
    """Convert ``BoomParameters`` into a canonical ruled fuselage-segment payload."""
    x_start = -params.forward_extension
    x_end = params.aft_length
    if params.construction == "tube":
        start_profile = _tube_profile(params.diameter, params.cross_section)
        end_profile = dict(start_profile)
    else:
        start_profile = _lofted_profile(params.root_diameter, params.aspect_ratio)
        end_profile = _lofted_profile(params.tip_diameter, params.aspect_ratio)

    return [
        {
            "tag": "boom",
            "loft": {"method": "ruled"},
            "sections": [
                {
                    "position": {"x": x_start, "y": 0.0, "z": 0.0},
                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "profile": start_profile,
                },
                {
                    "position": {"x": x_end, "y": 0.0, "z": 0.0},
                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "profile": end_profile,
                },
            ],
        }
    ]


def build_boom_geometry(
    component: dict[str, Any],
    _controls: list[dict[str, Any]] | None = None,
) -> tuple[LoftGeometry, ...]:
    """Generate loft geometry for an ``org.setuav.core:boom`` component."""
    parameters = component.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    geometry = parameters.get("geometry")
    if not isinstance(geometry, dict):
        return ()

    params = boom_parameters(geometry)
    proxy = {
        "id": str(component["id"]),
        "parameters": {"geometry": {"segments": boom_to_fuselage_segments(params)}},
    }
    return build_fuselage_geometry(proxy)


__all__ = [
    "BOOM_CONSTRUCTIONS",
    "BOOM_CROSS_SECTIONS",
    "BOOM_DEFAULTS",
    "BOOM_SYMMETRY_MODES",
    "BoomParameters",
    "boom_parameters",
    "boom_to_fuselage_segments",
    "build_boom_geometry",
    "new_boom_geometry",
]
