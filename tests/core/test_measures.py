"""Values with units, and the formulas they keep, as scripts write and read them."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

import numpy as np
import pytest

from setuav_studio import (
    Altitude,
    Angle,
    Area,
    Capacity,
    Density,
    Distance,
    Duration,
    Energy,
    Force,
    Formula,
    Frequency,
    Length,
    Mass,
    Number,
    Power,
    Torque,
    Velocity,
    Voltage,
)
from setuav_studio.model import ExpressionEvaluator
from setuav_studio.units import MEASURES, QUANTITIES
from setuav_studio.units.measures import Integer, Measure, Source, number_of, read

PROJECT = object()


def value(name: str, number: float, quantity: str | None) -> Any:
    return read(number, quantity, Source.named(name, PROJECT))


def test_every_unit_of_every_quantity_makes_a_measure_and_gives_its_number() -> None:
    assert set(MEASURES) == set(QUANTITIES)
    for quantity, measure in MEASURES.items():
        units = {unit.unit_id: name for name, unit in measure.units().items()}
        assert set(units) == set(QUANTITIES[quantity].units)
        for unit_id, name in units.items():
            given = getattr(measure, name)(2.0)
            assert getattr(given, name) == pytest.approx(2.0)
            stored = QUANTITIES[quantity].units[unit_id].to_base_value(2.0)
            assert number_of(given) == pytest.approx(stored)
            assert (deepcopy(given), type(deepcopy(given))) == (given, measure)


def test_a_measure_is_written_and_shown_with_its_unit() -> None:
    span = Length.m(1.4)
    assert (span.mm, span.m, span.cm) == (1400.0, 1.4, 140.0)
    assert (str(span), repr(span), f"{span:.1f}") == ("1400.0 mm", "Length.mm(1400.0)", "1400.0 mm")
    # Without a unit it is in the one Studio keeps the quantity in.
    assert Length(1400) == span == 1400
    assert (Mass(3).kg, Area(2).cm2) == (0.003, 200.0)
    assert {span: "same"}[Length(1400)] == "same"
    for wrong in ("3", True, Length(3)):
        with pytest.raises(TypeError, match="Length takes a number"):
            Length(wrong)  # type: ignore[arg-type]
        with pytest.raises(TypeError, match="Length takes a number"):
            Length.m(wrong)  # type: ignore[arg-type]
    with pytest.raises(AttributeError):
        _ = Length.kg  # type: ignore[attr-defined]


def test_equal_measures_are_one_key() -> None:
    for metres in (1.0, 0.1, 1.1001, 123.456, -0.0):
        length, altitude = Length.m(metres), Altitude.m(metres)
        assert length == altitude
        assert len({length, altitude}) == 1
    assert len({Length(3), Mass(3), Length.cm(0.3)}) == 2


def test_measures_reckon_in_units_that_go_together() -> None:
    assert (Length.cm(10) + Length.mm(5), Length.cm(10) - 5) == (105, 95)
    assert sum([Length(3), Length(4)]) == 7
    assert (type(Length(3) * 2), type(2 * Length(3)), -Length(3)) == (Length, Length, -3)
    assert (Length.m(2) * Length.m(3)).m2 == pytest.approx(6)
    assert type(Mass.g(1200) / Area(28.0) ** 1.5) is Density
    assert (Area.m2(4) ** 0.5).m == pytest.approx(2)
    assert Length.m(3) / Length.cm(50) == pytest.approx(6)
    assert (Length.m(3) + Altitude.m(2)).m == pytest.approx(5)
    assert Length.m(1) < Altitude.m(2) and Velocity.km_h(36) <= 10.0
    assert np.float64(2) * Length(3) == 6
    assert type(Length(3) * Mass(2)) is Measure
    # A number leaves what it multiplies or divides as it is.
    assert (Energy.Wh(50) * 0.8).Wh == pytest.approx(40)
    assert (0.5 * Distance.km(10)).km == (Distance.km(10) / 2).km == 5
    assert type(Altitude.m(100) * 2) is Altitude
    assert (Power.W(100) * Duration.h(1)).Wh == pytest.approx(100)
    assert (Voltage.V(10) * Capacity.Ah(2)).Wh == pytest.approx(20)
    assert (Force.N(3) * Length.m(2)).N_m == pytest.approx(6)
    speed, torque, power = Frequency.rpm(6000), Torque.N_m(1), Power.W(100)
    for wrong in (lambda: speed * torque, lambda: power / torque, lambda: power / speed):
        with pytest.raises(TypeError, match="counts turns"):
            wrong()
    for wrong in (lambda: Length(3) + Mass(3), lambda: Length(3) < Mass(3)):
        with pytest.raises(TypeError, match="Length and Mass do not go together"):
            wrong()
    with pytest.raises(TypeError, match="measures nothing"):
        _ = Length(3) ** 0.5
    assert Length(3) != Mass(3)


half = value("half", 700.0, "length")
area = value("wing.area", 28.0, "area")
mass = value("total_mass", 1800.0, "mass")
sweep = value("wing.sweep", 3.0, "angle")
taper = value("taper", 0.7, None)
cells = value("battery.cells", 6, None)


@pytest.mark.parametrize(
    ("given", "text"),
    [
        (2 * half, "2 * half"),
        (half - (half - 5), "half - (half - 5)"),
        (half / (half / 2), "half / (half / 2)"),
        (-(half + Length.cm(1)) * 2, "-(half + 10) * 2"),
        ((-half) / -2, "-half / -2"),
        ((taper + 1) ** 2, "(taper + 1) ** 2"),
        (2**cells, "2 ** battery.cells"),
        (half + half, "half + half"),
        (sum([half, half]), "half + half"),
        (2 * (cells // 4) + cells, "2 * (battery.cells // 4) + battery.cells"),
        (half * -(cells % 4), "half * -(battery.cells % 4)"),
        (20 % (cells // 4.5 + 2), "20 % (battery.cells // 4.5 + 2)"),
        (9 // cells // taper, "(9 // battery.cells) // taper"),
        (round(taper, 1), "round(taper, 1)"),
        (abs(-half), "abs(-half)"),
        # Of a unit Studio does not keep the quantity in.
        (half * half, "half * half * 0.0001"),
        (Formula.sqrt(area), "sqrt(wing.area) * 100"),
        (Length.m(taper), "taper * 1000"),
        (mass / area**1.5, "total_mass / wing.area ** 1.5"),
        (Formula.max(0.5 * half, Length.cm(40), 5), "max(0.5 * half, 400, 5)"),
        (Formula.min(taper, 1), "min(taper, 1)"),
        (half * Formula.cos(sweep), "half * cos(radians(wing.sweep))"),
        (Formula.sin(taper), "sin(taper)"),
        (Formula.tan(sweep), "tan(radians(wing.sweep))"),
        (Formula.asin(taper), "degrees(asin(taper))"),
        (Formula.acos(taper), "degrees(acos(taper))"),
        (Formula.atan(taper), "degrees(atan(taper))"),
        (Formula.exp(taper) + Formula.log(taper), "exp(taper) + log(taper)"),
    ],
)
def test_a_formula_gives_the_value_it_was_reckoned_as(given: Any, text: str) -> None:
    quantity = given.quantity if isinstance(given, Measure) else None
    formula = Formula(given)
    assert formula.text(quantity, "It", PROJECT) == text
    scope = {
        "half": 700.0,
        "wing": {"area": 28.0, "sweep": 3.0},
        "total_mass": 1800.0,
        "taper": 0.7,
        "battery": {"cells": 6},
    }
    from setuav_studio.model.scope import to_dot_dict

    assert ExpressionEvaluator().evaluate(text, to_dot_dict(scope)) == pytest.approx(
        given.kept_as(quantity, "It")[0] if isinstance(given, Measure) else given
    )


def test_a_formula_follows_something_of_its_project() -> None:
    assert Formula(half).text("altitude", "Height", PROJECT) == "half * 0.001"
    for nothing in (Length(3), Number(3), 3, half.mm * 2, math.sqrt(taper)):
        with pytest.raises(ValueError, match="follows none"):
            Formula(nothing)
    with pytest.raises(ValueError, match="It takes Mass, not Length"):
        Formula(half).text("mass", "It", PROJECT)
    with pytest.raises(ValueError, match="It takes a plain number, not Length"):
        Formula(half).text(None, "It", PROJECT)
    with pytest.raises(ValueError, match="of another project"):
        Formula(half + read(3.0, "length", Source.named("other", object()))).text(
            "length", "It", PROJECT
        )
    # What is not a formula's to do does not lose what it follows in silence.
    with pytest.raises(TypeError):
        math.sqrt(half)
    with pytest.raises(TypeError, match="exp takes a number, not Length"):
        Formula.exp(half)
    with pytest.raises(ValueError, match="sin takes Angle, not Length"):
        Formula.sin(half)


def test_a_comparison_of_a_projects_values_keeps_its_rule() -> None:
    rule = mass < Mass.kg(2)
    assert bool(rule) and repr(rule) == "True"
    assert rule.source.text == "total_mass < 2000"
    assert (area + 1 >= 30).source.text == "wing.area + 1 >= 30"
    assert not area + 1 >= 30
    assert (Mass(3) < Mass(4)) is True
    assert (type(cells), type(cells * 2), list(range(cells))[-1]) == (Integer, Integer, 5)
    assert type(taper / 2) is Number and Angle.deg(180).rad == pytest.approx(math.pi)
