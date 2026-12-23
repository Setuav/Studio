"""Numbers with what they measure, as scripts write and read them::

    talon.main_wing.span = Length(1.4, "m")
    talon.main_wing.span.to("in")

Studio keeps each quantity in one unit, a length in mm and a mass in g, and so does a
measure, whatever unit it is given in: ``Length(1.4, "m")`` is the number 1400.0, and
two lengths add and compare as numbers do.
"""

from __future__ import annotations

from typing import ClassVar, Self

from .quantities import QUANTITIES
from .unit import UnitDefinition

#: The class of the measures of each quantity.
MEASURES: dict[str, type[Measure]] = {}


class Measure(float):
    """A number of the quantity its class is of, in the unit Studio keeps that in."""

    quantity: ClassVar[str]
    __slots__ = ()

    def __init_subclass__(cls, quantity: str) -> None:
        cls.quantity = quantity
        MEASURES[quantity] = cls

    def __new__(cls, value: float, unit: str) -> Self:
        """``value`` in ``unit``, such as ``"mm"``, ``"dm²"`` or ``"dm2"``.

        @throws ValueError The quantity has no such unit.
        """
        return super().__new__(cls, cls._unit(unit).to_base_value(float(value)))

    @classmethod
    def of(cls, value: float) -> Self:
        """The measure of ``value``, in the unit Studio keeps the quantity in."""
        return float.__new__(cls, value)

    @classmethod
    def _unit(cls, unit: str) -> UnitDefinition:
        units = QUANTITIES[cls.quantity].units.values()
        found = next((u for u in units if unit in (u.id, u.symbol)), None)
        if found is None:
            known = ", ".join(u.symbol for u in units)
            raise ValueError(f"{cls.__name__} has no unit {unit!r}; it has {known}")
        return found

    @property
    def unit(self) -> str:
        """The unit the number is in."""
        return self._unit(QUANTITIES[self.quantity].base_unit_id).symbol

    def to(self, unit: str) -> float:
        """The number in ``unit``.

        @throws ValueError The quantity has no such unit.
        """
        return self._unit(unit).from_base_value(float(self))

    def within(self, quantity: str | None, name: str) -> float:
        """The number in the unit of ``quantity``, for ``name``, which takes that.

        @throws ValueError It measures something else.
        """
        if quantity == self.quantity:
            return float(self)
        own = QUANTITIES[self.quantity]
        asked = QUANTITIES.get(quantity or "")
        if asked is None or asked.dimension != own.dimension:
            takes = MEASURES[asked.id].__name__ if asked else "a plain number"
            raise ValueError(f"{name} takes {takes}, not {type(self).__name__}")
        return float(self) * own.base_in_si / asked.base_in_si

    def __repr__(self) -> str:
        return f"{type(self).__name__}({float(self)!r}, {self.unit!r})"

    def __str__(self) -> str:
        return str(float(self))

    def __getnewargs__(self) -> tuple[float, str]:  # type: ignore[override]
        return float(self), self.unit


class Length(Measure, quantity="length"):
    """A length, kept in mm."""


class Altitude(Measure, quantity="altitude"):
    """An altitude, kept in m."""


class Area(Measure, quantity="area"):
    """An area, kept in dm²."""


class Volume(Measure, quantity="volume"):
    """A volume, kept in dm³."""


class Mass(Measure, quantity="mass"):
    """A mass, kept in g."""


class Angle(Measure, quantity="angle"):
    """An angle, kept in degrees."""


class Velocity(Measure, quantity="velocity"):
    """A speed, kept in m/s."""


class Force(Measure, quantity="force"):
    """A force, kept in N."""


class Torque(Measure, quantity="torque"):
    """A torque, kept in N·m."""


class Pressure(Measure, quantity="pressure"):
    """A pressure, kept in Pa."""


class Power(Measure, quantity="power"):
    """A power, kept in W."""


class Voltage(Measure, quantity="voltage"):
    """A voltage, kept in V."""


class Current(Measure, quantity="current"):
    """A current, kept in A."""


class Capacity(Measure, quantity="capacity"):
    """A battery's capacity, kept in mAh."""


class Energy(Measure, quantity="energy"):
    """An energy, kept in Wh."""


class SpecificEnergy(Measure, quantity="specific_energy"):
    """An energy of a mass, kept in Wh/kg."""


class Resistance(Measure, quantity="resistance"):
    """An electrical resistance."""


class Inertia(Measure, quantity="inertia"):
    """A moment of inertia, kept in kg·m²."""


class WingLoading(Measure, quantity="wing_loading"):
    """A mass on an area, kept in g/dm²."""


class Frequency(Measure, quantity="frequency"):
    """A frequency or speed of rotation, kept in RPM."""


class Density(Measure, quantity="density"):
    """A mass of a volume, kept in kg/m³."""


__all__ = [
    "MEASURES",
    "Altitude",
    "Angle",
    "Area",
    "Capacity",
    "Current",
    "Density",
    "Energy",
    "Force",
    "Frequency",
    "Inertia",
    "Length",
    "Mass",
    "Measure",
    "Power",
    "Pressure",
    "Resistance",
    "SpecificEnergy",
    "Torque",
    "Velocity",
    "Voltage",
    "Volume",
    "WingLoading",
]
