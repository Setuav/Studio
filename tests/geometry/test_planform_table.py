import unittest

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from plugins.geometry.engine.lifting_surface_driver_solver import PLANFORM_PARAM_KEYS
from setuav_studio.api import StudioAPI
from setuav_studio.ui.widget.table import ExpressionPropertyCell
from tests._common import get_qapp


def _values() -> dict[str, float]:
    return {
        "area": 18.0,
        "span": 1200.0,
        "aspect_ratio": 8.0,
        "taper_ratio": 0.5,
        "root_chord": 200.0,
        "tip_chord": 100.0,
        "ave_chord": 150.0,
        "mac": 155.6,
    }


class PlanformTableTests(unittest.TestCase):
    def setUp(self) -> None:
        from plugins.geometry.editors.lifting_surface.planform_driver_table import (
            DriverPlanformTable,
        )

        get_qapp()
        self.changed: list[list[str]] = []
        self.table = DriverPlanformTable(
            ["span", "root_chord"],
            lambda *_args: None,
            self.changed.append,
            StudioAPI(),
        )
        self.addCleanup(self.table.deleteLater)
        self.table.set_parameters(_values(), active_drivers=["span", "root_chord"], expressions={})

    def _label(self, key: str):
        item = self.table.item(PLANFORM_PARAM_KEYS.index(key), 0)
        assert item is not None
        return item

    def _cell(self, key: str) -> ExpressionPropertyCell:
        cell = self.table.cellWidget(PLANFORM_PARAM_KEYS.index(key), 1)
        assert isinstance(cell, ExpressionPropertyCell)
        return cell

    def test_rows_hold_a_checkable_name_and_one_aligned_value(self) -> None:
        self.assertFalse(self.table.horizontalHeader().isVisible())
        self.assertEqual(self.table.columnCount(), 2)
        self.assertEqual(self._label("mac").text(), "MAC")
        for key in PLANFORM_PARAM_KEYS:
            label = self._label(key)
            self.assertNotEqual(label.font().weight(), QFont.Weight.DemiBold)
            driver = key in ("span", "root_chord")
            self.assertEqual(
                label.checkState(), Qt.CheckState.Checked if driver else Qt.CheckState.Unchecked
            )
            # Drivers are edited; calculated values are read-only cells in the same column.
            self.assertEqual(self._cell(key).isReadOnly(), not driver)
        self.assertEqual(self._cell("area").unit_label.text(), "dm²")

    def test_checking_a_name_makes_it_a_driver_up_to_three(self) -> None:
        self._label("tip_chord").setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.changed[-1], ["span", "root_chord", "tip_chord"])
        self.assertFalse(self._cell("tip_chord").isReadOnly())
        # With three drivers the other names cannot be checked.
        area = self._label("area")
        self.assertFalse(area.flags() & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertTrue(area.toolTip())
        self._label("span").setCheckState(Qt.CheckState.Unchecked)
        self.assertEqual(self.changed[-1], ["root_chord", "tip_chord"])
        self.assertTrue(area.flags() & Qt.ItemFlag.ItemIsUserCheckable)


if __name__ == "__main__":
    unittest.main()
