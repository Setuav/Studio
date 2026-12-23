"""Parameter fields as JSON-ready data, for operations that describe them."""

from __future__ import annotations

from typing import Any

from setuav_studio.api.contributions import ParameterField, TableParameterField
from setuav_studio.units.quantities import QUANTITIES

_KINDS = {
    float: "number",
    int: "integer",
    bool: "boolean",
    str: "text",
    dict: "mapping",
    list: "list",
}


def _unit_of(quantity: str | None) -> str:
    """The unit values of ``quantity`` are in; "" for none."""
    if not quantity:
        return ""
    definition = QUANTITIES[quantity]
    return definition.units[definition.base_unit_id].symbol


def field_info(field: ParameterField) -> dict[str, Any]:
    """What a caller needs to give ``field`` a value: its kind, unit, limits, options
    and default; values are in its ``unit``."""
    info: dict[str, Any] = {
        "key": field.key,
        "label": field.label,
        "kind": "table"
        if isinstance(field, TableParameterField)
        else _KINDS.get(field.field_type, "value"),
        "unit": field.unit or _unit_of(field.quantity),
        "default": field.default,
        "optional": field.optional,
        "readonly": field.readonly,
        "formula": field.takes_formula,
    }
    if field.quantity:
        info["quantity"] = field.quantity
    if field.min_value is not None:
        info["min"] = field.min_value
        info["exclusive_min"] = field.exclusive_min
    if field.max_value is not None:
        info["max"] = field.max_value
        info["exclusive_max"] = field.exclusive_max
    if field.options:
        info["options"] = [
            option[0] if isinstance(option, tuple) else option for option in field.options
        ]
    if field.component_type:
        info["component_type"] = field.component_type
    if field.group:
        info["group"] = field.group
    if field.tooltip:
        info["description"] = field.tooltip
    if isinstance(field, TableParameterField):
        info["columns"] = [field_info(column) for column in field.columns]
    return info


__all__ = ["field_info"]
