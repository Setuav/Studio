"""Unit tests for parametric expressions, dependency resolution, constraints, and universal scopes."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from plugins.geometry.ui.creation import AirframeCreationController
from setuav_studio.model.constraint import ConstraintChecker
from setuav_studio.model.expression import (
    ExpressionEvaluationError,
    ExpressionEvaluator,
    get_expression,
    set_expression,
)
from setuav_studio.model.parameter import (
    ParameterResolver,
)
from setuav_studio.model.scope import DotDict, to_dot_dict
from setuav_studio.model.symbol import get_available_symbols_metadata
from setuav_studio.project.document import (
    ProjectDocument,
    create_project,
    open_project,
    save_project,
)
from setuav_studio.project.evaluator import recompute_project_expressions
from tests._common import studio_api_with_ui

# ==============================================================================
# 1. ExpressionEvaluator Tests
# ==============================================================================


def test_is_expression() -> None:
    evaluator = ExpressionEvaluator()
    assert evaluator.is_expression("= 2 + 2")
    assert evaluator.is_expression("=sqrt(16)")
    assert not evaluator.is_expression("2 + 2")
    assert not evaluator.is_expression(123)
    assert not evaluator.is_expression(None)


def test_strip_prefix() -> None:
    evaluator = ExpressionEvaluator()
    assert evaluator.strip_prefix("= 2 + 2") == "2 + 2"
    assert evaluator.strip_prefix("=sqrt(16)") == "sqrt(16)"
    assert evaluator.strip_prefix("100") == "100"


def test_basic_arithmetic() -> None:
    evaluator = ExpressionEvaluator()
    assert evaluator.evaluate("= 2 + 3 * 4") == 14
    assert math.isclose(evaluator.evaluate("= 10 / 4"), 2.5)
    assert evaluator.evaluate("= 2 ** 3") == 8


def test_built_in_math_functions_and_constants() -> None:
    evaluator = ExpressionEvaluator()
    assert math.isclose(evaluator.evaluate("= sqrt(16)"), 4.0)
    assert math.isclose(evaluator.evaluate("= sin(pi / 2)"), 1.0)
    assert math.isclose(evaluator.evaluate("= cos(0)"), 1.0)
    assert math.isclose(evaluator.evaluate("= g"), 9.80665)
    assert math.isclose(evaluator.evaluate("= radians(180)"), math.pi)


def test_variables_substitution() -> None:
    evaluator = ExpressionEvaluator()
    vars_dict = {"aspect_ratio": 8.0, "wing_area": 2.0}
    res = evaluator.evaluate("= sqrt(aspect_ratio * wing_area)", vars_dict)
    assert math.isclose(res, 4.0)


def test_extract_symbols() -> None:
    evaluator = ExpressionEvaluator()
    symbols = evaluator.extract_symbols("= sqrt(aspect_ratio * wing_area) + pi + sin(alpha)")
    assert symbols == {"aspect_ratio", "wing_area", "alpha"}


def test_syntax_validation() -> None:
    evaluator = ExpressionEvaluator()
    assert evaluator.validate("= 2 + 2") == []
    assert evaluator.validate("") == ["Expression cannot be empty."]
    errors = evaluator.validate("= 2 +")
    assert len(errors) > 0


def test_evaluation_error_on_unknown_variable() -> None:
    evaluator = ExpressionEvaluator()
    with pytest.raises(ExpressionEvaluationError):
        evaluator.evaluate("= unknown_variable * 2")


def test_evaluate_preserves_standard_symbols_when_shadowed() -> None:
    evaluator = ExpressionEvaluator()
    # User variable 'e' (e.g. Oswald efficiency) or 'g' shadows a built-in constant.
    assert math.isclose(evaluator.evaluate("= e * 2 + g", {"e": 0.85, "g": 2.0}), 3.7)
    # Subsequent evaluations on the same evaluator must still see built-in e and g.
    assert math.isclose(evaluator.evaluate("= e"), math.e)
    assert math.isclose(evaluator.evaluate("= g"), 9.80665)


# ==============================================================================
# 2. ParameterResolver & Dependency Graph Tests
# ==============================================================================


def test_resolve_scalars_only() -> None:
    resolver = ParameterResolver()
    params = {"aspect_ratio": 8.5, "wing_area": 0.85, "name": "TestWing"}
    resolution = resolver.resolve_all(params)
    assert resolution.values == params
    assert resolution.diagnostics == []


def test_resolve_derived_parameters() -> None:
    resolver = ParameterResolver()
    params = {
        "aspect_ratio": 8.0,
        "wing_area": 2.0,
        "wing_span": "= sqrt(aspect_ratio * wing_area)",
        "mean_chord": "= wing_area / wing_span",
    }
    resolved = resolver.resolve_all(params).values
    assert math.isclose(resolved["aspect_ratio"], 8.0)
    assert math.isclose(resolved["wing_area"], 2.0)
    assert math.isclose(resolved["wing_span"], 4.0)
    assert math.isclose(resolved["mean_chord"], 0.5)


def test_resolve_all_follows_dependencies() -> None:
    resolver = ParameterResolver()
    params = {
        "c": "= b * 2",
        "a": 10,
        "b": "= a + 5",
    }
    assert resolver.resolve_all(params).values == {"a": 10, "b": 15, "c": 30}


def test_detect_circular_dependency() -> None:
    resolver = ParameterResolver()
    params = {
        "a": "= b + 1",
        "b": "= a + 1",
    }
    cycles = resolver.detect_cycles(params)
    assert len(cycles) > 0


def test_resolve_all_reports_cycles_and_dependents() -> None:
    resolver = ParameterResolver()
    params = {
        "a": "= b + 1",
        "b": "= a + 1",
        "c": "= a * 2",
        "d": 4.0,
    }
    resolution = resolver.resolve_all(params)
    assert resolution.values == {"d": 4.0}
    messages = {d["path"]: d["message"] for d in resolution.diagnostics}
    assert messages["parameters.a"].startswith("Circular dependency")
    assert messages["parameters.b"].startswith("Circular dependency")
    assert messages["parameters.c"] == "Depends on invalid parameter 'a'"


def test_resolve_all_reports_failed_expression() -> None:
    resolver = ParameterResolver()
    params = {"bad": "= missing + 1", "uses_bad": "= bad * 2", "ok": "= 2 * 3"}
    resolution = resolver.resolve_all(params)
    assert resolution.values == {"ok": 6}
    assert [d["path"] for d in resolution.diagnostics] == [
        "parameters.bad",
        "parameters.uses_bad",
    ]
    assert resolution.diagnostics[0]["expression"] == "= missing + 1"


def test_evaluate_component_parameters(tmp_path: Path) -> None:
    proj = ProjectDocument(
        tmp_path / "test.json",
        {
            "parameters": {
                "aspect_ratio": 8.0,
                "wing_area": 2.0,
                "wing_span": "= sqrt(aspect_ratio * wing_area)",
            },
            "components": [
                {
                    "id": "main-wing",
                    "name": "Main Wing",
                    "type": "org.setuav.core:lifting-surface",
                    "parameters": {
                        "geometry": {
                            "span": 0.0,
                            "_expressions": {"span": "= wing_span * 1000"},
                            "profiles": [
                                {
                                    "chord": 0.0,
                                    "_expressions": {"chord": "= wing_span / 4 * 1000"},
                                    "position": 0.0,
                                },
                                {"chord": 200.0, "position": 1.0},
                            ],
                        },
                        "name": "Main Wing",
                    },
                }
            ],
        },
    )

    diagnostics = recompute_project_expressions(proj)
    assert diagnostics == []
    comp = proj.data["components"][0]
    geom = comp["parameters"]["geometry"]
    assert math.isclose(geom["span"], 4000.0)
    assert math.isclose(geom["profiles"][0]["chord"], 1000.0)
    assert geom["profiles"][1]["chord"] == 200.0


def test_evaluate_component_extensions_and_solver_configs(tmp_path: Path) -> None:
    proj = ProjectDocument(
        tmp_path / "test.json",
        {
            "parameters": {"rod": 8.0, "cruise": 18.0},
            "components": [
                {
                    "id": "fuselage",
                    "type": "org.setuav.core:fuselage",
                    "parameters": {},
                    "extensions": {
                        "com.example.plugin": {
                            "spar": {"diameter": 0.0, "_expressions": {"diameter": "=rod + 2"}}
                        }
                    },
                }
            ],
            "solver_configs": {
                "cfg": {"parameters": {"airspeed": 0.0, "_expressions": {"airspeed": "=cruise"}}}
            },
        },
    )

    assert recompute_project_expressions(proj) == []
    extension = proj.data["components"][0]["extensions"]["com.example.plugin"]
    assert extension["spar"]["diameter"] == 10.0
    assert proj.data["solver_configs"]["cfg"]["parameters"]["airspeed"] == 18.0


# ==============================================================================
# 3. Design Constraints Checker Tests
# ==============================================================================


def test_evaluate_constraints() -> None:
    checker = ConstraintChecker()
    project_data = {
        "parameters": {
            "aspect_ratio": 8.0,
            "wing_area": 2.0,
            "mtow": 50.0,
        },
        "records": [
            {
                "id": "c1",
                "type": "org.setuav.core:constraint",
                "name": "Wing Loading Limit",
                "parameters": {
                    "expression": "mtow / wing_area <= 30",
                    "severity": "warning",
                    "enabled": True,
                },
            },
            {
                "id": "c2",
                "type": "org.setuav.core:constraint",
                "name": "Aspect Ratio Minimum",
                "parameters": {
                    "expression": "aspect_ratio >= 6.0",
                    "severity": "error",
                    "enabled": True,
                },
            },
            {
                "id": "c3",
                "type": "org.setuav.core:constraint",
                "name": "Disabled Rule",
                "parameters": {"expression": "mtow < 10", "enabled": False},
            },
        ],
    }
    results = checker.check_all(project_data)
    assert len(results) == 3

    # c1: 50 / 2 = 25 <= 30 -> True
    assert results[0].passed
    assert results[0].id == "c1"
    assert math.isclose(results[0].resolved_values.get("mtow", 0.0), 50.0)

    # c2: 8.0 >= 6.0 -> True
    assert results[1].passed

    # c3: disabled -> passed=True, enabled=False
    assert results[2].passed
    assert not results[2].enabled


def test_a_constraint_on_an_undefined_mtow_is_an_error() -> None:
    """A weight limit nobody set does not hold: ``mtow`` is a constant like any other."""
    rule = {"expression": "total_mass <= mtow"}
    data: dict[str, Any] = {
        "components": [{"id": "battery", "type": "x", "mass": 900.0}],
        "records": [
            {"id": "plain", "type": "org.setuav.core:constraint", "parameters": rule},
            {
                "id": "with-message",
                "type": "org.setuav.core:constraint",
                "parameters": {**rule, "message": "Too heavy"},
            },
        ],
    }
    error = "Evaluation error: name 'mtow' is not defined"
    results = ConstraintChecker().check_all(data)
    assert [r.problem_severity for r in results] == ["error", "error"]
    assert [r.message for r in results] == [error, f"Too heavy ({error})"]

    data["parameters"] = {"mtow": 1000.0}
    assert all(r.passed for r in ConstraintChecker().check_all(data))


def test_violated_constraint() -> None:
    checker = ConstraintChecker()
    project_data = {
        "parameters": {
            "aspect_ratio": 8.0,
            "wing_area": 2.0,
            "mtow": 80.0,
        },
        "records": [
            {
                "id": "c1",
                "type": "org.setuav.core:constraint",
                "name": "Wing Loading Limit",
                "parameters": {"expression": "mtow / wing_area <= 30", "enabled": True},
            }
        ],
    }
    results = checker.check_all(project_data)
    assert not results[0].passed
    assert "Wing Loading Limit" in results[0].name
    assert results[0].message == "40.0, expected <= 30.0 (exceeds by 10.0)"

    # Simple variable comparison shows evaluated value and excess directly without clutter.
    mass_res = checker.check_constraint(
        {
            "id": "c_mass",
            "type": "org.setuav.core:constraint",
            "name": "Mass",
            "parameters": {"expression": "total_mass < 1000"},
        },
        {"parameters": {"total_mass": 1245.3}},
    )
    assert not mass_res.passed
    assert mass_res.message == "1245.3, expected < 1000.0 (exceeds by 245.3)"
    assert mass_res.detail == mass_res.message

    # Passing comparison includes evaluated value and margin without leaking component reprs.
    pass_res = checker.check_constraint(
        {
            "id": "c_mass",
            "type": "org.setuav.core:constraint",
            "name": "Mass",
            "parameters": {"expression": "total_mass < 1000"},
        },
        {"parameters": {"total_mass": 850.0}},
    )
    assert pass_res.passed
    assert pass_res.message == ""
    assert pass_res.detail == "850.0 < 1000.0 (margin: 150.0)"


def test_a_constraint_tells_its_values_in_the_units_shown() -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.plugin import PluginManager
    from setuav_studio.units import get_unit_manager

    api = StudioAPI()
    PluginManager(api).discover()
    ballast = {"id": "c_1", "type": "org.setuav.core:point-mass", "mass": 850.0}
    api._host.set_project(
        ProjectDocument(
            Path("plane.suav"),
            {
                "components": [ballast],
                "parameters": {"reach": {"value": 1500.0, "quantity": "length"}},
            },
        )
    )
    project = api.project
    assert project is not None

    def message(expression: str) -> str:
        rule = {"id": "r", "parameters": {"expression": expression}}
        return ConstraintChecker().check_constraint(rule, project.data, api=api).message

    get_unit_manager().set_display_unit("length", "m")
    get_unit_manager().set_display_unit("mass", "g")
    assert message("reach <= 1200") == "1.5 m, expected <= 1.2 m (exceeds by 0.3 m)"
    assert message("c_1.mass < 800") == "850.0 g, expected < 800.0 g (exceeds by 50.0 g)"
    assert message("total_mass * 1 < 100").startswith("850.0, expected < 100.0"), "a calculation"


def test_constraint_syntax_or_unknown_variable() -> None:
    checker = ConstraintChecker()
    bad_constraint = {
        "id": "bad",
        "type": "org.setuav.core:constraint",
        "name": "Bad Expression",
        "parameters": {"expression": "unknown_var > 10", "enabled": True},
    }
    res = checker.check_constraint(bad_constraint, {"parameters": {}})
    assert not res.passed
    assert res.error is not None


def test_constraint_variables_map_to_project_numbers() -> None:
    checker = ConstraintChecker()
    project_data = {"parameters": {}, "limits": {"mass": 2.5, "label": "light"}}

    def constraint(path: str) -> dict[str, object]:
        return {
            "id": "c",
            "type": "org.setuav.core:constraint",
            "name": "Mass",
            "parameters": {"expression": "m < 3", "variables": {"m": path}},
        }

    assert checker.check_constraint(constraint("limits.mass"), project_data).passed
    missing = checker.check_constraint(constraint("limits.weight"), project_data)
    assert not missing.passed
    assert "Variable 'm'" in missing.message
    text = checker.check_constraint(constraint("limits.label"), project_data)
    assert not text.passed
    assert "is not a number" in text.message


# ==============================================================================
# 4. Universal Hierarchical Scope Tests
# ==============================================================================


def test_dot_dict_primitives_and_wrappers() -> None:
    assert to_dot_dict(42) == 42
    assert to_dot_dict(3.14) == 3.14
    assert to_dot_dict("hello") == "hello"
    assert to_dot_dict(None) is None

    d = to_dot_dict({"foo": {"bar": 100}})
    assert isinstance(d, DotDict)
    assert d.foo.bar == 100
    assert d["foo"]["bar"] == 100


def test_hierarchical_json_scope_access(tmp_path: Path) -> None:
    evaluator = ExpressionEvaluator()
    proj = create_project(tmp_path / "test.suav")
    proj.data["parameters"] = {
        "b_ref": 2000.0,
        "c_ref": 200.0,
    }
    proj.data["components"] = [
        {
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "mass": 350.0,
            "parameters": {
                "geometry": {
                    "span": 2000.0,
                },
            },
        },
        {
            "id": "battery",
            "name": "LiPo Battery",
            "mass": 500.0,
            "parameters": {
                "capacity_mah": 5000.0,
            },
        },
    ]

    scope = proj.get_scope()
    assert scope is not None

    # Access parameters directly
    assert math.isclose(evaluator.evaluate("=b_ref / 2", scope), 1000.0)

    # Access components via dotted path
    assert math.isclose(evaluator.evaluate("=main_wing.mass + battery.mass", scope), 850.0)

    # Symbol metadata completion
    symbols = get_available_symbols_metadata(proj)
    constant_keys = [c["key"] for c in symbols.get("constants", [])]
    component_ids = [c["id"] for c in symbols.get("components", [])]
    assert "b_ref" in constant_keys
    assert "c_ref" in constant_keys
    assert "main_wing" in component_ids
    assert "battery" in component_ids


def test_component_referencing_expression_evaluates_and_readers_use_stored_values(
    tmp_path: Path,
) -> None:
    from plugins.geometry.engine.scene import build_project_geometry

    proj = ProjectDocument(
        tmp_path / "component_ref.json",
        {
            "parameters": {"wing_mass_base": 400.0},
            "components": [
                {
                    "id": "main-wing",
                    "name": "Main Wing",
                    "type": "org.setuav.core:lifting-surface",
                    "mass": 120.0,
                    "_expressions": {"mass": "= wing_mass_base"},
                },
                {
                    "id": "ballast",
                    "name": "Ballast",
                    "type": "org.setuav.core:point-mass",
                    "mass": 10.0,
                    "_expressions": {"mass": "= main_wing.mass * 0.1"},
                },
            ],
        },
    )

    # Readers must read stored values directly without re-evaluating component expressions.
    scope_before = proj.get_scope()
    assert math.isclose(scope_before["ballast"].mass, 10.0)
    scene_before = build_project_geometry(proj, {})
    assert scene_before is not None

    diagnostics = recompute_project_expressions(proj)
    assert diagnostics == []
    assert math.isclose(proj.data["components"][0]["mass"], 400.0)
    assert math.isclose(proj.data["components"][1]["mass"], 40.0)

    scope_after = proj.get_scope()
    assert math.isclose(scope_after["ballast"].mass, 40.0)


def test_recompute_invalid_expression_produces_diagnostic_and_preserves_value(
    tmp_path: Path,
) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.editor import BaseComponentEditor
    from setuav_studio.ui.widget.table import ExpressionPropertyCell
    from tests._common import get_qapp

    get_qapp()
    proj = ProjectDocument(
        tmp_path / "invalid_expr.json",
        {
            "components": [
                {
                    "id": "main-wing",
                    "name": "Main Wing",
                    "type": "org.setuav.core:lifting-surface",
                    "mass": 250.0,
                    "_expressions": {"mass": "= missing_symbol * 2"},
                    "parameters": {
                        "geometry": {
                            "span": 1200.0,
                            "_expressions": {"span": "= unknown_var + 10"},
                        }
                    },
                }
            ]
        },
    )

    statuses: list[tuple[str, str, int]] = []
    api = StudioAPI()
    api._host.bind_status_handler(lambda msg, lvl, ms: statuses.append((msg, lvl, ms)))
    api._host.set_project(proj)

    diagnostics = api.recompute_project_expressions()
    assert len(diagnostics) == 2
    by_path = {d["path"]: d for d in diagnostics}
    assert by_path["mass"]["component_id"] == "main-wing"
    assert by_path["mass"]["expression"] == "= missing_symbol * 2"
    assert "missing_symbol" in by_path["mass"]["message"]
    assert by_path["parameters.geometry.span"]["expression"] == "= unknown_var + 10"

    # Last valid values remain untouched.
    assert math.isclose(proj.data["components"][0]["mass"], 250.0)
    assert math.isclose(proj.data["components"][0]["parameters"]["geometry"]["span"], 1200.0)

    # Diagnostic surfaced via API and status bar.
    assert api.expression_diagnostics == diagnostics
    assert any(lvl == "error" and "main-wing.mass" in msg for msg, lvl, _ in statuses)

    # Editor marks erroneous cell.
    editor = BaseComponentEditor(api, proj.data["components"][0])
    mass_cell = editor.mass_table.cellWidget(0, 1)
    assert isinstance(mass_cell, ExpressionPropertyCell)
    assert mass_cell._has_error
    assert mass_cell.line_edit.text().startswith("#REF!")
    editor.deleteLater()


def test_invalid_global_parameter_is_reported_not_raised(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input
    from tests._common import get_qapp, read_archive, write_archive

    get_qapp()
    project_file = tmp_path / "plane.suav"
    write_archive(
        project_file,
        {
            "format_version": "1.0",
            "name": "Bad Global",
            "parameters": {"bad": "= missing_global_var + 1", "k": 0.5},
            "components": [
                {"id": "a", "type": "x", "mass": 3.0, "_expressions": {"mass": "= bad * 2"}},
                {"id": "b", "type": "x", "mass": 1.0, "_expressions": {"mass": "= k * 10"}},
            ],
        },
    )
    proj = open_project(project_file)

    paths = [(d["component_id"], d["path"]) for d in proj.expression_diagnostics]
    assert paths == [("", "parameters.bad"), ("a", "mass")]
    assert proj.data["components"][0]["mass"] == 3.0
    assert proj.data["components"][1]["mass"] == 5.0

    save_project(proj)
    assert read_archive(project_file)["parameters"]["bad"] == ("= missing_global_var + 1")

    api = StudioAPI()
    api._host.set_project(proj)
    assert evaluate_table_cell_input("5.0", api) == (5.0, None)
    assert evaluate_table_cell_input("= k * 4", api) == (2.0, "= k * 4")


def test_get_and_set_expression_helper() -> None:
    node: dict[str, object] = {"span": 1000.0}
    assert get_expression(node, "span") is None
    assert get_expression(None, "span") is None

    set_expression(node, "span", "  = b_ref * 1000 ")
    assert node["_expressions"] == {"span": "= b_ref * 1000"}
    assert get_expression(node, "span") == "= b_ref * 1000"

    set_expression(node, "chord", "= 200")
    set_expression(node, "dihedral", "wing_dihedral * 2")
    assert get_expression(node, "dihedral") == "=wing_dihedral * 2"

    set_expression(node, "span", None)
    assert get_expression(node, "span") is None
    assert node["_expressions"] == {"chord": "= 200", "dihedral": "=wing_dihedral * 2"}

    set_expression(node, "chord", "   ")
    set_expression(node, "dihedral", "")
    assert "_expressions" not in node
    assert get_expression(node, "chord") is None


def test_single_expression_detection_and_scientific_notation(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.model.expression import (
        evaluate_numeric_input,
        normalize_equation_input,
    )
    from setuav_studio.ui.editor import BaseComponentEditor
    from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
    from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input
    from setuav_studio.ui.widget.table import ExpressionPropertyCell
    from tests._common import get_qapp

    get_qapp()

    # Scientific notation is parsed as a float, never as an expression.
    num_val, expr = evaluate_numeric_input("1e-3")
    assert math.isclose(num_val, 0.001)
    assert expr is None
    with pytest.raises(ValueError):
        evaluate_numeric_input("not_a_number")

    assert normalize_equation_input("1e-3") == "1e-3"
    assert normalize_equation_input("-5.5") == "-5.5"
    assert normalize_equation_input("b_ref * 2") == "=b_ref * 2"

    proj = ProjectDocument(
        tmp_path / "sci.json",
        {
            "parameters": {"k": 1.0},
            "components": [
                {
                    "id": "wing-1",
                    "type": "org.setuav.core:lifting-surface",
                    "mass": 25.0,
                    "parameters": {},
                }
            ],
        },
    )
    statuses: list[tuple[str, str, int]] = []
    api = StudioAPI()
    api._host.bind_status_handler(lambda msg, lvl, ms: statuses.append((msg, lvl, ms)))
    api._host.set_project(proj)

    editor = BaseComponentEditor(api, proj.data["components"][0])
    mass_cell = editor._property_cell(editor.mass_table, "mass")
    assert isinstance(mass_cell, ExpressionPropertyCell)
    assert not mass_cell._is_formula("1e-3")
    assert not mass_cell._is_formula("not_a_number")
    assert mass_cell._is_formula("=k * 2")

    assert evaluate_table_cell_input("1e-3", api, cell=mass_cell, label="Mass") == (0.001, None)
    editor._on_mass_changed("1e-3")
    assert math.isclose(proj.data["components"][0]["mass"], 0.001)
    assert get_expression(proj.data["components"][0], "mass") is None

    # Non-'=' non-float text produces a field error and preserves stored value.
    editor._on_mass_changed("bad_text")
    assert mass_cell._has_error
    assert math.isclose(proj.data["components"][0]["mass"], 0.001)
    assert get_expression(proj.data["components"][0], "mass") is None
    assert any(lvl == "error" for _, lvl, _ in statuses)
    editor.deleteLater()

    # ParameterPropertyEditor follows the same rule for global parameters.
    param_editor = ParameterPropertyEditor(api, {"key": "k"})
    param_editor._on_value_expression_changed("1e-3")
    assert math.isclose(proj.data["parameters"]["k"], 0.001)
    param_editor._on_value_expression_changed("bad_text")
    val_cell = param_editor._property_cell(param_editor.value_table, "value")
    assert isinstance(val_cell, ExpressionPropertyCell)
    assert val_cell._has_error
    assert math.isclose(proj.data["parameters"]["k"], 0.001)
    param_editor.deleteLater()


def test_recompute_reports_component_expression_cycle(tmp_path: Path) -> None:
    proj = ProjectDocument(
        tmp_path / "cycle.json",
        {
            "parameters": {},
            "components": [
                {"id": "a", "type": "x", "mass": 1.0, "_expressions": {"mass": "= b.mass + 1"}},
                {"id": "b", "type": "x", "mass": 1.0, "_expressions": {"mass": "= a.mass + 1"}},
                {"id": "c", "type": "x", "mass": 0.0, "_expressions": {"mass": "= 2 * 3"}},
            ],
        },
    )
    diagnostics = recompute_project_expressions(proj)

    cycle = {
        (d["component_id"], d["path"]) for d in diagnostics if d["message"].startswith("Circular")
    }
    assert cycle == {("a", "mass"), ("b", "mass")}
    assert [c["mass"] for c in proj.data["components"]] == [1.0, 1.0, 6.0]
    assert proj.expression_diagnostics == diagnostics


def test_recompute_rolls_back_all_members_of_multi_step_cycle(tmp_path: Path) -> None:
    proj = ProjectDocument(
        tmp_path / "cycle3.json",
        {
            "parameters": {},
            "components": [
                {"id": "a", "type": "x", "mass": 1.0, "_expressions": {"mass": "= b.mass + 1"}},
                {"id": "b", "type": "x", "mass": 1.0, "_expressions": {"mass": "= c.mass"}},
                {"id": "c", "type": "x", "mass": 1.0, "_expressions": {"mass": "= a.mass"}},
                {"id": "d", "type": "x", "mass": 0.0, "_expressions": {"mass": "= 2 * 3"}},
            ],
        },
    )
    diagnostics = recompute_project_expressions(proj)

    cycle = {
        (d["component_id"], d["path"]) for d in diagnostics if d["message"].startswith("Circular")
    }
    assert cycle == {("a", "mass"), ("b", "mass"), ("c", "mass")}
    assert [c["mass"] for c in proj.data["components"]] == [1.0, 1.0, 1.0, 6.0]
    assert proj.expression_diagnostics == diagnostics


def test_recompute_settles_long_chain_within_one_component(tmp_path: Path) -> None:
    proj = ProjectDocument(
        tmp_path / "chain.json",
        {
            "parameters": {},
            "components": [
                {
                    "id": "a",
                    "type": "x",
                    "mass": 0.0,
                    "parameters": {
                        "u": 0.0,
                        "v": 0.0,
                        "w": 1.0,
                        "_expressions": {"u": "= a.v + 1", "v": "= a.w + 1"},
                    },
                }
            ],
        },
    )
    assert recompute_project_expressions(proj) == []
    values = proj.data["components"][0]["parameters"]
    assert (values["u"], values["v"]) == (3.0, 2.0)


def test_recompute_rejects_non_finite_expression_without_false_cycle(tmp_path: Path) -> None:
    proj = ProjectDocument(
        tmp_path / "nonfinite.json",
        {
            "parameters": {},
            "components": [
                {
                    "id": "a",
                    "type": "x",
                    "mass": 5.0,
                    "_expressions": {"mass": "= 1e308 * 10"},
                }
            ],
        },
    )
    diagnostics = recompute_project_expressions(proj)
    assert len(diagnostics) == 1
    assert "finite" in diagnostics[0]["message"].lower()
    assert proj.data["components"][0]["mass"] == 5.0


def test_parameter_and_constraint_editors_follow_undo(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.editor.constraint import (
        ConstraintExpressionCell,
        ConstraintPropertyEditor,
    )
    from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
    from tests._common import get_qapp

    get_qapp()
    proj = ProjectDocument(
        tmp_path / "undo_editors.json",
        {
            "parameters": {"k": 10.0, "other": 20.0},
            "records": [
                {
                    "id": "c1",
                    "type": "org.setuav.core:constraint",
                    "name": "Min K",
                    "parameters": {"expression": "k >= 5", "severity": "warning", "enabled": True},
                }
            ],
            "components": [],
        },
    )
    api = StudioAPI()
    api._host.set_project(proj)

    param_editor = ParameterPropertyEditor(api, {"key": "k"})
    param_editor._on_value_expression_changed("25.0")
    assert proj.data["parameters"]["k"] == 25.0
    api.undo()
    assert proj.data["parameters"]["k"] == 10.0
    val_cell = param_editor._property_cell(param_editor.value_table, "value")
    assert val_cell is not None
    assert val_cell.value() == 10.0

    # Renaming onto an existing key must not overwrite it.
    name_item = param_editor.general_table.item(0, 1)
    assert name_item is not None
    name_item.setText("other")
    assert proj.data["parameters"]["other"] == 20.0
    assert "k" in proj.data["parameters"]
    param_editor.deleteLater()

    const_editor = ConstraintPropertyEditor(api, {"id": "c1"})
    const_editor._on_expression_changed("k >= 15")
    assert proj.data["records"][0]["parameters"]["expression"] == "k >= 15"
    status_item = const_editor.rule_table.item(1, 1)
    assert status_item is not None
    assert status_item.text() == "Violated"
    assert const_editor.status_detail_label.text() == "10.0, expected >= 15.0 (short by 5.0)"
    api.undo()
    assert proj.data["records"][0]["parameters"]["expression"] == "k >= 5"
    status_item = const_editor.rule_table.item(1, 1)
    assert status_item is not None
    assert status_item.text() == "Passed"
    assert const_editor.status_detail_label.text() == "10.0 >= 5.0 (margin: 5.0)"
    expr_widget = const_editor.rule_table.cellWidget(0, 1)
    assert isinstance(expr_widget, ConstraintExpressionCell)
    assert expr_widget.text() == "k >= 5"
    const_editor.deleteLater()


def test_parameter_rename_updates_selection_and_follows_undo_redo(tmp_path: Path) -> None:
    from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
    from setuav_studio.ui.panels.properties import PropertiesPanel
    from setuav_studio.ui.shell.native_registrations import register_native_editors
    from tests._common import get_qapp

    get_qapp()
    proj = ProjectDocument(
        tmp_path / "rename_param.json",
        {"parameters": {"k": 10.0}, "components": []},
    )
    api = studio_api_with_ui()
    register_native_editors(api)
    api._host.set_project(proj)

    panel = PropertiesPanel(api)
    initial_sel = {"kind": "parameter", "id": "param_k", "key": "k", "value": 10.0}
    api.set_selection(initial_sel)
    editor = panel._current_widget
    assert isinstance(editor, ParameterPropertyEditor)

    # Empty name restores original parameter name without modifying project data.
    name_item = editor.general_table.item(0, 1)
    assert name_item is not None
    name_item.setText("   ")
    assert name_item.text() == "k"
    assert "k" in proj.data["parameters"]

    # Valid rename updates project data, active selection, and supports undo/redo.
    name_item.setText("k_renamed")
    assert "k_renamed" in proj.data["parameters"]
    assert "k" not in proj.data["parameters"]
    assert api.current_selection is not None
    assert api.current_selection.get("id") == "param_k_renamed"
    assert api.current_selection.get("key") == "k_renamed"

    api.undo()
    assert "k" in proj.data["parameters"]
    assert "k_renamed" not in proj.data["parameters"]
    assert api.current_selection is not None
    assert api.current_selection.get("key") == "k"
    current_editor = panel._current_widget
    assert isinstance(current_editor, ParameterPropertyEditor)
    restored_name = current_editor.general_table.item(0, 1)
    assert restored_name is not None
    assert restored_name.text() == "k"

    api.redo()
    assert "k_renamed" in proj.data["parameters"]
    assert api.current_selection is not None
    assert api.current_selection.get("key") == "k_renamed"
    panel.deleteLater()


@pytest.mark.parametrize(
    ("stored", "value", "resolved"),
    [
        (0.0034, "0.0034", "0.0034"),
        (-0.00012345678, "-0.00012346", "-0.00012346"),
        (12.5, "12.5", "12.5"),
        (0, "0.0", "0.0"),
        ({"value": 0.0034, "quantity": "length"}, "0.0034", "0.0034 mm"),
        ({"value": 0.0034, "expression": "=0.0017 * 2"}, "0.0034", "0.0034"),
    ],
)
def test_a_small_constant_shows_its_digits(
    tmp_path: Path, stored: object, value: str, resolved: str
) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
    from tests._common import get_qapp

    get_qapp()
    api = StudioAPI()
    api._host.set_project(
        ProjectDocument(tmp_path / "k.suav", {"parameters": {"k": stored}, "components": []})
    )
    editor = ParameterPropertyEditor(api, {"key": "k"})
    cell = editor._property_cell(editor.value_table, "value")
    assert cell is not None

    assert cell.line_edit.text() == value
    assert editor._property_text(editor.value_table, 2) == resolved
    editor.deleteLater()


def test_parameter_stores_quantity_without_display_unit_and_formats_live(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
    from setuav_studio.ui.panels.project_explorer import ProjectExplorer
    from setuav_studio.units import get_unit_manager
    from tests._common import get_qapp

    get_qapp()
    um = get_unit_manager()
    um.set_active_preset("imperial")
    try:
        proj = ProjectDocument(
            tmp_path / "param_units.json",
            {
                "parameters": {
                    "span": 254.0,
                    "legacy_len": {"value": 254.0, "unit": "mm"},
                },
                "components": [],
            },
        )
        api = StudioAPI()
        api._host.set_project(proj)

        editor = ParameterPropertyEditor(api, {"key": "span"})
        editor._on_quantity_changed("length")
        assert proj.data["parameters"]["span"] == {"value": 254.0, "quantity": "length"}
        assert "unit" not in proj.data["parameters"]["span"]

        # Editing in imperial writes base mm and omits the transient display unit symbol.
        editor._on_value_expression_changed("508.0")
        assert proj.data["parameters"]["span"] == {"value": 508.0, "quantity": "length"}
        assert editor._property_text(editor.value_table, 1) == "in"
        assert editor._property_text(editor.value_table, 2) == "20.0 in"
        editor.deleteLater()

        # Legacy entries with only "unit" resolve their quantity and show active display units.
        legacy_editor = ParameterPropertyEditor(api, {"key": "legacy_len"})
        assert legacy_editor._current_quantity == "length"
        assert legacy_editor._property_text(legacy_editor.value_table, 1) == "in"
        assert legacy_editor._property_text(legacy_editor.value_table, 2) == "10.0 in"
        legacy_editor.deleteLater()

        # Formula metadata exposes base-unit symbol matching the evaluated scope value.
        meta = get_available_symbols_metadata(proj, api=api)
        by_key = {c["key"]: c for c in meta["constants"]}
        assert by_key["span"]["value"] == 508.0
        assert by_key["span"]["unit"] == "mm"
        assert by_key["legacy_len"]["unit"] == "mm"

        # Project Explorer tooltip formats constants in the active display unit and tracks changes.
        tree = ProjectExplorer(api)
        span_item = tree._item_map["param_span"]
        assert "20 in" in span_item.toolTip(0)
        um.set_active_preset("si")
        um.units_changed.emit()
        span_item = tree._item_map["param_span"]
        assert "508 mm" in span_item.toolTip(0)
        tree.deleteLater()
    finally:
        um.set_active_preset("si")


def test_expression_cell_preserves_raw_float_precision_across_unit_switches() -> None:
    from PySide6.QtWidgets import QTableWidget

    from setuav_studio.ui.widget.spinbox import set_table_spinbox
    from setuav_studio.units import get_unit_manager
    from tests._common import get_qapp

    get_qapp()
    um = get_unit_manager()
    um.set_active_preset("si")
    changes: list[str] = []
    try:
        table = QTableWidget(1, 1)
        exact_mm = 123.45678
        cell = set_table_spinbox(
            table,
            0,
            0,
            exact_mm,
            quantity="length",
            decimals=2,
            on_changed=lambda v: changes.append(v),
            api=None,
        )

        # Idle display rounds visually, while stored float keeps full precision.
        assert cell.line_edit.text() == "123.46"
        assert cell.value() == pytest.approx(exact_mm)
        assert cell.stored_expression() is None

        # Switching units converts from full-precision base value without drift
        # (123.45678 / 25.4 = 4.860503..., whereas pre-rounded 123.46 / 25.4 would be 4.8606).
        um.set_active_preset("imperial")
        um.units_changed.emit()
        assert cell.value() == pytest.approx(exact_mm)
        assert cell.line_edit.text() == "4.8605"

        um.set_active_preset("si")
        um.units_changed.emit()
        assert cell.value() == pytest.approx(exact_mm)
        assert cell.line_edit.text() == "123.46"

        # Focusing in and out without editing must not emit a change or truncate precision.
        cell._on_focus_in()
        cell._on_focus_out()
        assert changes == []
        assert cell.value() == pytest.approx(exact_mm)
        table.deleteLater()
    finally:
        um.set_active_preset("si")


def test_a_narrow_cell_shows_its_number_before_its_unit() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTableWidget

    from setuav_studio.ui.widget.table import ExpressionPropertyCell
    from tests._common import get_qapp

    get_qapp()
    table = QTableWidget(1, 1)
    # Its closing must not end the event loop of a later test.
    table.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
    cell = ExpressionPropertyCell(1300.0, quantity="length")
    table.setCellWidget(0, 0, cell)
    try:
        assert cell.minimumSize().isEmpty()
        table.resize(500, 100)
        table.show()
        for width, unit_shown in ((300, True), (80, False), (300, True)):
            table.setColumnWidth(0, width)
            table.updateGeometries()
            assert cell.unit_label.isVisible() == unit_shown
            assert cell.line_edit.cursorPosition() == 0
            if not unit_shown:
                assert cell.line_edit.width() == cell.width()
    finally:
        table.deleteLater()


def test_expression_cell_shows_base_unit_badge_while_editing_formula(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog
    from setuav_studio.ui.widget.table import ExpressionPropertyCell
    from setuav_studio.units import get_unit_manager
    from tests._common import get_qapp

    get_qapp()
    um = get_unit_manager()
    um.set_active_preset("imperial")
    try:
        proj = ProjectDocument(
            tmp_path / "formula_badge.json",
            {"parameters": {"span": {"value": 254.0, "quantity": "length"}}, "components": []},
        )
        api = StudioAPI()
        api._host.set_project(proj)

        cell = ExpressionPropertyCell(
            initial_value="= span",
            api=api,
            quantity="length",
            decimals=2,
        )

        # Idle display converts base mm (254) to active display unit (10 in).
        assert cell.line_edit.text() == "10.0"
        assert cell.unit_label.text() == "in"
        assert cell.unit_label.toolTip() == ""

        # Focusing into a formula switches the badge to the base unit (mm) with tooltip.
        cell._on_focus_in()
        assert cell.line_edit.text() == "= span"
        assert cell.unit_label.text() == "mm"
        assert "mm" in cell.unit_label.toolTip()

        # Deleting '=' returns to plain-number display unit entry; re-typing '=' switches back to base unit.
        cell.line_edit.setText("10")
        assert cell.unit_label.text() == "in"
        assert cell.unit_label.toolTip() == ""

        cell.line_edit.setText("= span * 2")
        assert cell.unit_label.text() == "mm"
        assert "mm" in cell.unit_label.toolTip()

        # Focusing out restores the active display unit badge with converted evaluated value.
        cell._on_focus_out()
        assert cell.unit_label.text() == "in"
        assert cell.line_edit.text() == "20.0"
        cell.deleteLater()

        # AdvancedExpressionDialog shows the target base unit on the numeric result preview.
        dlg = AdvancedExpressionDialog(api, initial_expression="= span", result_unit="mm")
        assert "254 mm" in dlg.preview_label.text()
        dlg.deleteLater()
    finally:
        um.set_active_preset("si")


def test_global_parameters_share_universal_scope_and_hyphen_aliases(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
    from tests._common import get_qapp

    get_qapp()
    proj = ProjectDocument(
        tmp_path / "unified_scope.json",
        {
            "parameters": {
                "wing-span": 2000.0,
                "half_span": "= wing_span / 2",
                "wing_mass_ratio": "= main_wing.mass / total_mass",
            },
            "components": [
                {
                    "id": "main-wing",
                    "name": "Main Wing",
                    "type": "org.setuav.core:lifting-surface",
                    "mass": 400.0,
                },
                {
                    "id": "battery",
                    "name": "Battery",
                    "type": "org.setuav.core:battery",
                    "mass": 300.0,
                },
                {
                    "id": "battery-2",
                    "name": "Aux Battery",
                    "type": "org.setuav.core:battery",
                    "mass": 300.0,
                },
                {
                    "id": "ballast",
                    "name": "Ballast",
                    "type": "org.setuav.core:point-mass",
                    "mass": 0.0,
                    "_expressions": {"mass": "= half_span / 10"},
                },
            ],
        },
    )
    api = StudioAPI()
    api._host.set_project(proj)

    # Instance battery-2 contributes 300 g just like mass_balance.py:
    # main-wing (400) + battery (300) + battery-2 (300) + ballast (100) = 1100 g.
    scope = proj.get_scope(api=api)
    assert math.isclose(scope["half_span"], 1000.0)
    assert math.isclose(proj.data["components"][3]["mass"], 100.0)
    assert math.isclose(scope["total_mass"], 1100.0)
    assert math.isclose(scope["total_mass"], proj.mass_properties.mass_kg * 1000.0, rel_tol=1e-6)
    assert math.isclose(scope["wing_mass_ratio"], 400.0 / 1100.0)
    assert api.expression_diagnostics == []

    # ParameterPropertyEditor accepts component & total_mass formulas cleanly.
    editor = ParameterPropertyEditor(api, {"key": "wing_mass_ratio"})
    editor._on_value_expression_changed("= main_wing.mass / total_mass")
    assert proj.data["parameters"]["wing_mass_ratio"] == "= main_wing.mass / total_mass"
    assert not editor._property_cell(editor.value_table, "value")._has_error  # type: ignore[union-attr]
    editor.deleteLater()

    # Parameter <-> component cycle is detected and rolled back.
    proj.data["parameters"]["loop_p"] = "= ballast.mass + 1"
    proj.data["components"][3]["_expressions"]["mass"] = "= loop_p + 1"
    before_mass = proj.data["components"][3]["mass"]
    diagnostics = recompute_project_expressions(proj, api=api)
    assert any("Circular" in d["message"] for d in diagnostics)
    assert proj.data["components"][3]["mass"] == before_mass


def test_recompute_converges_with_component_derivers_and_detects_deriver_cycles(
    tmp_path: Path,
) -> None:
    from collections.abc import Mapping

    from setuav_studio.api import ComponentTypeContribution, StudioAPI

    def _derive_pack_mass(comp: dict[str, Any], _by_id: Mapping[str, dict[str, Any]]) -> None:
        comp["mass"] = float(comp["parameters"]["cells"]) * 50.0

    proj = ProjectDocument(
        tmp_path / "deriver_converge.json",
        {
            "parameters": {"n_cells": 3.0},
            "components": [
                {
                    "id": "pack",
                    "type": "test:pack",
                    "mass": 0.0,
                    "parameters": {"cells": 3.0, "_expressions": {"cells": "= n_cells"}},
                },
                {
                    "id": "ballast",
                    "type": "test:mass",
                    "mass": 0.0,
                    "_expressions": {"mass": "= pack.mass * 0.2"},
                },
            ],
        },
    )
    api = StudioAPI()
    api.register_component_type(
        ComponentTypeContribution("test:pack", "Pack", derive=_derive_pack_mass)
    )
    api._host.set_project(proj)

    # Initial open converges: cells=3 -> derived pack.mass=150 -> ballast.mass=30.
    assert math.isclose(proj.data["components"][0]["mass"], 150.0)
    assert math.isclose(proj.data["components"][1]["mass"], 30.0)

    # Formula-driven input change settles both deriver and downstream formula in one edit.
    api.edit_project("Change n_cells", lambda: proj.data["parameters"].update({"n_cells": 6.0}))
    assert math.isclose(proj.data["components"][0]["mass"], 300.0)
    assert math.isclose(proj.data["components"][1]["mass"], 60.0)

    # Direct numeric edit (no formula on cells) also derives before downstream formula evaluates.
    def _set_direct_cells() -> None:
        params = proj.data["components"][0]["parameters"]
        params.pop("_expressions", None)
        params["cells"] = 4.0

    api.edit_project("Direct cells", _set_direct_cells)
    assert math.isclose(proj.data["components"][0]["mass"], 200.0)
    assert math.isclose(proj.data["components"][1]["mass"], 40.0)

    # Cycle passing through a deriver rolls back input and restores matching derived value.
    proj.data["components"][0]["parameters"]["_expressions"] = {"cells": "= pack.mass / 50 + 1"}
    diagnostics = api.recompute_project_expressions()
    assert any("Circular" in d["message"] for d in diagnostics)
    assert math.isclose(proj.data["components"][0]["parameters"]["cells"], 4.0)
    assert math.isclose(proj.data["components"][0]["mass"], 200.0)


def test_parameter_rename_rewrites_formulas_and_constraints_atomically(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.model.expression import rewrite_root_identifiers
    from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
    from tests._common import get_qapp

    get_qapp()

    # Tokenizer preserves attribute names after '.' and string literals.
    assert (
        rewrite_root_identifiers(
            "= wing_area + main_wing.wing_area + 'wing_area'", {"wing_area": "s_ref"}
        )
        == "= s_ref + main_wing.wing_area + 'wing_area'"
    )

    proj = ProjectDocument(
        tmp_path / "rename_refs.json",
        {
            "parameters": {
                "wing_area": 32.0,
                "double_area": "= wing_area * 2",
            },
            "components": [
                {
                    "id": "main-wing",
                    "type": "org.setuav.core:lifting-surface",
                    "mass": 0.0,
                    "_expressions": {"mass": "= wing_area * 10"},
                }
            ],
            "records": [
                {
                    "id": "c1",
                    "type": "org.setuav.core:constraint",
                    "name": "Min Area",
                    "parameters": {"expression": "wing_area >= 20", "enabled": True},
                }
            ],
        },
    )
    api = StudioAPI()
    api._host.set_project(proj)

    editor = ParameterPropertyEditor(api, {"key": "wing_area"})
    name_item = editor.general_table.item(0, 1)
    assert name_item is not None
    name_item.setText("s_ref")

    assert "s_ref" in proj.data["parameters"]
    assert "wing_area" not in proj.data["parameters"]
    assert proj.data["parameters"]["double_area"] == "= s_ref * 2"
    assert proj.data["components"][0]["_expressions"]["mass"] == "= s_ref * 10"
    assert proj.data["records"][0]["parameters"]["expression"] == "s_ref >= 20"
    assert api.expression_diagnostics == []
    assert math.isclose(proj.data["components"][0]["mass"], 320.0)

    # Single Undo restores both the parameter key and every formula/constraint reference.
    api.undo()
    assert "wing_area" in proj.data["parameters"]
    assert proj.data["parameters"]["double_area"] == "= wing_area * 2"
    assert proj.data["components"][0]["_expressions"]["mass"] == "= wing_area * 10"
    assert proj.data["records"][0]["parameters"]["expression"] == "wing_area >= 20"
    assert api.expression_diagnostics == []
    editor.deleteLater()


def test_component_formulas_store_stable_id_and_display_live_name(tmp_path: Path) -> None:
    from setuav_studio.api import StudioAPI
    from setuav_studio.model.symbol import build_component_symbol_map, slugify_identifier
    from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog
    from setuav_studio.ui.editor.constraint import (
        ConstraintExpressionCell,
        ConstraintPropertyEditor,
    )
    from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input
    from setuav_studio.ui.widget.table import ExpressionPropertyCell
    from tests._common import get_qapp

    get_qapp()

    # Deterministic identifier slugification (Turkish chars, leading digits, keywords).
    assert slugify_identifier("Ana Kanat (Ön)") == "ana_kanat_on"
    assert slugify_identifier("2. Gövde") == "c_2_govde"
    assert slugify_identifier("for") == "c_for"

    proj = ProjectDocument(
        tmp_path / "component_symbols.json",
        {
            "parameters": {"k": 2.0},
            "components": [
                {
                    "id": "lifting-surface-2",
                    "name": "V-Tail",
                    "type": "org.setuav.core:lifting-surface",
                    "mass": 150.0,
                },
                {
                    "id": "comp-dup-1",
                    "name": "Aileron",
                    "type": "org.setuav.core:point-mass",
                    "mass": 20.0,
                },
                {
                    "id": "comp-dup-2",
                    "name": "Aileron",
                    "type": "org.setuav.core:point-mass",
                    "mass": 25.0,
                },
                {
                    "id": "comp-pi",
                    "name": "pi",
                    "type": "org.setuav.core:point-mass",
                    "mass": 10.0,
                },
                {
                    "id": "ballast",
                    "name": "Ballast",
                    "type": "org.setuav.core:point-mass",
                    "mass": 0.0,
                },
            ],
            "records": [
                {
                    "id": "c1",
                    "type": "org.setuav.core:constraint",
                    "name": "Tail Mass",
                    "parameters": {"expression": "lifting_surface_2.mass > 100", "enabled": True},
                }
            ],
        },
    )
    api = StudioAPI()
    api._host.set_project(proj)

    smap = build_component_symbol_map(proj.data)
    assert smap.id_to_symbol["lifting_surface_2"] == "v_tail"
    assert smap.id_to_symbol["comp_dup_1"] == "aileron"
    assert smap.id_to_symbol["comp_dup_2"] == "aileron_2"
    assert smap.id_to_symbol["comp_pi"] == "pi_2"

    # The cell takes and gives formulas as the editors show them, with 'v_tail'.
    emitted: list[str] = []
    cell = ExpressionPropertyCell(
        initial_value=0.0,
        on_changed=lambda s: emitted.append(s),
        api=api,
        quantity="mass",
    )
    cell._on_focus_in()
    cell.line_edit.setText("= v_tail.mass * 2")
    cell._on_focus_out()
    assert emitted == ["= v_tail.mass * 2"]
    assert cell.stored_expression() == "= v_tail.mass * 2"
    assert math.isclose(cell.value(), 300.0)
    assert "v_tail.mass * 2" in cell.line_edit.toolTip()

    # A formula typed with display names evaluates; it is handed on as typed.
    assert evaluate_table_cell_input("= v_tail.mass * 2", api) == (300.0, "= v_tail.mass * 2")

    # Renaming 'V-Tail' -> 'Arka Kanat' never breaks the stored formula and updates UI live.
    api.edit_project(
        "Rename tail",
        lambda: proj.data["components"][0].update({"name": "Arka Kanat"}),
    )
    assert cell.stored_expression() == "= arka_kanat.mass * 2"
    assert math.isclose(cell.value(), 300.0)
    assert "arka_kanat.mass * 2" in cell.line_edit.toolTip()

    cell._on_focus_in()
    assert cell.line_edit.text() == "= arka_kanat.mass * 2"
    completion_names = {ins for ins, _ in cell.line_edit._build_completion_items()}
    assert "arka_kanat" in completion_names
    assert "arka_kanat.mass" in completion_names
    cell._on_focus_out()
    cell.deleteLater()

    # AdvancedExpressionDialog takes and gives the formula as shown, and previews it.
    dlg = AdvancedExpressionDialog(api, initial_expression="= arka_kanat.mass * 2")
    assert dlg.expr_edit.text() == "= arka_kanat.mass * 2"
    assert "300" in dlg.preview_label.text()
    assert dlg.get_expression() == "= arka_kanat.mass * 2"
    dlg.deleteLater()

    # A constraint's rule reads with the live name and is kept with the canonical ID.
    record = proj.get_record("c1")
    assert record is not None
    assert api.get_field(record, "expression") == "arka_kanat.mass > 100"
    const_editor = ConstraintPropertyEditor(api, {"id": "c1"})
    expr_cell = const_editor.rule_table.cellWidget(0, 1)
    assert isinstance(expr_cell, ConstraintExpressionCell)
    assert expr_cell.line_edit.text() == "arka_kanat.mass > 100"
    expr_cell.line_edit.setText("arka_kanat.mass > 120")
    expr_cell.line_edit.editingFinished.emit()
    assert record["parameters"]["expression"] == "lifting_surface_2.mass > 120"
    const_editor.deleteLater()

    # Scope never exposes invalid component type strings as child aliases.
    scope = proj.get_scope(api=api)
    assert not any(":" in k for k in scope)


def test_component_symbol_map_avoids_other_components_canonical_ids() -> None:
    from setuav_studio.model.scope import build_universal_scope
    from setuav_studio.model.symbol import build_component_symbol_map

    project_data = {
        "parameters": {},
        "components": [
            {"id": "wing", "name": "Main Wing", "type": "x", "mass": 100.0},
            {"id": "comp-2", "name": "Wing", "type": "x", "mass": 200.0},
            {"id": "tail", "name": "Tail", "type": "x", "mass": 50.0},
        ],
    }
    smap = build_component_symbol_map(project_data)
    scope = build_universal_scope(project_data)

    # Own ID matching own name keeps the clean name.
    assert smap.id_to_symbol["tail"] == "tail"
    # Second component's display symbol must not steal the first component's canonical ID.
    assert smap.id_to_symbol["wing"] == "main_wing"
    assert smap.id_to_symbol["comp_2"] == "wing_2"
    assert scope[smap.id_to_symbol["comp_2"]].mass == 200.0
    assert scope["wing"].mass == 100.0


def test_find_symbol_usages_avoids_false_positives_and_checks_constraints() -> None:
    from setuav_studio.model.expression import find_symbol_usages_in_project

    project_data = {
        "parameters": {
            "span": 1000.0,
            "wing": 1.0,
            "wing_area": 25.0,
            "derived_from_area": "= wing_area * 2",
        },
        "components": [
            {
                "id": "main-wing",
                "name": "Main Wing",
                "parameters": {
                    "span": 1200.0,
                    "ref_chord": 0.0,
                    "_expressions": {"ref_chord": "= main_wing.span / 5"},
                },
            },
            {
                "id": "tail",
                "name": "Tail",
                "parameters": {
                    "area": 0.0,
                    "_expressions": {"area": "= main_wing.area * 0.2"},
                },
            },
        ],
        "records": [
            {
                "id": "c-span",
                "type": "org.setuav.core:constraint",
                "name": "Max Span",
                "parameters": {"expression": "span <= 2000"},
            },
            {
                "id": "c-shadow",
                "type": "org.setuav.core:constraint",
                "name": "Local Shadow",
                "parameters": {
                    "expression": "wing > 0",
                    "variables": {"wing": "components[0].parameters.span"},
                },
            },
        ],
    }

    # Deleting parameter 'span' must report the constraint using root 'span',
    # NOT '= main_wing.span' where '.span' is a component attribute.
    span_usages = find_symbol_usages_in_project(project_data, "span")
    assert len(span_usages) == 1
    assert span_usages[0][1] == "span <= 2000"

    # Deleting parameter 'wing' must NOT match '= wing_area * 2' (separate parameter)
    # and must NOT match constraint 'c-shadow' where 'wing' is a local variable.
    assert find_symbol_usages_in_project(project_data, "wing") == []

    # Deleting component 'main-wing' must match the formulas that read it.
    wing_comp_usages = find_symbol_usages_in_project(project_data, "main-wing")
    assert {expr for _, expr in wing_comp_usages} == {
        "= main_wing.span / 5",
        "= main_wing.area * 0.2",
    }


def test_subpart_symbols_and_indexed_paths_in_fx_metadata(tmp_path: Path) -> None:
    """Root Fairing and Winglet expose valid fx expressions, clean child aliases, and dotted indexed paths."""
    from plugins.geometry import AirframeDesignPlugin
    from setuav_studio.api import StudioAPI

    api = StudioAPI()
    plugin = AirframeDesignPlugin()
    plugin.activate(api)
    try:
        proj = create_project(tmp_path / "subparts_fx.suav")
        proj.data["components"] = []
        api._host.set_project(proj)
        ctrl = AirframeCreationController(api)
        ctrl.add_fuselage()
        ctrl.add_lifting_surface()
        wing = next(
            c for c in proj.data["components"] if c["type"] == "org.setuav.core:lifting-surface"
        )
        wing["transform"]["position"]["y"] = 100.0
        wing_id = str(wing["id"])
        ctrl.add_root_fairing(wing_id)
        ctrl.add_tip_cap(wing_id)
        from plugins.geometry.engine.lifting_surface_tips import new_tip_cap_geometry

        tip_cap = next(c for c in proj.data["components"] if c["type"] == "org.setuav.core:tip-cap")
        tip_cap["parameters"]["geometry"] = new_tip_cap_geometry("winglet")

        meta = get_available_symbols_metadata(proj.data, api=api)
        by_id = {c["id"]: c for c in meta["components"]}
        wing_cid = wing_id.replace("-", "_")
        wing_sym = by_id[wing_cid]["symbol"]

        # The cells of a wing's sections are listed as formulas write them.
        wing_exprs = {p["expression"] for p in by_id[wing_cid]["properties"]}
        assert f"{wing_sym}.sections[0].tip_chord" in wing_exprs
        assert f"{wing_sym}.profiles[0].chord" in wing_exprs

        # Root Fairing & Winglet expose real geometry properties without bogus zero mass/transform fields.
        rf_meta = next(c for c in meta["components"] if c["type"] == "org.setuav.core:root-fairing")
        rf_keys = {p["key"] for p in rf_meta["properties"]}
        assert "le_extension" in rf_keys
        assert "te_extension" in rf_keys
        assert "mass" not in rf_keys
        assert "position_x" not in rf_keys
        assert "root_extension" in rf_meta["child_aliases"]
        assert "extension" not in rf_meta["child_aliases"]

        wl_meta = next(c for c in meta["components"] if c["type"] == "org.setuav.core:tip-cap")
        wl_keys = {p["key"] for p in wl_meta["properties"]}
        assert "winglet_height" in wl_keys
        assert "projected_span" in wl_keys
        assert "mass" not in wl_keys
        assert "tip_cap" in wl_meta["child_aliases"]

        # Formulas referencing root_extension and tip_cap evaluate cleanly in project scope!
        evaluator = ExpressionEvaluator()
        scope = meta["context"]
        expected_chord = float(wing["parameters"]["geometry"]["profiles"][0]["chord"])
        assert math.isclose(
            evaluator.evaluate(
                f"= root_extension.le_extension * {wing_sym}.profiles[0].chord", scope
            ),
            0.30 * expected_chord,
        )
        assert math.isclose(
            evaluator.evaluate(
                f"= {wing_sym}.root_extension.le_extension + tip_cap.tip_chord_scale", scope
            ),
            0.30 + 0.45,
        )
    finally:
        plugin.deactivate(api)


def test_plugin_extension_aliases_and_project_deriver_feed_formulas(tmp_path: Path) -> None:
    """Plugin extensions expose short namespace aliases on components/project and run via project derivers."""
    from setuav_studio.api import StudioAPI

    proj = ProjectDocument(
        tmp_path / "plugin_ext_formula.json",
        {
            "parameters": {"density_scale": 1.0},
            "extensions": {
                "com.example.print3d": {
                    "slicer": {"infill_percent": 4.0},
                    "summary": {"structural_mass": 0.0},
                }
            },
            "components": [
                {
                    "id": "main-wing",
                    "name": "Main Wing",
                    "type": "org.setuav.core:lifting-surface",
                    "mass": 100.0,
                    "_expressions": {"mass": "= main_wing.print3d.total_mass"},
                    "extensions": {
                        "com.example.print3d": {
                            "printed_mass": 0.0,
                            "carbon_mass": 20.0,
                            "total_mass": 0.0,
                        }
                    },
                },
                {
                    "id": "ballast",
                    "name": "Ballast",
                    "type": "org.setuav.core:point-mass",
                    "mass": 0.0,
                    "_expressions": {"mass": "= print3d.summary.structural_mass * 0.1"},
                },
            ],
        },
    )

    def fake_print3d_deriver(doc: ProjectDocument) -> None:
        scale = float(doc.data.get("parameters", {}).get("density_scale", 1.0))
        infill = float(
            doc.data["extensions"]["com.example.print3d"]["slicer"].get("infill_percent", 4.0)
        )
        wing_ext = doc.data["components"][0]["extensions"]["com.example.print3d"]
        printed = round(100.0 * scale + infill * 5.0, 2)
        carbon = float(wing_ext["carbon_mass"])
        wing_ext["printed_mass"] = printed
        wing_ext["total_mass"] = round(printed + carbon, 2)
        doc.data["extensions"]["com.example.print3d"]["summary"]["structural_mass"] = wing_ext[
            "total_mass"
        ]

    api = StudioAPI()
    api.register_project_deriver("com.example.print3d.mass", fake_print3d_deriver)
    try:
        api._host.set_project(proj)
        assert api.expression_diagnostics == []
        # 100*1 + 4*5 = 120 printed + 20 carbon = 140 total; ballast = 14.
        assert math.isclose(proj.data["components"][0]["mass"], 140.0)
        assert math.isclose(proj.data["components"][1]["mass"], 14.0)

        # Updating extension setting re-runs the project deriver and updates linked formulas.
        api.edit_project_extension(
            "com.example.print3d",
            "Change infill",
            lambda ext: ext["slicer"].__setitem__("infill_percent", 10.0),
        )
        assert math.isclose(proj.data["components"][0]["mass"], 170.0)
        assert math.isclose(proj.data["components"][1]["mass"], 17.0)

        # Undo restores both extension setting and derived linked masses.
        api.undo()
        assert math.isclose(proj.data["components"][0]["mass"], 140.0)
        assert math.isclose(proj.data["components"][1]["mass"], 14.0)

        # Formula Assistant metadata exposes component and project extension properties.
        meta = get_available_symbols_metadata(proj.data, api=api)
        by_id = {c["id"]: c for c in meta["components"]}
        wing_exprs = {p["expression"]: p["value"] for p in by_id["main_wing"]["properties"]}
        assert wing_exprs["main_wing.print3d.total_mass"] == 140.0
        assert wing_exprs["main_wing.print3d.printed_mass"] == 120.0
        assert wing_exprs["main_wing.print3d.carbon_mass"] == 20.0
        ext_exprs = {p["expression"]: p["value"] for p in by_id["print3d"]["properties"]}
        assert ext_exprs["print3d.summary.structural_mass"] == 140.0
    finally:
        api._remove_project_deriver("com.example.print3d.mass")
