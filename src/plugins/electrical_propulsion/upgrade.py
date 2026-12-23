"""Rewrites of propulsion project data saved in older layouts."""

from __future__ import annotations

from typing import Any

from plugins.electrical_propulsion.battery import BATTERY_TYPE
from plugins.electrical_propulsion.propulsor import PROPULSOR_TYPE
from setuav_studio.model.symbol import rewrite_component_values


def upgrade_propulsor_mirror_planes(data: dict[str, Any]) -> bool:
    """Turn a propulsor's ``symmetry`` and ``mirror`` parameters into the component's
    ``mirror`` plane: XZ for one mirrored of its own (bilateral, or mirrored with no
    symmetry kept); none for one that followed its parent or was single. Returns
    whether ``data`` changed."""
    changed = False
    for component in data.get("components") or ():
        if not isinstance(component, dict) or component.get("type") != PROPULSOR_TYPE:
            continue
        parameters = component.get("parameters")
        if not isinstance(parameters, dict) or not {"mirror", "symmetry"} & parameters.keys():
            continue
        mirrored = parameters.pop("mirror", False) is True
        symmetry = parameters.pop("symmetry", None)
        if symmetry is not None:
            mirrored = symmetry == "bilateral"
        if mirrored:
            component["mirror"] = "XZ"
        changed = True
    return changed


def upgrade_battery_energy(data: dict[str, Any]) -> bool:
    """Name a battery's energy in formulas by its field, ``battery.energy_wh`` as
    ``battery.energy``; return whether a formula changed."""

    def energy(component: dict[str, Any], owner: str, value: str) -> str | None:
        is_energy = component.get("type") == BATTERY_TYPE and value == "energy_wh"
        return f"{owner}.energy" if is_energy else None

    return rewrite_component_values(data, energy)
