"""The values formulas read from airframe components match what the editors show."""

from __future__ import annotations

import unittest
from typing import ClassVar

import shiboken6

from plugins.geometry.engine.lifting_surface_layout import layout_planform
from plugins.geometry.plugin import AirframeDesignPlugin
from setuav_studio.api import StudioAPI
from setuav_studio.model import ExpressionEvaluator
from setuav_studio.project import open_project
from setuav_studio.utilities.transform import get_local_transform
from tests._common import TEST_PROJECT_PATH, get_qapp, studio_api_with_ui


class AirframeFormulaScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = StudioAPI()
        plugin = AirframeDesignPlugin()
        plugin.activate(self.api)
        self.addCleanup(plugin.deactivate, self.api)
        self.project = open_project(TEST_PROJECT_PATH)
        self.api._host.set_project(self.project)
        self.scope = self.project.get_scope(api=self.api)

    def test_lifting_surface_values_match_the_planform_table(self) -> None:
        wing = self.project.get_component("main-wing")
        assert wing is not None
        geometry = wing["parameters"]["geometry"]
        (_x, y_offset, _z), _rotation = get_local_transform(wing)
        symmetric = wing["mirror"] == "XZ"
        table = layout_planform(geometry, symmetric=symmetric, y_offset=y_offset)

        model = self.scope["main_wing"]
        self.assertAlmostEqual(model.area, table["area"])  # dm²
        self.assertAlmostEqual(model.ave_chord, table["ave_chord"])
        self.assertAlmostEqual(model.mac, table["mac"])
        self.assertAlmostEqual(model.area, 32.0)

    def test_fuselage_section_size_comes_from_its_outline(self) -> None:
        fuselage = self.project.get_component("fuselage")
        assert fuselage is not None
        sections = fuselage["parameters"]["geometry"]["segments"][0]["sections"]
        sections[0]["profile"] = {"type": "circle", "diameter": 30.0}

        scope = self.project.get_scope(api=self.api)
        self.assertAlmostEqual(scope["fuselage_section_0_width"], 30.0, places=6)
        self.assertAlmostEqual(scope["fuselage_section_0_height"], 30.0, places=6)
        self.assertAlmostEqual(scope["fuselage_section_1_width"], 40.0, places=6)

    def test_control_surface_area_ratio_is_its_share_of_one_side(self) -> None:
        from plugins.geometry.engine.control_surface_geometry import (
            compute_control_surface_metrics,
        )

        wing = self.project.get_component("main-wing")
        aileron = self.project.get_component("aileron")
        assert wing is not None and aileron is not None
        metrics = compute_control_surface_metrics(
            dict(aileron["parameters"]["geometry"]), wing["parameters"]["geometry"]["profiles"]
        )
        model = self.scope["aileron"]
        self.assertGreater(model.area_ratio, 0.0)
        self.assertAlmostEqual(model.area_ratio, metrics["area_ratio"])
        self.assertAlmostEqual(model.area, metrics["area_dm2"])

    def test_every_field_reads_the_same_in_a_formula(self) -> None:
        for component in self.project.data["components"]:
            model = self.project.get_scope(api=self.api)[component["id"].replace("-", "_")]
            for listed in self.api.fields(component):
                for field in listed.with_cells(component):
                    value = self.api.get_field(component, field.key)
                    if not field.takes_formula or value is None:
                        continue
                    with self.subTest(component=component["id"], field=field.key):
                        read = ExpressionEvaluator().evaluate(f"c.{field.key}", {"c": model})
                        self.assertAlmostEqual(read, value, places=9)

    def test_formula_assistant_lists_the_fields_of_a_wing_section(self) -> None:
        from setuav_studio.model.symbol import get_available_symbols_metadata

        listed = get_available_symbols_metadata(self.project, self.api)["components"]
        wing = next(c for c in listed if c["symbol"] == "main_wing")
        keys = [prop["key"] for prop in wing["properties"]]
        self.assertIn("sections[0].root_chord", keys)
        self.assertEqual(len(keys), len(set(keys)))

    def test_constraint_status_reads_measured_geometry(self) -> None:
        from setuav_studio.ui.editor.constraint import ConstraintPropertyEditor

        constraint = {
            "id": "c_span",
            "type": "org.setuav.core:constraint",
            "name": "Span",
            "parameters": {
                "expression": "main_wing.span > 0",
                "severity": "warning",
                "enabled": True,
            },
        }
        self.project.data["records"] = [constraint]
        editor = ConstraintPropertyEditor(self.api, constraint)
        self.addCleanup(editor.deleteLater)
        self.assertEqual(editor._property_value(editor.rule_table, "status"), "Passed")

    def test_formulas_on_measured_geometry_evaluate_when_the_project_opens(self) -> None:
        from setuav_studio.project.evaluator import recompute_project_expressions

        point_mass = self.project.get_component("avionics-point-mass")
        assert point_mass is not None
        position = point_mass.setdefault("transform", {}).setdefault("position", {})
        position.setdefault("_expressions", {})["x"] = "=main_wing.span / 10"
        # Opening a project evaluates its formulas before any plugin model exists.
        recompute_project_expressions(self.project)
        self.assertNotEqual(self.project.expression_diagnostics, [])

        self.api._host.set_project(self.project)
        self.assertEqual(self.api.expression_diagnostics, [])
        self.assertAlmostEqual(position["x"], self.scope["main_wing"].span / 10, places=6)

    def test_a_wing_whose_geometry_cannot_be_read_leaves_the_other_formulas(self) -> None:
        wing = self.project.get_component("main-wing")
        point_mass = self.project.get_component("avionics-point-mass")
        assert wing is not None and point_mass is not None
        position = point_mass.setdefault("transform", {}).setdefault("position", {})
        position.setdefault("_expressions", {})["x"] = "=fuselage.length / 10"
        wing["parameters"]["geometry"] = "naca2412"

        self.api.notify_project_content_changed()

        reason = "Planform Drivers cannot be read: geometry holds 'naca2412'"
        self.assertAlmostEqual(position["x"], self.scope["fuselage"].length / 10, places=6)
        self.assertIn(
            {
                "component_id": "main-wing",
                "path": "",
                "expression": "",
                "message": f"Its values cannot be read: {reason}",
            },
            self.api.expression_diagnostics,
        )
        self.assertEqual(self.api.unreadable(wing), reason)
        self.assertNotIn("main_wing", self.project.get_scope(api=self.api))
        derive = [p for p in self.api.plugin_problems() if p.id == "derive.main-wing"]
        self.assertEqual([p.message for p in derive], [f"Its values cannot be read: {reason}"])
        # Its fields cannot set it right: setting one is refused, saying why.
        with self.assertRaisesRegex(ValueError, "Sweep Angle cannot be read: geometry holds"):
            self.api.set_field(wing, "sweep", 5.0)
        self.assertEqual(wing["parameters"]["geometry"], "naca2412")


