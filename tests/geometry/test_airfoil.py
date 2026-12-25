"""Unit and integration tests for airfoil definitions, generators, dat files, and cells."""

from __future__ import annotations

import math
import tempfile
import unittest
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest import mock

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from plugins.geometry.engine.airfoil import (
    PRESET_AIRFOILS,
    _naca5_mean_line,
    airfoil_label,
    apply_airfoil_shaping,
    biconvex,
    compute_airfoil_metrics,
    database_airfoil_names,
    naca4,
    naca5,
    parse_airfoil_dat,
    preset_airfoil_spec,
    resolve_airfoil_input,
    sample_airfoil_points,
)
from plugins.geometry.ui.editors.lifting_surface.sections_section import _AirfoilCell
from setuav_studio.project import open_project
from tests._common import TEST_PROJECT_PATH, cell_widget, get_qapp

_CUSTOM_COORDINATES = {
    "type": "coordinates",
    "name": "My Custom Foil",
    "points": [[2.0, 0.0], [1.0, 0.1], [0.0, 0.0], [1.0, -0.1], [2.0, 0.0]],
}


def _thin_airfoil_coefficients(
    mean_line: Callable[[float], tuple[float, float]], stations: int = 4000
) -> tuple[float, float]:
    """Return the thin-airfoil ideal lift coefficient and quarter-chord moment of a mean line."""
    lift = moment = 0.0
    step = math.pi / stations
    for index in range(stations):
        theta = (index + 0.5) * step
        _, slope = mean_line(0.5 * (1.0 - math.cos(theta)))
        lift += 2.0 * slope * math.cos(theta) * step
        moment += 0.5 * slope * (math.cos(2.0 * theta) - math.cos(theta)) * step
    return lift, moment


class AirfoilTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_airfoil_generators_and_dat_parser(self) -> None:
        # NACA 4
        pts_4 = naca4("2412")
        m_4 = compute_airfoil_metrics(pts_4)
        self.assertAlmostEqual(m_4.max_thickness, 0.12, places=2)
        self.assertAlmostEqual(m_4.max_camber, 0.02, places=2)

        # NACA 5
        pts_5 = naca5("23012")
        m_5 = compute_airfoil_metrics(pts_5)
        self.assertAlmostEqual(m_5.max_thickness, 0.12, places=2)
        self.assertAlmostEqual(m_5.max_camber, 0.018, places=2)

        # Biconvex
        pts_bi = biconvex(0.08)
        m_bi = compute_airfoil_metrics(pts_bi)
        self.assertAlmostEqual(m_bi.max_thickness, 0.08, places=2)
        self.assertEqual(m_bi.max_camber, 0.0)

        # DAT Parser
        dat_content = """CLARK Y
1.0000 0.0000
0.7000 0.0818
0.3000 0.1170
0.0000 0.0000
0.3000 -0.0380
0.7000 -0.0175
1.0000 0.0000"""
        name, dat_pts = parse_airfoil_dat(dat_content)
        self.assertEqual(name, "CLARK Y")
        self.assertEqual(len(dat_pts), 7)
        self.assertEqual(dat_pts[3], (0.0, 0.0))  # Exact LE preserved

        with self.assertRaisesRegex(ValueError, "empty"):
            parse_airfoil_dat("")
        with self.assertRaisesRegex(ValueError, "fewer than 3"):
            parse_airfoil_dat("Broken\n1.0 0.0\n0.0 0.0\n")

        # Preset spec
        self.assertIn("Selig S1223", PRESET_AIRFOILS)
        pts_selig = sample_airfoil_points(preset_airfoil_spec("Selig S1223"))
        m_selig = compute_airfoil_metrics(pts_selig)
        self.assertGreater(m_selig.max_camber, 0.05)

        with self.assertRaisesRegex(ValueError, "at least 3 coordinate points, got 2"):
            compute_airfoil_metrics([(1.0, 0.0), (0.0, 0.0)])

    def test_every_airfoil_of_the_library_has_a_thickness(self) -> None:
        for name in database_airfoil_names():
            heights = [z for _x, z in sample_airfoil_points(resolve_airfoil_input(name))]
            self.assertGreater(max(heights) - min(heights), 0.005, name)

    def test_naca4_cambered_code_requires_camber_position(self) -> None:
        with self.assertRaisesRegex(ValueError, "'2012' has 2% camber but camber-position digit 0"):
            naca4("2012")
        symmetric = compute_airfoil_metrics(naca4("0012"))
        self.assertEqual(symmetric.max_camber, 0.0)
        self.assertIsNone(symmetric.camber_x)
        self.assertAlmostEqual(symmetric.thickness_x, 0.30, delta=0.02)
        self.assertAlmostEqual(
            compute_airfoil_metrics(naca4("2412")).camber_x or 0.0, 0.4, delta=0.02
        )

    def test_naca5_design_lift_digit_scales_mean_line(self) -> None:
        standard = _naca5_mean_line("23012")
        doubled = _naca5_mean_line("43012")
        for x in (0.05, 0.15, 0.3, 0.6, 0.9):
            yc, slope = standard(x)
            doubled_yc, doubled_slope = doubled(x)
            self.assertAlmostEqual(doubled_yc, 2.0 * yc, places=12)
            self.assertAlmostEqual(doubled_slope, 2.0 * slope, places=12)

        # 23012: design CL 0.3, maximum camber of 1.84% at 15% chord.
        self.assertAlmostEqual(standard(0.15)[1], 0.0, places=3)
        self.assertAlmostEqual(standard(0.15)[0], 0.0184, places=4)
        self.assertAlmostEqual(_thin_airfoil_coefficients(standard)[0], 0.3, delta=0.001)
        self.assertAlmostEqual(_thin_airfoil_coefficients(doubled)[0], 0.6, delta=0.002)

        camber_23012 = compute_airfoil_metrics(naca5("23012")).max_camber
        camber_43012 = compute_airfoil_metrics(naca5("43012")).max_camber
        self.assertAlmostEqual(camber_43012, 2.0 * camber_23012, places=4)

    def test_naca5_reflexed_mean_line(self) -> None:
        reflexed = _naca5_mean_line("23112")
        standard = _naca5_mean_line("23012")
        self.assertAlmostEqual(reflexed(0.0)[0], 0.0, places=12)
        self.assertAlmostEqual(reflexed(1.0)[0], 0.0, places=12)

        # Aft of the camber peak the standard line is straight, the reflexed line curves up.
        aft = (0.4, 0.6, 0.8, 0.9, 1.0)
        reflexed_slopes = [reflexed(x)[1] for x in aft]
        self.assertEqual(reflexed_slopes, sorted(set(reflexed_slopes)))
        self.assertEqual(len({round(standard(x)[1], 12) for x in aft}), 1)
        self.assertGreater(reflexed(1.0)[1], 0.5 * standard(1.0)[1])

        # The reflex cancels the quarter-chord pitching moment at the same design CL.
        reflexed_cl, reflexed_cm = _thin_airfoil_coefficients(reflexed)
        _, standard_cm = _thin_airfoil_coefficients(standard)
        self.assertAlmostEqual(reflexed_cl, 0.3, delta=0.005)
        self.assertLess(abs(reflexed_cm), 0.002)
        self.assertLess(standard_cm, -0.01)

        self.assertNotEqual(naca5("23112"), naca5("23012"))
        with self.assertRaisesRegex(ValueError, "reflex digit 2"):
            naca5("23212")
        with self.assertRaisesRegex(ValueError, "reflexed mean lines expect 2-5"):
            naca5("21112")

    def test_generated_airfoils_keep_their_open_trailing_edge(self) -> None:
        """NACA loops run upper TE -> LE -> lower TE like every other airfoil source."""
        for code in ("0012", "2412", "23012"):
            with self.subTest(code=code):
                points = sample_airfoil_points(code)
                self.assertAlmostEqual(points[0][0], points[-1][0], delta=0.01)
                self.assertGreater(points[0][1], points[-1][1])
                expected_gap = 0.021 * int(code[-2:]) / 100.0
                self.assertAlmostEqual(
                    compute_airfoil_metrics(points).te_gap, expected_gap, delta=0.0005
                )

    def test_trailing_edge_thickness_adds_to_the_airfoil_own_gap(self) -> None:
        shaped = apply_airfoil_shaping(sample_airfoil_points("0012"), te_thickness=0.01)
        self.assertAlmostEqual(compute_airfoil_metrics(shaped).te_gap, 0.01252, delta=0.0003)

    def test_interpolate_z_at_x_falls_back_to_trailing_edge_endpoint(self) -> None:
        from plugins.geometry.engine.airfoil import _interpolate_z_at_x, airfoil_surfaces

        surface = [(0.0, 0.0), (0.5, 0.1), (1.0, 0.0)]
        self.assertAlmostEqual(_interpolate_z_at_x(surface, 1.05), 0.0)
        self.assertAlmostEqual(_interpolate_z_at_x([(0.5, 0.08)], 0.5), 0.08)

        upper, lower = airfoil_surfaces(naca4("2412"))
        # Cambered NACA upper TE extends slightly past lower TE in x; clamping should hit lower[-1].
        self.assertGreater(upper[-1][0], lower[-1][0])
        self.assertAlmostEqual(_interpolate_z_at_x(lower, upper[-1][0]), lower[-1][1])

    def test_split_surfaces_end_at_their_own_trailing_edge(self) -> None:
        from plugins.geometry.engine.lifting_surface_math import split_airfoil_upper_lower

        upper, lower = split_airfoil_upper_lower(sample_airfoil_points("0012"))
        self.assertAlmostEqual(upper[-1][1] - lower[-1][1], 0.00252, delta=0.0001)

    def test_canonical_airfoil_specs_sample_and_label(self) -> None:
        self.assertEqual(sample_airfoil_points("2412"), naca4("2412"))
        self.assertEqual(sample_airfoil_points("23012"), naca5("23012"))
        self.assertEqual(airfoil_label("2412"), "NACA 2412")
        self.assertEqual(airfoil_label("4418"), "NACA 4418")
        self.assertEqual(airfoil_label("23012"), "NACA 23012")

        points = sample_airfoil_points(_CUSTOM_COORDINATES)
        self.assertEqual(points[0], (1.0, 0.0))
        self.assertEqual(points[2], (0.0, 0.0))
        self.assertEqual(points[1], (0.5, 0.05))
        self.assertEqual(airfoil_label(_CUSTOM_COORDINATES), "My Custom Foil")

        self.assertEqual(preset_airfoil_spec("NACA 23012"), "23012")
        clark_y = preset_airfoil_spec("Clark-Y")
        assert isinstance(clark_y, dict)
        self.assertEqual(clark_y["type"], "coordinates")
        self.assertEqual(airfoil_label(clark_y), "Clark-Y")
        self.assertEqual(len(sample_airfoil_points(clark_y)), len(clark_y["points"]))

    def test_non_canonical_airfoil_specs_raise(self) -> None:
        with self.assertRaises(ValueError) as raised:
            sample_airfoil_points("NACA 2412")
        self.assertEqual(
            str(raised.exception),
            "Airfoil spec 'NACA 2412' is not a NACA 4- or 5-digit code such as '2412' or '23012'",
        )
        invalid_specs: list[object] = [
            "naca2412",
            " 2412",
            "241",
            "Clark-Y",
            "clarky.dat",
            "20012",
            "2012",
            "23212",
            "21112",
            2412,
            None,
            {"type": "naca", "code": "2412"},
            {"type": "file", "path": "clarky.dat"},
            {"code": "0012"},
            {"type": "coordinates", "points": [[1.0, 0.0], [0.0, 0.0], [1.0, -0.1]]},
            {"type": "coordinates", "name": "Short", "points": [[1.0, 0.0], [0.0, 0.0]]},
            {"type": "coordinates", "name": "Bad", "points": [[1.0, 0.0, 0.0]] * 3},
        ]
        for spec in invalid_specs:
            with self.subTest(spec=spec):
                with self.assertRaises(ValueError):
                    sample_airfoil_points(spec)
                with self.assertRaises(ValueError):
                    airfoil_label(spec)
        with self.assertRaisesRegex(ValueError, "Missing airfoil spec"):
            sample_airfoil_points(None)

    def _wing_editor(self) -> tuple[Any, Any, dict[str, Any]]:
        """The fixture wing's editor with a second section, section 2 selected."""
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
        editor._insert_section()
        self.assertEqual(editor._section_index, 1)
        return api, editor, wing["parameters"]["geometry"]

    @staticmethod
    def _airfoil_cell(editor: Any, row: int) -> _AirfoilCell:
        return cell_widget(editor.section_airfoil_table, row, 1, _AirfoilCell)

    @staticmethod
    def _enter(cell: _AirfoilCell, text: str) -> None:
        cell.line_edit.setText(text)
        cell.line_edit.editingFinished.emit()

    def test_section_airfoils_show_root_and_tip_for_every_section(self) -> None:
        api, editor, geometry = self._wing_editor()
        table = editor.section_airfoil_table
        self.assertEqual(
            [editor._property_key(table, row) for row in range(table.rowCount())],
            ["root_airfoil", "tip_airfoil"],
        )
        # Section 2 shows both its shared root airfoil and its tip airfoil.
        self.assertFalse(table.isRowHidden(0))
        self.assertFalse(table.isRowHidden(1))
        self.assertEqual(self._airfoil_cell(editor, 0).line_edit.text(), "Clark-Y")
        # Editing Section 2's root airfoil updates the shared Section 1 tip airfoil.
        self._enter(self._airfoil_cell(editor, 0), "2412")
        self.assertEqual(geometry["sections"][0]["tip"]["airfoil"], "2412")
        api.undo()

        editor.sections_table.selectRow(1)
        self.assertFalse(table.isRowHidden(0))
        self.assertEqual(self._airfoil_cell(editor, 1).line_edit.text(), "Clark-Y")

    def test_airfoil_cell_naca_entry_stores_the_code_and_undoes(self) -> None:
        api, editor, geometry = self._wing_editor()
        kink_airfoil = deepcopy(geometry["sections"][0]["tip"]["airfoil"])

        tip_cell = self._airfoil_cell(editor, 1)
        self._enter(tip_cell, "4415")
        self.assertEqual(geometry["sections"][1]["tip"]["airfoil"], "4415")
        self.assertEqual(tip_cell.line_edit.text(), "NACA 4415")
        self.assertEqual(api.current_section_selection, ("main-wing", 0, 2))

        # The same code again is not an edit: one undo per stored code.
        self._enter(tip_cell, "NACA 4415")

        # The kink airfoil is section 1's tip: station 1.
        editor.sections_table.selectRow(1)
        kink_cell = self._airfoil_cell(editor, 1)
        self._enter(kink_cell, "naca 23012")
        self.assertEqual(geometry["sections"][0]["tip"]["airfoil"], "23012")
        self.assertEqual(kink_cell.line_edit.text(), "NACA 23012")
        self.assertEqual(api.current_section_selection, ("main-wing", 0, 1))

        api.undo()
        self.assertEqual(geometry["sections"][0]["tip"]["airfoil"], kink_airfoil)
        self.assertEqual(self._airfoil_cell(editor, 1).line_edit.text(), "Clark-Y")
        api.undo()
        self.assertEqual(geometry["sections"][1]["tip"]["airfoil"], kink_airfoil)

    def test_airfoil_cell_invalid_entry_does_not_change_the_project(self) -> None:
        api, editor, geometry = self._wing_editor()
        before = deepcopy(geometry)
        cell = self._airfoil_cell(editor, 1)

        for text in ("12", "NACA", "2412x", "1012", "26012"):
            with self.subTest(text=text):
                self._enter(cell, text)
                self.assertEqual(geometry, before)
                self.assertIs(cell.line_edit.property("expressionError"), True)
                self.assertIn("Section 2, Tip: the airfoil is invalid", cell.line_edit.toolTip())

        # Confirming the shown name is not an edit and clears the error.
        self._enter(cell, "Clark-Y")
        self.assertEqual(geometry, before)
        self.assertIs(cell.line_edit.property("expressionError"), False)

        self._enter(cell, "2412")
        self.assertEqual(geometry["sections"][1]["tip"]["airfoil"], "2412")
        self.assertIs(cell.line_edit.property("expressionError"), False)
        api.undo()
        self.assertEqual(geometry["sections"], before["sections"])

    def test_airfoil_being_typed_stays_for_its_section_alone(self) -> None:
        api, editor, geometry = self._wing_editor()
        editor.show()
        editor.activateWindow()
        QApplication.processEvents()
        cell = self._airfoil_cell(editor, 1)
        cell.line_edit.setFocus()
        cell.line_edit.selectAll()
        QTest.keyClicks(cell.line_edit, "44")

        api.set_field(editor._component, "sweep", 7.0)
        self.assertEqual(cell.line_edit.text(), "44")

        # Another section shows its own airfoil, and does not get the text.
        before = deepcopy(geometry["sections"])
        editor.sections_table.selectRow(1)
        self.assertEqual(cell.line_edit.text(), "Clark-Y")
        cell.line_edit.clearFocus()
        self.assertEqual(geometry["sections"], before)

    def test_airfoil_cell_loads_a_dat_file(self) -> None:
        api, editor, geometry = self._wing_editor()
        kink_airfoil = deepcopy(geometry["sections"][0]["tip"]["airfoil"])
        editor.sections_table.selectRow(1)
        cell = self._airfoil_cell(editor, 1)
        module = "plugins.geometry.ui.editors.lifting_surface.sections_section"

        with tempfile.TemporaryDirectory() as tmp:
            dat_path = Path(tmp) / "custom.dat"
            dat_path.write_text(
                "My Custom Foil\n1.0   0.001\n0.5   0.05\n0.0   0.0\n0.5  -0.05\n1.0  -0.001\n",
                encoding="utf-8",
            )
            with mock.patch(
                f"{module}.QFileDialog.getOpenFileName", return_value=(str(dat_path), "")
            ):
                cell.load_button.click()
            stored = geometry["sections"][0]["tip"]["airfoil"]
            self.assertEqual(stored["type"], "coordinates")
            self.assertEqual(stored["name"], "My Custom Foil")
            self.assertEqual(len(stored["points"]), 5)
            self.assertAlmostEqual(min(x for x, _z in stored["points"]), 0.0)
            self.assertEqual(cell.line_edit.text(), "My Custom Foil")
            self.assertEqual(api.current_section_selection, ("main-wing", 0, 1))

            empty_path = Path(tmp) / "empty.dat"
            empty_path.write_text("", encoding="utf-8")
            with (
                mock.patch(
                    f"{module}.QFileDialog.getOpenFileName", return_value=(str(empty_path), "")
                ),
                mock.patch(f"{module}.MessageDialog.critical") as critical,
            ):
                cell.load_button.click()
            critical.assert_called_once()
            self.assertEqual(geometry["sections"][0]["tip"]["airfoil"], stored)

            # A cancelled file dialog changes nothing.
            with mock.patch(f"{module}.QFileDialog.getOpenFileName", return_value=("", "")):
                cell.load_button.click()
            self.assertEqual(geometry["sections"][0]["tip"]["airfoil"], stored)

        api.undo()
        self.assertEqual(geometry["sections"][0]["tip"]["airfoil"], kink_airfoil)

    def test_airfoil_cell_focus_highlights_its_station(self) -> None:
        api, editor, _geometry = self._wing_editor()
        for section, row, station in ((1, 1, 2), (1, 0, 1), (0, 0, 0), (0, 1, 1)):
            with self.subTest(section=section, row=row):
                editor.select_section(section)
                QApplication.sendEvent(
                    self._airfoil_cell(editor, row).line_edit,
                    QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason),
                )
                self.assertEqual(api.current_section_selection, ("main-wing", 0, station))

    def test_database_airfoil_lookup_and_editor_autocomplete(self) -> None:
        from plugins.geometry.engine.airfoil import (
            database_airfoil_names,
            load_database_airfoil,
            resolve_airfoil_input,
        )

        names = database_airfoil_names()
        self.assertFalse([name for name in names if name.startswith("tasopt")])
        self.assertIsNone(load_database_airfoil("tasopt-b"))
        self.assertGreater(len(names), 1000)
        self.assertIn("sd7037", {n.lower() for n in names})

        sd7037 = load_database_airfoil("SD7037")
        assert sd7037 is not None
        self.assertEqual(sd7037["type"], "coordinates")
        self.assertEqual(sd7037["name"].lower(), "sd7037")
        self.assertGreater(len(sd7037["points"]), 20)
        self.assertEqual(resolve_airfoil_input("NACA 2412"), "2412")
        self.assertEqual(resolve_airfoil_input("sd7037"), sd7037)
        with self.assertRaises(ValueError):
            resolve_airfoil_input("not_a_real_airfoil_xyz")

        api, editor, geometry = self._wing_editor()
        cell = self._airfoil_cell(editor, 1)
        self.assertIsNotNone(cell.line_edit.completer())
        self._enter(cell, "sd7037")
        stored = deepcopy(geometry["sections"][1]["tip"]["airfoil"])
        self.assertIsInstance(stored, dict)
        self.assertEqual(stored["type"], "coordinates")
        self.assertEqual(stored["name"].lower(), "sd7037")
        self.assertGreater(len(stored["points"]), 20)
        api.undo()
        self.assertNotEqual(geometry["sections"][1]["tip"]["airfoil"], stored)

    def test_airfoil_popup_filters_previews_and_selects(self) -> None:
        from plugins.geometry.engine.airfoil import load_database_airfoil
        from plugins.geometry.ui.editors.lifting_surface.airfoil_popup import AirfoilPopup

        popup = AirfoilPopup("Clark-Y", "Select Airfoil")
        self.addCleanup(popup.deleteLater)
        self.assertGreater(popup._proxy_model.rowCount(), 1000)

        popup.search_edit.setText("sd7037")
        self.assertGreaterEqual(popup._proxy_model.rowCount(), 1)
        self.assertIn("t/c", popup.preview_info.text())
        self.assertTrue(popup.select_button.isEnabled())
        popup.select_button.click()
        chosen = popup.chosen()
        self.assertIsInstance(chosen, dict)
        assert isinstance(chosen, dict)
        self.assertEqual(chosen["type"], "coordinates")
        self.assertIn("sd7037", chosen["name"].lower())

        # Arbitrary NACA codes work even when no database filename matches.
        naca_popup = AirfoilPopup("", "Select Airfoil")
        self.addCleanup(naca_popup.deleteLater)
        naca_popup.search_edit.setText("2418")
        self.assertTrue(naca_popup.select_button.isEnabled())
        naca_popup.select_button.click()
        self.assertEqual(naca_popup.chosen(), "2418")

        # Lifting surface Select button applies the picked airfoil with undo support.
        api, editor, geometry = self._wing_editor()
        cell = self._airfoil_cell(editor, 1)
        sd7037 = load_database_airfoil("sd7037")
        assert sd7037 is not None
        module = "plugins.geometry.ui.editors.lifting_surface.sections_section"
        with mock.patch(f"{module}.pick_airfoil", return_value=sd7037) as picker:
            cell.select_button.click()
        picker.assert_called_once()
        self.assertEqual(geometry["sections"][1]["tip"]["airfoil"], sd7037)
        self.assertEqual(cell.line_edit.text().lower(), "sd7037")
        api.undo()
        self.assertNotEqual(geometry["sections"][1]["tip"]["airfoil"], sd7037)


if __name__ == "__main__":
    unittest.main()
