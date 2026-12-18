"""Unit tests for Debug Plugin Inspector and Status Panel."""

from __future__ import annotations

import gc
import tempfile
import unittest
import weakref
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
from setuav_debug import DebugPlugin
from setuav_debug.panel import DebugPanel
from setuav_debug.solver import SOLVER_ID_MOCK_GENERATOR

from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.project import create_project
from setuav_studio.ui.api import StudioUI


class TestDebugPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.project_path = Path(self.temp_dir.name) / "test_debug_panel.suav"
        self.api = StudioAPI()
        self.ui = StudioUI(self.api)
        self.api._host.set_project(create_project(self.project_path))
        self.plugin = DebugPlugin()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_debug_plugin_registers_panel_hidden_by_default(self) -> None:
        registered_panels = []
        self.ui._register_panel = lambda p: registered_panels.append(p)

        manager = PluginManager(self.api)
        manager.activate(self.plugin)
        debug_panels = [p for p in registered_panels if p.id == "debug:panel"]
        self.assertEqual(len(debug_panels), 1)

        panel_contrib = debug_panels[0]
        self.assertEqual(panel_contrib.title, "Debug")
        self.assertFalse(panel_contrib.default_visible)

        # Test deactivate unregisters
        unregistered = []
        self.ui._unregister_panel = lambda pid: unregistered.append(pid)
        manager.deactivate(self.plugin.id)
        self.assertIn("debug:panel", unregistered)

    def test_debug_panel_tabs_and_structure(self) -> None:
        panel = DebugPanel(self.api)
        self.assertEqual(panel._tabs.count(), 2)
        self.assertEqual(panel._tabs.tabText(0), "Inspector")
        self.assertEqual(panel._tabs.tabText(1), "Status")

    def test_inspector_with_component_selection(self) -> None:
        panel = DebugPanel(self.api)

        comp_data = {
            "id": "box_test_1",
            "name": "Test Box",
            "type": "org.setuav.debug:box",
            "attach_to": "fuselage_root",
            "transform": {
                "position": {"x": 150.0, "y": -25.0, "z": 50.0},
                "rotation": {"roll": 5.0, "pitch": 15.0, "yaw": -30.0},
            },
            "parameters": {"width": 2.0, "height": 1.0, "depth": 0.5},
        }

        # Simulate selection changed
        self.api.set_selection(comp_data)

        # Check selection table
        self.assertEqual(panel._property_value(panel.selection_table, "kind"), "Component")
        self.assertIn("Test Box", panel._property_value(panel.selection_table, "target"))

        # Check component table
        self.assertEqual(panel._property_value(panel.component_table, "name"), "Test Box")
        self.assertEqual(panel._property_value(panel.component_table, "id"), "box_test_1")
        self.assertEqual(panel._property_value(panel.component_table, "attach_to"), "fuselage_root")
        self.assertEqual(
            panel._property_value(panel.component_table, "position"), "[150.000, -25.000, 50.000]"
        )
        self.assertEqual(
            panel._property_value(panel.component_table, "rotation"), "[5.00°, 15.00°, -30.00°]"
        )

        # Check parameters table
        self.assertEqual(panel.params_table.rowCount(), 3)
        self.assertEqual(panel._property_value(panel.params_table, "width"), "2.0")

    def test_inspector_with_empty_selection(self) -> None:
        panel = DebugPanel(self.api)
        self.api.set_selection(None)

        self.assertEqual(panel._property_value(panel.selection_table, "kind"), "-")
        self.assertEqual(panel._property_value(panel.component_table, "name"), "-")

    def test_status_tab_metrics_and_events(self) -> None:
        panel = DebugPanel(self.api)
        panel._refresh_status()

        uptime_val = panel._property_value(panel.system_table, "uptime")
        self.assertTrue(len(uptime_val) >= 5)  # HH:MM:SS

        ram_val = panel._property_value(panel.system_table, "ram_rss")
        self.assertIn("MB", ram_val)

        python_val = panel._property_value(panel.system_table, "python")
        self.assertTrue(python_val.startswith("3."))

        # Trigger events and verify event stream
        panel._log_event("TEST_EVENT", {"id": "obj_123"})
        self.assertEqual(panel.events_table.rowCount(), 1)
        event_name = panel.events_table.item(0, 1)
        event_details = panel.events_table.item(0, 2)
        assert event_name is not None
        assert event_details is not None
        self.assertEqual(event_name.text(), "TEST_EVENT")
        self.assertIn("id=obj_123", event_details.text())

        # Test clear button
        panel._clear_events()
        self.assertEqual(panel.events_table.rowCount(), 0)
        self.assertEqual(len(panel._events_history), 0)

    def test_destroyed_debug_panel_unregisters_all_listeners(self) -> None:
        panel = DebugPanel(self.api)
        panel_ref = weakref.ref(panel)
        panel.deleteLater()
        del panel
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        gc.collect()

        self.assertIsNone(panel_ref())
        self.api.set_selection(None)

    def test_inspector_units_summary_shows_velocity_and_refreshes_on_units_changed(self) -> None:
        from setuav_studio.units import get_unit_manager

        units = get_unit_manager()
        units.set_active_preset("si")
        try:
            panel = DebugPanel(self.api)
            panel._refresh_inspector()
            units_val = panel._property_value(panel.project_table, "units")
            self.assertIn("speed=m/s", units_val)

            units.set_display_unit("velocity", "kts")
            units.units_changed.emit()
            units_val = panel._property_value(panel.project_table, "units")
            self.assertIn("speed=kts", units_val)
            panel.close()
        finally:
            units.set_active_preset("si")
            units.units_changed.emit()

    def test_debug_plugin_registered_icons_resolve(self) -> None:
        from typing import Any

        from setuav_studio.ui.style.icons import get_icon

        registered_panels: list[Any] = []
        registered_toolbars: list[Any] = []
        registered_actions: list[Any] = []
        self.ui._register_panel = lambda p: registered_panels.append(p)
        self.ui._register_toolbar_item = lambda item: registered_toolbars.append(item)
        self.ui._register_action = lambda action: registered_actions.append(action)

        self.plugin.activate(self.api)
        try:
            icons: list[Any] = []
            for panel in registered_panels:
                if panel.icon:
                    icons.append(panel.icon)
            for action in registered_actions:
                if action.icon:
                    icons.append(action.icon)
            for item in registered_toolbars:
                if item.icon:
                    icons.append(item.icon)
                for menu_item in item.menu_items:
                    if menu_item.icon:
                        icons.append(menu_item.icon)
            for type_id in self.plugin._component_type_ids:
                contrib = self.api.get_component_type(type_id)
                self.assertIsNotNone(contrib)
                if contrib is not None and contrib.icon:
                    icons.append(contrib.icon)

            self.assertGreater(len(icons), 0)
            for icon_name in icons:
                self.assertFalse(get_icon(icon_name).isNull(), f"Icon {icon_name!r} resolved null")
        finally:
            self.plugin.deactivate(self.api)


def test_debug_plugin_stays_idle_without_a_user_interface() -> None:
    api = StudioAPI()
    plugin = DebugPlugin()
    plugin.activate(api)
    assert api.get_solver_class(SOLVER_ID_MOCK_GENERATOR) is None
    plugin.deactivate(api)
