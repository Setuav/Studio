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
        from plugins.geometry.ui.editors.lifting_surface.planform_driver_table import (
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

    def test_dependent_groups_block_algebraically_redundant_third_driver(self) -> None:
        from plugins.geometry.engine.lifting_surface_layout import (
            SECTION_DEPENDENT_GROUPS,
            SECTION_PARAM_KEYS,
            SECTION_PARAM_LABELS,
            SECTION_PARAM_UNITS,
        )
        from plugins.geometry.ui.editors.lifting_surface.planform_driver_table import (
            DriverPlanformTable,
        )

        table = DriverPlanformTable(
            ["root_chord", "tip_chord"],
            lambda *_args: None,
            lambda *_args: None,
            StudioAPI(),
            keys=SECTION_PARAM_KEYS,
            labels=SECTION_PARAM_LABELS,
            units=SECTION_PARAM_UNITS,
            max_drivers=3,
            dependent_groups=SECTION_DEPENDENT_GROUPS,
        )
        self.addCleanup(table.deleteLater)
        table.set_parameters(
            {
                "span": 500.0,
                "root_chord": 200.0,
                "tip_chord": 100.0,
                "area": 7.5,
                "taper_ratio": 0.5,
                "aspect_ratio": 500.0**2 / 75_000.0,
            },
            active_drivers=["root_chord", "tip_chord"],
            expressions={},
        )
        taper_item = table.item(SECTION_PARAM_KEYS.index("taper_ratio"), 0)
        span_item = table.item(SECTION_PARAM_KEYS.index("span"), 0)
        assert taper_item is not None and span_item is not None
        # With root_chord + tip_chord active, taper_ratio is dependent and blocked; span is allowed.
        self.assertFalse(taper_item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
        self.assertIn("Root Chord and Tip Chord", taper_item.toolTip())
        self.assertTrue(span_item.flags() & Qt.ItemFlag.ItemIsUserCheckable)


if __name__ == "__main__":
    unittest.main()
