"""The battery: a pack of cells of one chemistry."""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component
from setuav_studio.model.expression import set_expression

from ..battery import (
    BATTERY_TYPE,
    CELL_LIMITS,
    CELL_SIZE_AUTO,
    CELL_SIZE_OPTIONS,
    PACK_FORMAT_AUTO,
    PACK_FORMAT_CYLINDRICAL,
    PACK_FORMAT_OPTIONS,
    PACK_FORMAT_POUCH,
    BatteryGeometry,
    BatteryPack,
    battery_geometry,
    battery_pack,
    resolved_pack_format,
)
from ..chemistry import CHEMISTRIES, chemistry_profile

# The cell values the chemistry gives; one set by hand stays until another is picked.
_CELL_VALUES = ("charge_voltage", "cell_resistance", "c_rate", "pack_mass")
_PACK_SIZE = ("pack_length", "pack_width", "pack_height")
_CELL_DIMENSIONS = ("cell_size", "cell_diameter", "cell_height", "cell_spacing")


def _clear(parameters: dict[str, Any], keys: tuple[str, ...]) -> None:
    for key in keys:
        set_expression(parameters, key, None)
        parameters[key] = None


def _set_chemistry(component: dict[str, Any], value: Any, _components: Any) -> None:
    """Pick the chemistry ``value``; the cell values follow it again."""
    parameters = component["parameters"]
    parameters["chemistry"] = value
    _clear(parameters, _CELL_VALUES)


def _set_cell_size(component: dict[str, Any], value: Any, _components: Any) -> None:
    """Pick the cell size ``value``; the cell dimensions follow it again."""
    parameters = component["parameters"]
    parameters["cell_size"] = value
    _clear(parameters, ("cell_diameter", "cell_height"))


def _text(label: str) -> ParameterField:
    return ParameterField(
        label=label, field_type=str, default="", in_parameters=False, allow_formula=False
    )


def _cells(key: str, **kind: Any) -> ParameterField:
    _, low, high = CELL_LIMITS[key]
    return ParameterField(label=CELL_LIMITS[key][0], min_value=low, max_value=high, **kind)


def _follows(
    key: str, label: str, measure: Callable[[Mapping[str, Any], Any], float], **kind: Any
) -> ParameterField:
    """A value that follows the chemistry and the cells while it is empty; set, it
    overrides them."""

    def apply(component: dict[str, Any], value: Any, _components: Any) -> None:
        component["parameters"][key] = value

    return ParameterField(
        label=label, default=None, optional=True, measure=measure, apply=apply, **kind
    )


def _cell(
    key: str, label: str, read: Callable[[BatteryPack], float], **kind: Any
) -> ParameterField:
    return _follows(
        key, label, lambda item, _components: read(battery_pack(item["parameters"])), **kind
    )


def _dimension(
    key: str, label: str, read: Callable[[BatteryGeometry], float], **kind: Any
) -> ParameterField:
    return _follows(
        key,
        label,
        lambda item, _components: read(battery_geometry(item["parameters"])),
        quantity="length",
        decimals=1,
        **kind,
    )


def _of_pack(label: str, read: Callable[[BatteryPack], float], **kind: Any) -> ParameterField:
    """What the pack does."""
    return ParameterField(
        label=label,
        readonly=True,
        measure=lambda item, _components: read(battery_pack(item["parameters"])),
        **kind,
    )


