"""Values as scripts write and read them: numbers with what they measure, that know
which values of a project they come from::

    talon.main_wing.span = Length.m(1.4)
    talon.main_wing.span.inch                            # 55.1
    talon.main_wing.span = Formula(2 * talon.half_span)

Studio keeps each quantity in one unit, a length in mm and a mass in g, and so does a
measure, whatever unit it is given in; a number without a unit is in that one. What is
reckoned with a value read from a project keeps the formula that gives it, for
:class:`~setuav_studio.formula.Formula` to take.
"""

from __future__ import annotations

import functools
import math
import operator
from collections.abc import Callable
from dataclasses import astuple, dataclass
from numbers import Integral, Real
from typing import Any, ClassVar, Self, overload

from .dimension import DIMENSIONLESS, Dimension
from .quantities import QUANTITIES
from .unit import UnitDefinition

#: The class of the measures of each quantity.
MEASURES: dict[str, type[Measure]] = {}

# How tightly the last operation of a formula binds, from the loosest.
_COMPARED, _ADDED, _MULTIPLIED, _NEGATED, _RAISED, _WHOLE = range(6)


@dataclass(frozen=True)
class Source:
    """The formula a value comes from, and whose values it takes."""

    text: str
    level: int
    projects: frozenset[Any]

    @classmethod
    def named(cls, name: str, project: Any) -> Source:
        """The value ``name`` of ``project``."""
        return cls(name, _WHOLE, frozenset((project,)))

    def __deepcopy__(self, _memo: Any) -> Source:
        return self


def _literal(value: float) -> str:
    return str(int(value)) if float(value).is_integer() and abs(value) < 1e15 else repr(value)


def _written(value: float, source: Source | None, level: int) -> str:
    """A value within a formula, in brackets when it binds looser than ``level``."""
    if source is None:
        text, own = _literal(value), _WHOLE if value >= 0 else _NEGATED
    else:
        text, own = source.text, source.level
    return text if own >= level else f"({text})"


def _projects(*sources: Source | None) -> frozenset[Any]:
    return frozenset().union(*(source.projects for source in sources if source is not None))


def _scaled(value: float, source: Source | None, factor: float) -> tuple[float, Source | None]:
    """A value, and its source, times ``factor``."""
    # 0.0001 and not 0.00010000000000000002, but 1 / 3.6 as it is.
    short = float(f"{factor:.12g}")
    if math.isclose(short, factor, rel_tol=1e-14):
        factor = short
    if factor == 1.0:
        return value, source
    if source is not None:
        text = f"{_written(value, source, _MULTIPLIED)} * {_literal(factor)}"
        source = Source(text, _MULTIPLIED, source.projects)
    return value * factor, source


def called(name: str, *arguments: tuple[float, Source | None]) -> Source | None:
    """The source of what the formula function ``name`` gives of ``arguments``."""
    sources = [source for _, source in arguments]
    if not any(sources):
        return None
    text = ", ".join(_written(value, source, _COMPARED) for value, source in arguments)
    return Source(f"{name}({text})", _WHOLE, _projects(*sources))


class Condition:
    """A comparison of a project's values: true or false as they are now, and the rule
    a :class:`~setuav_studio.records.Constraint` keeps checking."""

    __slots__ = ("_holds", "source")

    def __init__(self, holds: bool, source: Source) -> None:
        self._holds = holds
        self.source = source

    def __bool__(self) -> bool:
        return self._holds

    def __repr__(self) -> str:
        return repr(self._holds)


def _reads(value: Any) -> bool:
    """Whether ``value`` is a number or a measure."""
    return isinstance(value, (Real, Measure)) and not isinstance(value, bool)


def _dimension(value: Any) -> Dimension:
    return value.dimension if isinstance(value, Measure) else DIMENSIONLESS


def _alike(like: Any, value: Any) -> tuple[float, Source | None]:
    """``value`` in the unit of ``like``, to be added to it or compared with it; a bare
    number is in it already."""
    if not isinstance(like, Measure) or not isinstance(value, Measure):
        return number_of(value), source_of(value)
    if value.dimension != like.dimension:
        raise TypeError(f"{type(like).__name__} and {type(value).__name__} do not go together")
    return _scaled(number_of(value), value.source, value.scale / like.scale)


