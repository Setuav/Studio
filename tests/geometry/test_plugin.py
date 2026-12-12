"""Tests for AirframeDesignPlugin lifecycle (activate / deactivate)."""

from __future__ import annotations

import unittest

from plugins.geometry import AirframeDesignPlugin
from setuav_studio.api import StudioAPI
from tests._common import get_qapp


class AirframeDesignPluginLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_activate_and_deactivate_lifecycle(self) -> None:
        api = StudioAPI()
        plugin = AirframeDesignPlugin()

        # 1. Activate
        plugin.activate(api)

        # Check toolbar items registered (pending since no host bound yet)
        self.assertEqual(len(api._pending_toolbar_items), 5)
        toolbar_ids = [item.id for item in api._pending_toolbar_items]
        self.assertIn("airframe.create-fuselage", toolbar_ids)
        self.assertIn("airframe.create-lifting-surface", toolbar_ids)
        self.assertIn("airframe.create-control-surface", toolbar_ids)
        self.assertIn("airframe.create-boom", toolbar_ids)
        self.assertIn("airframe.create-pod", toolbar_ids)

        # Check component models registered
        self.assertIn("org.setuav.core:lifting-surface", api._component_models)
        self.assertIn("org.setuav.core:fuselage", api._component_models)
        self.assertIn("org.setuav.core:control-surface", api._component_models)
        self.assertIn("org.setuav.core:root-fairing", api._component_models)
        self.assertIn("org.setuav.core:tip-cap", api._component_models)
        self.assertIn("org.setuav.core:boom", api._component_models)
        self.assertIn("org.setuav.core:pod", api._component_models)

        # Check component editors registered
        self.assertIn("org.setuav.core:lifting-surface", api._component_editors)
        self.assertIn("org.setuav.core:fuselage", api._component_editors)
        self.assertIn("org.setuav.core:control-surface", api._component_editors)
        self.assertIn("org.setuav.core:root-fairing", api._component_editors)
        self.assertIn("org.setuav.core:tip-cap", api._component_editors)
        self.assertIn("org.setuav.core:boom", api._component_editors)
        self.assertIn("org.setuav.core:pod", api._component_editors)
        self.assertEqual(
            api.subpart_types,
            {
                "org.setuav.core:control-surface",
                "org.setuav.core:root-fairing",
                "org.setuav.core:tip-cap",
            },
        )
        rf_contrib = api.get_component_type("org.setuav.core:root-fairing")
        tc_contrib = api.get_component_type("org.setuav.core:tip-cap")
        cs_contrib = api.get_component_type("org.setuav.core:control-surface")
        assert rf_contrib is not None and tc_contrib is not None and cs_contrib is not None
        self.assertTrue(rf_contrib.parameters_only)
        self.assertTrue(tc_contrib.parameters_only)
        self.assertFalse(cs_contrib.parameters_only)

        # Check component icons registered
        self.assertIn("org.setuav.core:lifting-surface", api._component_icons)
        self.assertIn("org.setuav.core:fuselage", api._component_icons)
        self.assertIn("org.setuav.core:control-surface", api._component_icons)
        self.assertIn("org.setuav.core:root-fairing", api._component_icons)
        self.assertIn("org.setuav.core:tip-cap", api._component_icons)
        self.assertIn("org.setuav.core:boom", api._component_icons)
        self.assertIn("org.setuav.core:pod", api._component_icons)

        # Check settings page registered
        self.assertIn("airframe_design.settings.editor", api._settings_pages)
        self.assertIn("org.setuav.core:tip-cap", api._project_upgraders)

        # Check attachment anchors registered
        self.assertIsNotNone(api.attachment_anchor("wing_surface"))
        self.assertIsNotNone(api.attachment_anchor("fuselage_tail"))
        self.assertIsNotNone(api.attachment_anchor("boom_station"))
        self.assertIsNotNone(api.attachment_anchor("between_booms"))
        self.assertIsNotNone(api.attachment_anchor("pod_station"))
        self.assertIsNotNone(api.attachment_anchor("between_pods"))

        # 2. Deactivate
        plugin.deactivate(api)

        # Verify all contributions cleaned up
        self.assertEqual(len(api._pending_toolbar_items), 0)
        self.assertNotIn("org.setuav.core:lifting-surface", api._component_models)
        self.assertNotIn("org.setuav.core:fuselage", api._component_models)
        self.assertNotIn("org.setuav.core:control-surface", api._component_models)
        self.assertNotIn("org.setuav.core:root-fairing", api._component_models)
        self.assertNotIn("org.setuav.core:tip-cap", api._component_models)
        self.assertNotIn("org.setuav.core:boom", api._component_models)
        self.assertNotIn("org.setuav.core:pod", api._component_models)

        self.assertNotIn("org.setuav.core:lifting-surface", api._component_editors)
        self.assertNotIn("org.setuav.core:fuselage", api._component_editors)
        self.assertNotIn("org.setuav.core:control-surface", api._component_editors)
        self.assertNotIn("org.setuav.core:root-fairing", api._component_editors)
        self.assertNotIn("org.setuav.core:tip-cap", api._component_editors)
        self.assertNotIn("org.setuav.core:boom", api._component_editors)
        self.assertNotIn("org.setuav.core:pod", api._component_editors)
        self.assertEqual(api.subpart_types, frozenset())
        self.assertNotIn("org.setuav.core:tip-cap", api._project_upgraders)

        self.assertNotIn("org.setuav.core:lifting-surface", api._component_icons)
        self.assertNotIn("org.setuav.core:fuselage", api._component_icons)
        self.assertNotIn("org.setuav.core:control-surface", api._component_icons)
        self.assertNotIn("org.setuav.core:root-fairing", api._component_icons)
        self.assertNotIn("org.setuav.core:tip-cap", api._component_icons)
        self.assertNotIn("org.setuav.core:boom", api._component_icons)
        self.assertNotIn("org.setuav.core:pod", api._component_icons)

        self.assertNotIn("airframe_design.settings.editor", api._settings_pages)
        self.assertIsNone(api.attachment_anchor("wing_surface"))
        self.assertIsNone(api.attachment_anchor("fuselage_tail"))
        self.assertIsNone(api.attachment_anchor("boom_station"))
        self.assertIsNone(api.attachment_anchor("between_booms"))
        self.assertIsNone(api.attachment_anchor("pod_station"))
        self.assertIsNone(api.attachment_anchor("between_pods"))

    def test_plugin_manager_toggle_airframe_design_plugin(self) -> None:
        from setuav_studio.plugin.manager import PluginManager

        api = StudioAPI()
        manager = PluginManager(api)
        plugin = AirframeDesignPlugin()

        # Toggle on (this is what Plugin Manager UI does)
        manager.activate(plugin)
        self.assertTrue(manager.is_active(plugin.id))

        # Toggle off
        manager.deactivate(plugin.id)
        self.assertFalse(manager.is_active(plugin.id))

    def test_activate_after_native_registrations(self) -> None:
        from setuav_studio.ui.shell.native_registrations import register_native_contributions

        api = StudioAPI()
        register_native_contributions(api)

        plugin = AirframeDesignPlugin()
        plugin.activate(api)

        # Fuselage model and editor should now be registered
        self.assertIn("org.setuav.core:fuselage", api._component_models)
        self.assertIn("org.setuav.core:fuselage", api._component_editors)

        plugin.deactivate(api)


if __name__ == "__main__":
    unittest.main()
