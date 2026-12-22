"""Formulas whose units do not agree are warned of; their values stay as they are."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from plugins.geometry.plugin import AirframeDesignPlugin
from setuav_studio.api import StudioAPI
from setuav_studio.model.formula_units import FormulaUnits
from setuav_studio.operations.session import Session
from setuav_studio.project import open_project
from setuav_studio.units import QUANTITIES
from tests._common import TEST_PROJECT_PATH, get_qapp, studio_api_with_ui

ACCEPTED = (
    ("fuselage.length - 210", "length"),
    ("main_wing.root_chord * 0.66", "length"),
    ("main_wing.x + 0.25 * main_wing.mac", "length"),
    ("main_wing.section_0.root_chord", "length"),
    ("main_wing.section_0.root_chord", None),
    ("300 * main_wing.tip_chord / main_wing.root_chord", "length"),
    ("main_wing.planform_area / main_wing.span * 10000", "length"),
    ("sqrt(main_wing.planform_area) * 100", "length"),
    ("sin(radians(main_wing.sweep_angle)) * main_wing.span", "length"),
    ("main_wing.sweep_angle * pi / 180 * main_wing.span", "length"),
    ("degrees(atan(main_wing.root_chord / main_wing.span))", "angle"),
    ("atan(main_wing.root_chord / main_wing.span) * 180 / pi", "angle"),
    ("total_mass * g / 1000", "force"),
    ("total_mass / main_wing.planform_area ** 1.5 <= 13", None),
    ("main_wing.span / main_wing.mac >= 5 and total_mass < limit", None),
    # What is not declared is not judged.
    ("main_wing.mirror_count + main_wing.span", "length"),
    ("coefficient * total_mass", "length"),
    ("main_wing.span ** coefficient", "mass"),
    ("main_wing.span ** 999999 / main_wing.span ** 2", "length"),
)

WARNED = (
    ("main_wing.mass + main_wing.span", None, "adds g and mm."),
    ("main_wing.span - total_mass", None, "takes g from mm."),
    ("max(total_mass, 2 * main_wing.span)", None, "compares g with mm."),
    ("total_mass <= main_wing.span", None, "compares g with mm."),
    ("limit > main_wing.span", None, "compares g with mm."),
    ("main_wing.mass", "length", "gives g, but the value here is in mm."),
    ("main_wing.tip_chord / main_wing.root_chord", "length", "gives a ratio, but"),
    ("main_wing.planform_area / main_wing.span", "length", "in mm: multiply it by 10000."),
    ("main_wing.span ** 2 / main_wing.planform_area", None, "multiply it by 0.0001."),
    ("main_wing.span ** 2 / main_wing.planform_area > 8", None, "compares mm²/dm² with a number"),
    ("total_mass * g", "force", "gives g·m/s², but the value here is in N: multiply it by 0.001."),
    ("sin(main_wing.sweep_angle)", None, "use sin(radians(…))."),
    ("cos(main_wing.span)", None, "cos takes an angle, but is given mm."),
    ("atan(main_wing.root_chord / main_wing.span)", "angle", "use degrees(…)."),
)


@pytest.fixture
def api() -> Iterator[StudioAPI]:
    get_qapp()
    studio = studio_api_with_ui()
    plugin = AirframeDesignPlugin()
    plugin.activate(studio)
    project = open_project(TEST_PROJECT_PATH)
    project.data["parameters"] = {
        "limit": {"value": 2500.0, "quantity": "mass"},
        "coefficient": 0.5,
    }
    studio._host.set_project(project)
    yield studio
    plugin.deactivate(studio)


def _problem(api: StudioAPI, expression: str, quantity: str | None) -> str | None:
    assert api.project is not None
    units = FormulaUnits(api.formula_scope(), api.project.data, api)
    return units.problem(f"={expression}", quantity)


def test_formulas_whose_units_agree_or_cannot_be_told_are_accepted(api: StudioAPI) -> None:
    assert {e: p for e, q in ACCEPTED if (p := _problem(api, e, q)) is not None} == {}


def test_formulas_whose_units_do_not_agree_are_told_why(api: StudioAPI) -> None:
    told = {(e, said): _problem(api, e, q) or "" for e, q, said in WARNED}
    assert {key: p for key, p in told.items() if key[1] not in p} == {}


def test_each_base_unit_is_what_its_si_unit_makes_it() -> None:
    si_units = {
        "length": "m",
        "altitude": "m",
        "area": "m2",
        "volume": "m3",
        "mass": "kg",
        "angle": "rad",
        "energy": "J",
        "wing_loading": "kg/m2",
        "frequency": "hz",
    }
    for name, unit in si_units.items():
        quantity = QUANTITIES[name]
        in_si = quantity.convert(1.0, quantity.base_unit_id, unit)
        assert quantity.base_in_si == pytest.approx(in_si), name


def _warnings(api: StudioAPI) -> list[dict[str, Any]]:
    return [d for d in api.expression_diagnostics if d.get("severity") == "warning"]


def test_a_field_a_parameter_and_a_constraint_are_warned_of(api: StudioAPI) -> None:
    from setuav_studio.ui.widget.table import ExpressionPropertyCell

    assert api.project is not None
    ballast = api.project.get_component("avionics-point-mass")
    assert ballast is not None
    assert _warnings(api) == []

    api.set_field(ballast, "mass", formula="=main_wing.span / 10")
    assert [(d["component_id"], d["path"]) for d in _warnings(api)] == [
        ("avionics-point-mass", "mass")
    ]
    assert api.get_field(ballast, "mass") == pytest.approx(
        api.formula_scope()["main_wing"].span / 10
    ), "the value is what the formula gives"
    report = Session(api).run("project.validate")
    assert report["valid"], "a warning leaves the project valid"
    formula = [p["severity"] for p in report["problems"] if p["source"] == "Formula"]
    assert formula == ["warning"]

    cell = ExpressionPropertyCell("=main_wing.span / 10", api=api, quantity="mass")
    assert "gives mm, but the value here is in g." in cell.line_edit.toolTip()
    cell.deleteLater()
    api.undo()
    assert _warnings(api) == []

    api.set_parameter("reach", formula="=main_wing.span + total_mass")
    assert [d["path"] for d in _warnings(api)] == ["parameters.reach"]
    api.undo()

    rule = {"expression": "total_mass < main_wing.span", "severity": "warning", "enabled": True}
    record = {
        "id": "rule",
        "type": "org.setuav.core:constraint",
        "name": "Rule",
        "parameters": rule,
    }
    api.project.data["records"] = [record]
    api.notify_project_content_changed()
    assert [d["component_id"] for d in _warnings(api)] == ["rule"]
    rule["enabled"] = False
    api.notify_project_content_changed()
    assert _warnings(api) == []
