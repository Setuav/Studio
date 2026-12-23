"""The formulas scripts give to fields and constants, made of a project's values."""

from __future__ import annotations

import math
from typing import Any

from setuav_studio.units.measures import (
    Angle,
    Measure,
    called,
    in_radians,
    number_of,
    powered,
    read,
    same_unit,
    source_of,
)


class Formula:
    """Makes what it is given to follow the values it was reckoned with::

        talon.main_wing.span = Formula(2 * talon.half_span)

    The span is then twice ``half_span`` also when that changes; without ``Formula`` it
    is what that is now. The functions of formulas are its methods, such as
    ``Formula.max(talon.main_wing.root_chord, Length.mm(150))``: Python's own ``max``
    gives one of the two, and the formula would follow only that one.

    @throws ValueError The value takes nothing of a project, so it has nothing to follow.
    """

    def __init__(self, value: Any) -> None:
        if source_of(value) is None:
            raise ValueError(
                f"A formula follows values of the project, as in "
                f"Formula(2 * project.half_span); {value!r} follows none"
            )
        self.value = value

    def text(self, quantity: str | None, name: str, project: Any) -> str:
        """The formula as the editors show it, for ``name`` of ``project``, which takes
        ``quantity``.

        @throws ValueError It gives something else, or takes values of another project.
        """
        value, source = self.value, source_of(self.value)
        if isinstance(value, Measure):
            _, source = value.kept_as(quantity, name)
        assert source is not None
        if source.projects != {project}:
            raise ValueError(f"The formula of {name} takes values of another project")
        return source.text

    def __repr__(self) -> str:
        source = source_of(self.value)
        return f"Formula({source.text if source else self.value!r})"

    @staticmethod
    def max(first: Any, *others: Any) -> Any:
        """The largest of the values."""
        return _of_all("max", max, first, *others)

    @staticmethod
    def min(first: Any, *others: Any) -> Any:
        """The smallest of the values."""
        return _of_all("min", min, first, *others)

    @staticmethod
    def sqrt(value: Any) -> Any:
        """The square root, of an area a length."""
        return powered(value, 0.5, "sqrt")

    @staticmethod
    def exp(value: Any) -> Any:
        """``e`` to the power of a number."""
        return _of_number("exp", math.exp, value)

    @staticmethod
    def log(value: Any) -> Any:
        """The natural logarithm of a number."""
        return _of_number("log", math.log, value)

    @staticmethod
    def sin(angle: Any) -> Any:
        """The sine of an angle; a bare number is in radians."""
        value, source = in_radians(angle, "sin")
        return read(math.sin(value), None, called("sin", (value, source)))

    @staticmethod
    def cos(angle: Any) -> Any:
        """The cosine of an angle; a bare number is in radians."""
        value, source = in_radians(angle, "cos")
        return read(math.cos(value), None, called("cos", (value, source)))

    @staticmethod
    def tan(angle: Any) -> Any:
        """The tangent of an angle; a bare number is in radians."""
        value, source = in_radians(angle, "tan")
        return read(math.tan(value), None, called("tan", (value, source)))

    @staticmethod
    def asin(value: Any) -> Angle:
        """The angle whose sine is a number."""
        return _angle("asin", math.asin, value)

    @staticmethod
    def acos(value: Any) -> Angle:
        """The angle whose cosine is a number."""
        return _angle("acos", math.acos, value)

    @staticmethod
    def atan(value: Any) -> Angle:
        """The angle whose tangent is a number."""
        return _angle("atan", math.atan, value)


def _of_all(name: str, function: Any, *values: Any) -> Any:
    like, numbers = same_unit(*values)
    result = function(number for number, _ in numbers)
    return like(result, called(name, *numbers))


def _plain(name: str, value: Any) -> Any:
    if isinstance(value, Measure):
        raise TypeError(f"{name} takes a number, not {type(value).__name__}")
    return number_of(value), source_of(value)


def _of_number(name: str, function: Any, value: Any) -> Any:
    number, source = _plain(name, value)
    return read(function(number), None, called(name, (number, source)))


def _angle(name: str, function: Any, value: Any) -> Angle:
    number, source = _plain(name, value)
    radians = function(number)
    degrees = called("degrees", (radians, called(name, (number, source))))
    return read(math.degrees(radians), "angle", degrees)


__all__ = ["Formula"]
