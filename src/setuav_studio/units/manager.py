"""Central Unit Manager with persisted display units and a change signal."""

from __future__ import annotations

import math

from setuav_studio.settings import load_settings, save_settings
from setuav_studio.signal import Signal
from setuav_studio.units.format import (
    DEFAULT_RESULT_DIGITS,
    RESULT_DIGITS,
    format_engineering_value,
    format_significant,
)
from setuav_studio.units.presets import PRESETS
from setuav_studio.units.quantities import (
    QUANTITIES,
    get_quantity_for_unit,
)


def convert_value(
    value: float,
    quantity_id: str,
    from_unit_id: str,
    to_unit_id: str,
) -> float:
    """Convert a numeric value between two units of the same physical quantity."""
    if from_unit_id == to_unit_id:
        return float(value)

    qty = QUANTITIES.get(quantity_id)
    if qty is None:
        return float(value)

    return qty.convert(value, from_unit_id, to_unit_id)


class UnitManager:
    """Central singleton managing application-wide display units and conversions, and
    the digits computed values are shown with.

    ``units_changed`` is emitted when they are saved.
    """

    _SETTINGS_PREFIX = "units/"
    _PRESET_KEY = "units/active_preset"
    _RESULT_DIGITS_KEY = "units/result_digits"

    def __init__(self) -> None:
        self.units_changed = Signal()
        self._display_units: dict[str, str] = {}
        self._active_preset: str = "si"
        self._result_digits = DEFAULT_RESULT_DIGITS
        self._load_from_settings()

    def _load_from_settings(self) -> None:
        settings = load_settings()
        self._active_preset = str(settings.get(self._PRESET_KEY, "si")).lower()

        preset_defaults = PRESETS.get(self._active_preset, PRESETS["si"])
        for q_id, q_def in QUANTITIES.items():
            fallback = preset_defaults.get(q_id, q_def.base_unit_id)
            saved_unit = str(settings.get(f"{self._SETTINGS_PREFIX}{q_id}", fallback))
            resolved = q_def.resolve_unit(saved_unit)
            self._display_units[q_id] = resolved.id if resolved is not None else fallback

        digits = settings.get(self._RESULT_DIGITS_KEY)
        self._result_digits = digits if digits in RESULT_DIGITS else DEFAULT_RESULT_DIGITS

    def save_to_settings(self) -> None:
        values: dict[str, str | int] = {
            self._PRESET_KEY: self._active_preset,
            self._RESULT_DIGITS_KEY: self._result_digits,
        }
        for q_id, unit_id in self._display_units.items():
            values[f"{self._SETTINGS_PREFIX}{q_id}"] = unit_id
        save_settings(values)
        self.units_changed.emit()

    @property
    def result_digits(self) -> int:
        """The significant digits computed values are shown with, one of ``RESULT_DIGITS``."""
        return self._result_digits

    @result_digits.setter
    def result_digits(self, digits: int) -> None:
        if digits not in RESULT_DIGITS:
            raise ValueError(f"Results show one of {RESULT_DIGITS} digits, not {digits}")
        self._result_digits = digits

    def format_result(self, value: object) -> str:
        """A computed value, already in the unit it is shown in, with the user's digits."""
        return format_significant(value, self._result_digits)

    def get_active_preset(self) -> str:
        return self._active_preset

    def set_active_preset(self, preset_id: str) -> None:
        preset_id = preset_id.lower()
        if preset_id in PRESETS:
            self._active_preset = preset_id
            preset_map = PRESETS[preset_id]
            for q_id in QUANTITIES:
                if q_id in preset_map:
                    self._display_units[q_id] = preset_map[q_id]
        else:
            self._active_preset = "custom"

    def get_display_unit(self, quantity_id: str) -> str:
        """Get the active display unit ID for a physical quantity (e.g. 'mm', 'in')."""
        if quantity_id in self._display_units:
            return self._display_units[quantity_id]
        qty = QUANTITIES.get(quantity_id)
        return qty.base_unit_id if qty else ""

    def set_display_unit(self, quantity_id: str, unit_id: str) -> None:
        """Set display unit for a quantity and switch preset to 'custom' if needed."""
        qty = QUANTITIES.get(quantity_id)
        if qty and unit_id in qty.units:
            self._display_units[quantity_id] = unit_id
            self._check_and_update_active_preset()

    def _check_and_update_active_preset(self) -> None:
        for preset_id, preset_map in PRESETS.items():
            matches = True
            for q_id, u_id in self._display_units.items():
                if q_id in preset_map and preset_map[q_id] != u_id:
                    matches = False
                    break
            if matches:
                self._active_preset = preset_id
                return
        self._active_preset = "custom"

    def get_unit_symbol(self, quantity_or_unit: str, unit_id: str | None = None) -> str:
        """Get the human-readable display symbol (e.g. 'dm²', 'in', '°', 'kg·m²')."""
        if not quantity_or_unit:
            return unit_id or ""
        q_id = get_quantity_for_unit(quantity_or_unit) or quantity_or_unit
        qty = QUANTITIES.get(q_id)
        if not qty:
            return unit_id or quantity_or_unit
        u_id = unit_id or self.get_display_unit(q_id)
        u_def = qty.resolve_unit(u_id)
        return u_def.symbol if u_def else u_id

    def to_display(self, base_value: float, quantity_or_schema_unit: str) -> float:
        """Convert a base storage value to the user's active display unit."""
        q_id = get_quantity_for_unit(quantity_or_schema_unit) or quantity_or_schema_unit
        qty = QUANTITIES.get(q_id)
        if qty is None:
            return float(base_value)

        target_unit = self.get_display_unit(q_id)
        return convert_value(base_value, q_id, qty.base_unit_id, target_unit)

    def display_decimals(self, quantity_or_schema_unit: str | None, decimals: int) -> int:
        """Decimals that keep a precision of ``decimals`` base-unit places in the display unit.

        A precision of 0.1 g shows as 0.0001 kg, and 0.001 dm³ as 1 cm³.
        """
        if not quantity_or_schema_unit:
            return decimals
        q_id = get_quantity_for_unit(quantity_or_schema_unit) or quantity_or_schema_unit
        qty = QUANTITIES.get(q_id)
        unit = qty.resolve_unit(self.get_display_unit(q_id)) if qty is not None else None
        if unit is None:
            return decimals
        base_per_unit = abs(unit.to_base_value(1.0) - unit.to_base_value(0.0))
        if base_per_unit <= 0.0:
            return decimals
        return max(0, decimals + math.ceil(math.log10(base_per_unit) - 1e-9))

    def format_number(
        self, base_value: float, quantity_or_schema_unit: str | None, decimals: int
    ) -> str:
        """``base_value`` as a number in the active display unit, e.g. ``"0.136"`` for 136 g."""
        if not quantity_or_schema_unit:
            return format_engineering_value(base_value, decimals)
        return format_engineering_value(
            self.to_display(base_value, quantity_or_schema_unit),
            self.display_decimals(quantity_or_schema_unit, decimals),
        )

    def format_value(
        self, base_value: float, quantity_or_schema_unit: str | None, decimals: int
    ) -> str:
        """``base_value`` in the active display unit with its symbol, e.g. ``"0.136 kg"``."""
        number = self.format_number(base_value, quantity_or_schema_unit, decimals)
        symbol = self.get_unit_symbol(quantity_or_schema_unit) if quantity_or_schema_unit else ""
        return f"{number} {symbol}" if symbol else number

    def to_base(self, display_value: float, quantity_or_schema_unit: str) -> float:
        """Convert a display unit value back to standard base storage unit."""
        q_id = get_quantity_for_unit(quantity_or_schema_unit) or quantity_or_schema_unit
        qty = QUANTITIES.get(q_id)
        if qty is None:
            return float(display_value)

        current_unit = self.get_display_unit(q_id)
        return convert_value(display_value, q_id, current_unit, qty.base_unit_id)


_unit_manager_instance: UnitManager | None = None


def get_unit_manager() -> UnitManager:
    """Get the global UnitManager instance."""
    global _unit_manager_instance
    if _unit_manager_instance is None:
        _unit_manager_instance = UnitManager()
    return _unit_manager_instance


__all__ = [
    "UnitManager",
    "convert_value",
    "get_unit_manager",
]
