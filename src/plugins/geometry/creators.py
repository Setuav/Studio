"""New airframe components, valid as made: the ``create`` of the geometry types.

Each maker returns a new component's data for Studio's ``add_component``,
which gives it its id and name: ``make(project, target)``, where ``target`` is
the component it attaches to, or None to choose where it goes. A maker raises
``ValueError`` when the component cannot go there.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from .engine.anchor import (
    new_boom_station_anchor,
    new_fuselage_tail_anchor,
    new_wing_surface_anchor,
)
from .engine.boom_geometry import BOOM_DEFAULTS, new_boom_geometry
from .engine.fuselage_geometry import create_default_section
from .engine.lifting_surface_layout import DEFAULT_ACTIVE_DRIVERS, build_profiles
from .engine.lifting_surface_root_fairing import is_attached_to_body, new_root_fairing_geometry
from .engine.lifting_surface_tips import new_tip_cap_geometry
from .engine.pod_geometry import new_pod_geometry, pod_extent_mm

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument

FUSELAGE_TYPE = "org.setuav.core:fuselage"
LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
CONTROL_SURFACE_TYPE = "org.setuav.core:control-surface"
ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"
TIP_CAP_TYPE = "org.setuav.core:tip-cap"
BOOM_TYPE = "org.setuav.core:boom"
POD_TYPE = "org.setuav.core:pod"

JsonObject = dict[str, Any]


def _components(project: ProjectDocument) -> list[JsonObject]:
    return [c for c in project.data.get("components") or () if isinstance(c, dict)]


def _first(project: ProjectDocument, component_type: str) -> JsonObject | None:
    return next((c for c in _components(project) if c.get("type") == component_type), None)


def _origin(position: JsonObject | None = None) -> JsonObject:
    return {
        "position": position or {"x": 0.0, "y": 0.0, "z": 0.0},
        "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
    }


def _lifting_surface(target: JsonObject | None, what: str) -> JsonObject:
    if target is None or target.get("type") != LIFTING_SURFACE_TYPE:
        raise ValueError(f"A {what} is part of a lifting surface")
    return target


def _has_subpart(project: ProjectDocument, surface_id: str, subpart_type: str) -> bool:
    return any(
        c.get("type") == subpart_type and c.get("attach_to") == surface_id
        for c in _components(project)
    )


def new_fuselage(_project: ProjectDocument, _target: JsonObject | None) -> JsonObject:
    """A 600 mm fuselage of three round sections."""
    sections = [
        create_default_section(0.0, "circle"),
        create_default_section(140.0, "circle"),
        create_default_section(600.0, "circle"),
    ]
    for section, diameter in zip(sections, (25.0, 120.0, 35.0), strict=True):
        section["profile"]["diameter"] = diameter
    return {
        "mass": 350.0,
        "transform": _origin(),
        "envelope": {
            "shape": "trapezoid",
            "size_mm": {"x": 600.0, "y": 120.0, "z": 120.0},
            "offset_mm": {"x": 300.0, "y": 0.0, "z": 0.0},
        },
        "parameters": {
            "geometry": {
                "segments": [{"tag": "main", "loft": {"method": "smooth"}, "sections": sections}]
            }
        },
    }


def wing_geometry(
    mirrored: bool, span: float, root_chord: float, tip_chord: float, airfoil: str
) -> JsonObject:
    """One straight-leading-edge section from the root to the tip."""
    sweep_location = 0.25
    # The leading edge stays straight, so the sweep-location line follows the taper.
    sweep = math.degrees(math.atan(sweep_location * (tip_chord - root_chord) / span))
    root = {"chord": root_chord, "airfoil": airfoil}
    sections = [
        {
            "span": span,
            "sweep": sweep,
            "dihedral": 0.0,
            "twist": 0.0,
            "tip": {"chord": tip_chord, "airfoil": airfoil},
        }
    ]
    return {
        "mirror": mirrored,
        "sweep_location": sweep_location,
        "twist_location": 0.25,
        "section_align": "xz",
        "planform": {"active_drivers": list(DEFAULT_ACTIVE_DRIVERS)},
        "root": root,
        "sections": sections,
        "profiles": build_profiles(root, sections, sweep_location, "xz"),
    }


def new_lifting_surface(project: ProjectDocument, target: JsonObject | None) -> JsonObject:
    """A mirrored 2 x 500 mm wing, on the first fuselage unless placed elsewhere."""
    span, root_chord, tip_chord, thickness = 500.0, 220.0, 110.0, 26.0
    host = target if target is not None else _first(project, FUSELAGE_TYPE)
    return {
        **({"attach_to": host["id"]} if host is not None else {}),
        "mass": 250.0,
        "transform": _origin(),
        "envelope": {
            "shape": "box",
            "size_mm": {"x": root_chord, "y": span * 2.0, "z": thickness},
            "offset_mm": {"x": root_chord / 2.0, "y": 0.0, "z": 0.0},
        },
        "parameters": {"geometry": wing_geometry(True, span, root_chord, tip_chord, "2412")},
    }


def lifting_surface_size(component: JsonObject) -> tuple[float, float]:
    """The semi-span and root chord of a lifting surface's profile stations."""
    profiles = component["parameters"]["geometry"]["profiles"]
    if len(profiles) < 2:
        raise ValueError(
            f"Lifting surface '{component['id']}' needs two profile stations, got {len(profiles)}."
        )
    spans = [float(profile["position"]["y"]) for profile in profiles]
    return max(spans) - min(spans), float(profiles[0]["chord"])


