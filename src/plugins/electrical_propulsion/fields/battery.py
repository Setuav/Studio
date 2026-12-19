"""The fields of a battery: its maker, chemistry and cells, the cell values its chemistry
gives unless overridden, its pack's performance, and its 3D pack.

A cell value or a pack dimension is measured from the chemistry and the cells; set, it
overrides that, and set empty it follows them again. Picking a chemistry drops the
overrides; picking a cell size drops the cell dimensions set by hand.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model.expression import set_expression

from ..chemistry import chemistry_profile
from ..models.battery import (
    BATTERY_CYLINDRICAL_OVERRIDES,
    BATTERY_OVERRIDES,
    BATTERY_POUCH_OVERRIDES,
    PACK_FORMAT_CYLINDRICAL,
    PACK_FORMAT_POUCH,
    BatteryGeometry,
    BatteryModel,
    BatteryPack,
    battery_geometry,
    battery_pack,
    resolved_pack_format,
)

_MODEL = {field.key: field for field in BatteryModel.get_scalar_fields()}


def _text(key: str, label: str) -> ParameterField:
    return ParameterField(
        key=key, label=label, field_type=str, default="", in_parameters=False, allow_formula=False
    )


def _clear(parameters: dict[str, Any], keys: tuple[str, ...]) -> None:
    for key in keys:
        set_expression(parameters, key, None)
        parameters[key] = None


def _set_chemistry(component: dict[str, Any], value: Any, _components: Any) -> None:
    """Pick the chemistry ``value``; the cell values follow it again."""
    parameters = component["parameters"]
    parameters["chemistry"] = value
    _clear(parameters, BATTERY_OVERRIDES)


def _set_cell_size(component: dict[str, Any], value: Any, _components: Any) -> None:
    """Pick the cell size ``value``; the cell dimensions follow it again."""
    parameters = component["parameters"]
    parameters["cell_size"] = value
    _clear(parameters, ("cell_diameter", "cell_height"))


def _override(key: str) -> Callable[[dict[str, Any], Any, Any], None]:
    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        component["parameters"][key] = value

    return apply


def _from_pack(read: Callable[[BatteryPack], float]) -> Callable[[Mapping[str, Any], Any], float]:
    return lambda component, _components: read(battery_pack(component["parameters"]))


def _from_geometry(
    read: Callable[[BatteryGeometry], float],
) -> Callable[[Mapping[str, Any], Any], float]:
    return lambda component, _components: read(battery_geometry(component["parameters"]))


MANUFACTURER = _text("manufacturer", "Manufacturer")
MODEL = _text("model", "Model")
CHEMISTRY = replace(_MODEL["chemistry"], allow_formula=False, apply=_set_chemistry)
CONFIGURATION = (
    MANUFACTURER,
    MODEL,
    _MODEL["cell_count"],
    _MODEL["parallel_count"],
    _MODEL["cell_capacity"],
)

# The cell values the chemistry gives, with the range one set by hand takes.
_CELL_VALUES = {
    "charge_voltage": (_from_pack(lambda p: p.charge_voltage_v), None, None),
    "cell_resistance": (_from_pack(lambda p: p.cell_resistance_ohm), 1e-5, 10.0),
    "c_rate": (_from_pack(lambda p: p.c_rate), 0.1, 500.0),
    "pack_mass": (_from_pack(lambda p: p.mass_g), 1.0, 1e6),
}
_CELL = {
    key: replace(
        _MODEL[key],
        optional=True,
        min_value=low,
        max_value=high,
        measure=measure,
        apply=_override(key),
    )
    for key, (measure, low, high) in _CELL_VALUES.items()
}
PACK_VALUES = tuple(
    ParameterField(
        key=key,
        label=label,
        unit=unit,
        quantity=quantity,
        decimals=decimals,
        default=0.0,
        readonly=True,
        measure=_from_pack(read),
    )
    for key, label, unit, quantity, decimals, read in (
        ("capacity", "Pack Capacity", "mAh", "capacity", 0, lambda p: p.capacity_mah),
        ("nominal_voltage", "Nominal Voltage", "V", "voltage", 1, lambda p: p.nominal_voltage_v),
        ("full_voltage", "Full-Charge Voltage", "V", "voltage", 2, lambda p: p.full_voltage_v),
        ("cutoff_voltage", "Cut-Off Voltage", "V", "voltage", 2, lambda p: p.cutoff_voltage_v),
        (
            "internal_resistance",
            "Internal Resistance (50% DoD)",
            "Ω",
            "resistance",
            4,
            lambda p: p.internal_resistance_ohm,
        ),
        ("max_current", "Max Continuous Current", "A", "current", 1, lambda p: p.max_current_a),
        ("energy", "Energy", "Wh", "energy", 1, lambda p: p.energy_wh),
    )
)

PACK_FORMAT = replace(_MODEL["pack_format"], allow_formula=False)
CELL_SIZE = replace(_MODEL["cell_size"], allow_formula=False, apply=_set_cell_size)
_DIMENSION_VALUES = {
    "pack_length": lambda g: g.length_mm,
    "pack_width": lambda g: g.width_mm,
    "pack_height": lambda g: g.height_mm,
    "pack_corner_radius": lambda g: g.corner_radius_mm,
    "cell_diameter": lambda g: g.cell_diameter_mm,
    "cell_height": lambda g: g.cell_height_mm,
    "cell_spacing": lambda g: g.cell_spacing_mm,
}
_DIMENSIONS = {
    key: replace(_MODEL[key], optional=True, measure=_from_geometry(read), apply=_override(key))
    for key, read in _DIMENSION_VALUES.items()
}


def cell_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The cell values; a charge voltage set by hand stays in its chemistry's range."""
    chemistry = CHEMISTRY.chosen(component.get("parameters") or {})
    if chemistry is None:
        return ()
    profile = chemistry_profile(str(chemistry))
    charge = replace(
        _CELL["charge_voltage"],
        min_value=profile.min_charge_voltage_v,
        max_value=profile.max_charge_voltage_v,
    )
    return (charge, *(_CELL[key] for key in BATTERY_OVERRIDES[1:]))


def geometry_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """The pack's format and the dimensions that format has."""
    parameters = component.get("parameters") or {}
    if PACK_FORMAT.chosen(parameters) is None:
        return (PACK_FORMAT,)
    pack_format = resolved_pack_format(parameters)
    if pack_format == PACK_FORMAT_POUCH:
        return (PACK_FORMAT, *(_DIMENSIONS[key] for key in BATTERY_POUCH_OVERRIDES))
    if pack_format == PACK_FORMAT_CYLINDRICAL:
        return (
            PACK_FORMAT,
            CELL_SIZE,
            *(_DIMENSIONS[key] for key in BATTERY_CYLINDRICAL_OVERRIDES),
        )
    return (PACK_FORMAT,)


def battery_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Every field of a battery as it is now."""
    return (
        CHEMISTRY,
        *CONFIGURATION,
        *cell_fields(component),
        *PACK_VALUES,
        *geometry_fields(component),
    )


def check_battery(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a battery whose pack or 3D pack cannot be made."""
    battery_geometry(component["parameters"])
