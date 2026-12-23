"""A battery as its cells make it: the pack's performance and its 3D pack."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any

from plugins.electrical_propulsion.chemistry import (
    ChemistryProfile,
    UsableCurves,
    chemistry_profile,
)

if TYPE_CHECKING:
    from pythrust.battery import RateMapBattery

BATTERY_TYPE = "org.setuav.core:battery"

# How many cells a pack has and how large they are: the label and the range of each, a
# whole number when its range is.
CELL_LIMITS: dict[str, tuple[str, float, float]] = {
    "cell_count": ("Series Count (S)", 1, 32),
    "parallel_count": ("Parallel Count (P)", 1, 64),
    "cell_capacity": ("Cell Capacity", 100.0, 200000.0),
}

PACK_FORMAT_AUTO = "auto"
PACK_FORMAT_POUCH = "pouch"
PACK_FORMAT_CYLINDRICAL = "cylindrical"
PACK_FORMAT_NONE = "none"
PACK_FORMAT_OPTIONS = (
    (PACK_FORMAT_AUTO, "Auto (from Chemistry)"),
    (PACK_FORMAT_POUCH, "Pouch (LiPo)"),
    (PACK_FORMAT_CYLINDRICAL, "Cylindrical (Li-Ion)"),
    (PACK_FORMAT_NONE, "None"),
)

CELL_SIZE_AUTO = "auto"
CYLINDRICAL_CELL_SIZES: dict[str, tuple[float, float]] = {
    "18650": (18.2, 65.2),
    "21700": (21.2, 70.5),
    "26650": (26.5, 65.5),
}
CELL_SIZE_OPTIONS = (
    (CELL_SIZE_AUTO, "Auto (from Capacity)"),
    ("18650", "18650 (18.2 × 65.2 mm)"),
    ("21700", "21700 (21.2 × 70.5 mm)"),
    ("26650", "26650 (26.5 × 65.5 mm)"),
)

# Typical wrapped LiPo pack density (g/mm^3) and pouch aspect ratios (L/W, single-layer t/W).
_LIPO_PACK_DENSITY_G_PER_MM3 = 0.00195
_LIPO_LENGTH_TO_WIDTH = 3.1
_LIPO_LAYER_THICKNESS_TO_WIDTH = 0.175
_DEFAULT_POUCH_CORNER_RADIUS_MM = 4.0
_DEFAULT_CELL_SPACING_MM = 1.0


@dataclass(frozen=True)
class BatteryGeometry:
    """Resolved 3D geometry of a battery pack (pouch or cylindrical cell matrix)."""

    pack_format: str
    length_mm: float
    width_mm: float
    height_mm: float
    corner_radius_mm: float
    cell_diameter_mm: float
    cell_height_mm: float
    cell_spacing_mm: float
    series: int
    parallel: int


@dataclass(frozen=True)
class BatteryPack:
    """Battery pack of ``series`` x ``parallel`` cells of one chemistry."""

    profile: ChemistryProfile
    series: int
    parallel: int
    cell_capacity_ah: float
    charge_voltage_v: float
    """Cell charge voltage."""
    cell_resistance_ohm: float
    """Cell resistance at half the usable depth of discharge."""
    c_rate: float
    """Continuous discharge rate."""
    mass_g: float
    """Pack mass, cells, wiring and packaging."""

    @cached_property
    def curves(self) -> UsableCurves:
        return self.profile.usable_curves(self.charge_voltage_v)

    @property
    def capacity_mah(self) -> float:
        return self.cell_capacity_ah * 1000.0 * self.parallel

    @property
    def nominal_voltage_v(self) -> float:
        return self.profile.nominal_voltage_v * self.series

    @property
    def full_voltage_v(self) -> float:
        """Pack charge voltage."""
        return self.charge_voltage_v * self.series

    @property
    def cutoff_voltage_v(self) -> float:
        return self.profile.cutoff_voltage_v * self.series

    @property
    def internal_resistance_ohm(self) -> float:
        """Pack resistance at half the usable depth of discharge."""
        return self.cell_resistance_ohm * self.series / self.parallel

    @property
    def max_current_a(self) -> float:
        return self.c_rate * self.cell_capacity_ah * self.parallel

    @property
    def energy_wh(self) -> float:
        """Open-circuit energy from full charge to empty."""
        return self.curves.mean_ocv_v * self.capacity_mah / 1000.0 * self.series

    def rate_map(self) -> RateMapBattery:
        # pythrust.battery imports scipy, which slows Studio's start; load it when used.
        from pythrust.battery import RateMapBattery

        curves = self.curves
        return RateMapBattery(
            name=f"{self.profile.chemistry} {self.cell_capacity_ah * 1000.0:.0f} mAh cell",
            source=self.profile.source,
            capacity_ah=self.cell_capacity_ah,
            cutoff_voltage_v=self.profile.cutoff_voltage_v,
            charge_voltage_v=self.charge_voltage_v,
            max_current_a=self.c_rate * self.cell_capacity_ah,
            series=self.series,
            parallel=self.parallel,
            dod=curves.dod,
            ocv_v=curves.ocv_v,
            resistance_ohm=tuple(r * self.cell_resistance_ohm for r in curves.resistance_ratio),
        )


def battery_pack(parameters: Mapping[str, Any]) -> BatteryPack:
    """Return the pack described by a battery component's parameters.

    Raises ``ValueError`` when a count or the capacity lies outside its range,
    for example after a formula changed it.
    """
    profile = chemistry_profile(str(parameters["chemistry"]))
    for key, (label, low, high) in CELL_LIMITS.items():
        number = float(parameters[key])
        whole = isinstance(low, int)
        if not low <= number <= high or (whole and number != round(number)):
            kind = "a whole number" if whole else "a value"
            raise ValueError(f"{label} must be {kind} from {low:g} to {high:g}, got {number:g}.")
    series = int(parameters["cell_count"])
    parallel = int(parameters["parallel_count"])
    capacity_ah = float(parameters["cell_capacity"]) / 1000.0

    def value(key: str, default: float) -> float:
        # A value not set by hand, kept as None or not kept at all, follows the cells.
        override = parameters.get(key)
        return default if override is None else float(override)

    return BatteryPack(
        profile=profile,
        series=series,
        parallel=parallel,
        cell_capacity_ah=capacity_ah,
        charge_voltage_v=value("charge_voltage", profile.charge_voltage_v),
        cell_resistance_ohm=value("cell_resistance", profile.cell_resistance_ohm(capacity_ah)),
        c_rate=value("c_rate", profile.c_rate),
        mass_g=value("pack_mass", series * parallel * profile.pack_mass_per_cell_g(capacity_ah)),
    )


def resolved_pack_format(parameters: Mapping[str, Any]) -> str:
    """Return the active pack geometry format: ``pouch``, ``cylindrical`` or ``none``."""
    raw = str(parameters.get("pack_format") or PACK_FORMAT_AUTO)
    if raw == PACK_FORMAT_AUTO:
        chemistry = str(parameters.get("chemistry") or "")
        return PACK_FORMAT_CYLINDRICAL if chemistry == "Li-Ion" else PACK_FORMAT_POUCH
    if raw in (PACK_FORMAT_POUCH, PACK_FORMAT_CYLINDRICAL, PACK_FORMAT_NONE):
        return raw
    raise ValueError(f"Unknown battery pack format {raw!r}.")


def default_pouch_dimensions(pack: BatteryPack) -> tuple[float, float, float]:
    """Return ``(length_mm, width_mm, height_mm)`` estimated from the pack's cells and mass."""
    pack_vol = max(1.0, pack.mass_g / _LIPO_PACK_DENSITY_G_PER_MM3)
    layer_vol = pack_vol / pack.series
    width = (layer_vol / (_LIPO_LENGTH_TO_WIDTH * _LIPO_LAYER_THICKNESS_TO_WIDTH)) ** (1.0 / 3.0)
    length = _LIPO_LENGTH_TO_WIDTH * width
    height = pack.series * _LIPO_LAYER_THICKNESS_TO_WIDTH * width
    return (round(length, 1), round(width, 1), round(height, 1))


