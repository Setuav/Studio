"""Rewrites of geometry project data saved in older layouts."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .engine.boom_geometry import BOOM_DEFAULTS
from .engine.lifting_surface_tips import WINGLET_DEFAULTS

_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_TIP_CAP_TYPE = "org.setuav.core:tip-cap"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"
_ROOT_FAIRING_TYPE_NAMES = {"blend": "fairing", "carry_through": "straight"}
_WINGLET_TYPE = "org.setuav.core:winglet"
_BOOM_TYPE = "org.setuav.core:boom"
_POD_TYPE = "org.setuav.core:pod"
_PROFILED_TYPES = ("org.setuav.core:fuselage", "org.setuav.core:pod")


def _number(value: Any, default: float) -> float:
    """``value`` as a number; ``default`` for one not kept, such as null, which a
    formula kept with it gives again."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return default


def upgrade_to_1(data: dict[str, Any]) -> bool:
    """Bring data saved before versions were kept to version 1; return whether it
    changed. Data already in that layout stays as it is."""
    changed = [
        upgrade(data)
        for upgrade in (
            upgrade_tip_caps,
            upgrade_boom_lengths,
            upgrade_root_fairings,
            upgrade_polygon_profiles,
            upgrade_mirror_planes,
        )
    ]
    return any(changed)


def upgrade_boom_lengths(data: dict[str, Any]) -> bool:
    """Turn a boom's aft ``length`` and its ``forward_length`` into its whole
    ``length`` and its ``forward_extension``, with their formulas. Returns whether
    ``data`` changed."""
    changed = False
    for component in data.get("components") or ():
        if not isinstance(component, dict) or component.get("type") != _BOOM_TYPE:
            continue
        parameters = component.get("parameters")
        geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
        if not isinstance(geometry, dict) or "forward_length" not in geometry:
            continue
        kept_forward = geometry.pop("forward_length")
        formulas = geometry.get("_expressions")
        formulas = formulas if isinstance(formulas, dict) else {}
        forward_formula = formulas.pop("forward_length", None)
        # A forward extension kept beside it was the one in use.
        if "forward_extension" not in geometry:
            forward = _number(kept_forward, BOOM_DEFAULTS.forward_extension)
            aft = _number(geometry.get("length"), BOOM_DEFAULTS.length)
            geometry["forward_extension"] = forward
            geometry["length"] = aft + forward
            aft_formula = formulas.get("length")
            if forward_formula is not None:
                formulas["forward_extension"] = forward_formula
            if aft_formula is not None or forward_formula is not None:
                aft_term = aft_formula.removeprefix("=") if aft_formula else repr(aft)
                forward_term = (
                    forward_formula.removeprefix("=") if forward_formula else repr(forward)
                )
                formulas["length"] = f"=({aft_term}) + ({forward_term})"
        if formulas:
            geometry["_expressions"] = formulas
        else:
            geometry.pop("_expressions", None)
        changed = True
    return changed


def upgrade_mirror_planes(data: dict[str, Any]) -> bool:
    """Turn the mirror of a lifting surface, boom or pod, its geometry's ``mirror``
    and a boom's or pod's ``symmetry``, into the component's ``mirror`` plane: XZ for
    one mirrored of its own (bilateral, or mirrored with no symmetry kept); none for
    one that followed its parent or was single. Returns whether ``data`` changed."""
    changed = False
    for component in data.get("components") or ():
        if not isinstance(component, dict) or component.get("type") not in (
            _LIFTING_SURFACE_TYPE,
            _BOOM_TYPE,
            _POD_TYPE,
        ):
            continue
        parameters = component.get("parameters")
        geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
        if not isinstance(geometry, dict) or not {"mirror", "symmetry"} & geometry.keys():
            continue
        mirrored = geometry.pop("mirror", False) is True
        symmetry = geometry.pop("symmetry", None)
        if symmetry is not None:
            mirrored = symmetry == "bilateral"
        if mirrored:
            component["mirror"] = "XZ"
        changed = True
    return changed


def upgrade_root_fairings(data: dict[str, Any]) -> bool:
    """Name root fairing types by their current names (blend is fairing, carry_through
    straight) and move a fairing's ``z_offset`` into its edges that have none, with its
    formula. Returns whether ``data`` changed."""
    changed = False
    for component in data.get("components") or ():
        if not isinstance(component, dict) or component.get("type") != _ROOT_FAIRING_TYPE:
            continue
        parameters = component.get("parameters")
        geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
        if not isinstance(geometry, dict):
            continue
        name = geometry.get("type")
        if name in _ROOT_FAIRING_TYPE_NAMES:
            geometry["type"] = _ROOT_FAIRING_TYPE_NAMES[name]
            changed = True
        if "z_offset" not in geometry:
            continue
        z_offset = geometry.pop("z_offset")
        formulas = geometry.get("_expressions")
        formula = formulas.pop("z_offset", None) if isinstance(formulas, dict) else None
        if isinstance(formulas, dict) and not formulas:
            del geometry["_expressions"]
        for edge in (geometry.get("le"), geometry.get("te")):
            if isinstance(edge, dict) and "z_offset" not in edge:
                edge["z_offset"] = z_offset
                if formula is not None:
                    edge.setdefault("_expressions", {})["z_offset"] = formula
        changed = True
    return changed


