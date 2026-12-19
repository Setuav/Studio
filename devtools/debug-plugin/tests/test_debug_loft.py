"""Unit tests for Debug Plugin Loft component and TableParameterField integration."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem
from setuav_debug import DebugPlugin
from setuav_debug.components.common import DEBUG_LAYER
from setuav_debug.components.loft import (
    create_loft_component,
    loft_scene_object,
    new_station,
)

from setuav_studio.api import StudioAPI
from setuav_studio.project import create_project
from setuav_studio.scene import LoftPrimitive
from setuav_studio.testing import activate
from setuav_studio.ui.api import StudioUI
from setuav_studio.ui.editor.component import BaseComponentEditor


def _item(table: QTableWidget, row: int, column: int) -> QTableWidgetItem:
    item = table.item(row, column)
    assert item is not None, f"no table item at ({row}, {column})"
    return item


def _header_text(table: QTableWidget, column: int) -> str:
    header = table.horizontalHeaderItem(column)
    assert header is not None, f"no header item for column {column}"
    return header.text()


class TestDebugLoft(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.project_path = Path(self.temp_dir.name) / "test_debug_loft.suav"
        self.api = StudioAPI()
        StudioUI(self.api)
        self.api._host.set_project(create_project(self.project_path))
        self.plugin = DebugPlugin()
        self.manager = activate(self.plugin, self.api)

    def tearDown(self) -> None:
        self.manager.deactivate(self.plugin.id)
        self.temp_dir.cleanup()

    def test_loft_component_model_and_table_parameter_field(self) -> None:
        loft = create_loft_component("loft-1", "My Loft")
        self.assertEqual(loft.id, "loft-1")
        self.assertEqual(loft.name, "My Loft")

        # Initial default stations, stored under parameters["sections"]
        self.assertEqual(len(loft.stations), 3)
        self.assertIs(loft.stations, loft.raw_data["parameters"]["sections"])
        self.assertEqual(loft.stations[0]["offset"], 0.0)
        self.assertEqual(loft.stations[0]["chord"], 180.0)
        self.assertEqual(loft.stations[1]["offset"], 200.0)
        self.assertEqual(loft.stations[1]["chord"], 135.0)
        self.assertEqual(loft.stations[2]["offset"], 400.0)
        self.assertEqual(loft.stations[2]["chord"], 90.0)

    def test_loft_component_editor_table_rendering(self) -> None:
        loft = create_loft_component("loft-test", "Test Wing")
        comp_dict = loft.raw_data
        assert self.api.project is not None
        self.api.project.data["components"].append(comp_dict)

        editor = BaseComponentEditor(self.api, comp_dict)
        self.addCleanup(editor.deleteLater)

        self.assertIn("sections", editor._table_widgets)
        table = editor._table_widgets["sections"]
        self.assertEqual(table.rowCount(), 4)  # 1 unit row + 3 stations
        # Check column headers: #, Offset, Chord, Twist
        self.assertIn("Offset", _header_text(table, 1))
        self.assertIn("Chord", _header_text(table, 2))
        self.assertIn("Twist", _header_text(table, 3))
        # Check Row 0 is Unit row
        self.assertEqual(_item(table, 0, 0).text(), "Unit")
        self.assertEqual(_item(table, 0, 1).text(), "[mm]")
        self.assertEqual(_item(table, 0, 2).text(), "[mm]")
        self.assertEqual(_item(table, 0, 3).text(), "[°]")

        # Edit station 1 chord to 160.0 (table row 2)
        _item(table, 2, 2).setText("160.0")
        self.assertEqual(comp_dict["parameters"]["sections"][1]["chord"], 160.0)

        # Test Undo
        self.api.undo()
        self.assertEqual(comp_dict["parameters"]["sections"][1]["chord"], 135.0)

        # Test Redo
        self.api.redo()
        self.assertEqual(comp_dict["parameters"]["sections"][1]["chord"], 160.0)

        # Add Row
        editor._on_add_table_row("sections")
        self.assertEqual(len(comp_dict["parameters"]["sections"]), 4)
        self.assertEqual(table.rowCount(), 5)  # 1 unit row + 4 stations

        # Remove Row
        editor._on_remove_table_row("sections")
        self.assertEqual(len(comp_dict["parameters"]["sections"]), 3)
        self.assertEqual(table.rowCount(), 4)

    def test_a_new_station_continues_the_spacing_or_splits_a_gap(self) -> None:
        rows = [{"offset": 0.0}, {"offset": 200.0}]
        self.assertEqual(new_station(rows, 2)["offset"], 400.0)
        self.assertEqual(new_station(rows, 1)["offset"], 100.0)
        self.assertEqual(new_station(rows[:1], 1)["offset"], 100.0)
        self.assertEqual(new_station([{"offset": "=x"}], 1)["offset"], 0.0)

    def test_loft_scene_object_with_stations(self) -> None:
        loft = create_loft_component("loft-render", "Render Wing")
        obj = loft_scene_object("loft-render", "Render Wing", loft, px=0.0, py=0.0, pz=0.0)

        self.assertEqual(obj.layer, DEBUG_LAYER)
        primitive = obj.primitives[0]
        self.assertIsInstance(primitive, LoftPrimitive)
        assert isinstance(primitive, LoftPrimitive)
        self.assertEqual(len(primitive.sections), len(loft.stations))


if __name__ == "__main__":
    unittest.main()
