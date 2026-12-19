"""Tests for AirframeDesignPlugin lifecycle (activate / deactivate)."""

from __future__ import annotations

import unittest

from plugins.geometry import AirframeDesignPlugin
from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.testing import activate
from setuav_studio.ui.api import StudioUI
from tests._common import get_qapp

_TYPES = tuple(
    f"org.setuav.core:{name}"
    for name in (
        "lifting-surface",
        "fuselage",
        "control-surface",
        "root-fairing",
        "tip-cap",
        "boom",
        "pod",
    )
)
_ANCHORS = (
    "wing_surface",
    "fuselage_nose",
    "fuselage_tail",
    "boom_station",
    "between_booms",
    "pod_nose",
    "pod_tail",
    "pod_station",
    "between_pods",
)


class AirframeDesignPluginLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_activate_and_deactivate_lifecycle(self) -> None:
        api = StudioAPI()
        ui = StudioUI(api)
        manager = PluginManager(api)

        manager.activate(AirframeDesignPlugin())

        # Toolbar items wait for the shell, which is not bound.
        self.assertEqual(
            {item.id for item in ui._pending_toolbar_items},
            {
                "airframe.create-fuselage",
                "airframe.create-lifting-surface",
                "airframe.create-control-surface",
                "airframe.create-boom",
                "airframe.create-pod",
            },
        )
        for type_id in _TYPES:
            self.assertIn(type_id, api._component_models)
            self.assertIn(type_id, ui._component_editors)
            contribution = api.get_component_type(type_id)
            assert contribution is not None
            self.assertIsNotNone(contribution.icon)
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
        self.assertIn("org.setuav.core:tip-cap", api._project_upgraders)
        for anchor_id in _ANCHORS:
            self.assertIsNotNone(api.attachment_anchor(anchor_id))

        manager.deactivate(AirframeDesignPlugin.id)

        self.assertFalse(manager.is_active(AirframeDesignPlugin.id))
        self.assertEqual(ui._pending_toolbar_items, [])
        for type_id in _TYPES:
            self.assertNotIn(type_id, api._component_models)
            self.assertNotIn(type_id, ui._component_editors)
            self.assertIsNone(api.get_component_type(type_id))
        self.assertEqual(api.subpart_types, frozenset())
        self.assertNotIn("org.setuav.core:tip-cap", api._project_upgraders)
        for anchor_id in _ANCHORS:
            self.assertIsNone(api.attachment_anchor(anchor_id))

    def test_activates_without_a_user_interface(self) -> None:
        api = StudioAPI()
        manager = PluginManager(api)

        manager.activate(AirframeDesignPlugin())

        self.assertFalse(api.has_ui)
        for type_id in _TYPES:
            self.assertIn(type_id, api._component_models)
            self.assertIn(type_id, api._component_derivers)
        for anchor_id in _ANCHORS:
            self.assertIsNotNone(api.attachment_anchor(anchor_id))
        manager.deactivate(AirframeDesignPlugin.id)
        for type_id in _TYPES:
            self.assertNotIn(type_id, api._component_derivers)

    def test_activate_after_native_registrations(self) -> None:
        from setuav_studio.ui.shell.native_registrations import register_native_contributions

        api = StudioAPI()
        ui = StudioUI(api)
        register_native_contributions(api)

        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)

        # Fuselage model and editor should now be registered
        self.assertIn("org.setuav.core:fuselage", api._component_models)
        self.assertIn("org.setuav.core:fuselage", ui._component_editors)

        manager.deactivate(plugin.id)


if __name__ == "__main__":
    unittest.main()
