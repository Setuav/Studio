"""Unit tests for the Electrical Propulsion plugin and component property editors."""

from __future__ import annotations

import itertools
import os
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import patch

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QDialog

from plugins.electrical_propulsion.propulsor import PROPULSOR_TYPE, propulsor_mass
from plugins.electrical_propulsion.ui.catalog_dialog import ComponentCatalogDialog
from plugins.electrical_propulsion.ui.editors import BatteryEditor, PropulsorEditor
from plugins.electrical_propulsion.ui.editors.propulsor import (
    PropulsorMotorEditor,
    PropulsorPropellerEditor,
)
from plugins.geometry.ui.creation import AirframeCreationController
from setuav_studio.api import StudioAPI, ToolbarContribution
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument, open_project
from setuav_studio.testing import activate
from setuav_studio.ui.panels.results import AnalysisChartPanel
from setuav_studio.units import get_unit_manager
from tests._common import TEST_PROJECT_PATH, get_qapp, studio_api_with_ui


class _CatalogSelection:
    """Catalog dialog stand-in that accepts a preselected motor or propeller entry."""

    selected_motor: Any = None
    selected_propeller: Any = None

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    def exec(self) -> QDialog.DialogCode:
        return QDialog.DialogCode.Accepted


class _RecordingToken:
    """Cancellation token stand-in that records solver progress reports."""

    def __init__(self) -> None:
        self.progress: list[tuple[int, int, str]] = []

    @property
    def is_cancelled(self) -> bool:
        return False

    def check_cancelled(self) -> None:
        return None

    def report_progress(self, current: int, total: int, message: str = "") -> None:
        self.progress.append((current, total, message))

    def cancel(self) -> None:
        return None


def _api_with_fixture() -> tuple[StudioAPI, ProjectDocument]:
    """An API with a user interface, the fixture project and the mass derivers the
    plugin registers."""
    from plugins.electrical_propulsion.battery import BATTERY_TYPE
    from plugins.electrical_propulsion.components import Battery, Propulsor
    from plugins.electrical_propulsion.components.battery import check_battery
    from plugins.electrical_propulsion.components.propulsor import check_propulsor
    from plugins.electrical_propulsion.operations import CATALOGS, OPERATIONS
    from plugins.electrical_propulsion.plugin import (
        _derive_battery_mass,
        _derive_propulsor_mass,
    )
    from setuav_studio.api import ComponentTypeContribution

    api = studio_api_with_ui()
    api.register_component_type(
        ComponentTypeContribution(
            PROPULSOR_TYPE,
            PROPULSOR_TYPE,
            derive=_derive_propulsor_mass,
            model=Propulsor,
            check=check_propulsor,
        )
    )
    api.register_component_type(
        ComponentTypeContribution(
            BATTERY_TYPE,
            BATTERY_TYPE,
            derive=_derive_battery_mass,
            model=Battery,
            check=check_battery,
        )
    )
    for operation in OPERATIONS:
        api.register_operation(operation)
    for catalog in CATALOGS:
        api.register_catalog(catalog)
    doc = open_project(TEST_PROJECT_PATH)
    api._host.set_project(doc)
    return api, doc