def new_control_surface(_project: ProjectDocument, target: JsonObject | None) -> JsonObject:
    """An aileron over 40 to 85 % of its lifting surface's semi-span, a quarter chord deep."""
    surface = _lifting_surface(target, "control surface")
    semi_span, root_chord = lifting_surface_size(surface)
    eta_start, eta_end, chord_fraction = 0.4, 0.85, 0.25
    return {
        "attach_to": surface["id"],
        "mass": 25.0,
        "transform": _origin(),
        "envelope": {
            "shape": "box",
            "size_mm": {
                "x": round(max(root_chord * chord_fraction, 10.0), 1),
                "y": round(max(semi_span * (eta_end - eta_start), 20.0), 1),
                "z": 15.0,
            },
            "offset_mm": {
                "x": round(root_chord * (1.0 - chord_fraction / 2.0), 1),
                "y": round(semi_span * (eta_start + eta_end) / 2.0, 1),
                "z": 0.0,
            },
        },
        "parameters": {
            "geometry": {
                "type": "aileron",
                "sizing_mode": "ratio",
                "span_start": round(semi_span * eta_start, 1),
                "span_end": round(semi_span * eta_end, 1),
                "eta_start": eta_start,
                "eta_end": eta_end,
                "chord_fraction": chord_fraction,
                "chord": round(root_chord * chord_fraction, 1),
                "hinge_mode": "constant_ratio",
                "hinge_sweep": 0.0,
                "deflection": 0.0,
                "symmetry_mode": "auto",
            }
        },
    }


def new_root_fairing(project: ProjectDocument, target: JsonObject | None) -> JsonObject:
    """A root extension of a lifting surface attached to a body; one per surface."""
    surface = _lifting_surface(target, "root extension")
    if not is_attached_to_body(surface, _components(project)):
        raise ValueError("Attach the lifting surface to a fuselage before adding a root extension")
    if _has_subpart(project, str(surface["id"]), ROOT_FAIRING_TYPE):
        raise ValueError("This lifting surface already has a root extension")
    return {
        "attach_to": surface["id"],
        "parameters": {"geometry": new_root_fairing_geometry("fairing")},
    }


def new_tip_cap(project: ProjectDocument, target: JsonObject | None) -> JsonObject:
    """A tip cap of a lifting surface; one per surface."""
    surface = _lifting_surface(target, "tip cap")
    if _has_subpart(project, str(surface["id"]), TIP_CAP_TYPE):
        raise ValueError("This lifting surface already has a tip cap")
    return {"attach_to": surface["id"], "parameters": {"geometry": new_tip_cap_geometry()}}