def _made(
    value: float,
    source: Source | None,
    dimension: Dimension,
    scale: float,
    kind: type[Measure] | None = None,
) -> Any:
    """The value of ``dimension`` in a unit of ``scale`` SI units, in Studio's unit, of
    ``kind`` rather than what the dimension is of otherwise."""
    kind = kind or _BY_DIMENSION.get(dimension)
    if dimension == DIMENSIONLESS:
        return _number(*_scaled(value, source, scale))
    if kind is None:
        return Measure._of(*_scaled(value, source, scale), dimension)
    return kind._of(*_scaled(value, source, scale / QUANTITIES[kind.quantity].base_in_si))


def _number(value: float, source: Source | None) -> Any:
    kind = Integer if isinstance(value, int) else Number
    made = kind(value)
    made.source = source
    return made


def _like(like: Any, value: float, source: Source | None) -> Any:
    """``value``, of what ``like`` measures."""
    if isinstance(like, Measure):
        return type(like)._of(value, source, like.dimension)
    return _number(value, source)


def _joined(sign: str, level: int, a: Any, b: Any) -> Source | None:
    """The source of two values, each a value with its source, with ``sign`` between."""
    if a[1] is None and b[1] is None:
        return None
    right = level + 1 if sign in ("-", "/", "//", "%") else level
    text = f"{_written(a[0], a[1], level)} {sign} {_written(b[0], b[1], right)}"
    return Source(text, level, _projects(a[1], b[1]))


def _added(a: Any, b: Any, sign: str) -> Any:
    """``a + b`` or ``a - b``; a bare number is in the unit of the other."""
    if not (_reads(a) and _reads(b)):
        return NotImplemented
    like = a if isinstance(a, Measure) else b
    left, right = _alike(like, a), _alike(like, b)
    if sign == "+" and left == (0, None):  # As ``sum`` starts.
        return _like(like, *right)
    value = left[0] + right[0] if sign == "+" else left[0] - right[0]
    return _like(like, value, _joined(sign, _ADDED, left, right))


def _multiplied(a: Any, b: Any, sign: str) -> Any:
    """``a * b`` or ``a / b``, of what the two measure together."""
    if not (_reads(a) and _reads(b)):
        return NotImplemented
    left, right = (number_of(a), source_of(a)), (number_of(b), source_of(b))
    source = _joined(sign, _MULTIPLIED, left, right)
    kinds = {type(a), type(b)}
    if len(kinds & {Frequency, Torque, Power}) == 2 and (sign == "/" or Power not in kinds):
        raise TypeError(
            "A frequency counts turns and a torque works by the radian; reckon with their "
            "numbers: Power.W(torque.N_m * speed.rad_s), Torque.N_m(power.W / speed.rad_s)"
        )
    if not isinstance(b, Measure):
        return _like(a, left[0] * right[0] if sign == "*" else left[0] / right[0], source)
    if sign == "*":
        if not isinstance(a, Measure):
            return _like(b, left[0] * right[0], source)
        return _made(
            left[0] * right[0],
            source,
            a.dimension * b.dimension,
            a.scale * b.scale,
            Torque if kinds == {Force, Length} else None,
        )
    return _made(left[0] / right[0], source, _dimension(a) / _dimension(b), _scale(a) / _scale(b))


def _divided(a: Any, b: Any, sign: str, reckon: Callable[[Any, Any], Any]) -> Any:
    """``a // b`` or ``a % b`` of two numbers; of a measure it would depend on the unit."""
    if not (_reads(a) and _reads(b)) or isinstance(a, Measure) or isinstance(b, Measure):
        return NotImplemented
    left, right = (number_of(a), source_of(a)), (number_of(b), source_of(b))
    source = _joined(sign, _MULTIPLIED, left, right)
    if source is not None:  # In brackets within a product: 2 * (a // b) is not 2 * a // b.
        source = Source(source.text, _ADDED, source.projects)
    return _number(reckon(left[0], right[0]), source)


