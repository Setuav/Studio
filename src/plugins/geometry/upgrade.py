"""Rewrites of geometry project data saved in older layouts."""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

from setuav_studio.model.symbol import rewrite_component_values

from .components.common import geometry_of
from .engine.boom_geometry import BOOM_DEFAULTS
from .engine.lifting_surface_tips import WINGLET_DEFAULTS

_FUSELAGE_TYPE = "org.setuav.core:fuselage"
_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_CONTROL_SURFACE_TYPE = "org.setuav.core:control-surface"
_TIP_CAP_TYPE = "org.setuav.core:tip-cap"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"
_ROOT_FAIRING_TYPE_NAMES = {"blend": "fairing", "carry_through": "straight"}
_WINGLET_TYPE = "org.setuav.core:winglet"
_BOOM_TYPE = "org.setuav.core:boom"
_POD_TYPE = "org.setuav.core:pod"
_PROFILED_TYPES = (_FUSELAGE_TYPE, _POD_TYPE)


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


def upgrade_to_2(data: dict[str, Any]) -> bool:
    """Name a lifting surface's values in formulas by its fields, the only names they
    have now: ``main_wing.planform_area`` as ``main_wing.area``; return whether a
    formula changed."""
    return rewrite_component_values(data, _wing_value)


def upgrade_to_3(data: dict[str, Any]) -> bool:
    """Name the values of the other geometry types in formulas by their fields too:
    ``fuselage.section_2.width`` as ``fuselage.segments[0].sections[2].width``; return
    whether a formula changed."""
    return rewrite_component_values(data, _part_value)


# What formulas called a lifting surface's values that its fields name now.
_WING_NAMES = {
    "planform_area": "area",
    "wingspan": "span",
    "ar": "aspect_ratio",
    "taper": "taper_ratio",
    "average_chord": "ave_chord",
    "sweep_angle": "sweep",
    "dihedral_angle": "dihedral",
    "washout": "twist",
    "root_fillet_upper_radius": "root_fillet.upper_radius",
    "root_fillet_lower_radius": "root_fillet.lower_radius",
}
# What its sections and profile stations kept their values under, and their columns now.
_STATION_NAMES = {
    "tip.chord": "tip_chord",
    "position.x": "x",
    "position.y": "y",
    "position.z": "z",
    "rotation.x": "roll",
    "rotation.y": "twist",
}


def upgrade_to_4(data: dict[str, Any]) -> bool:
    """Give the booms of the first layout their construction; return whether one lacked it."""
    return upgrade_boom_constructions(data)


def _wing_value(component: dict[str, Any], owner: str, value: str) -> str | None:
    """What stands now for ``owner.value`` of a lifting surface; None when it stays."""
    if component.get("type") != _LIFTING_SURFACE_TYPE:
        return None
    if value in _WING_NAMES:
        return f"{owner}.{_WING_NAMES[value]}"
    # A section or a station was one name with its number, ``section_0``, and once with
    # its value too, ``section_0_span``.
    match = re.fullmatch(r"(section|profile)(?:_|s\[)(\d+)\]?(?:[_.](.+))?", value)
    if match is None:
        return None
    row = f"{owner}.{match[1]}s[{match[2]}]"
    return row if match[3] is None else f"{row}.{_STATION_NAMES.get(match[3], match[3])}"


# What formulas called the values of the other types that a field names now.
_PART_NAMES = {
    _FUSELAGE_TYPE: {"max_width": "width", "max_height": "height"},
    _POD_TYPE: {"max_width": "width", "max_height": "height", "loft_method": "loft"},
    _TIP_CAP_TYPE: {"tip_type": "shape"},
}


def _part_value(component: dict[str, Any], owner: str, value: str) -> str | None:
    """What stands now for ``owner.value`` of a geometry type that is no lifting surface;
    None when it stays."""
    kind = str(component.get("type") or "")
    if value in _PART_NAMES.get(kind, {}):
        return f"{owner}.{_PART_NAMES[kind][value]}"
    if kind == _ROOT_FAIRING_TYPE and value == "z_offset":
        # Only a fairing has the two it was the mean of; it was 0 for the others.
        fairing = geometry_of(component).get("type") == "fairing"
        return f"(({owner}.le_z_offset + {owner}.te_z_offset) / 2)" if fairing else "0.0"
    if kind == _CONTROL_SURFACE_TYPE and value == "eta_length":
        return f"({owner}.eta_end - {owner}.eta_start)"
    if kind in _PROFILED_TYPES:
        return _section_value(component, owner, value)
    return None


def _section_value(component: dict[str, Any], owner: str, value: str) -> str | None:
    """What stands now for ``owner.value``, a value of a section of a fuselage or pod."""
    segments = geometry_of(component).get("segments") or []
    places = [
        (
            f"segments[{i}].sections[{j}]"
            if component["type"] == _FUSELAGE_TYPE
            else f"sections[{j}]",
            s,
        )
        for i, segment in enumerate(segments)
        for j, s in enumerate(segment.get("sections") or ())
    ]
    if value == "section_count":
        return str(len(places))
    # A fuselage's sections were numbered across its segments.
    match = re.fullmatch(r"(?:section_|sections\[)(\d+)\]?(?:[_.](.+))?", value)
    if match is not None and int(match[1]) < len(places):
        place, section = places[int(match[1])]
        rest = match[2]
    else:
        place, section, rest = next(
            ((p, s, value[len(p) + 1 :]) for p, s in places if value.startswith(f"{p}.")),
            ("", {}, None),
        )
        if rest is None:
            return None
    row = f"{owner}.{place}"
    if rest is None:
        return row
    axis = re.fullmatch(r"(?:(position|rotation)\.)?([xyz])", rest)
    if axis is not None:
        return f"{row}.{axis[1] or 'position'}_{axis[2]}"
    if rest in ("width", "height"):
        return _profile_size(row, str(section["profile"].get("type") or "circle"), rest)
    return f"{row}.{'type' if rest == 'shape' else rest.removeprefix('profile.')}"


def _profile_size(row: str, profile: str, side: str) -> str:
    """The ``width`` or ``height`` of the section ``row``, which every profile had: by
    the values its type has."""
    if profile == "point":
        return "0.0"
    if profile == "circle":
        return f"{row}.diameter"
    if profile == "trapezoid" and side == "width":
        return f"max({row}.top_width, {row}.bottom_width)"
    if profile == "triangle" and side == "width":
        return f"{row}.base_width"
    return f"{row}.{side}"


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


def upgrade_boom_constructions(data: dict[str, Any]) -> bool:
    """Write down that a boom saved before booms had a ``construction``, with a taper or
    a flattened section, is lofted. Returns whether ``data`` changed."""
    changed = False
    for component in data.get("components") or ():
        if not isinstance(component, dict) or component.get("type") != _BOOM_TYPE:
            continue
        parameters = component.get("parameters")
        geometry = parameters.get("geometry") if isinstance(parameters, dict) else None
        if not isinstance(geometry, dict) or "root_diameter" not in geometry:
            continue
        if "construction" in geometry or "diameter" in geometry:
            continue
        root = _number(geometry["root_diameter"], BOOM_DEFAULTS.root_diameter)
        tip = _number(geometry.get("tip_diameter"), root)
        if tip != root or _number(geometry.get("aspect_ratio"), 1.0) != 1.0:
            geometry["construction"] = "lofted"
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