def new_boom(project: ProjectDocument, target: JsonObject | None) -> JsonObject:
    """A boom: a mirrored pair under a wing, or one on a fuselage's tail; free otherwise."""
    host = target
    if host is None:
        host = _first(project, LIFTING_SURFACE_TYPE) or _first(project, FUSELAGE_TYPE)
    anchor: JsonObject | None = None
    symmetry, mirror = "bilateral", True
    position = {"x": 200.0, "y": 220.0, "z": 0.0}
    host_type = host.get("type") if host is not None else None
    if host_type == LIFTING_SURFACE_TYPE:
        anchor = new_wing_surface_anchor(
            eta=0.35, chord_ref="chord_fraction", chord_fraction=0.5, side="lower"
        )
        symmetry, mirror = "auto", True
    elif host_type == FUSELAGE_TYPE:
        anchor = new_fuselage_tail_anchor(offset=(-50.0, 0.0, 0.0))
        symmetry, mirror = "auto", False
        position = {"x": 0.0, "y": 0.0, "z": 0.0}
    elif host is not None:
        symmetry, mirror = "auto", False
        position = {"x": 0.0, "y": 0.0, "z": 0.0}
    return {
        **({"attach_to": host["id"]} if host is not None else {}),
        **({"anchor": anchor} if anchor else {}),
        "mass": 80.0,
        "transform": _origin(position),
        "envelope": {
            "shape": "trapezoid",
            "size_mm": {
                "x": BOOM_DEFAULTS.length,
                "y": BOOM_DEFAULTS.diameter,
                "z": BOOM_DEFAULTS.diameter,
            },
            "offset_mm": {
                "x": BOOM_DEFAULTS.length * 0.5 - BOOM_DEFAULTS.forward_extension,
                "y": 0.0,
                "z": 0.0,
            },
        },
        "parameters": {"geometry": new_boom_geometry(symmetry=symmetry, mirror=mirror)},
    }


def new_pod(project: ProjectDocument, target: JsonObject | None) -> JsonObject:
    """A pod under a wing, at a boom's end, or free at the origin."""
    host = target
    if host is None:
        host = _first(project, LIFTING_SURFACE_TYPE) or _first(project, BOOM_TYPE)
    anchor: JsonObject | None = None
    symmetry, mirror = "single", False
    host_type = host.get("type") if host is not None else None
    if host_type == LIFTING_SURFACE_TYPE:
        anchor = new_wing_surface_anchor(
            eta=0.35, chord_ref="leading_edge", side="lower", offset=(-40.0, 0.0, 0.0)
        )
        symmetry, mirror = "auto", True
    elif host_type == BOOM_TYPE and host is not None:
        anchor = new_boom_station_anchor(fraction=1.0)
        symmetry = "auto"
        boom_geom = host.get("parameters", {}).get("geometry", {})
        mirror = bool(boom_geom.get("mirror", False)) if isinstance(boom_geom, dict) else False
    pod_geom = new_pod_geometry(symmetry=symmetry, mirror=mirror)
    length_x, width_y, height_z, center_x = pod_extent_mm(pod_geom)
    return {
        **({"attach_to": host["id"]} if host is not None else {}),
        **({"anchor": anchor} if anchor else {}),
        "mass": 90.0,
        "transform": _origin(),
        "envelope": {
            "shape": "trapezoid",
            "size_mm": {"x": round(length_x, 1), "y": round(width_y, 1), "z": round(height_z, 1)},
            "offset_mm": {"x": round(center_x, 1), "y": 0.0, "z": 0.0},
        },
        "parameters": {"geometry": pod_geom},
    }


__all__ = [
    "lifting_surface_size",
    "new_boom",
    "new_control_surface",
    "new_fuselage",
    "new_lifting_surface",
    "new_pod",
    "new_root_fairing",
    "new_tip_cap",
    "wing_geometry",
]