def _scale(value: Any) -> float:
    return value.scale if isinstance(value, Measure) else 1.0


def powered(base: Any, power: Any, function: str = "") -> Any:
    """``base ** power``; written as ``function(base)`` when that is given."""
    if not (_reads(base) and _reads(power)):
        return NotImplemented
    if isinstance(power, Measure):
        raise TypeError(f"A power is a number, not {type(power).__name__}")
    given, exponent = (number_of(base), source_of(base)), (number_of(power), source_of(power))
    if function:
        source = called(function, given)
    elif given[1] is None and exponent[1] is None:
        source = None
    else:
        text = f"{_written(*given, _WHOLE)} ** {_written(*exponent, _NEGATED)}"
        source = Source(text, _RAISED, _projects(given[1], exponent[1]))
    if not isinstance(base, Measure):
        return _number(given[0] ** exponent[0], source)
    powers = [each * exponent[0] for each in astuple(base.dimension)]
    if any(abs(each - round(each)) > 1e-9 for each in powers):
        name = type(base).__name__
        raise TypeError(f"{name} to the power {_literal(exponent[0])} measures nothing")
    dimension = Dimension(*(round(each) for each in powers))
    return _made(given[0] ** exponent[0], source, dimension, base.scale ** exponent[0])


def _compared(a: Any, b: Any, sign: str, compare: Callable[[float, float], bool]) -> Any:
    if not (_reads(a) and _reads(b)):
        return NotImplemented
    like = a if isinstance(a, Measure) else b
    left, right = _alike(like, a), _alike(like, b)
    source = _joined(sign, _COMPARED, left, right)
    holds = compare(left[0], right[0])
    return holds if source is None else Condition(holds, source)


class _Reckoned:
    """What a script reckons with: its results keep the formula that gives them."""

    __slots__ = ()

    source: Source | None

    def __add__(self, other: Any) -> Any:
        return _added(self, other, "+")

    def __radd__(self, other: Any) -> Any:
        return _added(other, self, "+")

    def __sub__(self, other: Any) -> Any:
        return _added(self, other, "-")

    def __rsub__(self, other: Any) -> Any:
        return _added(other, self, "-")

    def __mul__(self, other: Any) -> Any:
        return _multiplied(self, other, "*")

    def __rmul__(self, other: Any) -> Any:
        return _multiplied(other, self, "*")

    def __truediv__(self, other: Any) -> Any:
        return _multiplied(self, other, "/")

    def __rtruediv__(self, other: Any) -> Any:
        return _multiplied(other, self, "/")

    def __floordiv__(self, other: Any) -> Any:
        return _divided(self, other, "//", operator.floordiv)

    def __rfloordiv__(self, other: Any) -> Any:
        return _divided(other, self, "//", operator.floordiv)

    def __mod__(self, other: Any) -> Any:
        return _divided(self, other, "%", operator.mod)

    def __rmod__(self, other: Any) -> Any:
        return _divided(other, self, "%", operator.mod)

    def __pow__(self, other: Any) -> Any:
        return powered(self, other)

    def __rpow__(self, other: Any) -> Any:
        return powered(other, self)

    def __neg__(self) -> Any:
        value, source = number_of(self), source_of(self)
        if source is not None:
            source = Source(f"-{_written(value, source, _NEGATED)}", _NEGATED, source.projects)
        return _like(self, -value, source)

    def __pos__(self) -> Any:
        return self

    def __abs__(self) -> Any:
        value, source = number_of(self), source_of(self)
        return _like(self, abs(value), called("abs", (value, source)))

    def __round__(self, digits: int | None = None) -> Any:
        value, source = number_of(self), source_of(self)
        given = ((value, source), *(() if digits is None else ((digits, None),)))
        return _like(self, round(value, digits), called("round", *given))

    def __lt__(self, other: Any) -> Any:
        return _compared(self, other, "<", operator.lt)

    def __le__(self, other: Any) -> Any:
        return _compared(self, other, "<=", operator.le)

    def __gt__(self, other: Any) -> Any:
        return _compared(self, other, ">", operator.gt)

    def __ge__(self, other: Any) -> Any:
        return _compared(self, other, ">=", operator.ge)


