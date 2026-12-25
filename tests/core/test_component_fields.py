"""A component's parameter fields: one way to read and write them, whatever the type."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import ComponentTypeContribution, ParameterField, StudioAPI
from setuav_studio.model.component import Component
from setuav_studio.model.expression import set_expression
from setuav_studio.project import ProjectDocument
from tests._common import model_of


class _Sensor(Component):
    COMPONENT_TYPE = "org.test:sensor"

    range_m = ParameterField(label="Range", unit="m", min_value=1.0, max_value=500.0, default=50.0)
    mode = ParameterField(label="Mode", field_type=str, options=("scan", "track"), default="scan")
    gain = ParameterField(label="Gain", path="electronics.gain", default=1.0)
    blades = ParameterField(
        label="Blades", field_type=int, options=(2, 3, 4), min_value=2, max_value=10, default=2
    )
    tag = ParameterField(label="Tag", field_type=str, default="")


def _wing_fields(component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    """Span and area: one drives, the other is computed, as the component says."""
    drivers = component.get("parameters", {}).get("planform", {}).get("drivers", ["span"])
    return tuple(
        ParameterField(
            key=key, label=key.title(), path=f"planform.{key}", readonly=key not in drivers
        )
        for key in ("span", "area")
    )


def _studio(*components: dict[str, Any]) -> StudioAPI:
    api = StudioAPI()
    api.register_component_type(
        ComponentTypeContribution("org.test:sensor", "Sensor", model=_Sensor)
    )
    api.register_component_type(
        ComponentTypeContribution("org.test:wing", "Wing", model=model_of(_wing_fields))
    )
    api._host.set_project(ProjectDocument(Path("fields.suav"), {"components": list(components)}))
    return api


def test_a_models_fields_are_read_and_written_with_undo() -> None:
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)

    assert [f.key for f in api.component_fields(sensor)] == [
        "range_m",
        "mode",
        "gain",
        "blades",
        "tag",
    ]
    assert api.get_field(sensor, "range_m") == 50.0, "the default before it is set"
    api.set_field(sensor, "range_m", 120)
    api.set_field(sensor, "gain", 2.5)

    assert sensor["parameters"] == {"range_m": 120.0, "electronics": {"gain": 2.5}}
    assert _Sensor(sensor).gain == 2.5, "the model reads the same place"
    api.undo()
    api.undo()
    assert api.get_field(sensor, "range_m") == 50.0


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("range_m", 900, "at most 500"),
        ("range_m", "far", "takes a number"),
        ("mode", "sleep", "takes one of"),
    ],
)
def test_a_value_the_field_does_not_take_is_refused(key: str, value: Any, message: str) -> None:
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)

    with pytest.raises(ValueError, match=message):
        api.set_field(sensor, key, value)
    assert sensor["parameters"] == {}


def test_a_types_fields_follow_the_component_and_computed_ones_are_refused() -> None:
    wing: dict[str, Any] = {"id": "w", "type": "org.test:wing", "parameters": {}}
    api = _studio(wing)

    api.set_field(wing, "span", 1200.0)
    with pytest.raises(ValueError, match="Area is not set directly"):
        api.set_field(wing, "area", 30.0)

    wing["parameters"]["planform"]["drivers"] = ["area"]
    api.set_field(wing, "area", 30.0)
    assert wing["parameters"]["planform"] == {"span": 1200.0, "area": 30.0, "drivers": ["area"]}


def test_a_formula_is_stored_and_evaluated_with_the_others() -> None:
    sensor: dict[str, Any] = {
        "id": "s",
        "name": "Sensor",
        "type": "org.test:sensor",
        "parameters": {},
    }
    api = _studio(sensor)

    api.set_field(sensor, "gain", formula="= 2 * 3")

    assert api.get_field(sensor, "gain") == 6.0
    assert sensor["parameters"]["electronics"]["_expressions"] == {"gain": "= 2 * 3"}
    api.set_field(sensor, "gain", 1.5)
    assert (
        "_expressions" not in sensor["parameters"]["electronics"]
        or not sensor["parameters"]["electronics"]["_expressions"]
    )


def test_an_unknown_field_is_named() -> None:
    sensor: dict[str, Any] = {"id": "s", "name": "Front", "type": "org.test:sensor"}
    api = _studio(sensor)

    with pytest.raises(KeyError, match="Front has no field 'zoom'"):
        api.set_field(sensor, "zoom", 2)
    assert api.component_fields({"id": "x", "type": "org.test:unknown"}) == ()


def test_an_exclusive_bound_refuses_the_bound_itself() -> None:
    field = ParameterField(
        key="d",
        label="Diameter",
        min_value=0.0,
        exclusive_min=True,
        max_value=10.0,
        exclusive_max=True,
    )

    assert field.range_error(0.0) == "Diameter is above 0, not 0"
    assert field.range_error(10.0) == "Diameter is below 10, not 10"
    assert field.range_error(5.0) is None
    assert ParameterField(key="d", label="D", min_value=0.0).range_error(0.0) is None


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_range_error_and_set_field_refuse_non_finite_numbers(bad: float) -> None:
    """K4: NaN and ±inf must be rejected by range_error() and set_field()."""
    field = ParameterField(key="d", label="Diameter", min_value=0.0, exclusive_min=True)
    assert field.range_error(bad) is not None

    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)
    with pytest.raises(ValueError, match="finite"):
        api.set_field(sensor, "range_m", bad)
    assert sensor["parameters"] == {}


@pytest.mark.parametrize("empty_formula", ["", "   "])
def test_set_field_refuses_empty_or_whitespace_formula(empty_formula: str) -> None:
    """K5: empty/whitespace formula must raise ValueError instead of writing None."""
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)
    with pytest.raises(ValueError, match="formula"):
        api.set_field(sensor, "range_m", formula=empty_formula)
    assert sensor["parameters"] == {}


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("blades", 5, "takes one of"),
        ("blades", 2.5, "whole number"),
        ("blades", 10.9, "whole number"),
        ("tag", 123, "takes text"),
        ("tag", None, "takes text"),
    ],
)
def test_checked_field_value_validates_numeric_options_int_and_str(
    key: str, value: Any, message: str
) -> None:
    """Ö5: numeric options, non-integral floats for int, and non-str values for str are rejected."""
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)
    with pytest.raises(ValueError, match=message):
        api.set_field(sensor, key, value)
    assert sensor["parameters"] == {}


def test_int_field_accepts_integral_float() -> None:
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)
    api.set_field(sensor, "blades", 3.0)
    assert sensor["parameters"]["blades"] == 3
    assert isinstance(sensor["parameters"]["blades"], int)


def test_out_of_range_formula_writes_value_and_emits_warning_diagnostic() -> None:
    """Decision 2: out-of-range formula results are kept and reported as a warning diagnostic."""
    sensor: dict[str, Any] = {
        "id": "s",
        "name": "Sensor",
        "type": "org.test:sensor",
        "parameters": {},
    }
    api = _studio(sensor)

    api.set_field(sensor, "range_m", formula="= -5")

    assert api.get_field(sensor, "range_m") == -5.0
    assert len(api.expression_diagnostics) == 1
    diag = api.expression_diagnostics[0]
    assert diag["component_id"] == "s"
    assert diag["path"] == "parameters.range_m"
    assert diag["message"] == "Range is at least 1 m, not -5 m"
    assert diag["severity"] == "warning"

    api.set_field(sensor, "range_m", formula="= 10")
    assert api.expression_diagnostics == []


def test_evaluate_table_cell_input_enforces_exclusive_bounds() -> None:
    """Ö4: exclusive bounds reject the bound value instead of clamping to it."""
    from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input

    assert (
        evaluate_table_cell_input("0", None, label="Diameter", min_val=0.0, exclusive_min=True)
        is None
    )
    assert (
        evaluate_table_cell_input("10", None, label="Diameter", max_val=10.0, exclusive_max=True)
        is None
    )
    assert evaluate_table_cell_input(
        "5",
        None,
        label="Diameter",
        min_val=0.0,
        max_val=10.0,
        exclusive_min=True,
        exclusive_max=True,
    ) == (5.0, None)
    assert evaluate_table_cell_input("=12", None, label="Diameter", max_val=10.0) == (
        12.0,
        "=12",
    ), "a formula's value outside the limits is kept, as set_field keeps it"


def test_a_number_typed_in_another_unit_is_refused_with_the_unit_of_the_limit() -> None:
    from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input
    from setuav_studio.ui.widget.table import ExpressionPropertyCell
    from tests._common import get_qapp

    get_qapp()
    cell = ExpressionPropertyCell(0.0, quantity="length")
    # As the cell hands over 5000 in.
    assert evaluate_table_cell_input("127000", None, cell=cell, label="X", max_val=1e5) is None
    assert cell.line_edit.toolTip() == "X is at most 100000 mm, not 127000 mm"


def test_create_component_editor_uses_contribution_fields_and_nested_path() -> None:
    """Ö4: create_component_editor handles ComponentTypeContribution.fields and nested paths."""
    from setuav_studio.ui.api import StudioUI
    from tests._common import get_qapp

    get_qapp()
    wing: dict[str, Any] = {
        "id": "w",
        "name": "Wing",
        "type": "org.test:wing",
        "parameters": {"planform": {"span": 1200.0, "drivers": ["span"]}},
    }
    api = _studio(wing)
    ui = StudioUI(api)
    editor: Any = ui.create_component_editor(wing)
    assert editor is not None
    cell = editor._property_cell(editor.parameters_table, "span")
    cell._on_focus_in()
    cell.line_edit.setText("1500")
    cell._on_focus_out()
    assert wing["parameters"]["planform"]["span"] == 1500.0
    assert "span" not in wing["parameters"]
    editor.deleteLater()


def test_parameter_field_write_rejects_non_dict_intermediate_node() -> None:
    field = ParameterField(key="span", path="planform.span", field_type=float)
    with pytest.raises(ValueError, match="planform"):
        field.write({"planform": "bad"}, 100.0)


def test_a_field_checks_a_value_by_its_type() -> None:
    assert ParameterField(key="n", field_type=int, default=1).check(3.0) == 3
    with pytest.raises(ValueError, match="takes a mapping"):
        ParameterField(key="p", label="Parameters", field_type=dict, default={}).check([1])
    with pytest.raises(ValueError, match="takes a list"):
        ParameterField(key="l", label="Items", field_type=list, default=[]).check("a")
    assert ParameterField(key="o", field_type=str, optional=True, default="").check(None) is None


def test_a_formula_is_stored_with_ids_and_shown_with_formula_symbols() -> None:
    wing: dict[str, Any] = {
        "id": "wing-1",
        "name": "Main Wing",
        "type": "org.test:sensor",
        "parameters": {"range_m": 100.0},
    }
    sensor: dict[str, Any] = {
        "id": "s",
        "name": "Sensor",
        "type": "org.test:sensor",
        "parameters": {},
    }
    api = _studio(wing, sensor)

    api.set_field(sensor, "gain", formula="= main_wing.range_m / 50")

    assert sensor["parameters"]["electronics"]["_expressions"] == {"gain": "= wing_1.range_m / 50"}
    assert api.get_field(sensor, "gain") == 2.0
    assert api.field_formula(sensor, "gain") == "= main_wing.range_m / 50"
    assert api.project is not None
    project = api.project
    api.edit_project("Rename", lambda: project.data["components"][0].update(name="Front Wing"))
    assert api.field_formula(sensor, "gain") == "= front_wing.range_m / 50", "it follows the name"
    assert api.field_formula(sensor, "range_m") is None


def _aft(boom: Mapping[str, Any], _components: Mapping[str, Mapping[str, Any]]) -> float:
    geometry = boom["parameters"]["geometry"]
    return geometry["length"] - geometry["forward"]


def _set_aft(boom: dict[str, Any], aft: float, _components: Mapping[str, Any]) -> None:
    geometry = boom["parameters"]["geometry"]
    geometry["forward"] = geometry["length"] - aft


def _set_style(boom: dict[str, Any], style: str, _components: Mapping[str, Any]) -> None:
    """A style of its own drops the formula of the length it no longer follows."""
    geometry = boom["parameters"]["geometry"]
    geometry["style"] = style
    set_expression(geometry, "length", None)


def _boom_fields(_component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
    return (
        ParameterField(key="length", label="Length", path="geometry.length"),
        ParameterField(key="forward", label="Forward", path="geometry.forward"),
        ParameterField(key="aft", label="Aft", path="geometry.aft", measure=_aft, apply=_set_aft),
        ParameterField(key="total", label="Total", path="geometry.total", measure=_aft),
        ParameterField(
            key="style",
            label="Style",
            field_type=str,
            options=("tube", "lofted"),
            path="geometry.style",
            apply=_set_style,
        ),
    )


def _boom() -> tuple[StudioAPI, dict[str, Any]]:
    boom: dict[str, Any] = {
        "id": "boom",
        "name": "Boom",
        "type": "org.test:boom",
        "parameters": {"geometry": {"length": 500.0, "forward": 100.0, "style": "tube"}},
    }
    api = _studio(boom)
    api.register_component_type(
        ComponentTypeContribution("org.test:boom", "Boom", model=model_of(_boom_fields))
    )
    return api, boom


def test_a_measured_field_is_read_from_the_data_it_is_measured_from() -> None:
    api, boom = _boom()

    assert api.get_field(boom, "aft") == 400.0
    assert "aft" not in boom["parameters"]["geometry"], "nothing is kept for it"


def test_a_measured_value_is_applied_by_changing_that_data_in_one_undo_step() -> None:
    api, boom = _boom()

    api.set_field(boom, "aft", 350.0)

    assert boom["parameters"]["geometry"] == {"length": 500.0, "forward": 150.0, "style": "tube"}
    assert api.get_field(boom, "aft") == 350.0
    api.undo()
    assert boom["parameters"]["geometry"]["forward"] == 100.0


def test_a_measured_field_without_apply_takes_no_value() -> None:
    api, boom = _boom()

    with pytest.raises(ValueError, match="not set directly"):
        api.set_field(boom, "total", 10.0)


def test_a_formula_of_a_measured_field_is_kept_at_its_path_and_a_value_clears_it() -> None:
    api, boom = _boom()

    api.set_field(boom, "aft", formula="= 2 * 150")
    geometry = boom["parameters"]["geometry"]
    assert (geometry["aft"], geometry["_expressions"]) == (300.0, {"aft": "= 2 * 150"})
    assert geometry["forward"] == 200.0, "a formula's value goes in as a typed one"

    api.set_field(boom, "aft", 320.0)
    assert api.field_formula(boom, "aft") is None
    assert geometry["forward"] == 180.0


def test_apply_edits_other_data_with_the_value_in_one_undo_step() -> None:
    api, boom = _boom()
    api.set_field(boom, "length", formula="= 600")

    api.set_field(boom, "style", "lofted")

    geometry = boom["parameters"]["geometry"]
    assert geometry["style"] == "lofted"
    assert api.field_formula(boom, "length") is None
    api.undo()
    assert (geometry["style"], api.field_formula(boom, "length")) == ("tube", "= 600")


def test_a_choice_reads_its_default_and_none_for_an_unknown_option() -> None:
    mode = ParameterField(key="mode", field_type=str, default="a", options=("a", ("b", "B")))

    assert mode.chosen({}) == "a"
    assert mode.chosen({"mode": "b"}) == "b"
    assert mode.chosen({"mode": "z"}) is None
    assert ParameterField(key="n", default=2.0).chosen({"n": 3.0}) == 3.0


def test_an_editor_shows_why_a_measured_value_cannot_be_read() -> None:
    from PySide6.QtWidgets import QTableWidget

    from setuav_studio.ui.widget.table import PropertyTableMixin
    from tests._common import get_qapp

    get_qapp()

    def unreadable(_item: Mapping[str, Any], _components: Any) -> float:
        raise ValueError("the cells are unknown")

    fields = (
        ParameterField(key="span", label="Span"),
        ParameterField(key="capacity", label="Capacity", measure=unreadable),
    )
    wing: dict[str, Any] = {"id": "w", "type": "org.test:wing", "parameters": {"span": 3.0}}
    api = _studio(wing)
    api.register_component_type(
        ComponentTypeContribution("org.test:battery", "Battery", model=model_of(lambda _c: fields))
    )
    battery: dict[str, Any] = {"id": "b", "type": "org.test:battery", "parameters": {}}
    assert api.project is not None
    api.project.data["components"].append(battery)
    table = QTableWidget()

    PropertyTableMixin().bind_item_fields(table, battery, fields, api)

    item = table.item(1, 1)
    assert item is not None
    assert (item.text(), item.toolTip()) == ("Cannot be read", "the cells are unknown")


def test_a_formula_evaluated_again_puts_its_value_in_as_its_field_does() -> None:
    api, boom = _boom()
    assert api.project is not None
    project = api.project
    project.data["parameters"] = {"aft": 300.0, "blades": 3.4}
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    project.data["components"].append(sensor)
    api.set_field(boom, "aft", formula="= aft")
    api.set_field(sensor, "blades", formula="= blades")
    assert sensor["parameters"]["blades"] == 3, "a whole number's rounded"

    api.edit_project("Lengthen", lambda: project.data["parameters"].update(aft=350.0, blades=7.0))

    assert boom["parameters"]["geometry"]["forward"] == 150.0, "through its apply"
    assert sensor["parameters"]["blades"] == 3, "a value its options refuse goes back"
    (refused,) = api.expression_diagnostics
    assert (refused["path"], refused["message"]) == (
        "parameters.blades",
        "Blades takes one of [2, 3, 4], not 7",
    )


def test_only_a_number_takes_a_formula() -> None:
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)

    for key in ("mode", "tag"):
        with pytest.raises(ValueError, match="does not take a formula"):
            api.set_field(sensor, key, formula="= 1")
    with pytest.raises(ValueError, match="takes one of"):
        api.set_field(sensor, "blades", formula="= 5")
    assert "_expressions" not in sensor["parameters"]


def test_a_whole_number_formula_settles_once_rounded() -> None:
    api, _boom_component = _boom()
    assert api.project is not None
    project = api.project
    project.data["parameters"] = {"blades": 3.0}
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    project.data["components"].append(sensor)
    api.set_field(sensor, "blades", formula="= blades + 0.5")

    assert sensor["parameters"]["blades"] == 4
    assert api.expression_diagnostics == [], "rounded again, it does not change"


def test_a_formula_on_a_field_that_takes_none_is_reported_and_left() -> None:
    sensor: dict[str, Any] = {
        "id": "s",
        "type": "org.test:sensor",
        "parameters": {"mode": "scan", "_expressions": {"mode": "= 1"}},
    }
    api = _studio(sensor)
    assert api.project is not None
    project = api.project

    api.edit_project("Touch", lambda: project.data.update(parameters={}))

    assert sensor["parameters"]["mode"] == "scan"
    (refused,) = api.expression_diagnostics
    assert refused["message"] == "Mode does not take a formula"


def test_a_formula_keeps_the_value_its_apply_puts_in() -> None:
    def put_size(item: dict[str, Any], value: Any, _components: Any) -> None:
        item["parameters"]["size"] = abs(value)

    api, _boom_component = _boom()
    api.register_component_type(
        ComponentTypeContribution(
            "org.test:pad",
            "Pad",
            model=model_of(lambda _c: (ParameterField(key="size", label="Size", apply=put_size),)),
        )
    )
    pad: dict[str, Any] = {"id": "pad", "type": "org.test:pad", "parameters": {}}
    assert api.project is not None
    api.project.data["components"].append(pad)

    api.set_field(pad, "size", formula="= -5")

    assert pad["parameters"]["size"] == 5.0
    assert api.field_formula(pad, "size") == "= -5"


def _checked_boom() -> tuple[StudioAPI, dict[str, Any]]:
    """The boom, its type refusing a forward part not within its length."""

    def check(boom: Mapping[str, Any], _components: Any) -> None:
        geometry = boom["parameters"]["geometry"]
        if not 0.0 <= geometry["forward"] <= geometry["length"]:
            raise ValueError("The forward part is not within the boom")

    api, boom = _boom()
    api.register_component_type(
        ComponentTypeContribution(
            "org.test:boom", "Boom", model=model_of(_boom_fields), check=check
        )
    )
    return api, boom


def test_a_formula_value_that_would_break_a_component_is_refused_and_leaves_it() -> None:
    api, boom = _checked_boom()
    assert api.project is not None
    project = api.project
    project.data["parameters"] = {"aft": 300.0}
    api.set_field(boom, "aft", formula="= aft")
    geometry = boom["parameters"]["geometry"]
    assert geometry["forward"] == 200.0

    api.edit_project("Lengthen", lambda: project.data["parameters"].update(aft=600.0))

    assert (geometry["forward"], geometry["aft"]) == (200.0, 300.0)
    (refused,) = api.expression_diagnostics
    assert refused["message"] == "The forward part is not within the boom"


def test_a_component_its_type_refuses_already_is_set_right_a_field_at_a_time() -> None:
    api, boom = _checked_boom()
    geometry = boom["parameters"]["geometry"]
    geometry.update(length=50.0, forward=100.0)

    api.set_field(boom, "style", "lofted")
    assert geometry["style"] == "lofted", "an edit of a refused component goes in"
    api.set_field(boom, "length", 500.0)

    with pytest.raises(ValueError, match="not within the boom"):
        api.set_field(boom, "forward", 600.0)


def test_a_stale_copy_of_a_component_sets_only_the_field_in_the_project() -> None:
    from copy import deepcopy

    api, boom = _checked_boom()
    copy = deepcopy(boom)
    copy["parameters"]["geometry"]["length"] = 80.0

    api.set_field(copy, "forward", 120.0)

    assert boom["parameters"]["geometry"] == {"length": 500.0, "forward": 120.0, "style": "tube"}


def test_a_small_value_follows_its_formula() -> None:
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "mass": 1.0, "parameters": {}}
    api = _studio(sensor)
    api.set_parameter("k", 1.0)
    api.set_field(sensor, "inertia_ixx", formula="8e-10 * k")
    api.set_field(sensor, "inertia_iyy", formula="5e-8 * k")
    api.set_field(sensor, "gain", formula="8e-10 * k")

    for k in (1.015, 0.0):
        api.set_parameter("k", k)
        assert api.get_field(sensor, "inertia_ixx") == pytest.approx(8e-10 * k, abs=0.0)
        assert api.get_field(sensor, "inertia_iyy") == pytest.approx(5e-8 * k, abs=0.0)
        assert api.get_field(sensor, "gain") == pytest.approx(8e-10 * k, abs=0.0)


def test_an_envelope_keeps_the_size_and_offset_set() -> None:
    sensor: dict[str, Any] = {"id": "s", "type": "org.test:sensor", "parameters": {}}
    api = _studio(sensor)

    for key, value in (("envelope_size_x", 0.01), ("envelope_offset_x", 7.25)):
        api.set_field(sensor, key, value)
        assert api.get_field(sensor, key) == value
