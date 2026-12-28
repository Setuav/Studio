"""Unit and integration tests for lifting surface planform, sections, tips, and editor."""

from __future__ import annotations

import math
import unittest
from copy import deepcopy
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QComboBox

from plugins.geometry.engine.data import LoftGeometry, Section
from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
from plugins.geometry.engine.lifting_surface_driver_solver import PLANFORM_PARAM_KEYS
from plugins.geometry.engine.lifting_surface_geometry import (
    build_lifting_surface_geometry,
)
from plugins.geometry.engine.lifting_surface_layout import SECTION_PARAM_KEYS
from plugins.geometry.engine.lifting_surface_tips import (
    TIP_CAP_DEFAULTS,
    WINGLET_DEFAULTS,
    WingletParameters,
    build_winglet_loft,
    build_winglet_tip_cap_loft,
    compute_winglet_projected_dimensions,
    tip_airfoil,
    winglet_parameters,
    winglet_sweep_angles,
)
from plugins.geometry.engine.scene import build_project_geometry
from plugins.geometry.engine.scene_objects import _collect_primitives
from setuav_studio.model.expression import get_expression
from setuav_studio.project import ProjectDocument, open_project
from setuav_studio.testing import activate
from setuav_studio.ui.viewport.mesh import (
    WIRE_FEATURE,
    WIRE_FULL,
    build_primitive_solid_vertices,
    build_primitive_wire_vertices,
)
from setuav_studio.ui.widget.table import ExpressionPropertyCell
from tests._common import TEST_PROJECT_PATH, cell_widget, get_qapp, studio_api_with_ui


def _tip_cap(wing_id: str, geometry: dict[str, Any], cap_id: str = "tip-cap") -> dict[str, Any]:
    """A tip cap component on ``wing_id`` with the given shape and parameters."""
    return {
        "id": cap_id,
        "name": "Tip Cap",
        "type": "org.setuav.core:tip-cap",
        "attach_to": wing_id,
        "parameters": {"geometry": {"anchor": "wing_tip", **geometry}},
    }


def _scene_solid(lofts: Any) -> list[float]:
    """Solid mesh of ``lofts`` as the geometry plugin hands them to the viewport."""
    vertices: list[float] = []
    for primitives in _collect_primitives(lofts)[0].values():
        vertices += build_primitive_solid_vertices(primitives)
    return vertices


def _scene_wire(lofts: Any, wire_mode: str) -> list[float]:
    """Wireframe of ``lofts`` as the geometry plugin hands them to the viewport."""
    vertices: list[float] = []
    for object_id, primitives in _collect_primitives(lofts)[0].items():
        vertices += build_primitive_wire_vertices(
            primitives, wire_mode=wire_mode, object_id=object_id
        )
    return vertices


class LiftingSurfaceGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_naca_wing_profiles_build_matching_loops(self) -> None:
        component = {
            "id": "wing-left",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0, "y": 0}, "chord": 250, "airfoil": "4412"},
                        {
                            "position": {"x": 40, "y": -700},
                            "chord": 130,
                            "airfoil": "0012",
                        },
                    ]
                }
            },
        }
        lofts = build_lifting_surface_geometry(component)
        self.assertEqual(len(lofts), 1)
        self.assertEqual(len(lofts[0].sections[0].points), 64)
        self.assertEqual(len(lofts[0].sections[0].points), len(lofts[0].sections[1].points))

    def test_bilateral_mirror_reflects_wing_geometry(self) -> None:
        project = ProjectDocument(
            Path("project.suav"),
            {
                "components": [
                    {
                        "kind": "component",
                        "id": "wing-left",
                        "type": "org.setuav.core:lifting-surface",
                        "transform": {"position": {"x": 10}},
                        "mirror": "XZ",
                        "parameters": {"geometry": {}},
                    },
                ]
            },
        )

        def provider(_component, _controls):
            return (
                LoftGeometry(
                    "wing-left",
                    (
                        Section(((0, -1, 0), (0, -2, 0), (0, -1, 1))),
                        Section(((1, -1, 0), (1, -2, 0), (1, -1, 1))),
                    ),
                    station_spacing=0.0,
                ),
            )

        data = build_project_geometry(project, {"org.setuav.core:lifting-surface": provider})
        left = next(loft for loft in data.lofts if loft.component_id == "wing-left")
        right = next(loft for loft in data.lofts if loft.component_id == "wing-left:mirror")
        self.assertEqual(left.sections[0].points[0], (10.0, -1.0, 0.0))
        self.assertEqual(right.sections[0].points[0], (10.0, 1.0, 0.0))

    def _fixture_wing_editor(self) -> tuple[Any, Any, dict[str, Any]]:
        """The editor of the fixture's main wing, with the geometry plugin deriving it."""
        from plugins.geometry.plugin import AirframeDesignPlugin
        from plugins.geometry.ui.editors.lifting_surface import LiftingSurfaceEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        doc = open_project(TEST_PROJECT_PATH)
        api._host.set_project(doc)
        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(plugin.deactivate, api)
        wing = next(c for c in doc.data["components"] if c.get("id") == "main-wing")
        editor = LiftingSurfaceEditor(api, wing)
        self.addCleanup(editor.deleteLater)
        return api, editor, wing

    @staticmethod
    def _type_into(cell: ExpressionPropertyCell, text: str) -> None:
        cell.line_edit.setText(text)
        cell._commit_line_edit(force=True)

    @staticmethod
    def _section_cell(editor: Any, key: str) -> ExpressionPropertyCell:
        """The selected section's planform value cell for ``key``."""
        return cell_widget(
            editor.section_planform_table, SECTION_PARAM_KEYS.index(key), 1, ExpressionPropertyCell
        )

    def test_a_wing_formula_follows_its_input_and_one_refused_leaves_the_wing(self) -> None:
        api, _editor, wing = self._fixture_wing_editor()
        project = api.project
        assert project is not None
        geometry = wing["parameters"]["geometry"]
        project.data["parameters"] = {"b": 1200.0}
        api.set_field(wing, "span", formula="= b")

        api.edit_project("Widen", lambda: project.data["parameters"].update(b=1400.0))
        self.assertAlmostEqual(api.get_field(wing, "span"), 1400.0)
        api.undo()
        self.assertAlmostEqual(api.get_field(wing, "span"), 1200.0)

        # A section span with a formula of its own holds: the wing span that would
        # change it is refused, and the whole wing is left as it was.
        span = geometry["sections"][0]["span"]
        api.set_field(wing, "sections[0].span", formula=f"= {span}")
        sections = deepcopy(geometry["sections"])
        api.edit_project("Widen", lambda: project.data["parameters"].update(b=1600.0))

        self.assertEqual(geometry["sections"], sections)
        self.assertAlmostEqual(api.get_field(wing, "span"), 1200.0)
        self.assertIn(
            "would change the section 1 span formula",
            " ".join(d["message"] for d in api.expression_diagnostics),
        )

    def test_a_formula_follows_its_section_when_an_inner_one_is_split(self) -> None:
        from setuav_studio.operations import Session

        api, _editor, wing = self._fixture_wing_editor()
        api.add_row(wing, "sections")
        chord = api.get_field(wing, "sections[1].tip_chord")
        api.set_parameter("tip", formula="main_wing.sections[1].tip_chord")

        Session(api).run("lifting_surface.split_section", component="#main-wing", index=0)

        (tip,) = (p for p in api.parameters() if p["name"] == "tip")
        self.assertEqual(tip["formula"], "=main_wing.sections[2].tip_chord")
        self.assertAlmostEqual(tip["value"], chord)
        api.undo()
        self.assertEqual(api.parameters()[-1]["formula"], "=main_wing.sections[1].tip_chord")

    def test_wing_fields_set_its_drivers_and_measure_the_rest(self) -> None:
        from setuav_studio.operations import OperationError, Session

        api, editor, wing = self._fixture_wing_editor()
        geometry = wing["parameters"]["geometry"]
        self.assertEqual(
            api.get_field(wing, "planform_drivers"), ["span", "root_chord", "tip_chord"]
        )

        api.set_field(wing, "span", 1200.0)
        self.assertAlmostEqual(api.get_field(wing, "span"), 1200.0)
        with self.assertRaisesRegex(ValueError, "not set directly"):
            api.set_field(wing, "area", 30.0)
        with self.assertRaisesRegex(ValueError, "Unknown airfoil"):
            api.set_field(wing, "sections[0].tip_airfoil", "nonsense")
        api.set_field(wing, "sections[0].tip_airfoil", "2412")
        self.assertEqual(geometry["sections"][0]["tip"]["airfoil"], "2412")

        # A section's value formula is kept where its value is.
        api.set_field(wing, "sections[0].span", formula="=500")
        self.assertEqual(get_expression(geometry["sections"][0], "span"), "=500")
        self.assertAlmostEqual(api.get_field(wing, "sections[0].span"), 500.0)

        # Splitting a section with a formula is refused, and changes nothing.
        session = Session(api)
        before = deepcopy(geometry)
        with self.assertRaisesRegex(OperationError, "formula"):
            session.run("lifting_surface.split_section", component="#main-wing", index=0)
        self.assertEqual(geometry, before)
        api.set_field(wing, "sections[0].span", 500.0)

        self.assertEqual(
            session.run("row.add", table="#main-wing.sections"),
            {"table": "main_wing.sections", "index": 1},
        )
        self.assertEqual(editor.sections_table.rowCount(), 3)
        self.assertEqual(editor._section_index, -1)
        session.run("lifting_surface.split_section", component="#main-wing", index=1)
        self.assertEqual(len(geometry["sections"]), 3)
        self.assertAlmostEqual(
            api.get_field(wing, "sections[2].root_chord"), geometry["sections"][1]["tip"]["chord"]
        )
        with self.assertRaisesRegex(OperationError, "no section 3"):
            session.run("lifting_surface.split_section", component="#main-wing", index=3)
        session.run("row.remove", table="#main-wing.sections", index=2)
        api.undo()
        self.assertEqual(len(geometry["sections"]), 3)

        # An airfoil is loaded from a coordinates file.
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            dat = Path(tmp) / "foil.dat"
            dat.write_text("Foil\n1.0 0.0\n0.5 0.05\n0.0 0.0\n0.5 -0.05\n1.0 0.0\n", "utf-8")
            loaded = session.run(
                "lifting_surface.load_airfoil",
                component="#main-wing",
                index=1,
                station="root",
                path=str(dat),
            )
            self.assertEqual(loaded, {"name": "Foil", "points": 5})
            self.assertEqual(geometry["sections"][0]["tip"]["airfoil"]["name"], "Foil")
            with self.assertRaisesRegex(OperationError, "No airfoil file"):
                session.run(
                    "lifting_surface.load_airfoil",
                    component="#main-wing",
                    index=0,
                    station="tip",
                    path=str(Path(tmp) / "missing.dat"),
                )

    def test_sections_table_lists_whole_surface_and_sections_in_display_units(self) -> None:
        from setuav_studio.units import get_unit_manager

        _api, editor, _wing = self._fixture_wing_editor()
        um = get_unit_manager()
        length_unit = um.get_display_unit("length")
        try:
            # Opens on Whole Surface (row 0) by default.
            self.assertEqual(editor.sections_table.currentRow(), 0)
            self.assertFalse(editor._whole_surface_container.isHidden())
            self.assertTrue(editor._section_container.isHidden())
            self.assertFalse(editor.split_section_button.isEnabled())
            self.assertFalse(editor.delete_section_button.isEnabled())
            self.assertTrue(editor.insert_section_button.isEnabled())

            um.set_display_unit("length", "in")
            editor._populate_sections()
            headers = [
                item.text()
                for column in range(editor.sections_table.columnCount())
                if (item := editor.sections_table.horizontalHeaderItem(column)) is not None
            ]
            self.assertEqual(headers, ["Item", "Span", "Root", "Tip"])
            whole_item = editor.sections_table.item(0, 0)
            sec1_label = editor.sections_table.item(1, 0)
            sec1_span = editor.sections_table.item(1, 1)
            sec1_root = editor.sections_table.item(1, 2)
            sec1_tip = editor.sections_table.item(1, 3)
            assert (
                whole_item is not None
                and sec1_label is not None
                and sec1_span is not None
                and sec1_root is not None
                and sec1_tip is not None
            )
            self.assertEqual(whole_item.text(), "Whole Surface")
            self.assertEqual(sec1_label.text(), "Section 1")
            span = editor._get_sections()[0]["span"]
            root_chord = editor._geometry()["root"]["chord"]
            tip_chord = editor._get_sections()[0]["tip"]["chord"]
            self.assertEqual(sec1_span.text(), um.format_value(span, "mm", 1))
            self.assertEqual(sec1_root.text(), um.format_value(root_chord, "mm", 1))
            self.assertEqual(sec1_tip.text(), um.format_value(tip_chord, "mm", 1))

            editor.sections_table.selectRow(1)
            self.assertTrue(editor._whole_surface_container.isHidden())
            self.assertFalse(editor._section_container.isHidden())
            self._type_into(self._section_cell(editor, "span"), "10")
            self.assertAlmostEqual(editor._get_sections()[0]["span"], 254.0, places=3)
            self._type_into(self._section_cell(editor, "span"), "=wide")
            self.assertAlmostEqual(editor._get_sections()[0]["span"], 254.0, places=3)
        finally:
            um.set_display_unit("length", length_unit)

    def test_section_root_chord_edits_root_and_shared_kink_with_formulas(self) -> None:
        api, editor, wing = self._fixture_wing_editor()
        geometry = wing["parameters"]["geometry"]
        editor._insert_section()
        self.assertEqual(editor.sections_table.rowCount(), 3)  # Whole Surface + Section 1 + 2

        # Section 1 root_chord driver edits geometry["root"]["chord"] and updates the master table.
        editor.sections_table.selectRow(1)
        orig_root = geometry["root"]["chord"]
        self._type_into(self._section_cell(editor, "root_chord"), "260")
        self.assertAlmostEqual(geometry["root"]["chord"], 260.0)
        self.assertAlmostEqual(geometry["profiles"][0]["chord"], 260.0)
        root_cell_row0 = editor.sections_table.item(0, 2)
        root_cell_row1 = editor.sections_table.item(1, 2)
        assert root_cell_row0 is not None and root_cell_row1 is not None
        self.assertEqual(root_cell_row0.text(), "260.0 mm")
        self.assertEqual(root_cell_row1.text(), "260.0 mm")
        api.undo()
        self.assertAlmostEqual(geometry["root"]["chord"], orig_root)

        # Section 2 root_chord driver edits the shared Section 1 tip chord, including formulas.
        api.edit_project(
            "Set kink chord param",
            lambda: api.project.data["parameters"].__setitem__("kink_c", 145.0),
        )
        editor.sections_table.selectRow(2)
        self._type_into(self._section_cell(editor, "root_chord"), "=kink_c")
        self.assertEqual(get_expression(geometry["sections"][0]["tip"], "chord"), "=kink_c")
        self.assertAlmostEqual(geometry["sections"][0]["tip"]["chord"], 145.0)
        self.assertAlmostEqual(geometry["profiles"][1]["chord"], 145.0)
        sec1_tip_cell = editor.sections_table.item(1, 3)
        sec2_root_cell = editor.sections_table.item(2, 2)
        assert sec1_tip_cell is not None and sec2_root_cell is not None
        self.assertEqual(sec1_tip_cell.text(), "145.0 mm")
        self.assertEqual(sec2_root_cell.text(), "145.0 mm")

        # Switching back to Whole Surface clears the 3D section highlight and restores whole view.
        editor.sections_table.selectRow(0)
        self.assertIsNone(api.current_section_selection)
        self.assertFalse(editor._whole_surface_container.isHidden())
        self.assertTrue(editor._section_container.isHidden())

    def test_sweep_and_twist_references_live_only_on_whole_surface(self) -> None:
        _api, editor, wing = self._fixture_wing_editor()
        geometry = wing["parameters"]["geometry"]

        # Whole Surface angles table uses Sweep Reference / Twist Reference labels.
        whole_labels = [
            item.text()
            for r in range(editor.angles_table.rowCount())
            if (item := editor.angles_table.item(r, 0)) is not None
        ]
        self.assertEqual(
            whole_labels,
            [
                "Sweep Angle",
                "Sweep Reference",
                "Dihedral Angle",
                "Twist / Washout",
                "Twist Reference",
            ],
        )

        whole_sweep_ref = cell_widget(editor.angles_table, 1, 1, QComboBox)
        whole_sweep_ref.setCurrentIndex(whole_sweep_ref.findData("0.5"))
        self.assertAlmostEqual(geometry["sweep_location"], 0.5)

        whole_twist_ref = cell_widget(editor.angles_table, 4, 1, QComboBox)
        whole_twist_ref.setCurrentIndex(whole_twist_ref.findData("0.75"))
        self.assertAlmostEqual(geometry["twist_location"], 0.75)

        # Section angles table holds only the section's Sweep, Dihedral, and Twist.
        editor.select_section(0)
        sec_labels = [
            item.text()
            for r in range(editor.section_angles_table.rowCount())
            if (item := editor.section_angles_table.item(r, 0)) is not None
        ]
        self.assertEqual(sec_labels, ["Sweep", "Dihedral", "Twist"])

    def test_section_drivers_set_each_section_tip_chord(self) -> None:
        api, editor, wing = self._fixture_wing_editor()
        geometry = wing["parameters"]["geometry"]
        editor._insert_section()
        self.assertEqual(editor.section_title.label.text(), "Section 2")

        # The kink chord: section 1's tip, station 1.
        editor.sections_table.selectRow(1)
        self.assertEqual(editor.section_title.label.text(), "Section 1")
        kink_chord = geometry["sections"][0]["tip"]["chord"]
        self._type_into(self._section_cell(editor, "tip_chord"), "150")
        self.assertEqual(geometry["sections"][0]["tip"]["chord"], 150.0)
        self.assertAlmostEqual(geometry["profiles"][1]["chord"], 150.0)
        api.undo()
        self.assertEqual(geometry["sections"][0]["tip"]["chord"], kink_chord)
        self.assertAlmostEqual(self._section_cell(editor, "tip_chord").value(), kink_chord)

        def set_parameter(value: float) -> None:
            api.edit_project(
                "Set tip chord",
                lambda: api.project.data["parameters"].__setitem__("tip_c", value),
            )

        set_parameter(90.0)
        editor.sections_table.selectRow(2)
        self._type_into(self._section_cell(editor, "tip_chord"), "=tip_c")
        tip = geometry["sections"][1]["tip"]
        self.assertEqual(get_expression(tip, "chord"), "=tip_c")
        self.assertAlmostEqual(tip["chord"], 90.0)
        set_parameter(80.0)
        self.assertAlmostEqual(geometry["sections"][1]["tip"]["chord"], 80.0)
        self.assertAlmostEqual(geometry["profiles"][2]["chord"], 80.0)

        api.undo()  # the parameter change
        api.undo()  # the tip chord formula
        self.assertIsNone(get_expression(geometry["sections"][1]["tip"], "chord"))

    def test_section_area_driver_keeps_the_tip_chord(self) -> None:
        _api, editor, wing = self._fixture_wing_editor()
        section = wing["parameters"]["geometry"]["sections"][0]
        editor.sections_table.selectRow(1)
        table = editor.section_planform_table
        area_label = table.item(SECTION_PARAM_KEYS.index("area"), 0)
        span_label = table.item(SECTION_PARAM_KEYS.index("span"), 0)
        assert area_label is not None and span_label is not None
        from PySide6.QtCore import Qt

        # Swap the span driver for area: uncheck span, then check area.
        span_label.setCheckState(Qt.CheckState.Unchecked)
        area_label.setCheckState(Qt.CheckState.Checked)
        self.assertEqual(section["active_drivers"], ["root_chord", "tip_chord", "area"])
        self.assertTrue(self._section_cell(editor, "span").isReadOnly())

        tip_chord = section["tip"]["chord"]
        root_chord = wing["parameters"]["geometry"]["root"]["chord"]
        self._type_into(self._section_cell(editor, "area"), "20")
        self.assertAlmostEqual(section["tip"]["chord"], tip_chord)
        self.assertAlmostEqual(section["span"], 2 * 200_000.0 / (root_chord + tip_chord))

    def test_planform_driver_cell_does_not_double_convert_display_units(self) -> None:
        from setuav_studio.units import get_unit_manager

        _api, editor, _wing = self._fixture_wing_editor()
        um = get_unit_manager()
        length_unit = um.get_display_unit("length")
        try:
            span_row = PLANFORM_PARAM_KEYS.index("span")
            span_mm = cell_widget(
                editor.planform_table, span_row, 1, ExpressionPropertyCell
            ).value()

            um.set_display_unit("length", "in")
            um.units_changed.emit()

            span_cell = cell_widget(editor.planform_table, span_row, 1, ExpressionPropertyCell)
            self.assertAlmostEqual(float(span_cell.line_edit.text()), span_mm / 25.4, delta=0.05)
            self.assertAlmostEqual(span_cell.value(), span_mm, delta=0.1)
        finally:
            um.set_display_unit("length", length_unit)
            um.units_changed.emit()

    def test_section_formulas_are_kept_and_follow_project_parameters(self) -> None:
        api, editor, wing = self._fixture_wing_editor()
        geometry = wing["parameters"]["geometry"]

        def set_parameter(value: float) -> None:
            api.edit_project(
                "Set panel span",
                lambda: api.project.data["parameters"].__setitem__("panel_span", value),
            )

        set_parameter(600.0)
        editor.sections_table.selectRow(1)
        self._type_into(self._section_cell(editor, "span"), "=panel_span")
        self.assertEqual(get_expression(geometry["sections"][0], "span"), "=panel_span")
        self.assertAlmostEqual(geometry["profiles"][-1]["position"]["y"], 600.0)

        set_parameter(700.0)
        self.assertAlmostEqual(geometry["sections"][0]["span"], 700.0)
        self.assertAlmostEqual(geometry["profiles"][-1]["position"]["y"], 700.0)

        # A whole-surface span formula would change the section's span formula: refused.
        editor.sections_table.selectRow(0)
        span_row = PLANFORM_PARAM_KEYS.index("span")
        self._type_into(
            cell_widget(editor.planform_table, span_row, 1, ExpressionPropertyCell), "=2000"
        )
        self.assertIsNone(get_expression(geometry["planform"], "span"))
        self.assertAlmostEqual(geometry["sections"][0]["span"], 700.0)

    def test_lifting_surface_editor_population_and_metrics(self) -> None:
        api, editor, wing_comp = self._fixture_wing_editor()
        geometry = wing_comp["parameters"]["geometry"]

        self.assertEqual(editor.planform_table.rowCount(), 8)

        # A planform span spreads over the sections. The tip-to-tip span is
        # 2 * (y_offset + y_tip); with the 75 mm root offset the local tip is at 525 mm.
        span_row = PLANFORM_PARAM_KEYS.index("span")
        cell_widget(editor.planform_table, span_row, 1, ExpressionPropertyCell).setValue(1200.0)
        self.assertAlmostEqual(geometry["profiles"][-1]["position"]["y"], 525.0, places=6)
        self.assertNotIn("_expressions", geometry["planform"])

        # Overall angles: a number changes the sections, a formula is kept on the planform.
        self.assertEqual(editor.angles_table.rowCount(), 5)
        self._type_into(editor._property_cell(editor.angles_table, "dihedral"), "3.0")
        tip = geometry["profiles"][-1]["position"]
        self.assertAlmostEqual(tip["z"], tip["y"] * math.tan(math.radians(3.0)))
        self._type_into(editor._property_cell(editor.angles_table, "twist"), "=-2")
        self.assertEqual(get_expression(geometry["planform"], "twist"), "=-2")
        self.assertAlmostEqual(geometry["profiles"][-1]["rotation"]["y"], -2.0)

        # Master table lists Whole Surface + each section; selecting Section 1 enables Split.
        self.assertGreaterEqual(editor.sections_table.rowCount(), 2)
        editor.select_section(0)
        self.assertEqual(editor.section_airfoil_table.rowCount(), 2)
        self.assertTrue(editor.insert_section_button.isEnabled())
        self.assertTrue(editor.split_section_button.isEnabled())

        self._type_into(self._section_cell(editor, "span"), "600")
        self.assertAlmostEqual(editor._get_sections()[0]["span"], 600.0)

        # The planform table allows three drivers: a fourth is blocked until one is freed.
        editor.select_whole_surface()
        init_drivers = list(editor.planform_table.get_active_drivers())
        self.assertEqual(len(init_drivers), 3)
        editor.planform_table._on_driver_toggled("area", True)
        self.assertEqual(editor.planform_table.get_active_drivers(), init_drivers)
        editor.planform_table._on_driver_toggled("tip_chord", False)
        self.assertEqual(geometry["planform"]["active_drivers"], ["span", "root_chord"])
        editor.planform_table._on_driver_toggled("area", True)
        self.assertEqual(geometry["planform"]["active_drivers"], ["span", "root_chord", "area"])

        # Control surfaces and the tip cap are components of their own, added from the
        # explorer; the lifting surface editor lists neither.
        self.assertFalse(hasattr(editor, "control_surfaces_table"))
        self.assertFalse(hasattr(editor, "tip_caps_table"))

        # Section Selection in 3D Viewport
        editor.select_section(0)
        self.assertEqual(api.current_section_selection, ("main-wing", 0, 0))
        editor.select_whole_surface()
        self.assertIsNone(api.current_section_selection)

        # General holds Name and Type; Symmetry is the Transform tab's.
        self.assertEqual(editor.general_table.rowCount(), 2)

        # A section's tip chord is the next station's chord.
        editor.sections_table.selectRow(1)
        self._type_into(self._section_cell(editor, "tip_chord"), "180")
        self.assertEqual(geometry["profiles"][1]["chord"], 180.0)

        # Split section
        init_rows = editor.sections_table.rowCount()
        editor.select_section(0)
        editor._split_section()
        self.assertEqual(editor.sections_table.rowCount(), init_rows + 1)

        # Delete section
        editor._delete_section()
        self.assertEqual(editor.sections_table.rowCount(), init_rows)

    def test_planform_metrics_and_sweep_conversion(self) -> None:
        from plugins.geometry.engine.lifting_surface_planform_engine import (
            calc_tan_sweep_at,
            compute_planform_metrics,
        )

        profiles = [
            {"position": {"x": 0, "y": 0, "z": 0}, "chord": 240.0},
            {"position": {"x": 20, "y": 240, "z": 0}, "chord": 180.0},
            {"position": {"x": 50, "y": 540, "z": 0}, "chord": 120.0},
        ]
        # A single panel (vertical fin) spans root to tip
        m_asym = compute_planform_metrics(profiles, symmetric=False)
        self.assertAlmostEqual(m_asym["span"], 540.0, places=1)

        # OpenVSP analytic sweep conversion formula test
        # Sweep 30 deg at LE (0.0), AR=6.0, taper=0.5 -> QC (0.25) sweep is ~27.55 deg
        sw_qc = calc_tan_sweep_at(0.25, 30.0, 0.0, aspect_ratio=6.0, taper_ratio=0.5)
        self.assertAlmostEqual(sw_qc, 27.55, places=1)

    def test_fuselage_wing_root_stub_geometry(self) -> None:
        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from plugins.geometry.engine.lifting_surface_geometry import (
            build_lifting_surface_geometry,
        )
        from plugins.geometry.engine.scene import build_project_geometry

        mock_project = {
            "components": [
                {
                    "kind": "component",
                    "type": "org.setuav.core:fuselage",
                    "id": "fuse",
                    "parameters": {
                        "geometry": {
                            "segments": [
                                {
                                    "sections": [
                                        {
                                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                            "profile": {"type": "circle", "diameter": 100.0},
                                        },
                                        {
                                            "position": {"x": 500.0, "y": 0.0, "z": 0.0},
                                            "profile": {"type": "circle", "diameter": 100.0},
                                        },
                                    ]
                                }
                            ]
                        }
                    },
                },
                {
                    "kind": "component",
                    "type": "org.setuav.core:lifting-surface",
                    "id": "wing",
                    "attach_to": "fuse",
                    "transform": {
                        "position": {"x": 200.0, "y": 0.0, "z": 0.0},
                    },
                    "parameters": {
                        "geometry": {
                            "profiles": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "chord": 150.0,
                                    "airfoil": "0012",
                                },
                                {
                                    "position": {"x": 0.0, "y": 300.0, "z": 0.0},
                                    "chord": 100.0,
                                    "airfoil": "0012",
                                },
                            ]
                        }
                    },
                },
            ]
        }

        providers = {
            "org.setuav.core:fuselage": build_fuselage_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        }

        scene_geom = build_project_geometry(
            ProjectDocument(Path("mock.suav"), mock_project), providers
        )
        wing_lofts = [loft for loft in scene_geom.lofts if loft.component_id == "wing"]
        self.assertEqual(len(wing_lofts), 1)
        wing_loft = wing_lofts[0]
        self.assertEqual(len(wing_loft.sections), 2)

        solid_verts = _scene_solid(scene_geom.lofts)
        wire_feature_verts = _scene_wire(scene_geom.lofts, WIRE_FEATURE)
        wire_full_verts = _scene_wire(scene_geom.lofts, WIRE_FULL)
        self.assertGreater(len(solid_verts), 0)
        self.assertGreater(len(wire_feature_verts), 0)
        self.assertGreater(len(wire_full_verts), len(wire_feature_verts))

        # Test tip cap and fuselage feature wireframe lines
        fuse_comp = {
            "kind": "component",
            "id": "fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "sections": [
                                {
                                    "position": {"x": 0},
                                    "profile": {"type": "circle", "diameter": 100},
                                },
                                {
                                    "position": {"x": 200},
                                    "profile": {"type": "circle", "diameter": 200},
                                },
                                {
                                    "position": {"x": 500},
                                    "profile": {"type": "circle", "diameter": 200},
                                },
                                {
                                    "position": {"x": 800},
                                    "profile": {"type": "circle", "diameter": 50},
                                },
                            ]
                        }
                    ]
                }
            },
        }
        fuse_lofts = build_fuselage_geometry(fuse_comp)
        fuse_wire_feature = _scene_wire(fuse_lofts, WIRE_FEATURE)
        self.assertGreater(len(fuse_wire_feature), 0)

        for tip_t in ("round", "sharp"):
            wing_with_cap = {
                "kind": "component",
                "id": "wing",
                "parameters": {
                    "geometry": {
                        "profiles": [
                            {
                                "chord": 200.0,
                                "position": {"x": 0, "y": 0, "z": 0},
                                "airfoil": "0012",
                            },
                            {
                                "chord": 100.0,
                                "position": {"x": 50, "y": 500, "z": 0},
                                "airfoil": "0012",
                            },
                        ],
                    }
                },
            }
            cap = _tip_cap("wing", {"type": tip_t, "length": 30.0, "offset_x": 0.0})
            cap_lofts = build_lifting_surface_geometry(wing_with_cap, tip_cap=cap)
            cap_wire_feature = _scene_wire(cap_lofts, WIRE_FEATURE)
            self.assertGreater(len(cap_wire_feature), 0)

    def test_no_heuristic_root_stubs_without_explicit_root_fairing(self) -> None:
        """Offset wings do not fabricate heuristic fuselage stubs; carry-through is an explicit child."""
        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from plugins.geometry.engine.lifting_surface_geometry import (
            build_lifting_surface_geometry,
        )
        from plugins.geometry.engine.lifting_surface_root_fairing import new_root_fairing_geometry
        from plugins.geometry.engine.scene import build_project_geometry

        fuselage = {
            "kind": "component",
            "type": "org.setuav.core:fuselage",
            "id": "fuse",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "sections": [
                                {
                                    "position": {"x": x, "y": 0, "z": 0},
                                    "profile": {"type": "circle", "diameter": 100},
                                }
                                for x in (0.0, 500.0)
                            ]
                        }
                    ]
                }
            },
        }
        wing = {
            "kind": "component",
            "type": "org.setuav.core:lifting-surface",
            "id": "wing",
            "attach_to": "fuse",
            "transform": {"position": {"x": 200.0, "y": 60.0, "z": 0.0}},
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0, "y": 0, "z": 0}, "chord": 150.0, "airfoil": "0012"},
                        {
                            "position": {"x": 0, "y": 300, "z": 0},
                            "chord": 100.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        providers = {
            "org.setuav.core:fuselage": build_fuselage_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        }

        # Without a Root Fairing child node, zero heuristic stubs are attached to the fuselage.
        bare = build_project_geometry(
            ProjectDocument(Path("mock.suav"), {"components": [fuselage, wing]}), providers
        )
        self.assertEqual(
            [loft for loft in bare.lofts if loft.owner_id == "fuse" and not loft.closed_ends],
            [],
        )

        # Adding an explicit Carry-Through Root Fairing bridges both mirrored sides to Y = 0.
        fairing = {
            "kind": "component",
            "id": "wing-rf",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "wing",
            "parameters": {
                "geometry": new_root_fairing_geometry("straight", {"direction": "horizontal"})
            },
        }
        with_ct = build_project_geometry(
            ProjectDocument(Path("mock.suav"), {"components": [fuselage, wing, fairing]}),
            providers,
        )
        rf_lofts = [loft for loft in with_ct.lofts if loft.component_id.endswith(":wing-rf")]
        self.assertEqual(len(rf_lofts), 2)
        # The root extension is its own scene object: clicked and colored on its own.
        self.assertTrue(all(loft.owner_id == "wing-rf" for loft in rf_lofts))
        ys = [p[1] for loft in rf_lofts for sec in loft.sections for p in sec.points]
        self.assertAlmostEqual(min(ys), -60.0, places=2)
        self.assertAlmostEqual(max(ys), 60.0, places=2)
        self.assertTrue(any(abs(y) < 1e-3 for y in ys))

    def test_fixed_wing_fixture_builds_cleanly_with_child_winglet(self) -> None:
        """Verify fixed-wing fixture builds lifting surfaces and attached winglet child cleanly."""
        doc = open_project(TEST_PROJECT_PATH)
        providers = {
            "org.setuav.core:fuselage": build_fuselage_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        }
        scene_geom = build_project_geometry(doc, providers)
        wing_lofts = [
            loft
            for loft in scene_geom.lofts
            if "wing" in loft.component_id or "v-tail" in loft.component_id
        ]
        self.assertGreaterEqual(len(wing_lofts), 4)
        winglet_lofts = [
            loft for loft in scene_geom.lofts if loft.component_id.endswith(":main-wing-winglet")
        ]
        # Mirrored main wing emits both starboard and port winglet lofts, owned by the winglet.
        self.assertEqual(len(winglet_lofts), 2)
        self.assertTrue(all(loft.owner_id == "main-wing-winglet" for loft in winglet_lofts))

    def test_root_fairing_blend_cuts_controls_inside_blend_and_dihedral_carry_through(
        self,
    ) -> None:
        """All 3 inboard root transition modes (straight, continue_wing, fairing) keep wing profiles untouched."""
        from itertools import pairwise

        from plugins.geometry.engine.lifting_surface_root_fairing import (
            EdgeBlendCurve,
            new_root_fairing_geometry,
        )
        from plugins.geometry.engine.scene import build_project_geometry

        # Monotonicity and endpoints of cubic-Bézier EdgeBlendCurve.
        curve = EdgeBlendCurve(extension=0.35, angle_deg=82.0, fullness=0.72)
        self.assertAlmostEqual(curve.eval_weight(0.0), 1.0, places=6)
        self.assertAlmostEqual(curve.eval_weight(1.0), 0.0, places=6)
        weights = [curve.eval_weight(i / 20.0) for i in range(21)]
        for a, b in pairwise(weights):
            self.assertGreaterEqual(a, b)

        fuselage = {
            "kind": "component",
            "id": "fuselage",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "transform": {"position": {"x": 0.0, "y": 0.0, "z": 0.0}},
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "sections": [
                                {
                                    "position": {"x": -100.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                                {
                                    "position": {"x": 500.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                            ]
                        }
                    ]
                }
            },
        }
        # Wing starts at y = 130 mm (80 mm outboard of 50 mm radius fuselage).
        wing = {
            "kind": "component",
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuselage",
            "transform": {"position": {"x": 0.0, "y": 130.0, "z": 0.0}},
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 30.0, "y": 500.0, "z": 10.0},
                            "chord": 120.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        flap = {
            "kind": "component",
            "id": "flap",
            "name": "Flap",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "flap",
                    "sizing_mode": "ratio",
                    "eta_start": 0.1,
                    "eta_end": 0.5,
                    "chord_fraction": 0.25,
                    "deflection": 15.0,
                }
            },
        }
        fairing = {
            "kind": "component",
            "id": "main-wing-rf",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    **new_root_fairing_geometry("fairing"),
                    "le": {
                        "extension": 0.35,
                        "angle_deg": 45.0,
                        "fullness": 0.60,
                        "z_offset": -8.0,
                    },
                    "te": {
                        "extension": 0.30,
                        "angle_deg": 45.0,
                        "fullness": 0.60,
                        "z_offset": -8.0,
                    },
                    "thickness_scale": 1.35,
                }
            },
        }
        providers = {"org.setuav.core:lifting-surface": build_lifting_surface_geometry}
        bare_scene = build_project_geometry(
            ProjectDocument(Path("m.suav"), {"components": [fuselage, wing, flap]}),
            providers,
        )
        blended_scene = build_project_geometry(
            ProjectDocument(Path("m.suav"), {"components": [fuselage, wing, flap, fairing]}),
            providers,
        )

        # Inboard fairing flares forward in X across [0..130 mm] without altering the wing or flap!
        rf_stbd = next(
            loft
            for loft in blended_scene.lofts
            if loft.component_id.endswith(":main-wing-rf") and ":mirror:" not in loft.component_id
        )
        rf_xs = [p[0] for sec in rf_stbd.sections for p in sec.points]
        rf_ys = [p[1] for sec in rf_stbd.sections for p in sec.points]
        self.assertLess(min(rf_xs), -65.0)
        self.assertAlmostEqual(min(rf_ys), 0.0, delta=0.5)
        self.assertAlmostEqual(max(rf_ys), 130.0, delta=0.5)

        bare_flap = next(
            loft
            for loft in bare_scene.lofts
            if loft.owner_id == "flap" and ":mirror:" not in loft.component_id
        )
        blend_flap = next(
            loft
            for loft in blended_scene.lofts
            if loft.owner_id == "flap" and ":mirror:" not in loft.component_id
        )
        self.assertEqual(bare_flap.sections, blend_flap.sections)

        # Continue-Wing mode extrapolates root panel taper & sweep cleanly to Y = 0 on a 45° V-tail.
        vtail = {
            "kind": "component",
            "id": "v-tail",
            "name": "V-Tail",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuselage",
            "transform": {
                "position": {"x": 500.0, "y": 40.0, "z": 50.0},
                "rotation": {"roll": 45.0, "pitch": 0.0, "yaw": 0.0},
            },
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0, "y": 0, "z": 0}, "chord": 140.0, "airfoil": "0012"},
                        {"position": {"x": 20, "y": 200, "z": 0}, "chord": 90.0, "airfoil": "0012"},
                    ],
                }
            },
        }
        vtail_straight = {
            "kind": "component",
            "id": "v-tail-rf",
            "name": "V-Tail Root",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "v-tail",
            "parameters": {
                "geometry": new_root_fairing_geometry("straight", {"direction": "follow_dihedral"})
            },
        }
        v_scene = build_project_geometry(
            ProjectDocument(Path("v.suav"), {"components": [fuselage, vtail, vtail_straight]}),
            providers,
        )
        v_rf_stbd = next(
            loft
            for loft in v_scene.lofts
            if loft.component_id.endswith(":v-tail-rf") and ":mirror:" not in loft.component_id
        )
        # Inner section sits at Y = 0 and Z = 50 - 40*tan(45°) = 10 mm!
        inner_pts = v_rf_stbd.sections[0].points
        mean_y = sum(p[1] for p in inner_pts) / len(inner_pts)
        mean_z = sum(p[2] for p in inner_pts) / len(inner_pts)
        self.assertAlmostEqual(mean_y, 0.0, delta=0.5)
        self.assertAlmostEqual(mean_z, 10.0, delta=0.5)

        # Continue-wing mode widens chord inward along the wing taper slope (chord > 140 mm at Y=0).
        vtail_cont = {
            **vtail_straight,
            "parameters": {"geometry": new_root_fairing_geometry("continue_wing")},
        }
        vc_scene = build_project_geometry(
            ProjectDocument(Path("vc.suav"), {"components": [fuselage, vtail, vtail_cont]}),
            providers,
        )
        vc_rf = next(
            loft
            for loft in vc_scene.lofts
            if loft.component_id.endswith(":v-tail-rf") and ":mirror:" not in loft.component_id
        )
        inner_chord = max(p[0] for p in vc_rf.sections[0].points) - min(
            p[0] for p in vc_rf.sections[0].points
        )
        self.assertGreater(inner_chord, 150.0)

    def test_root_fairing_blend_boundary_station_and_fixed_sweep_flap(self) -> None:
        """Inboard fairing terminates smoothly at attachment.y and leaves fixed_sweep flaps untouched."""
        from pathlib import Path

        from plugins.geometry.engine import (
            build_lifting_surface_geometry,
            build_project_geometry,
            new_root_fairing_geometry,
        )
        from setuav_studio.project import ProjectDocument

        wing = {
            "kind": "component",
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "transform": {"position": {"x": 0.0, "y": 150.0, "z": 0.0}},
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 230.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 10.0, "y": 675.0, "z": 0.0},
                            "chord": 160.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        flap = {
            "kind": "component",
            "id": "flap",
            "name": "Flap",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "flap",
                    "sizing_mode": "ratio",
                    "eta_start": 0.3,
                    "eta_end": 0.6,
                    "chord_fraction": 0.25,
                    "hinge_mode": "fixed_sweep",
                    "hinge_sweep": 0.0,
                    "deflection": 0.0,
                }
            },
        }
        providers = {"org.setuav.core:lifting-surface": build_lifting_surface_geometry}

        bare_scene = build_project_geometry(
            ProjectDocument(Path("bare.suav"), {"components": [wing, flap]}), providers
        )
        bare_flap = next(
            loft
            for loft in bare_scene.lofts
            if loft.owner_id == "flap" and ":mirror:" not in loft.component_id
        )
        bare_chords = [
            max(p[0] for p in sec.points) - min(p[0] for p in sec.points)
            for sec in bare_flap.sections
        ]
        self.assertGreater(min(bare_chords), 20.0)

        fairing = {
            "kind": "component",
            "id": "main-wing-rf",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    **new_root_fairing_geometry("fairing"),
                    "le": {"extension": 0.35, "angle_deg": 45.0, "fullness": 0.70},
                    "te": {"extension": 0.60, "angle_deg": 45.0, "fullness": 0.70},
                }
            },
        }
        faired_scene = build_project_geometry(
            ProjectDocument(Path("short.suav"), {"components": [wing, flap, fairing]}),
            providers,
        )
        rf_loft = next(
            loft
            for loft in faired_scene.lofts
            if loft.component_id.endswith(":main-wing-rf") and ":mirror:" not in loft.component_id
        )
        marked_ys = [round(sec.points[0][1], 2) for sec in rf_loft.sections if sec.is_station]
        self.assertEqual(marked_ys[0], 0.0)
        self.assertEqual(marked_ys[-1], 150.0)

        faired_flap = next(
            loft
            for loft in faired_scene.lofts
            if loft.owner_id == "flap" and ":mirror:" not in loft.component_id
        )
        faired_chords = [
            max(p[0] for p in sec.points) - min(p[0] for p in sec.points)
            for sec in faired_flap.sections
        ]
        for bare_c, blend_c in zip(bare_chords, faired_chords, strict=True):
            self.assertAlmostEqual(blend_c, bare_c, delta=1e-3)

        # Tapered fuselage: wide at LE (radius 60), narrow at TE (radius 30), wing at y=80.
        # TE curve must start immediately at y=30 (no exposed flat shelf out to y=60!).
        tapered_fuse = {
            "kind": "component",
            "id": "fuselage",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 120.0},
                                },
                                {
                                    "position": {"x": 300.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 120.0},
                                },
                                {
                                    "position": {"x": 600.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 40.0},
                                },
                            ]
                        }
                    ]
                }
            },
        }
        tapered_wing = {
            **wing,
            "attach_to": "fuselage",
            "transform": {"position": {"x": 280.0, "y": 80.0, "z": 0.0}},
        }
        tapered_scene = build_project_geometry(
            ProjectDocument(
                Path("tapered.suav"), {"components": [tapered_fuse, tapered_wing, fairing]}
            ),
            providers,
        )
        t_rf = next(
            loft
            for loft in tapered_scene.lofts
            if loft.component_id.endswith(":main-wing-rf") and ":mirror:" not in loft.component_id
        )
        # TE starts curving well before y=55 (mid-chord wall ~54 mm); TE X at y~55 is strictly
        # forward of max flared TE X at y=0, while outer root section at y=80 matches chord 230.
        te_x_at_center = max(p[0] for p in t_rf.sections[0].points)
        mid_sec = min(t_rf.sections, key=lambda sec: abs(sec.points[0][1] - 55.0))
        te_x_at_55 = max(p[0] for p in mid_sec.points)
        self.assertLess(te_x_at_55, te_x_at_center - 5.0)
        outer_chord = max(p[0] for p in t_rf.sections[-1].points) - min(
            p[0] for p in t_rf.sections[-1].points
        )
        self.assertAlmostEqual(outer_chord, 230.0, delta=0.5)

    def test_root_extension_blend_dual_g1_and_3d_tapered_body_contact(self) -> None:
        """Blend uses explicit span, stays un-yawed, matches wing sweep/taper G1, and supports independent LE/TE Z."""
        from itertools import pairwise

        from plugins.geometry.engine.lifting_surface_root_fairing import (
            _resolve_fairing_planform,
            compute_root_transition_stations,
            new_root_fairing_geometry,
            root_blend_parameters,
        )
        from plugins.geometry.engine.transforms import transform_matrix

        fuselage = {
            "kind": "component",
            "id": "fuselage",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "loft": {"method": "smooth"},
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                                {
                                    "position": {"x": 650.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 80.0},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        # Swept LE (+0.16) and tapered TE (-0.24) attached at y = 80 mm.
        wing = {
            "kind": "component",
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuselage",
            "transform": {"position": {"x": 210.0, "y": 80.0, "z": 30.0}},
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 230.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 80.0, "y": 500.0, "z": 0.0},
                            "chord": 30.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        fairing_geom = {
            **new_root_fairing_geometry("fairing"),
            "blend_span": 45.0,
            "le": {"extension": 0.15, "angle_deg": 75.0, "fullness": 0.75, "z_offset": 0.0},
            "te": {"extension": 0.20, "angle_deg": 90.0, "fullness": 0.65, "z_offset": 0.0},
        }
        fairing = {
            "kind": "component",
            "id": "main-wing-root-extension",
            "name": "Root Extension",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "main-wing",
            "parameters": {"geometry": fairing_geom},
        }

        profiles = wing["parameters"]["geometry"]["profiles"]
        comp_mat = transform_matrix(wing["transform"])
        blend = root_blend_parameters(fairing_geom)
        # Mirrored across XZ, it closes on that plane, 80 mm in along -Y.
        plan = _resolve_fairing_planform(profiles, blend, comp_mat, 0.25, 80.0, (0.0, -1.0, 0.0))

        # 1. Explicit blend_span = 45 mm on y_root = 80 mm starts both LE and TE at y = 35 mm.
        self.assertAlmostEqual(plan.le.y_wall, 35.0, delta=1e-4)
        self.assertAlmostEqual(plan.te.y_wall, 35.0, delta=1e-4)

        # 2. Exact wing-end G1 tangent matching (LE slope = +0.16, TE slope = -0.24).
        eps = 1e-2
        x_le_r, x_te_r = plan.eval_le_te(1.0)
        x_le_m, x_te_m = plan.eval_le_te((plan.y_root - eps) / plan.y_root)
        self.assertAlmostEqual((x_le_r - x_le_m) / eps, 0.16, delta=0.015)
        self.assertAlmostEqual((x_te_r - x_te_m) / eps, -0.24, delta=0.015)

        # 3. CAD/aero stations are un-yawed, strictly monotonic in Y from Y=0 to attachment.y.
        stations = compute_root_transition_stations(
            wing, profiles, fairing, mirror=True, parent_body=fuselage, wing_world_matrix=comp_mat
        )
        self.assertGreaterEqual(len(stations), 14)
        ys = [float(s["position"]["y"]) for s in stations]
        self.assertAlmostEqual(ys[0], -80.0, delta=0.1)
        self.assertAlmostEqual(ys[1], -45.0, delta=0.1)
        self.assertAlmostEqual(ys[-1], 0.0, delta=0.1)
        for a, b in pairwise(ys):
            self.assertLess(a, b)
        self.assertAlmostEqual(float(stations[-1]["chord"]), 230.0, delta=0.1)
        for s in stations:
            self.assertAlmostEqual(float(s["rotation"]["z"]), 0.0, delta=1e-4)

        # 4. Independent LE and TE Z offsets pitch the root profile cleanly and return to 0 at wing root.
        pitched_geom = {
            **fairing_geom,
            "le": {**fairing_geom["le"], "z_offset": 8.0},
            "te": {**fairing_geom["te"], "z_offset": -6.0},
        }
        pitched_fairing = {**fairing, "parameters": {"geometry": pitched_geom}}
        pitched_stations = compute_root_transition_stations(
            wing,
            profiles,
            pitched_fairing,
            mirror=True,
            parent_body=fuselage,
            wing_world_matrix=comp_mat,
        )
        self.assertGreater(float(pitched_stations[0]["rotation"]["y"]), 1.5)
        self.assertAlmostEqual(float(pitched_stations[-1]["rotation"]["y"]), 0.0, delta=1e-4)

        # 5. A blend_span of 0 spans the full root.
        full_blend = root_blend_parameters(
            {
                "type": "fairing",
                "le": {"extension": 0.15, "angle_deg": 75.0, "fullness": 0.75},
                "te": {"extension": 0.20, "angle_deg": 90.0, "fullness": 0.65},
                "thickness_scale": 1.0,
            }
        )
        full_plan = _resolve_fairing_planform(
            profiles, full_blend, comp_mat, 0.25, 80.0, (0.0, -1.0, 0.0)
        )
        self.assertAlmostEqual(full_plan.le.y_wall, 0.0, delta=1e-4)
        with self.assertRaisesRegex(ValueError, "unknown keys \\['z_offset'\\]"):
            root_blend_parameters({"type": "fairing", **asdict(full_blend), "z_offset": -5.0})

    def test_a_single_surface_root_extension_closes_inside_its_sloped_body(self) -> None:
        """A fin's root extension reaches down its span until its closing section is all
        inside the tapering, rising tail cone, and the seat depth more."""
        from plugins.geometry.engine.lifting_surface_root_fairing import (
            ROOT_SEAT_DEPTH_MM,
            compute_root_transition_stations,
            new_root_fairing_geometry,
        )
        from plugins.geometry.engine.transforms import transform_matrix

        # A cone from radius 60 at the nose to 20 at x = 800, its axis rising to z = 30.
        def radius(x: float) -> float:
            return 60.0 - 40.0 * x / 800.0

        def axis_z(x: float) -> float:
            return 30.0 * x / 800.0

        fuselage = {
            "kind": "component",
            "id": "fuselage",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "loft": {"method": "ruled"},
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 120.0},
                                },
                                {
                                    "position": {"x": 800.0, "y": 0.0, "z": 30.0},
                                    "profile": {"type": "circle", "diameter": 40.0},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        # A fin rolled up, its root about 17 mm above the cone.
        fin = {
            "kind": "component",
            "id": "fin",
            "name": "Fin",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuselage",
            "transform": {
                "position": {"x": 520.0, "y": 0.0, "z": 70.0},
                "rotation": {"roll": 90.0, "pitch": 0.0, "yaw": 0.0},
            },
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 160.0,
                            "airfoil": "0010",
                        },
                        {
                            "position": {"x": 60.0, "y": 220.0, "z": 0.0},
                            "chord": 90.0,
                            "airfoil": "0010",
                        },
                    ]
                }
            },
        }
        profiles = fin["parameters"]["geometry"]["profiles"]
        providers = {
            "org.setuav.core:fuselage": build_fuselage_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        }
        for mode in ("straight", "continue_wing", "fairing"):
            with self.subTest(mode=mode):
                fairing = {
                    "kind": "component",
                    "id": "fin-root",
                    "name": "Root Extension",
                    "type": "org.setuav.core:root-fairing",
                    "attach_to": "fin",
                    "parameters": {"geometry": new_root_fairing_geometry(mode)},
                }
                stations = compute_root_transition_stations(
                    fin,
                    profiles,
                    fairing,
                    mirror=False,
                    parent_body=fuselage,
                    wing_world_matrix=transform_matrix(fin["transform"]),
                )
                self.assertGreaterEqual(len(stations), 2)
                self.assertLess(float(stations[0]["position"]["y"]), -17.0)

                scene = build_project_geometry(
                    ProjectDocument(Path("fin.suav"), {"components": [fuselage, fin, fairing]}),
                    providers,
                )
                (extension,) = [loft for loft in scene.lofts if loft.component_id == "fin:fin-root"]
                # How far inside the cone each point of the closing section is: the
                # shallowest by the seat depth.
                depths = [
                    radius(x) - math.hypot(y, z - axis_z(x))
                    for x, y, z in extension.sections[0].points
                ]
                self.assertGreater(min(depths), ROOT_SEAT_DEPTH_MM - 0.5)
                self.assertLess(min(depths), ROOT_SEAT_DEPTH_MM + 1.5)

        # A single surface attached to no body has nothing to reach.
        free_fin = {**fin, "attach_to": None}
        self.assertEqual(
            compute_root_transition_stations(
                free_fin,
                profiles,
                fairing,
                mirror=False,
                wing_world_matrix=transform_matrix(fin["transform"]),
            ),
            [],
        )

    def test_twist_location_pivot_rotation(self) -> None:
        """Verify that section transform rotates exactly around the chosen twist_location chord fraction."""
        from plugins.geometry.engine.transforms import section_transform, transform_point

        pos = {"x": 100.0, "y": 200.0, "z": 50.0}
        chord = 200.0
        sec_0 = {"position": pos, "rotation": {"x": 0.0, "y": 0.0, "z": 0.0}}
        sec_w = {
            "position": pos,
            "rotation": {"x": 0.0, "y": -5.0, "z": 0.0},
        }  # -5 deg pitch (washout)

        # 1. Test Quarter-Chord pivot (0.25)
        mat0_qc = section_transform(sec_0, chord=chord, twist_location=0.25)
        matw_qc = section_transform(sec_w, chord=chord, twist_location=0.25)
        p0_qc = transform_point(mat0_qc, (50.0, 0.0, 0.0))  # 0.25 * 200 = 50 mm
        pw_qc = transform_point(matw_qc, (50.0, 0.0, 0.0))
        self.assertAlmostEqual(p0_qc[0], pw_qc[0], places=4)
        self.assertAlmostEqual(p0_qc[1], pw_qc[1], places=4)
        self.assertAlmostEqual(p0_qc[2], pw_qc[2], places=4)

        # 2. Test Leading-Edge pivot (0.0)
        mat0_le = section_transform(sec_0, chord=chord, twist_location=0.0)
        matw_le = section_transform(sec_w, chord=chord, twist_location=0.0)
        p0_le = transform_point(mat0_le, (0.0, 0.0, 0.0))
        pw_le = transform_point(matw_le, (0.0, 0.0, 0.0))
        self.assertAlmostEqual(p0_le[0], pw_le[0], places=4)
        self.assertAlmostEqual(p0_le[1], pw_le[1], places=4)
        self.assertAlmostEqual(p0_le[2], pw_le[2], places=4)

        # 3. Test Trailing-Edge pivot (1.0)
        mat0_te = section_transform(sec_0, chord=chord, twist_location=1.0)
        matw_te = section_transform(sec_w, chord=chord, twist_location=1.0)
        p0_te = transform_point(mat0_te, (200.0, 0.0, 0.0))
        pw_te = transform_point(matw_te, (200.0, 0.0, 0.0))
        self.assertAlmostEqual(p0_te[0], pw_te[0], places=4)
        self.assertAlmostEqual(p0_te[1], pw_te[1], places=4)
        self.assertAlmostEqual(p0_te[2], pw_te[2], places=4)

    def test_wing_tip_caps_flat_round_sharp(self) -> None:
        """Verify that flat, round, and sharp wingtip caps generate correct 3D loft extensions."""
        wing_comp = {
            "id": "wing-test",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 0.0, "y": 500.0, "z": 0.0},
                            "chord": 100.0,
                            "airfoil": "0012",
                        },
                    ]
                }
            },
        }

        # 1. Default (flat) tip cap: exactly 1 loft with 2 sections
        lofts_flat = build_lifting_surface_geometry(wing_comp)
        self.assertEqual(len(lofts_flat), 1)
        self.assertEqual(len(lofts_flat[0].sections), 2)
        tip_flat_y = max(p[1] for p in lofts_flat[0].sections[-1].points)
        self.assertAlmostEqual(tip_flat_y, 500.0, places=2)

        # 2. Round tip cap with length 25 mm: returns main wing + dedicated bullnose tip cap loft
        wing_round = deepcopy(wing_comp)
        cap_round = _tip_cap(
            "wing-test",
            {
                "type": "round",
                "length": 25.0,
                "offset_x": 0.0,
            },
        )
        lofts_round = build_lifting_surface_geometry(wing_round, tip_cap=cap_round)
        self.assertEqual(len(lofts_round), 2)
        tip_cap_loft = lofts_round[1]
        self.assertEqual(tip_cap_loft.component_id, "wing-test:tip-cap")
        self.assertEqual(len(tip_cap_loft.sections), 17)
        all_y = [p[1] for sec in tip_cap_loft.sections for p in sec.points]
        self.assertAlmostEqual(min(all_y), 500.0, places=2)
        self.assertAlmostEqual(max(all_y), 525.0, places=2)

        # 3. Sharp tip cap with length 15 mm: returns main wing + dedicated sharp beveled tip cap loft
        wing_sharp = deepcopy(wing_comp)
        cap_sharp = _tip_cap(
            "wing-test",
            {
                "type": "sharp",
                "length": 15.0,
                "offset_x": 5.0,
            },
        )
        lofts_sharp = build_lifting_surface_geometry(wing_sharp, tip_cap=cap_sharp)
        self.assertEqual(len(lofts_sharp), 2)
        sharp_cap_loft = lofts_sharp[1]
        self.assertEqual(sharp_cap_loft.component_id, "wing-test:tip-cap")
        self.assertEqual(len(sharp_cap_loft.sections), 3)
        all_sharp_y = [p[1] for sec in sharp_cap_loft.sections for p in sec.points]
        self.assertAlmostEqual(min(all_sharp_y), 500.0, places=2)
        self.assertAlmostEqual(max(all_sharp_y), 515.0, places=2)

        # 4. Raked tip cap: straight TE, curved LE, tapered-fin & full-curvature smoothness
        wing_raked = deepcopy(wing_comp)
        cap_raked = _tip_cap(
            "wing-test",
            {
                "type": "raked",
                "length": 30.0,
                "tip_chord_ratio": 0.15,
                "le_curvature": 0.75,
            },
        )
        lofts_raked = build_lifting_surface_geometry(wing_raked, tip_cap=cap_raked)
        self.assertEqual(len(lofts_raked), 2)
        raked_loft = lofts_raked[1]
        self.assertEqual(raked_loft.component_id, "wing-test:tip-cap")
        self.assertEqual(len(raked_loft.sections), 17)
        self.assertTrue(raked_loft.closed_ends)
        root_pts = raked_loft.sections[0].points
        outer_pts = raked_loft.sections[-1].points
        self.assertAlmostEqual(root_pts[0][1], 500.0, places=2)
        self.assertAlmostEqual(outer_pts[0][1], 530.0, places=2)
        outer_chord = max(p[0] for p in outer_pts) - min(p[0] for p in outer_pts)
        # Tapered wing (200 -> 100 over 500 mm) extrapolates to c_avail = 94 mm at y = 530 mm.
        self.assertAlmostEqual(outer_chord, 0.15 * 94.0, delta=0.5)
        # Midpoint leading edge stays ahead of straight chord-line chamfer due to convex curvature.
        mid_pts = raked_loft.sections[8].points
        mid_y = mid_pts[0][1]
        mid_le_x = min(p[0] for p in mid_pts)
        root_le_x = min(p[0] for p in root_pts)
        outer_le_x = min(p[0] for p in outer_pts)
        linear_le_x = root_le_x + ((mid_y - 500.0) / 30.0) * (outer_le_x - root_le_x)
        self.assertLess(mid_le_x, linear_le_x)

        # Heavily tapered fin with le_curvature=1.0 must stay smoothly rounded, never pinched.
        fin_raked = deepcopy(wing_comp)
        fin_raked["parameters"]["geometry"]["profiles"] = [
            {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 200.0, "airfoil": "0012"},
            {"position": {"x": 48.1233, "y": 150.0, "z": 0.0}, "chord": 60.0, "airfoil": "0012"},
        ]
        cap_fin = _tip_cap(
            "wing-test",
            {
                "type": "raked",
                "length": 30.0,
                "tip_chord_ratio": 0.15,
                "le_curvature": 1.0,
            },
        )
        fin_lofts = build_lifting_surface_geometry(fin_raked, tip_cap=cap_fin)
        fin_main_loft, fin_loft = fin_lofts[0], fin_lofts[1]
        fin_outer_pts = fin_loft.sections[-1].points
        fin_outer_chord = max(p[0] for p in fin_outer_pts) - min(p[0] for p in fin_outer_pts)
        # Tapered fin extrapolates to c_avail = 32 mm, so ratio=0.15 gives ~4.8 mm outer chord.
        self.assertAlmostEqual(fin_outer_chord, 0.15 * 32.0, delta=0.5)
        fin_mid_y = fin_loft.sections[8].points[0][1]
        # With handle_k = 0.72 * 1.0, midpoint stays well below the sharp corner at y = 180 mm.
        self.assertLess(fin_mid_y, 175.0)
        self.assertGreater(fin_mid_y, 165.0)
        # Feature rails on the 64-point main fin must align cleanly with the raked tip cap at the
        # shared tip section (TE, upper 50%, LE, lower 50% — zero jump across the boundary).
        from setuav_studio.ui.viewport.loft_mesh import _sample_loop_point

        self.assertIsNotNone(fin_main_loft.feature_rails)
        main_tip_loop = fin_main_loft.sections[-1].points
        cap_root_loop = fin_loft.sections[0].points
        cap_n = len(cap_root_loop)
        cap_rails = tuple(float(int(f * cap_n) % cap_n) for f in (0.0, 0.25, 0.5, 0.75))
        for main_rail, cap_rail in zip(fin_main_loft.feature_rails or (), cap_rails, strict=True):
            p_main = _sample_loop_point(main_tip_loop, main_rail)
            p_cap = _sample_loop_point(cap_root_loop, cap_rail)
            self.assertAlmostEqual(p_main[0], p_cap[0], delta=0.05)
            self.assertAlmostEqual(p_main[1], p_cap[1], delta=0.05)
            self.assertAlmostEqual(p_main[2], p_cap[2], delta=0.05)

        # 5. Round/sharp tip caps must honor airfoil_shaping to stay flush with tip section
        wing_shaped = deepcopy(wing_round)
        wing_shaped["parameters"]["geometry"]["airfoil_shaping"] = {
            "thickness_scale": 2.0,
            "camber_scale": 1.0,
            "te_thickness": 0.0,
        }
        lofts_shaped = build_lifting_surface_geometry(wing_shaped, tip_cap=cap_round)
        wing_tip_zs = [p[2] for p in lofts_shaped[0].sections[-1].points]
        cap_upper_zs = [p[2] for p in lofts_shaped[1].sections[0].points]
        cap_lower_zs = [p[2] for p in lofts_shaped[1].sections[-1].points]
        self.assertAlmostEqual(max(cap_upper_zs), max(wing_tip_zs), places=2)
        self.assertAlmostEqual(min(cap_lower_zs), min(wing_tip_zs), places=2)

    def test_tip_cap_editor_switches_shapes(self) -> None:
        """The shape in General picks the parameters the Tip Cap editor shows and stores."""
        from plugins.geometry.engine.lifting_surface_tips import new_tip_cap_geometry

        wing_comp = self._winglet_wing()
        cap = _tip_cap("main-wing", new_tip_cap_geometry("round"), "main-wing-tip-cap")
        api, editor = self._tip_cap_editor([wing_comp, cap], cap)

        def geometry() -> dict[str, Any]:
            return cap["parameters"]["geometry"]

        self.assertIn("shape", self._table_rows(editor, editor.general_table))
        self.assertEqual(
            set(self._table_rows(editor, editor._tables["Cap"])), {"length", "offset_x"}
        )
        self.assertEqual(
            geometry(), {"anchor": "wing_tip", "type": "round", **asdict(TIP_CAP_DEFAULTS)}
        )

        length_row = self._table_rows(editor, editor._tables["Cap"])["length"]
        cell_widget(editor._tables["Cap"], length_row, 1, ExpressionPropertyCell).setValue(35.0)
        self.assertAlmostEqual(geometry()["length"], 35.0)

        # Round and sharp share their parameters, so switching keeps the edited length
        self._choose(editor, editor.general_table, "shape", "sharp")
        self.assertEqual(
            geometry(), {"anchor": "wing_tip", "type": "sharp", "length": 35.0, "offset_x": 0.0}
        )

        # A raked cap shows its own parameters
        self._choose(editor, editor.general_table, "shape", "raked")
        self.assertEqual(
            set(self._table_rows(editor, editor._tables["Cap"])),
            {"length", "tip_chord_ratio", "le_curvature"},
        )
        with self.assertRaisesRegex(ValueError, "Chord Ratio"):
            api.set_field(cap, "tip_chord_ratio", 1.5)

        # A winglet shows the winglet sections in place of the cap's
        self._choose(editor, editor.general_table, "shape", "winglet")
        self.assertEqual(winglet_parameters(geometry()), WINGLET_DEFAULTS)
        self.assertTrue(editor._sections["Cap"].isHidden())
        self.assertFalse(editor._sections["Geometry"].isHidden())
        lofts = build_lifting_surface_geometry(wing_comp, tip_cap=cap)
        self.assertEqual(lofts[-1].component_id, "main-wing:main-wing-tip-cap")

        api.undo()
        self.assertEqual(geometry()["type"], "raked")

    def _tip_cap_editor(self, components: list[dict[str, Any]], cap: dict[str, Any]) -> Any:
        """A Tip Cap editor of ``cap`` in a project of ``components``, with the
        geometry plugin active; the editor goes before the plugin does."""
        import shiboken6

        from plugins.geometry import AirframeDesignPlugin
        from plugins.geometry.ui.editors.tip_cap import TipCapEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)
        api._host.set_project(
            ProjectDocument(Path("/tmp/test_tip_caps.suav"), {"components": components})
        )
        editor = TipCapEditor(api, cap)
        self.addCleanup(shiboken6.delete, editor)
        return api, editor

    @staticmethod
    def _choose(editor: Any, table: Any, key: str, data: str) -> None:
        rows = {editor._property_key(table, row): row for row in range(table.rowCount())}
        combo = cell_widget(table, rows[key], 1, QComboBox)
        combo.setCurrentIndex(combo.findData(data))

    @staticmethod
    def _table_rows(editor: Any, table: Any) -> dict[str, int]:
        return {editor._property_key(table, row): row for row in range(table.rowCount())}

    @staticmethod
    def _winglet_component(
        winglet: WingletParameters, wing_id: str = "main-wing"
    ) -> dict[str, Any]:
        return _tip_cap(wing_id, {"type": "winglet", **asdict(winglet)}, f"{wing_id}-winglet")

    @staticmethod
    def _winglet_wing() -> dict[str, Any]:
        return {
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "sweep_location": 0.0,
                    "twist_location": 0.25,
                    "section_align": "xz",
                    "planform": {"active_drivers": ["span", "root_chord", "tip_chord"]},
                    "root": {"chord": 200.0, "airfoil": "0012"},
                    "sections": [
                        {
                            "span": 500.0,
                            "sweep": math.degrees(math.atan(60.0 / 500.0)),
                            "dihedral": 0.0,
                            "twist": 0.0,
                            "tip": {"chord": 120.0, "airfoil": "0012"},
                        },
                    ],
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 60.0, "y": 500.0, "z": 0.0},
                            "chord": 120.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }

    @staticmethod
    def _winglet_loft(
        tip_profile: dict[str, Any],
        winglet: WingletParameters,
        incoming_le_sweep_deg: float = 0.0,
        incoming_te_sweep_deg: float = 0.0,
    ) -> LoftGeometry | None:
        return build_winglet_loft(
            owner_id="wing",
            loft_id="wing:winglet",
            tip_profile=tip_profile,
            winglet=winglet,
            span_dir=1.0,
            incoming_le_sweep_deg=incoming_le_sweep_deg,
            incoming_te_sweep_deg=incoming_te_sweep_deg,
            twist_location=0.25,
            te_thickness=0.0,
            thickness_scale=1.0,
            camber_scale=1.0,
        )

    def test_winglet_geometry(self) -> None:
        """Verify build_winglet_loft generates correct curved/scimitar geometry."""
        tip_profile = {
            "chord": 100.0,
            "airfoil": "0012",
            "position": {"x": 0.0, "y": 500.0, "z": 0.0},
            "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
        }

        # Winglet canting from the wing plane to vertical (cant tip 90°)
        loft = self._winglet_loft(
            tip_profile,
            replace(
                WINGLET_DEFAULTS,
                winglet_height=100.0,
                cant_root=0.0,
                cant_tip=90.0,
                blend_radius=45.0,
                le_sweep_tip=30.0,
                te_sweep_tip=15.0,
                toe_root=0.0,
                toe_tip=0.0,
                root_chord_scale=1.0,
                tip_chord_scale=0.5,
            ),
        )
        self.assertIsNotNone(loft)
        assert loft is not None
        self.assertEqual(loft.component_id, "wing:winglet")
        self.assertEqual(len(loft.sections), 24)
        # All sections should have the same number of points
        pts_per_section = len(loft.sections[0].points)
        self.assertGreater(pts_per_section, 0)
        for sec in loft.sections:
            self.assertEqual(len(sec.points), pts_per_section)

        # Root section (s=0) should be centered on tip profile Y position (y=500)
        root_pts = loft.sections[0].points
        root_ys = [p[1] for p in root_pts]
        root_mean_y = sum(root_ys) / len(root_ys)
        self.assertAlmostEqual(root_mean_y, 500.0, delta=1.0)

        # Trailing-edge closure wall must walk monotonically from lower TE (index 56) up to upper TE (index 0)
        wall_zs = [p[2] for p in root_pts[56:]]
        self.assertEqual(wall_zs, sorted(wall_zs))
        self.assertAlmostEqual(root_pts[-1][2], root_pts[0][2], places=6)

        # Tip section (s=100) fully vertical cant=90° → Y barely changes, Z increases
        tip_zs = [p[2] for p in loft.sections[-1].points]
        root_zs = [p[2] for p in loft.sections[0].points]
        self.assertGreater(max(tip_zs), max(root_zs))

        # Zero winglet_height → None
        none_loft = self._winglet_loft(tip_profile, replace(WINGLET_DEFAULTS, winglet_height=0.0))
        self.assertIsNone(none_loft)

        # Curved scimitar winglet with independent LE/TE curves and thickness taper
        scimitar_loft = self._winglet_loft(
            tip_profile,
            replace(
                WINGLET_DEFAULTS,
                winglet_height=140.0,
                cant_root=0.0,
                cant_tip=85.0,
                blend_radius=50.0,
                match_wing_tangent=True,
                le_sweep_tip=55.0,
                le_curvature=10.0,
                te_sweep_tip=-15.0,
                te_curvature=-8.0,
                toe_root=0.0,
                toe_tip=-2.0,
                tip_thickness_scale=0.6,
            ),
            incoming_le_sweep_deg=10.0,
            incoming_te_sweep_deg=5.0,
        )
        self.assertIsNotNone(scimitar_loft)
        assert scimitar_loft is not None
        self.assertEqual(len(scimitar_loft.sections), 24)

        # Blended cant check: root section should emerge in span direction (near Y=500)
        # Mid/tip sections should reach higher Z smoothly
        mid_z = max(p[2] for p in scimitar_loft.sections[len(scimitar_loft.sections) // 2].points)
        tip_scimitar_z = max(p[2] for p in scimitar_loft.sections[-1].points)
        self.assertGreater(tip_scimitar_z, mid_z)
        self.assertGreater(mid_z, max(root_zs))

        # Thickness check at root section (in Z since cant_root=0 is horizontal)
        root_thickness_z = max(p[2] for p in scimitar_loft.sections[0].points) - min(
            p[2] for p in scimitar_loft.sections[0].points
        )
        self.assertGreater(root_thickness_z, 5.0)

    def test_winglet_editor_shows_the_values_the_preview_draws(self) -> None:
        """Every winglet value TipCapEditor displays is the one the preview builds from."""
        from setuav_studio.units import get_unit_manager

        winglet = WingletParameters(
            winglet_height=110.0,
            match_wing_tangent=False,
            cant_root=10.0,
            cant_tip=70.0,
            blend_radius=35.0,
            le_sweep_root=25.0,
            le_sweep_tip=50.0,
            le_curvature=4.0,
            te_sweep_root=12.0,
            te_sweep_tip=18.0,
            te_curvature=-3.0,
            toe_root=1.0,
            toe_tip=-2.5,
            root_chord_scale=0.9,
            tip_chord_scale=0.4,
            tip_thickness_scale=0.65,
        )
        wing_comp = self._winglet_wing()
        wl_comp = self._winglet_component(winglet)
        _api, editor = self._tip_cap_editor([wing_comp, wl_comp], wl_comp)

        all_rows: dict[str, tuple[Any, int]] = {}
        for tbl in editor.property_tables:
            for key, row in self._table_rows(editor, tbl).items():
                all_rows[key] = (tbl, row)

        winglet_keys = {field.name for field in fields(WingletParameters)} - {
            "tip_cap",
            "tip_cap_length",
        }
        self.assertEqual(
            set(all_rows) - {"projected_height", "projected_span"},
            winglet_keys,
        )
        displayed: dict[str, Any] = {
            key: cell_widget(all_rows[key][0], all_rows[key][1], 1, ExpressionPropertyCell).value()
            for key in winglet_keys - {"match_wing_tangent"}
        }
        mt_tbl, mt_row = all_rows["match_wing_tangent"]
        displayed["match_wing_tangent"] = (
            cell_widget(mt_tbl, mt_row, 1, QComboBox).currentData() == "True"
        )
        shown = WingletParameters(**displayed)
        self.assertEqual(shown, winglet_parameters(wl_comp["parameters"]["geometry"]))

        # The preview loft is exactly the winglet built from the displayed values
        preview = build_lifting_surface_geometry(wing_comp, tip_cap=wl_comp)[-1]
        tip_profile = wing_comp["parameters"]["geometry"]["profiles"][-1]
        from_editor = self._winglet_loft(tip_profile, shown)
        assert from_editor is not None
        self.assertEqual(preview.component_id, "main-wing:main-wing-winglet")
        self.assertEqual(preview.owner_id, "main-wing-winglet")
        self.assertEqual(preview.sections, from_editor.sections)

        # Projected metrics display converts cleanly via read-only ExpressionPropertyCell
        units = get_unit_manager()
        units.set_active_preset("si")
        try:
            units.set_display_unit("length", "in")
            units.units_changed.emit()
            h_cell = cell_widget(*all_rows["projected_height"], 1, ExpressionPropertyCell)
            s_cell = cell_widget(*all_rows["projected_span"], 1, ExpressionPropertyCell)
            self.assertEqual(h_cell.unit_label.text(), "in")
            self.assertEqual(s_cell.unit_label.text(), "in")
        finally:
            units.set_active_preset("si")
            units.units_changed.emit()

    def test_root_fairing_and_winglet_creation_cardinality_and_editors(self) -> None:
        """Context menu creation requires body attachment for root fairing, enforces max 1, and editors undo cleanly."""
        from plugins.geometry import AirframeDesignPlugin
        from plugins.geometry.components import RootFairing, TipCap
        from plugins.geometry.ui.creation import AirframeCreationController
        from plugins.geometry.ui.editors.root_fairing import RootFairingEditor

        fuselage = {
            "kind": "component",
            "id": "fuselage",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 80.0},
                                },
                                {
                                    "position": {"x": 600.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 80.0},
                                },
                            ]
                        }
                    ]
                }
            },
        }
        wing_comp = self._winglet_wing()
        api = studio_api_with_ui()
        doc = ProjectDocument(
            Path("/tmp/test_subparts.suav"), {"components": [fuselage, wing_comp]}
        )
        api._host.set_project(doc)
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        self.addCleanup(lambda: manager.deactivate(plugin.id))

        ctrl = AirframeCreationController(api)
        # Detached wing cannot add Root Extension (in the context menu's Add submenu).
        detached_add = {item.title: item for item in ctrl.component_menu_items(wing_comp)}
        self.assertTrue(all(item.adds for item in detached_add.values()))
        self.assertFalse(detached_add["Root Extension"].enabled)
        ctrl.add_root_fairing("main-wing")
        self.assertEqual(len(doc.data["components"]), 2)

        # Attach wing to fuselage (at y = 100 mm outboard of 40 mm fuselage radius).
        wing_comp["attach_to"] = "fuselage"
        wing_comp["transform"] = {"position": {"x": 200.0, "y": 100.0, "z": 0.0}}
        ctrl.add_root_fairing("main-wing")
        ctrl.add_tip_cap("main-wing")
        self.assertEqual(len(doc.data["components"]), 4)

        # Second creation on same lifting surface is rejected (max 1 of each).
        ctrl.add_root_fairing("main-wing")
        ctrl.add_tip_cap("main-wing")
        self.assertEqual(len(doc.data["components"]), 4)

        menu_add = {item.title: item for item in ctrl.component_menu_items(wing_comp)}
        self.assertFalse(menu_add["Root Extension"].enabled)
        self.assertFalse(menu_add["Tip Cap"].enabled)

        rf_comp = next(
            c for c in doc.data["components"] if c["type"] == "org.setuav.core:root-fairing"
        )
        wl_comp = next(c for c in doc.data["components"] if c["type"] == "org.setuav.core:tip-cap")
        # Pure geometry continuations carry no independent transform, mass, or envelope.
        for subpart in (rf_comp, wl_comp):
            self.assertNotIn("transform", subpart)
            self.assertNotIn("mass", subpart)
            self.assertNotIn("envelope", subpart)

        # PropertiesPanel renders parameters-only editor (no Transform/Envelope/Mass tabs) for
        # Root Fairing and Tip Cap, while keeping full tabs for Lifting Surface.
        import shiboken6
        from PySide6.QtWidgets import QTabWidget

        from plugins.geometry.ui.editors.tip_cap import TipCapEditor
        from setuav_studio.ui.panels.properties import PropertiesPanel

        panel = PropertiesPanel(api)
        self.addCleanup(shiboken6.delete, panel)
        panel.set_selection(wing_comp)
        self.assertIsInstance(panel._current_widget, QTabWidget)
        panel.set_selection(rf_comp)
        self.assertIsInstance(panel._current_widget, RootFairingEditor)
        panel.set_selection(wl_comp)
        self.assertIsInstance(panel._current_widget, TipCapEditor)

        fairing: Any = RootFairing(rf_comp)
        self.assertEqual(fairing.fairing_type, "fairing")
        self.assertIn("le_extension", {f.key for f in RootFairing.fields_of(rf_comp)})
        cap: Any = TipCap(wl_comp)
        self.assertEqual(cap.shape, "round")
        self.assertIn("length", {f.key for f in TipCap.fields_of(wl_comp)})

        # RootFairingEditor switches between fairing, straight, and continue_wing with undo/redo.
        editor = RootFairingEditor(api, rf_comp)
        self.addCleanup(shiboken6.delete, editor)
        # The shape is the extension's main choice, in General.
        self.assertEqual(
            list(self._table_rows(editor, editor.general_table)),
            ["name", "type", "attach_to", "fairing_type"],
        )
        self.assertEqual(
            list(self._table_rows(editor, editor.le_table)),
            ["le_extension", "le_angle_deg", "le_fullness", "le_z_offset"],
        )
        api.set_field(rf_comp, "te_z_offset", -4.0)
        self.assertEqual(rf_comp["parameters"]["geometry"]["te"]["z_offset"], -4.0)
        self._choose(editor, editor.general_table, "fairing_type", "straight")
        self.assertEqual(rf_comp["parameters"]["geometry"]["type"], "straight")
        self.assertIn("direction", self._table_rows(editor, editor.properties_table))
        self._choose(editor, editor.properties_table, "direction", "follow_dihedral")
        self.assertEqual(rf_comp["parameters"]["geometry"]["direction"], "follow_dihedral")
        with self.assertRaisesRegex(KeyError, "blend_span"):
            api.set_field(rf_comp, "blend_span", 10.0)
        self._choose(editor, editor.general_table, "fairing_type", "continue_wing")
        self.assertEqual(rf_comp["parameters"]["geometry"]["type"], "continue_wing")
        # A continuous extension has no fields of its own.
        self.assertTrue(editor._transition_section.isHidden())
        api.undo()
        self.assertEqual(rf_comp["parameters"]["geometry"]["type"], "straight")
        api.undo()
        api.undo()
        self.assertEqual(rf_comp["parameters"]["geometry"]["type"], "fairing")
        api.redo()
        self.assertEqual(rf_comp["parameters"]["geometry"]["type"], "straight")

    def test_tip_cap_fields_follow_its_shape_and_are_checked(self) -> None:
        """A tip cap's fields are its shape's; a winglet's projected size is measured."""
        from plugins.geometry.engine.lifting_surface_tips import new_tip_cap_geometry

        wing_comp = self._winglet_wing()
        cap = _tip_cap("main-wing", new_tip_cap_geometry("winglet"), "main-wing-tip-cap")
        api, _editor = self._tip_cap_editor([wing_comp, cap], cap)
        wing_geometry = wing_comp["parameters"]["geometry"]
        height, span = compute_winglet_projected_dimensions(
            WINGLET_DEFAULTS, tip_airfoil(wing_geometry), wing_geometry["profiles"][-1]["chord"]
        )
        self.assertAlmostEqual(api.get_field(cap, "projected_height"), height)
        self.assertAlmostEqual(api.get_field(cap, "projected_span"), span)
        with self.assertRaisesRegex(ValueError, "Projected Height"):
            api.set_field(cap, "projected_height", 10.0)
        with self.assertRaisesRegex(KeyError, "le_sweep_root"):
            api.set_field(cap, "le_sweep_root", 10.0)
        api.set_field(cap, "match_wing_tangent", False)
        api.set_field(cap, "le_sweep_root", 10.0)
        self.assertEqual(cap["parameters"]["geometry"]["le_sweep_root"], 10.0)
        with self.assertRaisesRegex(ValueError, "true or false"):
            api.set_field(cap, "match_wing_tangent", "no")
        api.set_field(cap, "shape", "round")
        self.assertEqual(
            cap["parameters"]["geometry"],
            {"anchor": "wing_tip", "type": "round", **asdict(TIP_CAP_DEFAULTS)},
        )
        with self.assertRaisesRegex(KeyError, "winglet_height"):
            api.set_field(cap, "winglet_height", 100.0)

    def test_a_root_extension_follows_the_sections_dihedral_to_the_plane(self) -> None:
        from plugins.geometry.engine.lifting_surface_root_fairing import (
            compute_root_transition_stations,
            new_root_fairing_geometry,
        )
        from plugins.geometry.engine.transforms import transform_matrix, transform_point

        rise = math.tan(math.radians(10.0))
        profiles = [
            {
                "position": {"x": 0.2 * y, "y": y, "z": y * rise},
                "chord": 200.0,
                "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                "airfoil": "0012",
            }
            for y in (0.0, 600.0)
        ]
        for shape, roll in (("straight", 0.0), ("straight", 20.0), ("continue_wing", 20.0)):
            with self.subTest(shape=shape, roll=roll):
                transform = {"position": {"y": 60.0}, "rotation": {"roll": roll}}
                wing = {"id": "wing", "transform": transform}
                geometry = new_root_fairing_geometry(shape, {"direction": "follow_dihedral"})
                extension = {"parameters": {"geometry": geometry}}
                inner = compute_root_transition_stations(wing, profiles, extension, mirror=True)[0]
                position = inner["position"]
                closing = transform_point(
                    transform_matrix(transform), (position["x"], position["y"], position["z"])
                )
                self.assertAlmostEqual(closing[1], 0.0, places=6)
                self.assertAlmostEqual(
                    closing[2], -60.0 * math.tan(math.radians(10.0 + roll)), places=6
                )

    def test_a_winglets_projected_size_is_that_of_its_loft(self) -> None:
        geometry = self._winglet_wing()["parameters"]["geometry"]
        tip = geometry["profiles"][-1]
        # A blend too tight for the thickness of the wing tip is drawn wider.
        for blend_radius in (0.0, 20.0, 60.0):
            with self.subTest(blend_radius=blend_radius):
                winglet = replace(WINGLET_DEFAULTS, blend_radius=blend_radius, toe_tip=0.0)
                loft = self._winglet_loft(tip, winglet)
                assert loft is not None
                first, last = (min(loft.sections[index].points) for index in (0, -1))
                height, span = compute_winglet_projected_dimensions(
                    winglet, tip_airfoil(geometry), tip["chord"]
                )
                self.assertAlmostEqual(height, last[2] - first[2], delta=1.0)
                self.assertAlmostEqual(span, last[1] - first[1], delta=1.0)

    def test_winglet_match_wing_tangent(self) -> None:
        """Matched winglets continue the wing edges; unmatched ones use their root sweeps."""
        winglet = replace(
            WINGLET_DEFAULTS,
            le_sweep_root=30.0,
            le_sweep_tip=50.0,
            te_sweep_root=-10.0,
            te_sweep_tip=20.0,
        )
        self.assertEqual(
            winglet_sweep_angles(replace(winglet, match_wing_tangent=True), 7.0, 3.0),
            (7.0, 50.0, 3.0, 20.0),
        )
        self.assertEqual(
            winglet_sweep_angles(replace(winglet, match_wing_tangent=False), 7.0, 3.0),
            (30.0, 50.0, -10.0, 20.0),
        )

        def winglet_sections(match: bool, le_root: float, te_root: float) -> Any:
            wl = self._winglet_component(
                replace(
                    winglet,
                    match_wing_tangent=match,
                    le_sweep_root=le_root,
                    te_sweep_root=te_root,
                )
            )
            return build_lifting_surface_geometry(self._winglet_wing(), tip_cap=wl)[-1].sections

        # Matched: the root sweeps are not used
        self.assertEqual(winglet_sections(True, 30.0, -10.0), winglet_sections(True, 0.0, 15.0))
        # Unmatched: the root sweeps shape the winglet
        self.assertNotEqual(
            winglet_sections(False, 30.0, -10.0), winglet_sections(False, 0.0, 15.0)
        )

        # TipCapEditor hides the root sweeps while matching the wing tangent
        wing_comp = self._winglet_wing()
        wl_comp = self._winglet_component(winglet)
        _api, editor = self._tip_cap_editor([wing_comp, wl_comp], wl_comp)
        self.assertNotIn("le_sweep_root", self._table_rows(editor, editor._tables["Leading Edge"]))
        self.assertNotIn("te_sweep_root", self._table_rows(editor, editor._tables["Trailing Edge"]))

        self._choose(editor, editor._tables["Geometry"], "match_wing_tangent", "False")
        self.assertFalse(wl_comp["parameters"]["geometry"]["match_wing_tangent"])
        le_rows = self._table_rows(editor, editor._tables["Leading Edge"])
        te_rows = self._table_rows(editor, editor._tables["Trailing Edge"])
        self.assertEqual(
            cell_widget(
                editor._tables["Leading Edge"], le_rows["le_sweep_root"], 1, ExpressionPropertyCell
            ).value(),
            30.0,
        )
        self.assertEqual(
            cell_widget(
                editor._tables["Trailing Edge"], te_rows["te_sweep_root"], 1, ExpressionPropertyCell
            ).value(),
            -10.0,
        )

    def test_tip_caps_must_hold_exactly_their_parameters(self) -> None:
        winglet = {"anchor": "wing_tip", "type": "winglet", **asdict(WINGLET_DEFAULTS)}

        missing = {key: value for key, value in winglet.items() if key != "toe_tip"}
        with self.assertRaisesRegex(ValueError, "Winglet tip cap is missing key 'toe_tip'"):
            winglet_parameters(missing)

        with self.assertRaisesRegex(ValueError, "Winglet tip cap has unknown key 'cant_angle'"):
            winglet_parameters({**winglet, "cant_angle": 50.0})

        with self.assertRaisesRegex(ValueError, "'match_wing_tangent' must be true or false"):
            winglet_parameters({**winglet, "match_wing_tangent": 1})

        wing = self._winglet_wing()
        with self.assertRaisesRegex(ValueError, "Round tip cap is missing key 'offset_x'"):
            build_lifting_surface_geometry(
                wing, tip_cap=_tip_cap("main-wing", {"type": "round", "length": 20.0})
            )

        with self.assertRaisesRegex(ValueError, "Unknown tip cap type 'bevel'"):
            build_lifting_surface_geometry(wing, tip_cap=_tip_cap("main-wing", {"type": "bevel"}))

        # Backwards compatibility: older winglet geometries without tip_cap keys still load
        legacy = {k: v for k, v in winglet.items() if k not in ("tip_cap", "tip_cap_length")}
        parsed_legacy = winglet_parameters(legacy)
        self.assertEqual(parsed_legacy.tip_cap, "none")
        self.assertEqual(parsed_legacy.tip_cap_length, 0.0)

        with self.assertRaisesRegex(ValueError, "'tip_cap' must be one of"):
            winglet_parameters({**winglet, "tip_cap": "flat"})

    def test_winglet_tip_cap_builds_conformal_cap_without_overhang(self) -> None:
        wing = self._winglet_wing()
        tip_profile = wing["parameters"]["geometry"]["profiles"][-1]
        swept_wl = replace(
            WINGLET_DEFAULTS,
            winglet_height=70.0,
            blend_radius=0.0,
            cant_root=0.0,
            cant_tip=45.0,
            le_sweep_tip=76.0,
            te_sweep_tip=5.0,
            tip_chord_scale=0.2,
            tip_thickness_scale=0.5,
        )
        base = self._winglet_loft(tip_profile, swept_wl)
        rounded_cap = build_winglet_tip_cap_loft(
            "main-wing",
            tip_profile,
            replace(swept_wl, tip_cap="round", tip_cap_length=0.0),
            span_dir=1.0,
            incoming_le_sweep_deg=0.0,
            incoming_te_sweep_deg=0.0,
            twist_location=0.25,
            te_thickness=0.0,
            thickness_scale=1.0,
            camber_scale=1.0,
            loft_id="main-wing:wl:cap",
        )
        sharp_cap = build_winglet_tip_cap_loft(
            "main-wing",
            tip_profile,
            replace(swept_wl, tip_cap="sharp", tip_cap_length=6.0),
            span_dir=1.0,
            incoming_le_sweep_deg=0.0,
            incoming_te_sweep_deg=0.0,
            twist_location=0.25,
            te_thickness=0.0,
            thickness_scale=1.0,
            camber_scale=1.0,
            loft_id="main-wing:wl:cap",
        )
        assert base is not None and rounded_cap is not None and sharp_cap is not None
        self.assertEqual(len(rounded_cap.sections), 17)
        self.assertEqual(len(sharp_cap.sections), 3)
        base_xs = [pt[0] for sec in base.sections for pt in sec.points]
        cap_xs = [pt[0] for sec in rounded_cap.sections for pt in sec.points]
        # Conformal cap stays strictly within the winglet's LE/TE bounds (no backward horn).
        self.assertLessEqual(max(cap_xs), max(base_xs) + 0.5)
        self.assertGreaterEqual(min(cap_xs), min(base_xs) - 0.5)
        base_max_z = max(pt[2] for sec in base.sections for pt in sec.points)
        round_max_z = max(pt[2] for sec in rounded_cap.sections for pt in sec.points)
        sharp_max_z = max(pt[2] for sec in sharp_cap.sections for pt in sec.points)
        self.assertGreater(round_max_z, base_max_z + 0.2)
        self.assertGreater(sharp_max_z, base_max_z + 2.5)
        sharp_xs = [pt[0] for sec in sharp_cap.sections for pt in sec.points]
        self.assertLessEqual(max(sharp_xs), max(base_xs) + 1.0)

    def test_tip_cap_editor_refreshes_on_undo_redo(self) -> None:
        wing_comp = self._winglet_wing()
        cap = _tip_cap("main-wing", {"type": "round", "length": 30.0, "offset_x": 0.0})
        api, editor = self._tip_cap_editor([wing_comp, cap], cap)

        def geometry() -> dict[str, Any]:
            return cap["parameters"]["geometry"]

        length_row = self._table_rows(editor, editor._tables["Cap"])["length"]
        length_cell = cell_widget(editor._tables["Cap"], length_row, 1, ExpressionPropertyCell)
        self.assertAlmostEqual(length_cell.value(), 30.0)

        length_cell.setValue(45.0)
        self.assertAlmostEqual(geometry()["length"], 45.0)

        api.undo()
        self.assertAlmostEqual(
            cell_widget(editor._tables["Cap"], length_row, 1, ExpressionPropertyCell).value(),
            30.0,
        )

        # Switch to a raked tip cap, verify its 3 fields, edit tip_chord_ratio with a formula.
        self._choose(editor, editor.general_table, "shape", "raked")
        self.assertEqual(
            geometry(),
            {
                "anchor": "wing_tip",
                "type": "raked",
                "length": 30.0,
                "tip_chord_ratio": 0.15,
                "le_curvature": 0.75,
            },
        )
        raked_rows = self._table_rows(editor, editor._tables["Cap"])
        self.assertIn("tip_chord_ratio", raked_rows)
        self.assertIn("le_curvature", raked_rows)
        ratio = cell_widget(
            editor._tables["Cap"], raked_rows["tip_chord_ratio"], 1, ExpressionPropertyCell
        )
        ratio.line_edit.setText("= 0.25 + 0.15")
        ratio._commit_line_edit(force=True)
        self.assertAlmostEqual(geometry()["tip_chord_ratio"], 0.4)
        self.assertEqual(api.field_formula(cap, "tip_chord_ratio"), "= 0.25 + 0.15")

    def test_wing_fuselage_root_fillet_bare_fairing_asymmetric_vtail_and_detached(self) -> None:
        """Wing-fuselage intersection fillet works for bare, blended, asymmetric, and V-tail wings."""
        from plugins.geometry.engine import (
            build_fuselage_geometry,
            build_lifting_surface_geometry,
            build_project_geometry,
            new_root_fairing_geometry,
            root_fillet_parameters,
        )

        # Validation checks
        self.assertIsNone(root_fillet_parameters({}))
        self.assertIsNone(
            root_fillet_parameters({"root_fillet": {"upper_radius": 0.0, "lower_radius": 0.0}})
        )
        with self.assertRaises(ValueError):
            root_fillet_parameters({"root_fillet": {"upper_radius": -2.0, "lower_radius": 5.0}})

        fuselage = {
            "kind": "component",
            "id": "fuselage",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "loft": {"method": "smooth"},
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 40.0},
                                },
                                {
                                    "position": {"x": 350.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 110.0},
                                },
                                {
                                    "position": {"x": 850.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 50.0},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        providers = {
            "org.setuav.core:fuselage": build_fuselage_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        }

        def make_wing(
            *,
            z: float = 0.0,
            roll: float = 0.0,
            upper_r: float = 8.0,
            lower_r: float = 12.0,
        ) -> dict[str, Any]:
            return {
                "kind": "component",
                "id": "main-wing",
                "name": "Main Wing",
                "type": "org.setuav.core:lifting-surface",
                "transform": {
                    "position": {"x": 260.0, "y": 0.0, "z": z},
                    "rotation": {"roll": roll, "pitch": 0.0, "yaw": 0.0},
                },
                "mirror": "XZ",
                "parameters": {
                    "geometry": {
                        "root_fillet": {
                            "upper_radius": upper_r,
                            "lower_radius": lower_r,
                        },
                        "profiles": [
                            {
                                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "chord": 200.0,
                                "airfoil": "2412",
                            },
                            {
                                "position": {"x": 10.0, "y": 500.0, "z": 0.0},
                                "chord": 150.0,
                                "airfoil": "2412",
                            },
                        ],
                    }
                },
            }

        # 1. Bare wing with asymmetric upper/lower radii: fillet is stitched directly onto
        #    the trimmed inboard wing loft AND fuselage gets a zero-crack trimmed SurfaceMeshGeometry.
        bare_wing = make_wing(upper_r=6.0, lower_r=14.0)
        bare_scene = build_project_geometry(
            ProjectDocument(Path("bare.suav"), {"components": [fuselage, bare_wing]}),
            providers,
            include_root_fillets=True,
        )
        stbd = next(
            loft
            for loft in bare_scene.lofts
            if loft.component_id == "main-wing" and loft.start_normals is not None
        )
        port = next(
            loft
            for loft in bare_scene.lofts
            if loft.component_id == "main-wing:mirror" and loft.start_normals is not None
        )
        self.assertEqual(stbd.owner_id, "main-wing")
        self.assertGreater(stbd.wire_start_section, 8)
        fillet_end = stbd.wire_start_section
        # Fuselage loft becomes wireframe-only while trimmed SurfaceMeshGeometry supplies the solid.
        fuse_loft = next(loft for loft in bare_scene.lofts if loft.component_id == "fuselage")
        self.assertFalse(fuse_loft.solid)
        self.assertTrue(fuse_loft.wireframe)
        self.assertEqual(len(bare_scene.meshes), 1)
        fuse_mesh = bare_scene.meshes[0]
        self.assertEqual(fuse_mesh.component_id, "fuselage")
        # Every seam vertex of stbd & port fillets appears directly in the trimmed fuselage mesh!
        mesh_pts = {
            (round(p[0], 3), round(p[1], 3), round(p[2], 3))
            for tri in fuse_mesh.triangles
            for p in tri
        }
        for p in stbd.sections[0].points:
            self.assertIn((round(p[0], 3), round(p[1], 3), round(p[2], 3)), mesh_pts)
        # Mirror symmetry in Y across the fillet section rings [0 .. fillet_end]
        stbd_ys = [p[1] for sec in stbd.sections[: fillet_end + 1] for p in sec.points]
        port_ys = [p[1] for sec in port.sections[: fillet_end + 1] for p in sec.points]
        self.assertAlmostEqual(min(stbd_ys), -max(port_ys), delta=1e-3)
        self.assertAlmostEqual(max(stbd_ys), -min(port_ys), delta=1e-3)
        # TE (u=0) tapers smoothly to zero width across the fillet arc
        self.assertAlmostEqual(
            stbd.sections[0].points[0][0], stbd.sections[fillet_end].points[0][0], delta=1e-3
        )
        self.assertAlmostEqual(
            stbd.sections[0].points[0][1], stbd.sections[fillet_end].points[0][1], delta=1e-3
        )
        # Lower fillet arc (R=14) is strictly wider than upper fillet arc (R=6)
        upper_idx = len(stbd.sections[0].points) // 4
        lower_idx = (3 * len(stbd.sections[0].points)) // 4
        upper_span = math.dist(
            stbd.sections[0].points[upper_idx], stbd.sections[fillet_end].points[upper_idx]
        )
        lower_span = math.dist(
            stbd.sections[0].points[lower_idx], stbd.sections[fillet_end].points[lower_idx]
        )
        self.assertGreater(lower_span, upper_span + 4.0)

        # 2. Offset wing WITH Root Fairing (inboard fairing) expands fillet X extent along the flared fairing
        offset_wing = make_wing(upper_r=6.0, lower_r=14.0)
        offset_wing["attach_to"] = "fuselage"
        offset_wing["transform"]["position"]["y"] = 140.0
        fairing = {
            "kind": "component",
            "id": "main-wing-rf",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    **new_root_fairing_geometry("fairing"),
                    "le": {"extension": 0.35, "angle_deg": 45.0, "fullness": 0.7},
                    "te": {"extension": 0.45, "angle_deg": 45.0, "fullness": 0.7},
                }
            },
        }
        blend_scene = build_project_geometry(
            ProjectDocument(Path("blend.suav"), {"components": [fuselage, offset_wing, fairing]}),
            providers,
            include_root_fillets=True,
        )
        blend_stbd = next(
            loft
            for loft in blend_scene.lofts
            if loft.component_id == "main-wing" and loft.start_normals is not None
        )
        bare_xs = [p[0] for sec in stbd.sections[: fillet_end + 1] for p in sec.points]
        blend_xs = [p[0] for sec in blend_stbd.sections[: fillet_end + 1] for p in sec.points]
        self.assertLess(min(blend_xs), min(bare_xs) - 5.0)
        self.assertGreater(max(blend_xs), max(bare_xs) + 5.0)

        # 3. One-sided fillet (upper=0, lower=12): upper mid-chord stays collapsed on intersection
        lower_only_wing = make_wing(upper_r=0.0, lower_r=12.0)
        lo_scene = build_project_geometry(
            ProjectDocument(Path("lo.suav"), {"components": [fuselage, lower_only_wing]}),
            providers,
            include_root_fillets=True,
        )
        lo_stbd = next(
            loft
            for loft in lo_scene.lofts
            if loft.component_id == "main-wing" and loft.start_normals is not None
        )
        upper_gap = math.dist(
            lo_stbd.sections[0].points[upper_idx], lo_stbd.sections[fillet_end].points[upper_idx]
        )
        lower_gap = math.dist(
            lo_stbd.sections[0].points[lower_idx], lo_stbd.sections[fillet_end].points[lower_idx]
        )
        self.assertLess(upper_gap, 1e-4)
        self.assertGreater(lower_gap, 8.0)

        # 4. V-tail (45° dihedral) intersecting fuselage produces bilateral stitched fillets
        vtail = make_wing(z=5.0, roll=45.0, upper_r=6.0, lower_r=6.0)
        vt_scene = build_project_geometry(
            ProjectDocument(Path("vt.suav"), {"components": [fuselage, vtail]}),
            providers,
            include_root_fillets=True,
        )
        vt_fillets = [loft for loft in vt_scene.lofts if loft.start_normals is not None]
        self.assertEqual(len(vt_fillets), 2)
        self.assertEqual(len(vt_scene.meshes), 1)

        # 5. Detached parasol wing above fuselage produces no fillets and keeps fuselage uncut
        parasol = make_wing(z=200.0, upper_r=8.0, lower_r=8.0)
        par_scene = build_project_geometry(
            ProjectDocument(Path("par.suav"), {"components": [fuselage, parasol]}),
            providers,
            include_root_fillets=True,
        )
        self.assertEqual(
            [loft for loft in par_scene.lofts if loft.start_normals is not None],
            [],
        )
        self.assertEqual(len(par_scene.meshes), 0)

        # 6. Live viewport default (include_root_fillets=False) skips fillet & trim.
        default_scene = build_project_geometry(
            ProjectDocument(Path("default.suav"), {"components": [fuselage, bare_wing]}),
            providers,
        )
        self.assertEqual(default_scene.meshes, ())
        self.assertEqual(
            [loft for loft in default_scene.lofts if loft.start_normals is not None],
            [],
        )

    def test_added_control_surfaces_keep_unique_ids(self) -> None:
        from plugins.geometry.creators import wing_geometry
        from plugins.geometry.plugin import AirframeDesignPlugin
        from plugins.geometry.ui.creation import AirframeCreationController
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(plugin.deactivate, api)

        wing = {
            "kind": "component",
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "mirror": "XZ",
            "parameters": {"geometry": wing_geometry(500.0, 200.0, 120.0, "2412")},
        }
        doc = ProjectDocument(Path("cs-ids.suav"), {"components": [wing]})
        api._host.set_project(doc)
        ctrl = AirframeCreationController(api)

        def control_surface_ids() -> list[str]:
            return [
                c["id"]
                for c in doc.data["components"]
                if c["type"] == "org.setuav.core:control-surface"
            ]

        # Add two, delete the first, add a third -> IDs must all stay unique.
        ctrl.add_control_surface("main-wing")
        ctrl.add_control_surface("main-wing")
        api.delete_components([control_surface_ids()[0]], "Delete control surface")
        ctrl.add_control_surface("main-wing")
        ids = control_surface_ids()
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(ids), len(set(ids)))

    def test_root_fillet_overlay_curves_and_cad_strips_wrap_leading_edge(self) -> None:
        from plugins.geometry.engine.data import LoftGeometry, Section
        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from plugins.geometry.engine.lifting_surface_geometry import (
            build_lifting_surface_geometry,
        )
        from plugins.geometry.engine.lifting_surface_root_fairing import (
            new_root_fairing_geometry,
        )
        from plugins.geometry.engine.lifting_surface_root_fillet import (
            FuselageSurface,
            compute_root_fillet_overlay_curves,
        )
        from plugins.geometry.engine.transforms import (
            identity_matrix,
            transform_matrix,
            transform_point,
        )

        fuselage = {
            "id": "fuse-1",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "transform": {"position": {"x": 0.0, "y": 0.0, "z": 0.0}},
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "interpolation": "linear",
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                                {
                                    "position": {"x": 600.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        wing = {
            "id": "wing-1",
            "name": "Wing",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuse-1",
            "transform": {"position": {"x": 200.0, "y": 70.0, "z": 10.0}},
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 180.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 10.0, "y": 500.0, "z": 0.0},
                            "chord": 140.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        fuse_lofts = build_fuselage_geometry(fuselage)
        surface = FuselageSurface([(loft, identity_matrix()) for loft in fuse_lofts])
        wing_mat = transform_matrix(wing["transform"])

        for mode in ("straight", "continue_wing", "fairing"):
            fairing = {
                "id": "rf-1",
                "name": "Root Extension",
                "type": "org.setuav.core:root-fairing",
                "attach_to": "wing-1",
                "parameters": {"geometry": new_root_fairing_geometry(mode)},
            }
            wing_lofts = build_lifting_surface_geometry(
                wing,
                root_fairing=fairing,
                parent_body=fuselage,
                wing_world_matrix=wing_mat,
            )
            inboard = [
                LoftGeometry(
                    component_id=loft.component_id,
                    owner_id=loft.owner_id,
                    sections=tuple(
                        Section(
                            tuple(transform_point(wing_mat, pt) for pt in sec.points),
                            is_station=sec.is_station,
                        )
                        for sec in loft.sections
                    ),
                )
                for loft in wing_lofts
                if loft.component_id in ("wing-1:rf-1", "wing-1")
            ]
            curves = compute_root_fillet_overlay_curves(
                inboard_lofts=inboard,
                fuselage=surface,
                radius=10.0,
            )
            self.assertIsNotNone(curves, msg=f"Missing overlay curves for {mode}")
            assert curves is not None
            self.assertGreaterEqual(len(curves["fuselage_loop"]), 32)
            self.assertEqual(len(curves["fuselage_loop"]), len(curves["wing_loop"]))
            self.assertGreaterEqual(len(curves["arc_ribs"]), 4)
            # Leading edge fuselage contact must never collapse rearward past the wing LE.
            min_wing_x = min(pt[0] for pt in curves["wing_loop"])
            min_fuse_x = min(pt[0] for pt in curves["fuselage_loop"])
            self.assertLessEqual(
                min_fuse_x,
                min_wing_x + 0.5,
                msg=f"Leading-edge fillet collapsed rearward in mode={mode}",
            )
            # The wing contact line rounds the leading edge as smoothly as the
            # airfoil's own samples do: no point snaps onto the edge out of turn.
            loop = curves["wing_loop"]
            turns = [
                _turning_degrees(loop[i - 1], loop[i], loop[(i + 1) % len(loop)])
                for i in range(2, len(loop) - 1)
            ]
            self.assertLess(max(turns), 45.0, msg=f"Kinked wing contact line in mode={mode}")


def _turning_degrees(
    before: tuple[float, float, float],
    at: tuple[float, float, float],
    after: tuple[float, float, float],
) -> float:
    """How far a polyline turns at ``at``, in degrees."""
    a = [p - q for p, q in zip(at, before, strict=True)]
    b = [p - q for p, q in zip(after, at, strict=True)]
    cos = sum(x * y for x, y in zip(a, b, strict=True)) / (math.hypot(*a) * math.hypot(*b))
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


if __name__ == "__main__":
    unittest.main()