class Number(_Reckoned, float):
    """A number without a unit: ``project.taper = Number(0.6)`` adds a constant."""

    source: Source | None = None


class Integer(_Reckoned, int):
    """A whole number read from a project, such as a count."""

    source: Source | None = None


class Unit:
    """A unit of a measure: ``Length.mm(700)`` is a length given in it, and
    ``span.mm`` the number of a length in it."""

    def __init__(self, unit_id: str) -> None:
        self.unit_id = unit_id

    @overload
    def __get__[M: Measure](self, measure: None, kind: type[M]) -> Callable[[float], M]: ...
    @overload
    def __get__(self, measure: Measure, kind: type[Measure]) -> float: ...
    def __get__(self, measure: Measure | None, kind: type[Measure]) -> Any:
        unit = self.definition(kind)
        if measure is not None:
            return number_of(measure) / unit.to_base_value(1.0)
        return lambda value: kind._in(unit, value)

    def definition(self, kind: type[Measure]) -> UnitDefinition:
        return QUANTITIES[kind.quantity].units[self.unit_id]


class Measure(_Reckoned):
    """A number of the quantity its class is of, in the unit Studio keeps that in.

    What two measures give together is of the quantity they make, such as an area of
    two lengths; one Studio has no name for is a plain ``Measure``, in SI units.
    """

    __slots__ = ("_value", "dimension", "source")
    __array_ufunc__ = None  # A NumPy number leaves what it does with a measure to it.

    quantity: ClassVar[str] = ""

    def __init_subclass__(cls, quantity: str) -> None:
        cls.quantity = quantity
        MEASURES[quantity] = cls

    def __init__(self, value: float) -> None:
        """``value``, in the unit Studio keeps the quantity in."""
        if isinstance(value, Measure) or not _reads(value):
            raise TypeError(f"{type(self).__name__} takes a number, not {value!r}")
        self._value = float(number_of(value))
        self.source = source_of(value)
        self.dimension = QUANTITIES[self.quantity].dimension

    @classmethod
    def _of(cls, value: float, source: Source | None, dimension: Dimension | None = None) -> Self:
        """The measure of ``value``, which ``source`` gives."""
        made = cls.__new__(cls)
        made._value, made.source = float(value), source
        made.dimension = dimension or QUANTITIES[cls.quantity].dimension
        return made

    @classmethod
    def _in(cls, unit: UnitDefinition, value: float) -> Self:
        """The measure of ``value`` given in ``unit``."""
        if isinstance(value, Measure) or not _reads(value):
            raise TypeError(f"{cls.__name__} takes a number, not {value!r}")
        return cls._of(*_scaled(number_of(value), source_of(value), unit.to_base_value(1.0)))

    @classmethod
    def units(cls) -> dict[str, Unit]:
        """The units of the measure, by the names scripts use."""
        return {name: unit for name, unit in vars(cls).items() if isinstance(unit, Unit)}

    @property
    def scale(self) -> float:
        """The SI units in one of its own."""
        return QUANTITIES[self.quantity].base_in_si if self.quantity else 1.0

    def kept_as(self, quantity: str | None, name: str) -> tuple[float, Source | None]:
        """The number, and its source, in the unit of ``quantity``, for ``name``, which
        takes that.

        @throws ValueError It measures something else.
        """
        asked = QUANTITIES.get(quantity or "")
        if asked is None or asked.dimension != self.dimension:
            takes = MEASURES[asked.id].__name__ if asked else "a plain number"
            given = type(self).__name__ if self.quantity else repr(self.dimension)
            raise ValueError(f"{name} takes {takes}, not {given}")
        return _scaled(self._value, self.source, self.scale / asked.base_in_si)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Measure) and other.dimension != self.dimension:
            return False
        return _reads(other) and self._value == _alike(self, other)[0]

    def __hash__(self) -> int:
        # Rounded, as equal measures kept in different units are a last digit apart in SI.
        return hash((float(f"{self._value * self.scale:.12g}"), self.dimension))

    @property
    def symbol(self) -> str:
        """The unit Studio keeps it in, as it is shown."""
        definition = QUANTITIES.get(self.quantity)
        return definition.units[definition.base_unit_id].symbol if definition else "SI"

    def __repr__(self) -> str:
        if not self.quantity:
            return f"Measure({self._value!r}, {self.dimension!r})"
        base = QUANTITIES[self.quantity].base_unit_id
        name = next(name for name, unit in self.units().items() if unit.unit_id == base)
        return f"{type(self).__name__}.{name}({self._value!r})"

    def __str__(self) -> str:
        return f"{float(f'{self._value:.10g}')} {self.symbol}"

    def __format__(self, spec: str) -> str:
        return f"{self._value:{spec}} {self.symbol}" if spec else str(self)


