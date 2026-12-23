"""What a formula's units tell of it: that it adds or compares values in different
units, or gives another unit than the one its value is kept in.

Values keep the units they are stored in, such as an area in dm² beside a length in
mm, and formulas are evaluated on them as they are; the check changes no value. It
says nothing of a name whose quantity is not declared, nor of the scale of a value
multiplied by a number, which may convert it.
"""

from __future__ import annotations

import ast
import math
from collections.abc import Mapping
from dataclasses import astuple, dataclass
from itertools import pairwise
from typing import Any

from setuav_studio.model.component import Component, Row
from setuav_studio.model.expression import ExpressionEvaluator
from setuav_studio.units import QUANTITIES
from setuav_studio.units.dimension import ACCELERATION, ANGLE, DIMENSIONLESS, Dimension


@dataclass(frozen=True)
class _Measure:
    """What a part of a formula is measured in: ``scale`` is one of its unit in SI
    units, None when a number may have converted it."""

    dimension: Dimension
    scale: float | None
    unit: str

    @property
    def text(self) -> str:
        return self.unit or ("a number" if self.is_factor else "a ratio")

    @property
    def is_factor(self) -> bool:
        """Whether it goes with any unit, as a number in the formula does."""
        return self is _NUMBER or (self.dimension == DIMENSIONLESS and self.scale is None)


_DEGREE = math.pi / 180.0
_NUMBER = _Measure(DIMENSIONLESS, 1.0, "")
_RATIO = _Measure(DIMENSIONLESS, 1.0, "")
_FACTOR = _Measure(DIMENSIONLESS, None, "")
_RADIANS = _Measure(ANGLE, 1.0, "radians")
_DEGREES = _Measure(ANGLE, _DEGREE, "°")

# No physical unit has a higher power; beyond it a formula's units are not told.
_LARGEST_POWER = 12

_CONSTANTS = {"pi": _NUMBER, "e": _NUMBER, "g": _Measure(ACCELERATION, 1.0, "m/s²")}


def _quantity_measure(quantity: str | None) -> _Measure | None:
    """The measure of a value of ``quantity``, in the unit it is stored in."""
    definition = QUANTITIES.get(quantity or "")
    if definition is None:
        return None
    unit = definition.units[definition.base_unit_id].symbol
    return _Measure(definition.dimension, definition.base_in_si, unit)


def _same_scale(a: _Measure, b: _Measure) -> bool:
    return a.scale is None or b.scale is None or math.isclose(a.scale, b.scale, rel_tol=1e-9)


def _agree(a: _Measure, b: _Measure) -> bool:
    if a.dimension == b.dimension:
        return _same_scale(a, b)
    return a.is_factor or b.is_factor


def _as_factor(measure: _Measure) -> _Measure:
    """``measure`` where it multiplies or divides: an angle in radians, or converted by
    a number, is a plain factor there."""
    if measure.dimension != ANGLE or measure.scale == _DEGREE:
        return measure
    return _RATIO if measure.scale is not None else _FACTOR


def _power_unit(unit: str, power: float) -> str:
    base = f"({unit})" if any(mark in unit for mark in "·/^²³") else unit
    return base + {2.0: "²", 3.0: "³"}.get(power, f"^{power:g}")


