"""What Studio's core contributes itself: its component and record types and project
upgrades."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from setuav_studio.model.constraint import CONSTRAINT_TYPE

from .contributions import ComponentTypeContribution, ParameterField, RecordTypeContribution

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument

    from .api import StudioAPI

POINT_MASS_TYPE = "org.setuav.core:point-mass"
# Whose data the core's own is in a project's ``data_versions``.
CORE_DATA = "org.setuav.studio"
# Early development projects kept parameter relations and driver groups that nothing reads.
_UNUSED_RELATION_KEYS = ("parameter_relations", "driver_groups")

CONSTRAINT_FIELDS = (
    ParameterField(
        key="expression",
        label="Expression",
        field_type=str,
        default="",
        allow_formula=False,
        names_components=True,
        tooltip="A rule that holds, such as total_mass < 2000",
    ),
    ParameterField(
        key="severity",
        label="Severity",
        field_type=str,
        default="warning",
        options=(("warning", "Warning"), ("error", "Error"), ("info", "Info")),
        allow_formula=False,
    ),
    ParameterField(
        key="enabled", label="Enabled", field_type=bool, default=True, allow_formula=False
    ),
    ParameterField(
        key="description", label="Description", field_type=str, default="", allow_formula=False
    ),
)


def new_point_mass(_project: ProjectDocument, _target: dict[str, Any] | None) -> dict[str, Any]:
    """A 50 g point mass at the vehicle origin."""
    return {
        "transform": {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        },
        "mass": 50.0,
    }


def drop_unused_relations(data: dict[str, Any]) -> bool:
    """Remove the parameter relations and driver groups no Studio reads; return whether any were."""
    removed = [key for key in _UNUSED_RELATION_KEYS if data.pop(key, None) is not None]
    return bool(removed)


def constraints_as_records(data: dict[str, Any]) -> bool:
    """Make the project's list of constraints its constraint records, each keeping its
    id and name and its rule as parameters; return whether it had any."""
    constraints = [c for c in data.pop("constraints", None) or () if isinstance(c, dict)]
    records = data.setdefault("records", []) if constraints else []
    taken = {
        str(item.get("id"))
        for item in (*(data.get("components") or ()), *records)
        if isinstance(item, dict)
    }
    for index, constraint in enumerate(constraints, start=1):
        base = str(constraint.get("id") or f"c_{index}")
        record_id, suffix = base, 2
        while record_id in taken:
            record_id, suffix = f"{base}_{suffix}", suffix + 1
        taken.add(record_id)
        record: dict[str, Any] = {"id": record_id, "type": CONSTRAINT_TYPE}
        if constraint.get("name"):
            record["name"] = str(constraint["name"])
        record["parameters"] = {k: v for k, v in constraint.items() if k not in ("id", "name")}
        records.append(record)
    return bool(constraints)


def upgrade_to_1(data: dict[str, Any]) -> bool:
    """Bring data saved before versions were kept to version 1; return whether it
    changed. Data already in that layout stays as it is."""
    dropped = drop_unused_relations(data)
    return constraints_as_records(data) or dropped


# What formulas called the values of any component, and the field each is.
_VALUE_NAMES = (
    (r"(?:transform\.(?:position\.)?|position\.)?([xyz])", r"position_\1"),
    (r"(?:transform\.)?(?:rotation\.)?(roll|pitch|yaw)", r"rotation_\1"),
    (r"local_cg\.([xyz])", r"cg_\1"),
    (r"inertia\.(i[xyz]{2})", r"inertia_\1"),
    (r"envelope\.(size|offset)_mm\.([xyz])", r"envelope_\1_\2"),
)


def _value_name(_component: dict[str, Any], owner: str, value: str) -> str | None:
    for old, new in _VALUE_NAMES:
        if match := re.fullmatch(old, value):
            return f"{owner}.{match.expand(new)}"
    return None


def upgrade_to_2(data: dict[str, Any]) -> bool:
    """Name the values of components in formulas by their fields, the only names they
    have now: ``main_wing.x`` as ``main_wing.position_x``, and ``main_wing_mass`` as
    ``main_wing.mass``; return whether a formula changed."""
    from setuav_studio.model.symbol import rewrite_component_values

    return rewrite_component_values(data, _value_name, split_flat_names=True)


def register_native(api: StudioAPI) -> None:
    """Register the component and record types and project upgrades the core itself
    defines."""
    api.register_project_upgrades(CORE_DATA, (upgrade_to_1, upgrade_to_2))
    api.register_record_type(
        RecordTypeContribution(
            id=CONSTRAINT_TYPE,
            name="Constraint",
            fields=CONSTRAINT_FIELDS,
            project_wide=True,
            icon="constraint",
        )
    )
    api.register_component_type(
        ComponentTypeContribution(
            id=POINT_MASS_TYPE,
            name="Point Mass",
            icon="point_mass",
            category="Structure",
            can_be_attach_target=False,
            create=new_point_mass,
        )
    )


__all__ = [
    "CONSTRAINT_FIELDS",
    "POINT_MASS_TYPE",
    "constraints_as_records",
    "drop_unused_relations",
    "register_native",
]