def number_of(value: Any) -> Any:
    """The number ``value`` is, a measure's in the unit Studio keeps it in."""
    if isinstance(value, Measure):
        return value._value
    return int(value) if isinstance(value, Integral) else float(value)


def source_of(value: Any) -> Source | None:
    """The formula ``value`` comes from; None of one that takes nothing of a project."""
    return value.source if isinstance(value, _Reckoned) else None


def read(value: float, quantity: str | None, source: Source | None = None) -> Any:
    """The number ``value`` of ``quantity`` as a script reads it, from ``source``."""
    if quantity is None:
        return _number(value, source)
    return MEASURES[quantity]._of(value, source)


def read_in(value: Any, quantity: str | None, unit: str) -> Any:
    """``value`` of a result, in ``unit``, an id or a symbol, as a script reads it."""
    measure = MEASURES.get(quantity or "")
    if measure is None or not isinstance(value, (int, float)) or isinstance(value, bool):
        return value
    units = QUANTITIES[measure.quantity].units.values()
    given = next((each for each in units if unit in (each.id, each.symbol)), None)
    return measure(value) if given is None else measure._in(given, value)


class Length(Measure, quantity="length"):
    """A length, kept in mm."""

    mm = Unit("mm")
    cm = Unit("cm")
    m = Unit("m")
    inch = Unit("in")
    ft = Unit("ft")


class Altitude(Measure, quantity="altitude"):
    """An altitude, kept in m."""

    m = Unit("m")
    ft = Unit("ft")


class Distance(Measure, quantity="distance"):
    """A distance flown, kept in km."""

    km = Unit("km")
    mi = Unit("mi")
    nmi = Unit("nmi")


class Duration(Measure, quantity="duration"):
    """A time, kept in min."""

    s = Unit("s")
    min = Unit("min")
    h = Unit("h")


class Area(Measure, quantity="area"):
    """An area, kept in dm²."""

    dm2 = Unit("dm2")
    m2 = Unit("m2")
    cm2 = Unit("cm2")
    mm2 = Unit("mm2")
    in2 = Unit("in2")
    ft2 = Unit("ft2")


class Volume(Measure, quantity="volume"):
    """A volume, kept in dm³."""

    dm3 = Unit("dm3")
    l = Unit("l")  # noqa: E741
    ml = Unit("ml")
    cm3 = Unit("cm3")
    m3 = Unit("m3")
    in3 = Unit("in3")
    gal = Unit("gal")


class Mass(Measure, quantity="mass"):
    """A mass, kept in g."""

    g = Unit("g")
    kg = Unit("kg")
    oz = Unit("oz")
    lb = Unit("lb")


class Angle(Measure, quantity="angle"):
    """An angle, kept in degrees."""

    deg = Unit("deg")
    rad = Unit("rad")


class Velocity(Measure, quantity="velocity"):
    """A speed, kept in m/s."""

    m_s = Unit("m/s")
    km_h = Unit("km/h")
    kts = Unit("kts")
    mph = Unit("mph")
    ft_s = Unit("ft/s")


class Force(Measure, quantity="force"):
    """A force, kept in N."""

    N = Unit("N")
    kgf = Unit("kgf")
    gf = Unit("gf")
    lbf = Unit("lbf")