def upgrade_tip_caps(data: dict[str, Any]) -> bool:
    """Turn winglets and wing tip treatments into tip caps.

    A winglet component becomes a tip cap of type winglet, replacing a tip cap
    already on its wing; a winglet tip cap gets the winglet defaults for the
    parameters it does not hold. A wing's round, sharp or
    raked ``tip_treatment`` becomes a tip cap attached to the wing, unless the wing has
    one already; a flat tip treatment is dropped, since a wing without a tip cap ends
    flat. Returns whether ``data`` changed.
    """
    components = data.get("components")
    if not isinstance(components, list):
        return False
    changed = False
    # A winglet shaped its wing's tip, so it wins over a tip cap already on the wing.
    winglet_wings = {
        str(c.get("attach_to"))
        for c in components
        if isinstance(c, dict) and c.get("type") == _WINGLET_TYPE
    }
    kept = [
        c
        for c in components
        if not (
            isinstance(c, dict)
            and c.get("type") == _TIP_CAP_TYPE
            and str(c.get("attach_to")) in winglet_wings
        )
    ]
    if len(kept) != len(components):
        components[:] = kept
        changed = True
    for component in components:
        if isinstance(component, dict) and component.get("type") == _WINGLET_TYPE:
            component["type"] = _TIP_CAP_TYPE
            geometry = component.setdefault("parameters", {}).setdefault("geometry", {})
            geometry["type"] = "winglet"
            changed = True
        if not isinstance(component, dict) or component.get("type") != _TIP_CAP_TYPE:
            continue
        parameters = component.get("parameters")
        geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
        if isinstance(geometry, dict) and geometry.get("type") == "winglet":
            # A winglet's parameters it does not hold had their defaults, also in
            # one turned into a tip cap before they were filled in.
            for key, value in asdict(WINGLET_DEFAULTS).items():
                if key not in geometry:
                    geometry[key] = value
                    changed = True

    capped = {
        str(c.get("attach_to"))
        for c in components
        if isinstance(c, dict) and c.get("type") == _TIP_CAP_TYPE
    }
    ids = {str(c.get("id")) for c in components if isinstance(c, dict)}
    names = {str(c.get("name") or "") for c in components if isinstance(c, dict)}
    for wing in list(components):
        if not isinstance(wing, dict) or wing.get("type") != _LIFTING_SURFACE_TYPE:
            continue
        parameters = wing.get("parameters")
        geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
        if not isinstance(geometry, dict) or "tip_treatment" not in geometry:
            continue
        tip = geometry.pop("tip_treatment")
        changed = True
        wing_id = str(wing["id"])
        if not isinstance(tip, dict) or tip.get("type") == "flat" or wing_id in capped:
            continue
        cap_id, name = _unique(f"{wing_id}-tip-cap", "Tip Cap", ids, names)
        ids.add(cap_id)
        names.add(name)
        components.append(
            {
                "kind": "component",
                "id": cap_id,
                "name": name,
                "type": _TIP_CAP_TYPE,
                "attach_to": wing_id,
                "parameters": {"geometry": {"anchor": "wing_tip", **tip}},
            }
        )
    return changed


def _unique(base_id: str, base_name: str, ids: set[str], names: set[str]) -> tuple[str, str]:
    if base_id not in ids and base_name not in names:
        return base_id, base_name
    suffix = 2
    while f"{base_id}-{suffix}" in ids or f"{base_name} {suffix}" in names:
        suffix += 1
    return f"{base_id}-{suffix}", f"{base_name} {suffix}"


def upgrade_polygon_profiles(data: dict[str, Any]) -> bool:
    """Turn fuselage and pod polygons given by their vertices into regular polygons
    with as many sides (3 to 12) and the same bounding box. Returns whether ``data``
    changed."""
    from .engine.polygon_profile import section_profiles, upgrade_polygon_profile

    changed = False
    for component in data.get("components") or []:
        if not isinstance(component, dict) or component.get("type") not in _PROFILED_TYPES:
            continue
        geometry = (component.get("parameters") or {}).get("geometry")
        if isinstance(geometry, dict):
            for profile in section_profiles(geometry):
                changed = upgrade_polygon_profile(profile) or changed
    return changed