class Battery(Component):
    """A pack of ``cell_count`` cells in series and ``parallel_count`` in parallel, of one
    chemistry and capacity.

    The chemistry gives the cell values and the cells the pack's dimensions; one that is
    set overrides that, and set empty it follows them again. Picking a chemistry drops
    the cell values set by hand, and picking a cell size the cell's dimensions. The
    component's mass is the pack's.
    """

    COMPONENT_TYPE = BATTERY_TYPE

    chemistry = ParameterField(
        label="Chemistry",
        field_type=str,
        default=CHEMISTRIES[0],
        options=CHEMISTRIES,
        allow_formula=False,
        tooltip="Cell chemistry; selects the discharge curves and scaling rules.",
        apply=_set_chemistry,
    )
    manufacturer = _text("Manufacturer")
    model = _text("Model")
    cell_count = _cells(
        "cell_count",
        unit="S",
        field_type=int,
        default=6,
        tooltip="Number of cells connected in series determining voltage.",
    )
    parallel_count = _cells(
        "parallel_count",
        unit="P",
        field_type=int,
        default=1,
        tooltip="Number of cells connected in parallel determining capacity.",
    )
    cell_capacity = _cells(
        "cell_capacity",
        quantity="capacity",
        default=5000.0,
        decimals=0,
        tooltip="Rated capacity of one cell.",
    )

    charge_voltage = _cell(
        "charge_voltage",
        "Charge Voltage",
        lambda pack: pack.charge_voltage_v,
        quantity="voltage",
        decimals=2,
        tooltip="Cell charge voltage; empty uses the chemistry default.",
    )
    cell_resistance = _cell(
        "cell_resistance",
        "Cell Resistance (50% DoD)",
        lambda pack: pack.cell_resistance_ohm,
        quantity="resistance",
        min_value=1e-5,
        max_value=10.0,
        decimals=4,
        tooltip="Cell DC resistance at half depth of discharge; empty scales the "
        "chemistry's specific resistance with the capacity.",
    )
    c_rate = _cell(
        "c_rate",
        "Continuous C-Rate",
        lambda pack: pack.c_rate,
        unit="C",
        min_value=0.1,
        max_value=500.0,
        decimals=1,
        tooltip="Continuous discharge rate; empty uses the chemistry default.",
    )
    pack_mass = _cell(
        "pack_mass",
        "Pack Mass",
        lambda pack: pack.mass_g,
        quantity="mass",
        min_value=1.0,
        max_value=1e6,
        decimals=1,
        tooltip="Pack mass with wiring and packaging; empty scales the chemistry's "
        "mass rule with the capacity.",
    )

    capacity = _of_pack(
        "Pack Capacity", lambda pack: pack.capacity_mah, quantity="capacity", decimals=0
    )
    nominal_voltage = _of_pack(
        "Nominal Voltage", lambda pack: pack.nominal_voltage_v, quantity="voltage", decimals=1
    )
    full_voltage = _of_pack(
        "Full-Charge Voltage", lambda pack: pack.full_voltage_v, quantity="voltage"
    )
    cutoff_voltage = _of_pack(
        "Cut-Off Voltage", lambda pack: pack.cutoff_voltage_v, quantity="voltage"
    )
    internal_resistance = _of_pack(
        "Internal Resistance (50% DoD)",
        lambda pack: pack.internal_resistance_ohm,
        quantity="resistance",
        decimals=4,
    )
    max_current = _of_pack(
        "Max Continuous Current", lambda pack: pack.max_current_a, quantity="current", decimals=1
    )
    energy = _of_pack("Energy", lambda pack: pack.energy_wh, quantity="energy", decimals=1)

    pack_format = ParameterField(
        label="Pack Format",
        field_type=str,
        default=PACK_FORMAT_AUTO,
        options=PACK_FORMAT_OPTIONS,
        allow_formula=False,
        tooltip="3D pack style; Auto picks Pouch for LiPo and Cylindrical for Li-Ion.",
    )
    cell_size = ParameterField(
        label="Cell Size",
        field_type=str,
        default=CELL_SIZE_AUTO,
        options=CELL_SIZE_OPTIONS,
        allow_formula=False,
        tooltip="Standard cylindrical cell format (18650 / 21700 / 26650); Auto picks by capacity.",
        apply=_set_cell_size,
    )
    cell_diameter = _dimension(
        "cell_diameter",
        "Cell Diameter",
        lambda pack: pack.cell_diameter_mm,
        min_value=5.0,
        max_value=200.0,
        tooltip="Diameter of one cylindrical cell; empty selects 18650/21700/26650 by capacity.",
    )
    cell_height = _dimension(
        "cell_height",
        "Cell Height",
        lambda pack: pack.cell_height_mm,
        min_value=10.0,
        max_value=500.0,
        tooltip="Height of one cylindrical cell along Z; empty selects 18650/21700/26650 by capacity.",
    )
    cell_spacing = _dimension(
        "cell_spacing",
        "Cell Spacing",
        lambda pack: pack.cell_spacing_mm,
        min_value=0.0,
        max_value=50.0,
        tooltip="Gap between neighboring cylindrical cells; empty uses 1.0 mm.",
    )
    pack_length = _dimension(
        "pack_length",
        "Length (X)",
        lambda pack: pack.length_mm,
        min_value=5.0,
        max_value=2000.0,
        tooltip="Pouch pack length along X; empty scales automatically from the cells.",
    )
    pack_width = _dimension(
        "pack_width",
        "Width (Y)",
        lambda pack: pack.width_mm,
        min_value=5.0,
        max_value=2000.0,
        tooltip="Pouch pack width along Y; empty scales automatically from the cells.",
    )
    pack_height = _dimension(
        "pack_height",
        "Height (Z)",
        lambda pack: pack.height_mm,
        min_value=2.0,
        max_value=2000.0,
        tooltip="Pouch pack height along Z; empty scales automatically from the cells.",
    )
    pack_corner_radius = _dimension(
        "pack_corner_radius",
        "Corner Radius",
        lambda pack: pack.corner_radius_mm,
        min_value=0.0,
        max_value=100.0,
        tooltip="Fillet radius on the pouch pack's vertical corners; empty uses 4.0 mm.",
    )

    @classmethod
    def fields_of(cls, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """Its fields, with the dimensions its format has: a pack of cylindrical cells
        is as large as they make it."""
        parameters = component.get("parameters") or {}
        known = cls.pack_format.chosen(parameters) is not None
        return _fields_of(
            cls,
            cls.chemistry.chosen(parameters),
            resolved_pack_format(parameters) if known else None,
        )


@functools.cache
def _fields_of(
    cls: type[Battery], chemistry: str | None, pack_format: str | None
) -> tuple[ParameterField, ...]:
    dropped: set[str] = set()
    changed: dict[str, ParameterField] = {}
    if chemistry is None:
        dropped.update(_CELL_VALUES)
    else:
        profile = chemistry_profile(chemistry)
        changed["charge_voltage"] = replace(
            cls.charge_voltage,
            min_value=profile.min_charge_voltage_v,
            max_value=profile.max_charge_voltage_v,
        )
    if pack_format != PACK_FORMAT_CYLINDRICAL:
        dropped.update(_CELL_DIMENSIONS)
    if pack_format != PACK_FORMAT_POUCH:
        dropped.add("pack_corner_radius")
    if pack_format == PACK_FORMAT_CYLINDRICAL:
        for key in _PACK_SIZE:
            field = getattr(cls, key)
            changed[key] = replace(field, optional=False, readonly=True, apply=None, tooltip="")
    elif pack_format != PACK_FORMAT_POUCH:
        dropped.update(_PACK_SIZE)
    return tuple(changed.get(f.key, f) for f in cls.get_fields() if f.key not in dropped)


def check_battery(component: Mapping[str, Any], _components: Any) -> None:
    """Refuse a battery whose pack or 3D pack cannot be made."""
    battery_geometry(component["parameters"])