class Torque(Measure, quantity="torque"):
    """A torque, kept in N·m."""

    N_m = Unit("N*m")
    N_cm = Unit("N*cm")
    kgf_cm = Unit("kgf*cm")
    lbf_in = Unit("lbf*in")
    oz_in = Unit("oz*in")


class Pressure(Measure, quantity="pressure"):
    """A pressure, kept in Pa."""

    Pa = Unit("Pa")
    kPa = Unit("kPa")
    bar = Unit("bar")
    mbar = Unit("mbar")
    psi = Unit("psi")
    atm = Unit("atm")


class Power(Measure, quantity="power"):
    """A power, kept in W."""

    W = Unit("W")
    kW = Unit("kW")
    hp = Unit("hp")


class Voltage(Measure, quantity="voltage"):
    """A voltage, kept in V."""

    V = Unit("V")
    mV = Unit("mV")
    kV = Unit("kV")


class Current(Measure, quantity="current"):
    """A current, kept in A."""

    A = Unit("A")
    mA = Unit("mA")


class Capacity(Measure, quantity="capacity"):
    """A battery's capacity, kept in mAh."""

    mAh = Unit("mAh")
    Ah = Unit("Ah")


class Energy(Measure, quantity="energy"):
    """An energy, kept in Wh."""

    Wh = Unit("Wh")
    kWh = Unit("kWh")
    mWh = Unit("mWh")
    J = Unit("J")
    kJ = Unit("kJ")
    MJ = Unit("MJ")


class SpecificEnergy(Measure, quantity="specific_energy"):
    """An energy of a mass, kept in Wh/kg."""

    Wh_kg = Unit("Wh/kg")
    kJ_kg = Unit("kJ/kg")
    J_g = Unit("J/g")


class Resistance(Measure, quantity="resistance"):
    """An electrical resistance, kept in Ω."""

    ohm = Unit("ohm")
    mohm = Unit("mohm")
    kohm = Unit("kohm")


class Inertia(Measure, quantity="inertia"):
    """A moment of inertia, kept in kg·m²."""

    kg_m2 = Unit("kg*m2")
    g_mm2 = Unit("g*mm2")
    lb_in2 = Unit("lb*in2")
    slug_ft2 = Unit("slug*ft2")


class WingLoading(Measure, quantity="wing_loading"):
    """A mass on an area, kept in g/dm²."""

    g_dm2 = Unit("g/dm2")
    kg_m2 = Unit("kg/m2")
    oz_ft2 = Unit("oz/ft2")
    lb_ft2 = Unit("lb/ft2")


class Frequency(Measure, quantity="frequency"):
    """A frequency or speed of rotation, kept in RPM."""

    rpm = Unit("rpm")
    hz = Unit("hz")
    rad_s = Unit("rad/s")


class Density(Measure, quantity="density"):
    """A mass of a volume, kept in kg/m³."""

    kg_m3 = Unit("kg/m3")
    g_cm3 = Unit("g/cm3")
    lb_ft3 = Unit("lb/ft3")


#: What the values of each dimension are, the first of its measures if not told: a length
#: rather than an altitude.
_BY_DIMENSION: dict[Dimension, type[Measure]] = {QUANTITIES["energy"].dimension: Energy}
for _kind in MEASURES.values():
    _BY_DIMENSION.setdefault(QUANTITIES[_kind.quantity].dimension, _kind)


def same_unit(*values: Any) -> tuple[Callable[..., Any], list[tuple[float, Source | None]]]:
    """``values``, with their sources, in the unit of the first measure among them, and
    what makes one of its kind of a number and a source."""
    like = next((value for value in values if isinstance(value, Measure)), values[0])
    return functools.partial(_like, like), [_alike(like, value) for value in values]


def in_radians(value: Any, name: str) -> tuple[float, Source | None]:
    """The angle ``value`` in radians for the function ``name``, which takes that; a
    bare number is in radians."""
    if not isinstance(value, Measure):
        return number_of(value), source_of(value)
    degrees, source = value.kept_as("angle", name)
    return math.radians(degrees), called("radians", (degrees, source))