class TestElectricalPropulsion(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_plugin_discovery_and_registration(self) -> None:
        from setuav_studio.ui.shell import MainWindow

        api = StudioAPI()
        _win = MainWindow(api)
        pm = PluginManager(api)
        issues = pm.discover()
        propulsion_issues = [
            issue for issue in issues if issue.source == "plugins.electrical_propulsion"
        ]
        self.assertEqual(len(propulsion_issues), 0)
        self.assertIn("org.setuav.studio.electrical_propulsion", pm._plugins)

        self.assertIn(PROPULSOR_TYPE, api.ui._component_editors)
        self.assertIn("org.setuav.core:battery", api.ui._component_editors)
        _win.close()
        _win.deleteLater()

    def test_plugin_can_be_deactivated_and_reactivated(self) -> None:
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
        from setuav_studio.ui.shell import MainWindow

        api = StudioAPI()
        window = MainWindow(api)
        manager = PluginManager(api)
        plugin = ElectricalPropulsionPlugin()
        manager.activate(plugin)

        self.assertIn(PROPULSOR_TYPE, api.ui._component_editors)
        self.assertIn("tools/electrical propulsion", window.action_manager.menus)
        self.assertIn("studio:project-explorer", window._panels)
        self.assertIn("studio:properties", window._panels)

        manager.deactivate(plugin.id)

        self.assertNotIn(PROPULSOR_TYPE, api.ui._component_editors)
        self.assertIsNone(api.get_component_type(PROPULSOR_TYPE))
        self.assertNotIn("tools/electrical propulsion", window.action_manager.menus)
        self.assertIn("studio:project-explorer", window._panels)
        self.assertIn("studio:properties", window._panels)

        manager.activate_plugin(plugin.id)
        self.assertIn(PROPULSOR_TYPE, api.ui._component_editors)
        window.close()
        window.deleteLater()

    def _propulsor(self) -> tuple[StudioAPI, dict[str, Any]]:
        api, doc = _api_with_fixture()
        propulsor = next(c for c in doc.data["components"] if c["type"] == PROPULSOR_TYPE)
        return api, propulsor

    def _page(self, page: Any) -> Any:
        self.addCleanup(shiboken6.delete, page)
        return page

    def test_propulsor_page_sums_up_its_motor_and_propeller(self) -> None:
        api, propulsor = self._propulsor()
        editor = self._page(PropulsorEditor(api, propulsor))

        self.assertEqual(editor._property_value(editor.general_table, "name"), propulsor["name"])
        mass = editor._property_cell(editor.assembly_table, "mass")
        assert mass is not None
        self.assertTrue(mass.isReadOnly())
        self.assertEqual(mass.line_edit.text(), "136.0")
        self.assertEqual(mass.unit_label.text(), "g")
        units = get_unit_manager()
        units.set_display_unit("mass", "oz")
        units.units_changed.emit()
        self.assertEqual(mass.line_edit.text(), "4.797")
        self.assertEqual(mass.unit_label.text(), "oz")
        self.assertEqual(editor._property_value(editor.assembly_table, "motor"), "X2814 KV900 3-4S")
        self.assertEqual(editor._property_value(editor.assembly_table, "propeller"), "APC_12x6")

    def test_motor_and_propeller_pages_show_catalog_values_read_only(self) -> None:
        api, propulsor = self._propulsor()
        motor = self._page(PropulsorMotorEditor(api, propulsor))
        propeller = self._page(PropulsorPropellerEditor(api, propulsor))

        self.assertEqual(motor._property_value(motor.motor_table, "motor_manufacturer"), "SunnySky")
        for table, key, text, unit in (
            (motor.motor_table, "motor_kv", "900", "RPM/V"),
            (propeller.propeller_table, "propeller_diameter", "304.8", "mm"),
            (propeller.propeller_table, "propeller_pitch", "152.4", "mm"),
            (propeller.propeller_table, "propeller_blade_count", "2", ""),
        ):
            cell = motor._property_cell(table, key)
            assert cell is not None
            self.assertTrue(cell.isReadOnly(), key)
            self.assertEqual(cell.line_edit.text(), text)
            self.assertEqual(cell.unit_label.text(), unit)
        for page, table, key in (
            (motor, motor.motor_table, "motor_mass"),
            (propeller, propeller.propeller_table, "propeller_mass"),
        ):
            cell = page._property_cell(table, key)
            assert cell is not None
            self.assertFalse(cell.isReadOnly(), key)

    def test_new_propulsor_pages_wait_for_catalog_picks(self) -> None:
        from plugins.electrical_propulsion.creation import new_propulsor

        api, _propulsor = self._propulsor()
        empty = {
            **new_propulsor(None, None),
            "kind": "component",
            "id": "propulsor-2",
            "name": "Propulsor 2",
            "type": "org.setuav.core:propulsor",
        }
        assert api.project is not None
        api.project.data["components"].append(empty)
        motor = self._page(PropulsorMotorEditor(api, empty))
        propeller = self._page(PropulsorPropellerEditor(api, empty))

        self.assertIn("Not selected", motor._property_value(motor.motor_table, "motor_model"))
        self.assertIn(
            "Not selected",
            propeller._property_value(propeller.propeller_table, "propeller_catalog_id"),
        )
        for page, table, key in (
            (motor, motor.motor_table, "motor_kv"),
            (motor, motor.motor_table, "motor_mass"),
            (propeller, propeller.propeller_table, "propeller_mass"),
        ):
            cell = page._property_cell(table, key)
            assert cell is not None
            self.assertTrue(cell.isReadOnly(), key)
            self.assertEqual(cell.line_edit.text(), "")
        self.assertEqual(empty["mass"], 0.0)

    def test_catalog_picks_fill_the_pages_with_undo(self) -> None:
        from plugins.electrical_propulsion.database import (
            get_motor_database,
            get_propeller_database,
        )

        api, propulsor = self._propulsor()
        opened = deepcopy(propulsor)
        motor_page = self._page(PropulsorMotorEditor(api, propulsor))
        propeller_page = self._page(PropulsorPropellerEditor(api, propulsor))
        motor_db = get_motor_database()
        _CatalogSelection.selected_motor = next(
            entry
            for entry in (motor_db.get(name) for name in motor_db.list_motors())
            if entry is not None and float(entry.kv) != 900.0
        )
        _CatalogSelection.selected_propeller = get_propeller_database().get("APC_13x6.5E")
        with patch(
            "plugins.electrical_propulsion.ui.editors.propulsor.ComponentCatalogDialog",
            _CatalogSelection,
        ):
            motor_page._open_catalog()
            propeller_page._open_catalog()

        motor = _CatalogSelection.selected_motor
        params = propulsor["parameters"]
        self.assertEqual(params["motor_kv"], float(motor.kv))
        self.assertEqual(params["motor_model"], motor.name)
        self.assertEqual(params["motor_mass"], float(motor.weight_g))
        self.assertEqual(propulsor["mass"], propulsor_mass(params, 1))
        self.assertEqual(params["propeller_catalog_id"], "APC_13x6.5E")
        self.assertEqual(params["propeller_diameter"], 330.2)
        # The propeller mass is the user's and stays as entered.
        self.assertEqual(params["propeller_mass"], 28.0)
        kv_cell = motor_page._property_cell(motor_page.motor_table, "motor_kv")
        assert kv_cell is not None
        self.assertEqual(kv_cell.line_edit.text(), str(round(float(motor.kv))))

        api.undo()
        api.undo()
        self.assertEqual(propulsor, opened)
        kv_cell = motor_page._property_cell(motor_page.motor_table, "motor_kv")
        assert kv_cell is not None
        self.assertEqual(kv_cell.line_edit.text(), "900")

    def test_catalog_search_and_pick_operations(self) -> None:
        from setuav_studio.operations import OperationError, Session

        api, propulsor = self._propulsor()
        session = Session(api)
        found = session.run("catalog.search", catalog="motors", query="sunnysky x2814")
        self.assertTrue(found)
        self.assertTrue(all("sunnysky" in m["manufacturer"].lower() for m in found))
        propellers = session.run("catalog.search", catalog="propellers", query="APC 13x6.5E")
        self.assertIn("APC_13x6.5E", [p["id"] for p in propellers])
        self.assertEqual(len(session.run("catalog.search", catalog="motors")), 500, "the most")
        with self.assertRaisesRegex(OperationError, "No catalog 'wheels'"):
            session.run("catalog.search", catalog="wheels")

        target = f"#{propulsor['id']}"
        motor = found[-1]["id"]
        picked = session.run("propulsor.pick", record=target, path="motor", entry=motor)
        self.assertEqual(propulsor["parameters"]["motor_model"], picked["motor_model"])
        with self.assertRaisesRegex(OperationError, "No motor"):
            session.run("propulsor.pick", record=target, path="motor", entry="no-such-motor")
        with self.assertRaisesRegex(OperationError, "No propeller"):
            session.run("propulsor.pick", record=target, path="propeller", entry=motor)

    def test_propeller_mass_sums_into_the_component_mass(self) -> None:
        api, propulsor = self._propulsor()
        page = self._page(PropulsorPropellerEditor(api, propulsor))
        cell = page._property_cell(page.propeller_table, "propeller_mass")
        assert cell is not None
        cell.setValue(35.0)

        self.assertEqual(propulsor["parameters"]["propeller_mass"], 35.0)
        self.assertEqual(propulsor["mass"], 108.0 + 35.0)
        api.undo()
        self.assertEqual(propulsor["mass"], 136.0)

    def test_battery_counts_outside_the_model_range_are_reported(self) -> None:
        from plugins.electrical_propulsion.battery import battery_pack

        api, _doc = _api_with_fixture()
        assert api.project is not None
        battery = next(
            c for c in api.project.data["components"] if c["type"] == "org.setuav.core:battery"
        )
        parameters = dict(battery["parameters"])
        for key, value in (("parallel_count", 0), ("parallel_count", 2.7), ("cell_count", 40)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                battery_pack({**parameters, key: value})
        self.assertEqual(battery_pack({**parameters, "parallel_count": 64}).parallel, 64)

    def test_a_battery_of_an_unknown_chemistry_opens_and_is_set_right(self) -> None:
        api, _doc = _api_with_fixture()
        assert api.project is not None
        battery = next(
            c for c in api.project.data["components"] if c["type"] == "org.setuav.core:battery"
        )
        battery["parameters"].update({"chemistry": "NiMH-old", "pack_format": "hexagonal"})

        keys = [f.key for f in api.component_fields(battery)]
        self.assertIn("chemistry", keys)
        self.assertNotIn("charge_voltage", keys, "the chemistry decides its range")
        self.assertNotIn("pack_length", keys, "the pack format decides it")
        editor = self._page(BatteryEditor(api, battery))
        self.assertIsNotNone(editor)

        api.set_field(battery, "chemistry", "LiPo")
        api.set_field(battery, "pack_format", "pouch")
        keys = [f.key for f in api.component_fields(battery)]
        self.assertIn("charge_voltage", keys)
        self.assertIn("pack_length", keys)

    def test_battery_editor_survives_a_formula_count_of_zero(self) -> None:
        api, _doc = _api_with_fixture()
        assert api.project is not None
        battery = next(
            c for c in api.project.data["components"] if c["type"] == "org.setuav.core:battery"
        )
        battery["parameters"]["parallel_count"] = 0
        statuses: list[str] = []
        editor = self._page(BatteryEditor(api, battery))
        cell = editor._property_cell(editor.config_table, "parallel_count")
        self.assertIsNotNone(cell)
        row = next(
            r
            for r in range(editor.pack_table.rowCount())
            if editor._property_key(editor.pack_table, r) == "capacity"
        )
        unreadable = editor.pack_table.item(row, 1)
        assert unreadable is not None
        self.assertEqual(unreadable.text(), "Cannot be read")
        self.assertIn("Parallel Count (P)", unreadable.toolTip())

        # Toggling an override checkbox while configuration is invalid must report, not crash.
        from PySide6.QtCore import Qt

        statuses.clear()
        with patch.object(
            api, "show_status", side_effect=lambda message, *a: statuses.append(message)
        ):
            editor._label_item(editor.cell_table, "pack_mass").setCheckState(Qt.CheckState.Checked)
        self.assertTrue(any("Parallel Count (P)" in message for message in statuses))
        self.assertIsNone(battery["parameters"]["pack_mass"])
        self.assertEqual(
            editor._label_item(editor.cell_table, "pack_mass").checkState(),
            Qt.CheckState.Unchecked,
        )

    def test_propulsion_editors_reject_blank_names(self) -> None:
        _api, battery_comp, bat_editor = self._battery_editor()
        orig_bat_name = battery_comp["name"]
        bat_item = bat_editor.general_table.item(0, 1)
        assert bat_item is not None
        bat_item.setText("   ")
        self.assertEqual(battery_comp["name"], orig_bat_name)
        self.assertEqual(
            bat_editor._property_value(bat_editor.general_table, "name"), orig_bat_name
        )

        api_p, propulsor = self._propulsor()
        orig_prop_name = propulsor["name"]
        prop_editor = self._page(PropulsorEditor(api_p, propulsor))
        prop_item = prop_editor.general_table.item(0, 1)
        assert prop_item is not None
        prop_item.setText("   ")
        self.assertEqual(propulsor["name"], orig_prop_name)
        self.assertEqual(
            prop_editor._property_value(prop_editor.general_table, "name"), orig_prop_name
        )

    def test_component_mass_follows_a_formula_in_the_propeller_mass(self) -> None:
        from setuav_studio.model.expression import set_expression

        api, propulsor = self._propulsor()
        assert api.project is not None
        project = api.project

        def add_constant_and_formula() -> None:
            project.data["parameters"]["prop_mass"] = {"value": 30.0, "unit": "g"}
            set_expression(propulsor["parameters"], "propeller_mass", "= prop_mass")

        api.edit_project("Drive the propeller mass", add_constant_and_formula)
        self.assertEqual(propulsor["mass"], 108.0 + 30.0)

        api.edit_project(
            "Heavier propeller",
            lambda: project.data["parameters"]["prop_mass"].update(value=45.0),
        )
        self.assertEqual(propulsor["parameters"]["propeller_mass"], 45.0)
        self.assertEqual(propulsor["mass"], 108.0 + 45.0)

    def test_propulsor_and_battery_masses_are_marked_derived(self) -> None:
        from plugins.electrical_propulsion.battery import BATTERY_TYPE
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin

        api = StudioAPI()
        plugin = ElectricalPropulsionPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)

        for type_id in (PROPULSOR_TYPE, BATTERY_TYPE):
            component_type = api.get_component_type(type_id)
            assert component_type is not None
            self.assertTrue(component_type.derived_mass, type_id)

    def test_explorer_lists_the_motor_and_propeller_under_their_propulsor(self) -> None:
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
        from setuav_studio.ui.panels.project_explorer.tree import ProjectExplorer

        api = studio_api_with_ui()
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        plugin = ElectricalPropulsionPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)
        explorer = self._page(ProjectExplorer(api))
        explorer.set_project(api.project)

        item = explorer._item_map["propulsor-cruise"]
        children = [item.child(index).text(0) for index in range(item.childCount())]
        self.assertEqual(children, ["Motor", "Propeller"])
        motor_item = explorer._item_map["propulsor-cruise:motor"]
        editor = api.ui.create_component_editor(explorer._element_map[motor_item])
        self.assertIsInstance(editor, PropulsorMotorEditor)
        assert editor is not None
        shiboken6.delete(editor)

    def _battery_editor(self) -> tuple[StudioAPI, dict[str, Any], BatteryEditor]:
        api, doc = _api_with_fixture()
        battery_comp = next(
            c for c in doc.data["components"] if c.get("type") == "org.setuav.core:battery"
        )
        editor = BatteryEditor(api, battery_comp)
        self.addCleanup(editor.deleteLater)
        return api, battery_comp, editor

    def test_enabling_the_plugin_again_with_the_explorer_open(self) -> None:
        """Its tree nodes draw its icons as soon as it registers them."""
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
        from plugins.geometry import AirframeDesignPlugin
        from setuav_studio.plugin import PluginManager
        from setuav_studio.ui.panels.project_explorer.tree import ProjectExplorer

        api = studio_api_with_ui()
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        manager = PluginManager(api)
        manager.activate(AirframeDesignPlugin())
        manager.activate(ElectricalPropulsionPlugin())
        explorer = self._page(ProjectExplorer(api))
        explorer.set_project(api.project)
        manager.set_enabled("org.setuav.studio.electrical_propulsion", False)

        manager.set_enabled("org.setuav.studio.electrical_propulsion", True)
        explorer.set_project(api.project)

        self.assertIn("propulsor-cruise:motor", explorer._item_map)
        manager.deactivate("org.setuav.studio.electrical_propulsion")
        manager.deactivate("org.setuav.studio.airframe_design")

    def test_battery_editor(self) -> None:
        from PySide6.QtCore import Qt

        from plugins.electrical_propulsion.battery import battery_pack

        api, battery_comp, editor = self._battery_editor()
        opened = deepcopy(battery_comp)
        params = battery_comp["parameters"]

        # Opening the editor leaves the project untouched; derived values are read-only.
        self.assertEqual(battery_comp, opened)
        self.assertFalse(api.can_undo)
        self.assertEqual(editor._property_value(editor.general_table, "chemistry"), "LiPo")
        for key in ("charge_voltage", "cell_resistance", "c_rate", "pack_mass"):
            label = editor._label_item(editor.cell_table, key)
            self.assertEqual(label.checkState(), Qt.CheckState.Unchecked)
            cell = editor._property_cell(editor.cell_table, key)
            assert cell is not None
            self.assertTrue(cell.isReadOnly())

        # 6S: the pack mass and values follow the chemistry's scaling rules.
        cell_count = editor._property_cell(editor.config_table, "cell_count")
        assert cell_count is not None
        cell_count.setValue(6)
        self.assertEqual(params["cell_count"], 6)
        derived_mass = battery_pack(params).mass_g
        self.assertAlmostEqual(derived_mass, 2 * float(opened["mass"]))
        self.assertEqual(battery_comp["mass"], derived_mass)
        # General holds the identity and chemistry; the pack mass is a cell property.
        self.assertIsNone(editor._property_cell(editor.general_table, "mass"))
        mass = editor._property_cell(editor.cell_table, "pack_mass")
        assert mass is not None
        self.assertEqual(mass.line_edit.text(), f"{derived_mass:.1f}")
        self.assertEqual(mass.unit_label.text(), "g")
        nominal = editor._property_cell(editor.pack_table, "nominal_voltage")
        assert nominal is not None
        self.assertTrue(nominal.isReadOnly())
        self.assertEqual(nominal.line_edit.text(), "22.2")

        # Overriding the pack mass starts from the derived value and makes it editable.
        editor._label_item(editor.cell_table, "pack_mass").setCheckState(Qt.CheckState.Checked)
        self.assertEqual(params["pack_mass"], derived_mass)
        pack_mass = editor._property_cell(editor.cell_table, "pack_mass")
        assert pack_mass is not None
        self.assertFalse(pack_mass.isReadOnly())
        pack_mass.setValue(1200.0)
        self.assertEqual(params["pack_mass"], 1200.0)
        self.assertEqual(battery_comp["mass"], 1200.0)

        # Clearing the override returns to the derived mass.
        editor._label_item(editor.cell_table, "pack_mass").setCheckState(Qt.CheckState.Unchecked)
        self.assertIsNone(params["pack_mass"])
        self.assertEqual(battery_comp["mass"], derived_mass)

        while api.can_undo:
            api.undo()
        self.assertEqual(battery_comp, opened)

    def test_battery_editor_follows_undo(self) -> None:
        api, battery_comp, editor = self._battery_editor()
        cell = editor._property_cell(editor.config_table, "cell_count")
        assert cell is not None
        cell.setValue(6)
        self.assertEqual(battery_comp["parameters"]["cell_count"], 6)

        api.undo()
        cell = editor._property_cell(editor.config_table, "cell_count")
        assert cell is not None
        self.assertEqual(cell.line_edit.text(), "3")

    def test_closed_propulsion_editors_unregister_content_listeners(self) -> None:
        import gc
        import weakref

        from PySide6.QtCore import QCoreApplication, QEvent

        api, doc = _api_with_fixture()
        initial_listeners = len(api._project_content_listeners)
        battery = next(
            c for c in doc.data["components"] if c.get("type") == "org.setuav.core:battery"
        )
        propulsor = next(c for c in doc.data["components"] if c.get("type") == PROPULSOR_TYPE)

        bat_editor = BatteryEditor(api, battery)
        prop_editor = PropulsorEditor(api, propulsor)
        bat_ref = weakref.ref(bat_editor)
        prop_ref = weakref.ref(prop_editor)
        self.assertGreater(len(api._project_content_listeners), initial_listeners)

        bat_editor.deleteLater()
        prop_editor.deleteLater()
        del bat_editor, prop_editor
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        gc.collect()

        self.assertIsNone(bat_ref())
        self.assertIsNone(prop_ref())
        self.assertEqual(len(api._project_content_listeners), initial_listeners)

    def test_battery_editor_chemistry_change_clears_overrides(self) -> None:
        from PySide6.QtCore import Qt

        from plugins.electrical_propulsion.chemistry import chemistry_profile

        api, battery_comp, editor = self._battery_editor()
        opened = deepcopy(battery_comp)
        params = battery_comp["parameters"]

        editor._label_item(editor.cell_table, "c_rate").setCheckState(Qt.CheckState.Checked)
        self.assertEqual(params["c_rate"], chemistry_profile("LiPo").c_rate)
        rows = editor.general_table
        chemistry = rows.cellWidget(
            next(r for r in range(rows.rowCount()) if editor._property_key(rows, r) == "chemistry"),
            1,
        )
        assert isinstance(chemistry, QComboBox)
        chemistry.setCurrentIndex(chemistry.findData("Li-Ion"))
        li_ion = chemistry_profile("Li-Ion")
        self.assertEqual(params["chemistry"], "Li-Ion")
        self.assertIsNone(params["c_rate"])
        self.assertAlmostEqual(battery_comp["mass"], 3 * li_ion.pack_mass_per_cell_g(6.0))
        self.assertEqual(editor._property_value(editor.general_table, "chemistry"), "Li-Ion")
        charge = editor._property_cell(editor.cell_table, "charge_voltage")
        assert charge is not None
        self.assertEqual(charge.line_edit.text(), "4.2")

        while api.can_undo:
            api.undo()
        self.assertEqual(battery_comp, opened)

    def test_battery_fields_override_and_follow_the_chemistry(self) -> None:
        from plugins.electrical_propulsion.chemistry import chemistry_profile

        api, battery, _editor = self._battery_editor()
        params = battery["parameters"]
        lipo = chemistry_profile("LiPo")
        self.assertEqual(api.get_field(battery, "c_rate"), lipo.c_rate)
        api.set_field(battery, "c_rate", 40.0)
        self.assertEqual(params["c_rate"], 40.0)
        with self.assertRaisesRegex(ValueError, "Charge Voltage"):
            api.set_field(battery, "charge_voltage", lipo.max_charge_voltage_v + 1.0)
        with self.assertRaisesRegex(ValueError, "not set directly"):
            api.set_field(battery, "energy", 100.0)
        api.set_field(battery, "c_rate", None)
        self.assertEqual(api.get_field(battery, "c_rate"), lipo.c_rate)

        api.set_field(battery, "manufacturer", "Tattu")
        self.assertEqual(battery["manufacturer"], "Tattu")
        api.set_field(battery, "pack_mass", 900.0)
        api.set_field(battery, "chemistry", "Li-Ion")
        self.assertIsNone(params["pack_mass"])

    def test_battery_model_derives_the_pack_from_its_chemistry(self) -> None:
        from plugins.electrical_propulsion.battery import battery_pack
        from plugins.electrical_propulsion.components import Battery

        doc = open_project(TEST_PROJECT_PATH)
        battery_comp = next(
            c for c in doc.data["components"] if c.get("type") == "org.setuav.core:battery"
        )
        self.assertTrue(
            set(battery_comp["parameters"]).issubset({f.key for f in Battery.get_fields()})
        )

        battery: Any = Battery(deepcopy(battery_comp))
        pack = battery_pack(battery_comp["parameters"])
        profile = pack.profile
        self.assertEqual(profile.chemistry, "LiPo")
        self.assertAlmostEqual(pack.capacity_mah, 6000.0)
        self.assertAlmostEqual(pack.nominal_voltage_v, 3 * 3.7)
        self.assertAlmostEqual(pack.full_voltage_v, 3 * 4.2)
        self.assertAlmostEqual(
            pack.internal_resistance_ohm, 3 * profile.resistance_mohm_ah / 1000.0 / 6.0
        )
        self.assertAlmostEqual(pack.max_current_a, profile.c_rate * 6.0)
        self.assertAlmostEqual(pack.energy_wh, pack.curves.mean_ocv_v * 6.0 * 3)
        self.assertAlmostEqual(pack.mass_g, 3 * profile.pack_mass_per_cell_g(6.0))
        self.assertEqual(pack.mass_g, battery_comp["mass"])
        self.assertEqual(battery.chemistry, "LiPo")
        self.assertAlmostEqual(battery.capacity, pack.capacity_mah)
        self.assertAlmostEqual(battery.energy, pack.energy_wh)
        self.assertAlmostEqual(battery.pack_mass, pack.mass_g)

        rate_map = pack.rate_map()
        self.assertEqual((rate_map.series, rate_map.parallel), (3, 1))
        self.assertEqual(rate_map.capacity_ah, 6.0)

    def test_catalog_database_and_dialog(self) -> None:
        from plugins.electrical_propulsion.database import (
            get_motor_database,
            get_propeller_database,
        )

        mot_db = get_motor_database()
        self.assertGreater(mot_db.motor_count, 100)

        prop_db = get_propeller_database()
        self.assertGreater(prop_db.propeller_count, 100)

        dialog = ComponentCatalogDialog(component_type="all")
        self.assertIsNotNone(dialog)
        # Opened from Tools the catalog is for browsing: nothing to apply.
        self.assertTrue(dialog.apply_btn.isHidden())
        dialog.motor_view.doubleClicked.emit(dialog.motor_model.index(0, 0))
        self.assertEqual(dialog.result(), 0)
        chooser = ComponentCatalogDialog(component_type="motor")
        self.assertFalse(chooser.apply_btn.isHidden())
        self.assertEqual(chooser.apply_btn.text(), "Apply")
        chooser.deleteLater()
        dialog.motor_search.setText("Tiger")
        self.assertLessEqual(dialog.motor_table.rowCount(), 400)
        dialog.close()
        dialog.deleteLater()

    def _motor_chooser(self) -> ComponentCatalogDialog:
        """The motor catalog as it opens, with "Tiger" searched for."""
        dialog = ComponentCatalogDialog(component_type="motor")
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        dialog.motor_search.setText("Tiger")
        self.assertGreater(dialog.motor_table.rowCount(), 1)
        return dialog

    def test_enter_in_the_catalogs_search_applies_the_selected_motor(self) -> None:
        dialog = self._motor_chooser()
        first = dialog.motor_model.get_entry(0)

        QTest.keyClick(dialog.motor_search, Qt.Key.Key_Return)

        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertIs(dialog.selected_motor, first)

    def test_sorting_the_catalog_keeps_its_row_selected(self) -> None:
        dialog = self._motor_chooser()
        chosen = dialog.selected_motor
        assert chosen is not None

        for column in range(dialog.motor_model.columnCount()):
            for order in (Qt.SortOrder.DescendingOrder, Qt.SortOrder.AscendingOrder):
                dialog.motor_view.sortByColumn(column, order)
                (selected,) = dialog.motor_view.selectionModel().selectedRows()
                self.assertIs(dialog.motor_model.get_entry(selected.row()), chosen)
                self.assertIs(dialog.selected_motor, chosen)

    def test_analysis_buttons_add_solver_configs(self) -> None:
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
        from plugins.electrical_propulsion.solver import (
            SOLVER_ID_AIRSPEED_SWEEP,
            SOLVER_ID_OPERATING_POINT,
            SOLVER_ID_THROTTLE_SWEEP,
            AirspeedSweepSolver,
            OperatingPointSolver,
            ThrottleSweepSolver,
        )

        api, buttons, statuses = self._api_with_toolbar()
        plugin = ElectricalPropulsionPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)

        self._press(buttons, "Add Airspeed Sweep Analysis")
        self.assertEqual(api.get_solver_configs(), {})
        self.assertEqual(statuses[-1][:2], ("Open or create a project first.", "warning"))

        api._host.set_project(open_project(TEST_PROJECT_PATH))
        expected = [
            ("Throttle Sweep", SOLVER_ID_THROTTLE_SWEEP, ThrottleSweepSolver),
            ("Airspeed Sweep", SOLVER_ID_AIRSPEED_SWEEP, AirspeedSweepSolver),
            ("Propulsion Operating Point", SOLVER_ID_OPERATING_POINT, OperatingPointSolver),
        ]
        for name, solver_id, solver_cls in expected:
            self._press(buttons, f"Add {name} Analysis")
            config = api.get_current_solver_config()
            assert config is not None
            self.assertEqual(config.solver_id, solver_id)
            self.assertEqual(config.name, name)
            self.assertIs(api.get_solver_class(solver_id), solver_cls)
            self.assertEqual(statuses[-1][:2], (f"Added {name} configuration.", "success"))
        self.assertEqual(len(api.get_solver_configs()), len(expected))

    def test_analysis_runs_through_core_solver_runner(self) -> None:
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
        from setuav_studio.solver import SolverResult, SolverStatus

        api, buttons, _statuses = self._api_with_toolbar()
        plugin = ElectricalPropulsionPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        self._press(buttons, "Add Airspeed Sweep Analysis")

        config = api.get_current_solver_config()
        assert config is not None
        solver_cls = api.get_solver_class(config.solver_id)
        assert solver_cls is not None
        completed: list[SolverResult] = []
        api.run_solver(solver_cls(config), on_complete=completed.append)
        self.assertTrue(api.tasks.wait_for_done(10))
        # The user interface receives the result on its own thread.
        self.app.processEvents()

        self.assertEqual(len(completed), 1)
        result = completed[0]
        self.assertEqual(result.status, SolverStatus.COMPLETED)
        self.assertIsNotNone(api.get_solver_result(result.id))

        table = result.tables["propulsion_data"]
        airspeeds = table.get_column("airspeed")
        self.assertEqual(len(airspeeds), 36)
        self.assertEqual((airspeeds[0], airspeeds[-1]), (0.0, 35.0))
        static_thrust = result.summary["static_thrust"]
        self.assertGreater(float(static_thrust.value), 0.0)
        self.assertEqual(static_thrust.unit, "N")
        self.assertEqual(
            set(result.plots),
            {"plot_thrust", "plot_power_current", "plot_rpm", "plot_efficiency"},
        )
        for plot in result.plots.values():
            self.assertGreater(len(plot.series), 0)
            for series in plot.series:
                self.assertEqual(len(table.get_column(series.y_column)), len(airspeeds))

    def test_sweep_solvers_report_progress_per_point(self) -> None:
        from plugins.electrical_propulsion.solver import (
            SOLVER_ID_AIRSPEED_SWEEP,
            SOLVER_ID_OPERATING_POINT,
            SOLVER_ID_THROTTLE_SWEEP,
            AirspeedSweepSolver,
            OperatingPointSolver,
            ThrottleSweepSolver,
        )
        from setuav_studio.solver import SolverConfig, SolverStatus, execute_solver

        doc = open_project(TEST_PROJECT_PATH)
        cases = [
            (
                ThrottleSweepSolver,
                SOLVER_ID_THROTTLE_SWEEP,
                {"airspeed": 15.0, "t_min": 20.0, "t_max": 100.0, "t_step": 20.0},
                "throttle",
                [20.0, 40.0, 60.0, 80.0, 100.0],
            ),
            (
                AirspeedSweepSolver,
                SOLVER_ID_AIRSPEED_SWEEP,
                {"v_min": 0.0, "v_max": 20.0, "v_step": 5.0, "throttle": 100.0},
                "airspeed",
                [0.0, 5.0, 10.0, 15.0, 20.0],
            ),
            (
                OperatingPointSolver,
                SOLVER_ID_OPERATING_POINT,
                {"airspeed": 18.0, "throttle": 80.0},
                "airspeed",
                [18.0],
            ),
        ]
        for solver_cls, solver_id, parameters, x_column, x_values in cases:
            with self.subTest(solver=solver_cls.__name__):
                config = SolverConfig(
                    solver_id=solver_id,
                    name="Propulsion",
                    parameters={**solver_cls.default_parameters(), **parameters},
                )
                token = _RecordingToken()
                result = execute_solver(solver_cls(config, doc), token)

                self.assertEqual(result.status, SolverStatus.COMPLETED)
                table = result.tables["propulsion_data"]
                self.assertEqual(table.get_column(x_column), x_values)
                self.assertEqual(table.row_count(), len(x_values))
                point_reports = [(current, total) for current, total, _ in token.progress[1:-1]]
                self.assertEqual(
                    point_reports,
                    [(index + 1, len(x_values)) for index in range(len(x_values))],
                )

    def test_motor_current_limit_marks_operating_point_infeasible(self) -> None:
        from plugins.electrical_propulsion.solver import (
            SOLVER_ID_OPERATING_POINT,
            OperatingPointSolver,
        )
        from setuav_studio.solver import SolverConfig

        doc = open_project(TEST_PROJECT_PATH)
        config = SolverConfig(
            solver_id=SOLVER_ID_OPERATING_POINT,
            name="Cruise Point",
            parameters={
                **OperatingPointSolver.default_parameters(),
                "airspeed": 18.0,
                "throttle": 80.0,
            },
        )

        within_limit = OperatingPointSolver(config, doc).run()
        table = within_limit.tables["propulsion_data"]
        self.assertEqual(table.get_column("feasible"), [True])
        self.assertEqual(within_limit.summary["feasible_points"].value, 1)
        self.assertEqual(within_limit.summary["endurance"].value, table.get_column("endurance")[0])
        self.assertNotIn("static_thrust", within_limit.summary)

        propulsor = next(c for c in doc.data["components"] if c["id"] == "propulsor-cruise")
        propulsor["parameters"]["motor_max_current"] = 0.001
        over_limit = OperatingPointSolver(config, doc).run()
        self.assertEqual(over_limit.tables["propulsion_data"].get_column("feasible"), [False])
        self.assertEqual(over_limit.summary["feasible_points"].value, 0)
        self.assertNotIn("max_thrust", over_limit.summary)

    def test_plot_axes_name_the_unit_their_values_are_shown_in(self) -> None:
        from plugins.electrical_propulsion.solver import (
            SOLVER_ID_OPERATING_POINT,
            OperatingPointSolver,
        )
        from setuav_studio.solver import SolverConfig

        config = SolverConfig(
            solver_id=SOLVER_ID_OPERATING_POINT,
            parameters=OperatingPointSolver.default_parameters(),
        )
        result = OperatingPointSolver(config, open_project(TEST_PROJECT_PATH)).run()
        panel = AnalysisChartPanel(StudioAPI())
        self.addCleanup(panel.deleteLater)

        def titles(plot_id: str) -> list[str]:
            panel.load_plot(result.plots[plot_id], result.tables["propulsion_data"], result)
            chart = panel._chart_widget.chart
            sides = (Qt.Orientation.Horizontal, Qt.Orientation.Vertical)
            return [axis.titleText() for side in sides for axis in chart.axes(side)]

        units = get_unit_manager()
        self.addCleanup(units.set_active_preset, units.get_active_preset())
        units.set_display_unit("force", "kgf")
        units.set_display_unit("velocity", "km/h")
        units.set_display_unit("frequency", "hz")

        self.assertEqual(titles("plot_thrust"), ["Airspeed [km/h]", "Thrust [kgf]"])
        self.assertEqual(titles("plot_rpm"), ["Airspeed [km/h]", "RPM [Hz]"])

    def test_throttle_sweep_summary_reports_its_own_points(self) -> None:
        from plugins.electrical_propulsion.solver import (
            SOLVER_ID_THROTTLE_SWEEP,
            ThrottleSweepSolver,
        )
        from setuav_studio.solver import SolverConfig

        config = SolverConfig(
            solver_id=SOLVER_ID_THROTTLE_SWEEP,
            name="Throttle Sweep",
            parameters={**ThrottleSweepSolver.default_parameters(), "airspeed": 15.0},
        )
        result = ThrottleSweepSolver(config, open_project(TEST_PROJECT_PATH)).run()
        table = result.tables["propulsion_data"]
        thrust = table.get_column("thrust")
        endurance = table.get_column("endurance")
        feasible = table.get_column("feasible")

        # A sweep in flight has no static point and no cruise of its own.
        self.assertNotIn("static_thrust", result.summary)
        self.assertNotIn("endurance", result.summary)
        self.assertEqual(
            result.summary["max_thrust"].value,
            max(t for t, ok in zip(thrust, feasible, strict=True) if ok),
        )
        self.assertTrue(0.0 < float(result.summary["best_efficiency"].value) < 1.0)
        self.assertIn(result.summary["best_efficiency_at"].value, table.get_column("throttle"))
        # More throttle draws more power and so empties the pack sooner.
        flying = [e for e, ok in zip(endurance, feasible, strict=True) if ok]
        self.assertGreater(len(flying), 2)
        self.assertTrue(all(b < a for a, b in itertools.pairwise(flying)))

    def test_powertrain_loads_only_its_own_propeller(self) -> None:
        from plugins.electrical_propulsion import database

        database._PROP_ENTRIES.clear()
        with patch.object(database, "_PROP_DB", None):
            entry = database.get_propeller_entry("APC_13x6.5E")
            assert entry is not None
            self.assertEqual(entry.metadata.id, "APC_13x6.5E")
            self.assertIsNone(database._PROP_DB)
            self.assertEqual(list(database._PROP_ENTRIES), ["APC_13x6.5E"])
            self.assertIsNone(database.get_propeller_entry("APC_does_not_exist"))

    def test_pythrust_data_dir_resolution(self) -> None:
        """The env var picks the dataset folder; otherwise PyThrust's own dataset is used."""
        import tempfile

        from pythrust import dataset_dir

        from plugins.electrical_propulsion import database as db_module

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PYTHRUST_DATA_DIR", None)
            self.assertEqual(db_module._resolve_pythrust_data_dir(), dataset_dir())
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["PYTHRUST_DATA_DIR"] = tmp
                self.assertEqual(db_module._resolve_pythrust_data_dir(), Path(tmp))
            os.environ["PYTHRUST_DATA_DIR"] = "/nonexistent/pythrust-data"
            with self.assertRaisesRegex(FileNotFoundError, "PYTHRUST_DATA_DIR"):
                db_module._resolve_pythrust_data_dir()

    @staticmethod
    def _fixture_components() -> list[dict[str, Any]]:
        doc = open_project(TEST_PROJECT_PATH)
        return [c for c in doc.data["components"] if isinstance(c, dict)]

    @staticmethod
    def _powertrain(components: list[dict[str, Any]], state_of_charge: float = 1.0) -> Any:
        from plugins.electrical_propulsion.powertrain import (
            build_powertrain,
            find_powertrain_members,
        )

        members = find_powertrain_members(components)
        assert members is not None
        return build_powertrain(members, state_of_charge=state_of_charge)

    def test_powertrain_solves_fixture_propulsor(self) -> None:
        powertrain = self._powertrain(self._fixture_components())

        self.assertEqual(len(powertrain.units), 1)
        (unit,) = powertrain.units
        self.assertEqual(unit.prop_entry.metadata.id, "APC_12x6")
        (pack,) = powertrain.network.packs
        self.assertEqual((pack.series, pack.parallel), (3, 1))
        point = powertrain.solve(rho=1.225, airspeed_mps=15.0, throttle=1.0)
        self.assertTrue(point.feasible)
        self.assertGreater(point.rpm, 1000.0)
        self.assertGreater(point.thrust_n, 0.0)
        self.assertGreater(point.battery_current_a, 0.0)
        self.assertTrue(0.0 <= point.system_efficiency <= 1.0)
        # The pack voltage sags below its open-circuit value under load.
        self.assertLess(point.battery_voltage_v, powertrain.open_circuit_voltage_v)

        half = self._powertrain(self._fixture_components(), state_of_charge=0.5).solve(
            rho=1.225, airspeed_mps=15.0, throttle=1.0
        )
        self.assertLess(half.battery_voltage_v, point.battery_voltage_v)
        self.assertLess(half.thrust_n, point.thrust_n)

    def test_powertrain_without_an_operating_point_is_infeasible(self) -> None:
        powertrain = self._powertrain(self._fixture_components())
        # At a small throttle and a high airspeed the propeller would windmill.
        point = powertrain.solve(rho=1.225, airspeed_mps=30.0, throttle=0.05)
        self.assertFalse(point.feasible)
        self.assertEqual(point.units[0].infeasible_reason, "no_bracket")

    def test_powertrain_discharge_time_at_constant_power(self) -> None:
        from plugins.electrical_propulsion.powertrain import PowertrainError

        powertrain = self._powertrain(self._fixture_components())

        light = powertrain.discharge_time_s(power_w=30.0, final_soc=0.2)
        heavy = powertrain.discharge_time_s(power_w=300.0, final_soc=0.2)
        # At 30 W the resistive loss is small: the time approaches the open-circuit
        # energy between 100 % and 20 % state of charge divided by the power.
        (battery,) = powertrain.network.packs
        steps = 800
        ocv_energy_wh = (
            battery.capacity_ah
            * battery.series
            * battery.parallel
            * sum(battery.ocv(0.8 * (k + 0.5) / steps) for k in range(steps))
            * 0.8
            / steps
        )
        self.assertLess(light / 3600.0, ocv_energy_wh / 30.0)
        self.assertGreater(light / 3600.0, 0.98 * ocv_energy_wh / 30.0)
        self.assertLess(heavy * 10.0, light)
        with self.assertRaisesRegex(PowertrainError, "not below"):
            self._powertrain(self._fixture_components(), state_of_charge=0.2).discharge_time_s(
                power_w=30.0, final_soc=0.2
            )

    def test_propulsors_share_one_bus(self) -> None:
        components = self._fixture_components()
        single = self._powertrain(components)
        propulsor = next(c for c in components if c["id"] == "propulsor-cruise")
        twin = self._powertrain([*components, {**deepcopy(propulsor), "id": "propulsor-2"}])

        self.assertEqual(len(twin.units), 2)
        one = single.solve(rho=1.225, airspeed_mps=15.0, throttle=0.6)
        two = twin.solve(rho=1.225, airspeed_mps=15.0, throttle=0.6)
        # Both units load the same pack: its voltage sags further, so each unit
        # turns slightly slower than a single unit would.
        self.assertLess(two.battery_voltage_v, one.battery_voltage_v)
        self.assertLess(two.rpm, one.rpm)
        self.assertLess(two.thrust_n, 2.0 * one.thrust_n)
        ocv_v, resistance_ohm = twin.network.thevenin(twin.network_state)
        for point in (one, two):
            self.assertAlmostEqual(
                point.battery_voltage_v,
                ocv_v - point.battery_current_a * resistance_ohm,
                delta=1e-6,
            )
        self.assertAlmostEqual(
            two.battery_power_w, two.battery_voltage_v * two.battery_current_a, delta=1e-6
        )

    def test_batteries_feed_the_bus_in_parallel(self) -> None:
        components = self._fixture_components()
        single = self._powertrain(components)
        battery = next(c for c in components if c["id"] == "battery-main")
        double = self._powertrain([*components, {**deepcopy(battery), "id": "battery-2"}])

        self.assertEqual(len(double.network.packs), 2)
        # Two packs halve the source resistance and double the charge.
        self.assertAlmostEqual(
            double.network.thevenin(double.network_state)[1],
            0.5 * single.network.thevenin(single.network_state)[1],
        )
        one = single.solve(rho=1.225, airspeed_mps=15.0, throttle=0.6)
        two = double.solve(rho=1.225, airspeed_mps=15.0, throttle=0.6)
        self.assertGreater(two.battery_voltage_v, one.battery_voltage_v)
        # Each pack carries half the current, so the pair loses less than twice the
        # single pack's resistive energy and lasts a little longer than twice as long.
        single_s = single.discharge_time_s(power_w=30.0, final_soc=0.2)
        double_s = double.discharge_time_s(power_w=30.0, final_soc=0.2)
        self.assertGreater(double_s, 2.0 * single_s)
        self.assertLess(double_s, 2.01 * single_s)

    def test_powertrain_rejects_unanalysable_systems(self) -> None:
        from plugins.electrical_propulsion.powertrain import (
            PowertrainError,
            build_powertrain,
            find_powertrain_members,
        )

        components = self._fixture_components()
        propulsor = next(c for c in components if c["id"] == "propulsor-cruise")
        battery = next(c for c in components if c["id"] == "battery-main")
        self.assertIsNone(find_powertrain_members([]))

        cases = []
        for catalog_id, message in ((None, "has no propeller"), ("APC_none", "no data")):
            unlinked = deepcopy(propulsor)
            unlinked["parameters"]["propeller_catalog_id"] = catalog_id
            cases.append(([unlinked, battery], message))
        motorless = deepcopy(propulsor)
        motorless["parameters"]["motor_model"] = None
        cases.append(([motorless, battery], "has no motor"))
        unrated = deepcopy(propulsor)
        unrated["parameters"]["motor_max_current"] = 0.0
        cases.append(([unrated, battery], "has no maximum current"))
        cases.append(([propulsor], "requires: Battery"))
        cases.append(([battery], "requires: Propulsor"))
        four_cell = deepcopy(battery)
        four_cell["id"] = "battery-4s"
        four_cell["parameters"]["cell_count"] = 4
        cases.append(([propulsor, battery, four_cell], "cannot share one bus"))
        overcharged = deepcopy(battery)
        overcharged["parameters"]["charge_voltage"] = 5.0
        cases.append(([propulsor, overcharged], r"^Battery 'LiPo Battery': .*4\.35 V\.$"))
        for members_components, message in cases:
            with self.subTest(message=message):
                members = find_powertrain_members(members_components)
                assert members is not None
                with self.assertRaisesRegex(PowertrainError, message):
                    build_powertrain(members, state_of_charge=1.0)

    def test_propulsion_results_convert_to_display_units(self) -> None:
        from plugins.electrical_propulsion.solver import (
            SOLVER_ID_AIRSPEED_SWEEP,
            AirspeedSweepSolver,
        )
        from setuav_studio.solver import SolverConfig
        from setuav_studio.units import get_unit_manager

        um = get_unit_manager()
        saved_units = {
            quantity: um.get_display_unit(quantity) for quantity in ("velocity", "force")
        }

        def restore_units() -> None:
            for quantity, unit in saved_units.items():
                um.set_display_unit(quantity, unit)

        self.addCleanup(restore_units)

        config = SolverConfig(
            solver_id=SOLVER_ID_AIRSPEED_SWEEP,
            name="Airspeed Sweep",
            parameters={
                **AirspeedSweepSolver.default_parameters(),
                "v_min": 0.0,
                "v_max": 20.0,
                "v_step": 5.0,
                "throttle": 100.0,
            },
        )
        result = AirspeedSweepSolver(config, open_project(TEST_PROJECT_PATH)).run()
        table = result.tables["propulsion_data"]
        airspeed_column = table.get_column_def("airspeed")
        thrust_column = table.get_column_def("thrust")
        assert airspeed_column is not None
        assert thrust_column is not None

        um.set_display_unit("velocity", "m/s")
        um.set_display_unit("force", "N")
        self.assertEqual(airspeed_column.header_text(use_display_units=True), "Airspeed [m/s]")
        self.assertEqual(thrust_column.header_text(use_display_units=True), "Thrust [N]")
        self.assertEqual(table.get_column_display_values("thrust"), table.get_column("thrust"))

        um.set_display_unit("velocity", "ft/s")
        um.set_display_unit("force", "lbf")
        self.assertEqual(airspeed_column.header_text(use_display_units=True), "Airspeed [ft/s]")
        self.assertEqual(thrust_column.header_text(use_display_units=True), "Thrust [lbf]")
        for key, quantity in (("airspeed", "velocity"), ("thrust", "force")):
            for shown, stored in zip(
                table.get_column_display_values(key), table.get_column(key), strict=True
            ):
                self.assertAlmostEqual(shown, um.to_display(stored, quantity))

        static_thrust = result.summary["static_thrust"]
        shown_thrust, shown_unit = static_thrust.display_value_and_unit()
        self.assertEqual(shown_unit, "lbf")
        self.assertAlmostEqual(
            float(shown_thrust), um.to_display(float(static_thrust.value), "force")
        )

    def test_propulsion_analyses_need_a_propulsor_and_a_battery(self) -> None:
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
        from plugins.electrical_propulsion.solver import (
            AirspeedSweepSolver,
            OperatingPointSolver,
            ThrottleSweepSolver,
        )

        api, buttons, _statuses = self._api_with_toolbar()
        plugin = ElectricalPropulsionPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)
        titles = (
            "Add Throttle Sweep Analysis",
            "Add Airspeed Sweep Analysis",
            "Add Propulsion Operating Point Analysis",
        )
        analysis_buttons = [button for button in buttons if button.title in titles]
        self.assertEqual(len(analysis_buttons), len(titles))

        def enabled() -> list[bool]:
            return [
                bool(button.enabled_when and button.enabled_when()) for button in analysis_buttons
            ]

        without_propulsors = open_project(TEST_PROJECT_PATH)
        without_propulsors.data["components"] = [
            component
            for component in without_propulsors.data["components"]
            if component.get("type") != PROPULSOR_TYPE
        ]
        api._host.set_project(without_propulsors)
        self.assertEqual(enabled(), [False, False, False])
        for solver_cls in (ThrottleSweepSolver, AirspeedSweepSolver, OperatingPointSolver):
            self.assertEqual(
                solver_cls.unmet_requirement(api.project),  # type: ignore[arg-type]
                "Add a propulsor and a battery to the design first.",
            )
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        self.assertEqual(enabled(), [True, True, True])

    def test_mirrored_pod_twin_propulsor_symmetry_viewport_mass_and_powertrain(self) -> None:
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
        from plugins.electrical_propulsion.powertrain import (
            build_powertrain,
            find_powertrain_members,
        )
        from plugins.electrical_propulsion.scene_objects import (
            PROPULSION_LAYER,
            propulsion_scene_objects,
        )
        from plugins.geometry import AirframeDesignPlugin
        from plugins.geometry.engine.anchor import new_pod_station_anchor
        from setuav_studio.scene import RingPrimitive
        from setuav_studio.utilities.mass_balance import (
            resolve_component_intrinsic_mass_properties,
        )

        api = studio_api_with_ui()
        airframe = AirframeDesignPlugin()
        prop_plugin = ElectricalPropulsionPlugin()
        manager = PluginManager(api)
        manager.activate(airframe)
        manager.activate(prop_plugin)
        self.addCleanup(manager.deactivate, airframe.id)
        self.addCleanup(manager.deactivate, prop_plugin.id)

        doc = open_project(TEST_PROJECT_PATH)
        api._host.set_project(doc)

        # The fixture's propulsor, on the fuselage, is single.
        propulsor = next(c for c in doc.data["components"] if c.get("type") == PROPULSOR_TYPE)
        single_mass = float(propulsor["mass"])
        self.assertGreater(single_mass, 0.0)
        self.assertIsNone(api.mirror_plane(propulsor))

        members_single = find_powertrain_members(doc.data["components"])
        assert members_single is not None
        pt_single = build_powertrain(members_single, state_of_charge=1.0)
        self.assertEqual(len(pt_single.units), 1)
        op_single = pt_single.solve(rho=1.225, airspeed_mps=15.0, throttle=0.8)

        # Add a pod on the mirrored wing and attach the propulsor to it.
        creation = AirframeCreationController(api)
        creation.add_pod()
        pod = doc.get_component("pod")
        assert pod is not None
        self.assertEqual(api.mirror_plane(pod), "XZ")

        propulsor["attach_to"] = pod["id"]
        propulsor["anchor"] = new_pod_station_anchor(fraction=0.0)
        propulsor["transform"]["rotation"] = {"roll": 0.0, "pitch": 0.0, "yaw": 5.0}
        api.derive_components()

        # 1. It mirrors with the pod (2 units) and doubles mass with CG on Y=0 symmetry plane.
        self.assertEqual(api.mirror_plane(propulsor), "XZ")
        self.assertAlmostEqual(float(propulsor["mass"]), 2.0 * single_mass, places=4)
        mass_props = resolve_component_intrinsic_mass_properties(propulsor, doc)
        self.assertAlmostEqual(mass_props.mass_kg, 2.0 * single_mass / 1000.0, places=6)
        self.assertAlmostEqual(mass_props.cg_body_m[1], 0.0, places=5)

        # 2. 3D scene draws 2 symmetric propeller disks at +Y and -Y with reflected yaw normals.
        objects = {obj.object_id: obj for obj in propulsion_scene_objects(doc)}
        obj = objects[propulsor["id"]]
        self.assertEqual(obj.layer, PROPULSION_LAYER)
        rings = [p for p in obj.primitives if isinstance(p, RingPrimitive)]
        self.assertEqual(len(rings), 2)
        self.assertGreater(abs(rings[0].center[1]), 50.0)
        self.assertAlmostEqual(rings[0].center[0], rings[1].center[0], places=3)
        self.assertAlmostEqual(rings[0].center[1], -rings[1].center[1], places=3)
        self.assertAlmostEqual(rings[0].center[2], rings[1].center[2], places=3)
        self.assertAlmostEqual(rings[0].normal[0], rings[1].normal[0], places=5)
        self.assertAlmostEqual(rings[0].normal[1], -rings[1].normal[1], places=5)

        # 3. Powertrain emits 2 parallel units -> ~2x thrust and current draw at same throttle.
        members_twin = find_powertrain_members(doc.data["components"])
        assert members_twin is not None
        pt_twin = build_powertrain(members_twin, state_of_charge=1.0)
        self.assertEqual(len(pt_twin.units), 2)
        op_twin = pt_twin.solve(rho=1.225, airspeed_mps=15.0, throttle=0.8)
        self.assertGreater(op_twin.thrust_n, 1.7 * op_single.thrust_n)
        self.assertGreater(op_twin.battery_current_a, 1.7 * op_single.battery_current_a)

        # 4. A single wing makes it single: 1 disk & 1× mass, and no Mirror Spin.
        wing = doc.get_component(str(pod["attach_to"]))
        assert wing is not None
        api.set_field(wing, "mirror", "")
        self.assertIsNone(api.mirror_plane(propulsor))
        self.assertAlmostEqual(float(propulsor["mass"]), single_mass, places=4)
        editor = self._page(PropulsorEditor(api, propulsor))
        spin = editor._property_cell_widget("mirror_rotation")
        assert spin is not None
        self.assertFalse(spin.isEnabled())
        objects = {obj.object_id: obj for obj in propulsion_scene_objects(doc)}
        rings_after = [
            p for p in objects[propulsor["id"]].primitives if isinstance(p, RingPrimitive)
        ]
        self.assertEqual(len(rings_after), 1)

    def test_propulsor_motor_editor_follows_live_component_after_project_list_replacement(
        self,
    ) -> None:
        from plugins.electrical_propulsion.propulsor import PROPULSOR_TYPE
        from plugins.electrical_propulsion.ui.editors.propulsor import PropulsorMotorEditor

        api, doc = _api_with_fixture()
        propulsor = next(c for c in doc.data["components"] if c.get("type") == PROPULSOR_TYPE)
        prop_id = str(propulsor["id"])
        original_mass = float(propulsor["parameters"]["motor_mass"])

        editor = self._page(PropulsorMotorEditor(api, propulsor))
        # Edit motor_mass through undo stack.
        editor._set_field("motor_mass", original_mass + 25.0)
        self.assertEqual(
            editor._property_numeric(editor.motor_table, "motor_mass"), original_mass + 25.0
        )

        # Trigger a project-level edit + undo that replaces project.data['components'] with deepcopy.
        api.edit_project(
            "Add temp",
            lambda: doc.data["components"].append(
                {"id": "temp-comp", "type": "org.setuav.core:point-mass", "name": "Temp"}
            ),
        )
        api.undo()

        # Now edit the live component (or recompute formulas on it): the motor editor must
        # reflect the live component rather than staying bound to the pre-undo detached dict.
        live = doc.get_component(prop_id)
        assert live is not None
        self.assertIsNot(live, propulsor)
        api.edit_component(
            live,
            "Change motor mass externally",
            lambda: live["parameters"].__setitem__("motor_mass", original_mass + 99.0),
        )
        self.assertEqual(
            editor._property_numeric(editor.motor_table, "motor_mass"), original_mass + 99.0
        )

    @staticmethod
    def _api_with_toolbar() -> tuple[
        StudioAPI, list[ToolbarContribution], list[tuple[str, str, int]]
    ]:
        """An API whose toolbar items and status messages are collected, without a window."""
        api = studio_api_with_ui()
        buttons: list[ToolbarContribution] = []
        statuses: list[tuple[str, str, int]] = []
        api.ui._host.bind_toolbar_handlers(buttons.append)
        api._host.bind_status_handler(
            lambda message, level, timeout_ms: statuses.append((message, level, timeout_ms))
        )
        return api, buttons, statuses

    @staticmethod
    def _press(buttons: list[ToolbarContribution], title: str) -> None:
        button = next(button for button in buttons if button.title == title)
        assert button.callback is not None
        button.callback()


if __name__ == "__main__":
    unittest.main()