class FormulaUnits:
    """The units of the formulas of a project: ``scope`` has the names they use, with
    the quantities of their fields, and ``project_data`` those of its constants."""

    def __init__(self, scope: Mapping[str, Any], project_data: Mapping[str, Any]) -> None:
        self._scope = scope
        parameters = project_data.get("parameters")
        self._parameters: dict[str, str | None] = {
            str(name).replace("-", "_"): entry.get("quantity") if isinstance(entry, dict) else None
            for name, entry in (parameters if isinstance(parameters, dict) else {}).items()
        }
        self._found: list[str] = []

    def problem(self, expression: str, quantity: str | None = None) -> str | None:
        """What is wrong with the units of ``expression``, whose value is kept as one of
        ``quantity``; None when nothing is, or it cannot be told."""
        try:
            tree = ast.parse(ExpressionEvaluator.strip_prefix(expression), mode="eval")
        except SyntaxError:
            # Evaluating it reports that.
            return None
        self._found = []
        result = self._measure(tree.body)
        if self._found:
            return self._found[0]
        return None if result is None else self._misfit(result, _quantity_measure(quantity))

    @staticmethod
    def _misfit(result: _Measure, kept: _Measure | None) -> str | None:
        """Why a formula that gives ``result`` does not fit a value kept as ``kept``."""
        if kept is None:
            if result.dimension == DIMENSIONLESS and not _same_scale(result, _RATIO):
                return (
                    f"The formula gives {result.unit}, a ratio of different units: "
                    f"multiply it by {result.scale:g}."
                )
            return None
        if _agree(result, kept):
            return None
        said = f"The formula gives {result.text}, but the value here is in {kept.unit}"
        if result.dimension != kept.dimension or result.scale is None or kept.scale is None:
            return f"{said}."
        if result is _RADIANS:
            return f"{said}: use degrees(…)."
        return f"{said}: multiply it by {result.scale / kept.scale:g}."

    def _measure(self, node: ast.AST) -> _Measure | None:
        """The measure of ``node``; None when it cannot be told."""
        if isinstance(node, ast.Constant):
            return _NUMBER
        if isinstance(node, ast.Name):
            if node.id in self._parameters:
                return _quantity_measure(self._parameters[node.id])
            if node.id == "total_mass":
                return _quantity_measure("mass")
            return _CONSTANTS.get(node.id)
        if isinstance(node, ast.Attribute):
            return _quantity_measure(self._declared(self._object(node.value), node.attr))
        if isinstance(node, ast.UnaryOp):
            operand = self._measure(node.operand)
            return _RATIO if isinstance(node.op, ast.Not) else operand
        if isinstance(node, ast.BinOp):
            return self._operation(node)
        if isinstance(node, ast.Compare):
            measures = [self._measure(part) for part in (node.left, *node.comparators)]
            for a, b in pairwise(measures):
                self._together("compares {} with {}", a, b)
            return _RATIO
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return self._call(node.func.id, [self._measure(arg) for arg in node.args], node.args)
        for child in ast.iter_child_nodes(node):
            self._measure(child)
        return None

    def _operation(self, node: ast.BinOp) -> _Measure | None:
        left = self._measure(node.left)
        if isinstance(node.op, ast.Pow):
            self._measure(node.right)
            return self._power(left, _number(node.right))
        right = self._measure(node.right)
        if isinstance(node.op, ast.Add):
            return self._together("adds {} and {}", left, right)
        if isinstance(node.op, ast.Sub):
            return self._together("takes {1} from {0}", left, right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Mult):
            return self._product(left, right)
        if isinstance(node.op, ast.Div):
            return self._product(left, right, divide=True)
        return None

    def _together(self, verb: str, a: _Measure | None, b: _Measure | None) -> _Measure | None:
        """The measure of ``a`` and ``b`` added or compared, which ``verb`` says."""
        if a is None or b is None:
            return None
        if not _agree(a, b):
            hint = ": convert one of them first" if a.dimension == b.dimension else ""
            self._found.append(f"The formula {verb.format(a.text, b.text)}{hint}.")
            return None
        if a.is_factor or b.is_factor:
            return b if a.is_factor else a
        return a if a.scale is not None else b

    @staticmethod
    def _product(a: _Measure, b: _Measure, *, divide: bool = False) -> _Measure:
        if a is _NUMBER and b is _NUMBER:
            return _NUMBER
        if b is _NUMBER:
            return _Measure(a.dimension, None, a.unit)
        if a is _NUMBER and not divide:
            return _Measure(b.dimension, None, b.unit)
        x, y = _as_factor(a), _as_factor(b)
        scale: float | None = None
        if a is not _NUMBER and x.scale is not None and y.scale is not None:
            scale = x.scale / y.scale if divide else x.scale * y.scale
        if divide:
            dimension = x.dimension / y.dimension
            below = f"({y.unit})" if any(mark in y.unit for mark in "·/") else y.unit
            unit = f"{x.unit or '1'}/{below}" if y.unit else x.unit
        else:
            dimension = x.dimension * y.dimension
            unit = "·".join(part for part in (x.unit, y.unit) if part)
        if dimension == DIMENSIONLESS and scale is not None and math.isclose(scale, 1.0):
            return _RATIO
        return _Measure(dimension, scale, unit)

    @staticmethod
    def _power(base: _Measure | None, power: float | None) -> _Measure | None:
        if base is None or power is None:
            return None
        if base.dimension == DIMENSIONLESS and not base.unit:
            return base
        powers = [exponent * power for exponent in astuple(base.dimension)]
        if any(
            abs(value) > _LARGEST_POWER or not math.isclose(value, round(value), abs_tol=1e-9)
            for value in powers
        ):
            return None
        scale = None if base.scale is None else base.scale**power
        return _Measure(
            Dimension(*(round(value) for value in powers)), scale, _power_unit(base.unit, power)
        )

    def _call(
        self, name: str, arguments: list[_Measure | None], nodes: list[ast.expr]
    ) -> _Measure | None:
        first = arguments[0] if arguments else None
        if name in ("abs", "round", "ceil", "floor"):
            return first
        if name in ("min", "max"):
            for argument in arguments[1:]:
                first = self._together("compares {} with {}", first, argument)
            return first
        if name == "sqrt":
            return self._power(first, 0.5)
        if name == "pow" and len(nodes) == 2:
            return self._power(first, _number(nodes[1]))
        if name in ("sin", "cos", "tan"):
            if first is not None and first.dimension == ANGLE and first.scale == _DEGREE:
                self._found.append(f"{name} takes radians, but is given °: use {name}(radians(…)).")
            elif first is not None and first.dimension not in (ANGLE, DIMENSIONLESS):
                self._found.append(f"{name} takes an angle, but is given {first.text}.")
            return _RATIO
        if name == "atan2" and len(arguments) == 2:
            self._together("compares {} with {}", *arguments)
        if name in ("asin", "acos", "atan", "atan2", "radians"):
            return _RADIANS
        if name == "degrees":
            return _DEGREES
        return None

    def _object(self, node: ast.expr) -> Any:
        """What ``node`` names in the scope; None when it names nothing there."""
        if isinstance(node, ast.Name):
            return self._scope.get(node.id)
        if isinstance(node, ast.Attribute):
            return getattr(self._object(node.value), node.attr, None)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            rows, index = self._object(node.value), node.slice.value
            if (
                isinstance(rows, list)
                and isinstance(index, int)
                and -len(rows) <= index < len(rows)
            ):
                return rows[index]
        return None

    def _declared(self, owner: Any, name: str) -> str | None:
        """The quantity of ``owner``'s value ``name``: its model's or its field's."""
        for cls in type(owner).__mro__:
            if (quantity := vars(cls).get("QUANTITIES", {}).get(name)) is not None:
                return quantity
        field = owner.find_field(name) if isinstance(owner, (Component, Row)) else None
        return None if field is None else field.quantity


def _number(node: ast.AST) -> float | None:
    """The number ``node`` writes, such as ``2``, ``-0.5`` or ``1/3``; else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        operand = _number(node.operand)
        return None if operand is None else -operand
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        above, below = _number(node.left), _number(node.right)
        return above / below if above is not None and below else None
    return None


__all__ = ["FormulaUnits"]
