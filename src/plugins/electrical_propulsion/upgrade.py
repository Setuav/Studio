"""Rewrites of propulsion project data saved in older layouts."""

from __future__ import annotations

from typing import Any

from plugins.electrical_propulsion.models.propulsor import PROPULSOR_TYPE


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