class EditorFormulaTests(unittest.TestCase):
    """Numeric cells that accept a formula store it, and the recompute follows it."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = studio_api_with_ui()
        plugin = AirframeDesignPlugin()
        plugin.activate(self.api)
        self.addCleanup(plugin.deactivate, self.api)
        self.project = open_project(TEST_PROJECT_PATH)
        self.project.data["parameters"]["k"] = {"value": 2.0, "unit": "1"}
        self.api._host.set_project(self.project)

    def _component(self, component_id: str) -> dict:
        component = self.project.get_component(component_id)
        assert component is not None
        return component

    def _set_k(self, value: float) -> None:
        parameters = self.project.data["parameters"]
        self.api.edit_project("Set k", lambda: parameters["k"].update(value=value))

    def test_airfoil_shaping_keeps_its_formula(self) -> None:
        from plugins.geometry.ui.editors.lifting_surface import LiftingSurfaceEditor

        wing = self._component("main-wing")
        editor = LiftingSurfaceEditor(self.api, wing)
        self.addCleanup(shiboken6.delete, editor)
        cell = editor._property_cell(editor.airfoil_shaping_table, "thickness_scale")
        assert cell is not None
        cell.line_edit.setText("=k/2")
        cell._commit_line_edit(force=True)
        self._set_k(3.0)
        self.assertAlmostEqual(
            wing["parameters"]["geometry"]["airfoil_shaping"]["thickness_scale"], 1.5
        )

    def test_polygon_width_keeps_its_formula_and_its_vertices_follow(self) -> None:
        from plugins.geometry.engine.polygon_profile import new_polygon_profile
        from plugins.geometry.ui.editors.fuselage.editor import FuselageEditor
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        fuselage = self._component("fuselage")
        section = fuselage["parameters"]["geometry"]["segments"][0]["sections"][0]
        section["profile"] = new_polygon_profile()
        editor = FuselageEditor(self.api, fuselage)
        self.addCleanup(shiboken6.delete, editor)
        cell = editor._property_cell(editor.section_properties_table, "width")
        assert isinstance(cell, ExpressionPropertyCell)
        cell.line_edit.setText("=k*10")
        cell._commit_line_edit(force=True)
        self._set_k(4.0)
        profile = fuselage["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"]
        self.assertAlmostEqual(profile["width"], 40.0)
        self.assertAlmostEqual(max(v["y"] for v in profile["vertices"]), 20.0)

    def test_inline_completion_offers_measured_values(self) -> None:
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        cell = ExpressionPropertyCell(api=self.api)
        self.addCleanup(cell.deleteLater)
        names = {insert for insert, _label in cell.line_edit._build_completion_items()}
        self.assertIn("main_wing.span", names)
        self.assertIn("main_wing.area", names)
        self.assertIn("k", names)

    def test_a_component_whose_values_cannot_be_read_gets_no_editor_but_why(self) -> None:
        from PySide6.QtWidgets import QLabel

        fuselage = self._component("fuselage")
        fuselage["parameters"]["geometry"] = "text"

        editor = self.api.ui.create_component_editor(fuselage)
        assert isinstance(editor, QLabel)
        self.addCleanup(editor.deleteLater)
        self.assertIn("Segments cannot be read: geometry holds 'text'", editor.text())

    def test_envelope_rejects_a_formula(self) -> None:
        from setuav_studio.ui.editor.envelope import EnvelopeEditor

        point_mass = self._component("avionics-point-mass")
        editor = EnvelopeEditor(self.api, point_mass)
        self.addCleanup(editor.deleteLater)
        before = dict(point_mass.get("envelope") or {})
        cell = editor.dimension_spins["x"]
        editor._on_vector_changed(cell, "=k*10")
        self.assertEqual(dict(point_mass.get("envelope") or {}), before)


class ControlSurfaceSizingTests(unittest.TestCase):
    """Control surface area follows the hinge line the 3D model cuts."""

    PROFILES: ClassVar[list[dict]] = [
        {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 300.0},
        {"position": {"x": 0.0, "y": 1000.0, "z": 0.0}, "chord": 100.0},
    ]

    def test_full_span_quarter_chord_flap_is_a_quarter_of_the_panel(self) -> None:
        from plugins.geometry.engine.control_surface_geometry import (
            compute_control_surface_metrics,
        )

        rectangle = [
            {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 200.0},
            {"position": {"x": 0.0, "y": 1000.0, "z": 0.0}, "chord": 200.0},
        ]
        geometry = {
            "sizing_mode": "ratio",
            "eta_start": 0.0,
            "eta_end": 1.0,
            "chord_fraction": 0.25,
        }
        self.assertAlmostEqual(
            compute_control_surface_metrics(geometry, rectangle)["area_ratio"], 25.0
        )

    def test_unswept_hinge_keeps_the_control_chord_at_span_start(self) -> None:
        from plugins.geometry.engine.control_surface_geometry import control_area_mm2

        # Hinge 60 mm ahead of the trailing edge at span start, parallel to the span axis:
        # the control chord falls from 60 mm to 20 mm over 200 mm of taper.
        geometry = {
            "sizing_mode": "dimension",
            "span_start": 0.0,
            "span_end": 200.0,
            "chord": 60.0,
            "hinge_sweep": 0.0,
        }
        self.assertAlmostEqual(control_area_mm2(geometry, self.PROFILES), 8000.0, places=3)


if __name__ == "__main__":
    unittest.main()