def default_cylindrical_cell_dimensions(
    cell_capacity_mah: float, cell_size: str = CELL_SIZE_AUTO
) -> tuple[float, float]:
    """Return ``(cell_diameter_mm, cell_height_mm)`` for a standard or auto-picked cell size."""
    if cell_size in CYLINDRICAL_CELL_SIZES:
        return CYLINDRICAL_CELL_SIZES[cell_size]
    if cell_size != CELL_SIZE_AUTO:
        raise ValueError(f"Unknown cylindrical cell size {cell_size!r}.")
    if cell_capacity_mah <= 3600.0:
        return CYLINDRICAL_CELL_SIZES["18650"]
    if cell_capacity_mah <= 6000.0:
        return CYLINDRICAL_CELL_SIZES["21700"]
    return CYLINDRICAL_CELL_SIZES["26650"]


def battery_geometry(parameters: Mapping[str, Any]) -> BatteryGeometry:
    """Resolve a battery's 3D pack geometry from its cells and any user overrides."""
    pack = battery_pack(parameters)
    fmt = resolved_pack_format(parameters)
    def_l, def_w, def_h = default_pouch_dimensions(pack)
    cell_size = str(parameters.get("cell_size") or CELL_SIZE_AUTO)
    def_d, def_ch = default_cylindrical_cell_dimensions(pack.cell_capacity_ah * 1000.0, cell_size)

    def _opt(key: str, default: float, *, allow_zero: bool = False) -> float:
        raw = parameters.get(key)
        val = default if raw is None else float(raw)
        if allow_zero:
            if val < 0.0:
                raise ValueError(f"{key} must be non-negative, got {val:g}.")
        elif val <= 0.0:
            raise ValueError(f"{key} must be positive, got {val:g}.")
        return val

    pouch_l = _opt("pack_length", def_l)
    pouch_w = _opt("pack_width", def_w)
    pouch_h = _opt("pack_height", def_h)
    max_r = max(0.0, 0.5 * min(pouch_l, pouch_w) - 0.1)
    pouch_r = min(
        _opt("pack_corner_radius", _DEFAULT_POUCH_CORNER_RADIUS_MM, allow_zero=True), max_r
    )

    cell_d = _opt("cell_diameter", def_d)
    cell_h = _opt("cell_height", def_ch)
    cell_sp = _opt("cell_spacing", _DEFAULT_CELL_SPACING_MM, allow_zero=True)

    if fmt == PACK_FORMAT_CYLINDRICAL:
        outer_l = round(pack.series * (cell_d + cell_sp) - cell_sp, 1)
        outer_w = round(pack.parallel * (cell_d + cell_sp) - cell_sp, 1)
        outer_h = round(cell_h, 1)
    else:
        outer_l, outer_w, outer_h = pouch_l, pouch_w, pouch_h

    return BatteryGeometry(
        pack_format=fmt,
        length_mm=outer_l,
        width_mm=outer_w,
        height_mm=outer_h,
        corner_radius_mm=round(pouch_r, 2),
        cell_diameter_mm=cell_d,
        cell_height_mm=cell_h,
        cell_spacing_mm=cell_sp,
        series=pack.series,
        parallel=pack.parallel,
    )
