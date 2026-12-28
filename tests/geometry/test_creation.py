"""Tests for geometry component creation commands."""

from __future__ import annotations

import unittest
from pathlib import Path

import shiboken6

from plugins.geometry.plugin import AirframeDesignPlugin
from plugins.geometry.ui.creation import AirframeCreationController
from setuav_studio.api import ToolbarContribution, ToolbarMenuItemContribution
from setuav_studio.project import ProjectDocument
from tests._common import get_qapp, studio_api_with_ui, table_item


def _enabled(contribution: ToolbarContribution | ToolbarMenuItemContribution) -> bool:
    assert contribution.enabled_when is not None
    return contribution.enabled_when()


class GeometryCreationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = studio_api_with_ui()
        plugin = AirframeDesignPlugin()
        plugin.activate(self.api)
        self.addCleanup(plugin.deactivate, self.api)
        self.statuses: list[tuple[str, str, int]] = []
        self.api._host.bind_status_handler(
            lambda message, level, timeout: self.statuses.append((message, level, timeout))
        )
        self.project = ProjectDocument(
            Path("geometry-creation.suav"),
            {"components": [], "assemblies": []},
        )
        self.api._host.set_project(self.project)
        self.controller = AirframeCreationController(self.api)

    def test_toolbar_contributions_dispatch_and_predicates(self) -> None:
        contributions = self.controller.contributions()
        self.assertEqual(
            tuple(c.id for c in contributions),
            AirframeCreationController.toolbar_ids,
        )
        fuse_act, wing_act, cs_act, pod_act, boom_act = contributions

        self.assertTrue(_enabled(fuse_act))
        self.assertTrue(_enabled(wing_act))
        # A control surface needs a selected lifting surface.
        self.assertFalse(_enabled(cs_act))
        self.assertTrue(_enabled(boom_act))
        self.assertTrue(_enabled(pod_act))

        self.project.read_only = True
        self.assertFalse(_enabled(fuse_act))
        self.assertFalse(_enabled(wing_act))
        self.assertFalse(_enabled(boom_act))
        self.assertFalse(_enabled(pod_act))

    def test_add_fuselage_allows_adding_sections_and_updates_table(self) -> None:
        from plugins.geometry.ui.editors.fuselage import FuselageEditor

        self.controller.add_fuselage()
        fuse = next(
            c
            for c in self.project.data["components"]
            if c.get("type") == "org.setuav.core:fuselage"
        )
        self.assertNotIn("attach_to", fuse)
        editor = FuselageEditor(self.api, fuse)
        self.addCleanup(shiboken6.delete, editor)
        self.assertEqual(editor.sections_table.rowCount(), 3)
        self.assertEqual(table_item(editor.segments_table, 0, 1).text(), "3")

        editor._add_section()
        self.assertEqual(editor.sections_table.rowCount(), 4)
        self.assertEqual(len(editor._sections()), 4)
        self.assertEqual(table_item(editor.segments_table, 0, 1).text(), "4")

    def test_add_fuselage_populates_mass_transform_envelope(self) -> None:
        self.controller.add_fuselage()
        fuse = next(
            c
            for c in self.project.data["components"]
            if c.get("type") == "org.setuav.core:fuselage"
        )
        self._assert_valid_physical_contract(fuse)
        self.assertEqual(fuse["envelope"]["shape"], "trapezoid")
        self.assertEqual(fuse["mass"], 350.0)
        self.assertNotIn("attach_to", fuse)

    def test_add_lifting_surface_populates_mass_transform_envelope(self) -> None:
        self.controller.add_fuselage()
        self.controller.add_lifting_surface()
        self.controller.add_lifting_surface()

        wings = [
            c
            for c in self.project.data["components"]
            if c.get("type") == "org.setuav.core:lifting-surface"
        ]
        self.assertEqual([c["name"] for c in wings], ["Lifting Surface", "Lifting Surface 2"])

        for comp in wings:
            self._assert_valid_physical_contract(comp)
            self.assertEqual(comp["envelope"]["shape"], "box")
            self.assertEqual(comp["mirror"], "XZ")
            # A lifting surface is mounted on the fuselage.
            self.assertEqual(comp["attach_to"], "fuselage")

    def test_add_control_surface_populates_mass_transform_envelope(self) -> None:
        self.controller.add_lifting_surface()
        wing = next(
            c
            for c in self.project.data["components"]
            if c.get("type") == "org.setuav.core:lifting-surface"
        )
        self.api.set_selection(wing)

        self.controller.add_control_surface()
        cs = next(
            c
            for c in self.project.data["components"]
            if c.get("type") == "org.setuav.core:control-surface"
        )
        self._assert_valid_physical_contract(cs)
        self.assertEqual(cs["mass"], 25.0)
        self.assertEqual(cs["name"], "Control Surface")
        self.assertEqual(cs["parameters"]["geometry"]["type"], "aileron")
        self.assertEqual(cs["envelope"]["shape"], "box")
        self.assertEqual(cs["attach_to"], wing["id"])

    def test_add_control_surface_toolbar_action_ignores_qt_checked_arg(self) -> None:
        from PySide6.QtGui import QAction

        self.controller.add_lifting_surface()
        wing = next(
            c
            for c in self.project.data["components"]
            if c.get("type") == "org.setuav.core:lifting-surface"
        )
        self.api.set_selection(wing)

        cs_contrib = self.controller.contributions()[2]
        assert cs_contrib.callback is not None
        action = QAction(cs_contrib.title)
        # Simulates Qt's QAction.triggered(bool) emitting False on click.
        action.triggered.connect(cs_contrib.callback)
        action.trigger()

        control_surfaces = [
            c
            for c in self.project.data["components"]
            if c.get("type") == "org.setuav.core:control-surface"
        ]
        self.assertEqual(len(control_surfaces), 1)
        self.assertEqual(control_surfaces[0]["attach_to"], wing["id"])

    def _assert_valid_physical_contract(self, comp: dict) -> None:
        self.assertIn("mass", comp)
        self.assertIsInstance(comp["mass"], (int, float))
        self.assertGreater(comp["mass"], 0.0)

        self.assertIn("transform", comp)
        self.assertIsInstance(comp["transform"], dict)
        self.assertIn("position", comp["transform"])
        self.assertIn("rotation", comp["transform"])

        self.assertIn("envelope", comp)
        self.assertIsInstance(comp["envelope"], dict)
        self.assertIn(comp["envelope"]["shape"], {"box", "trapezoid", "cylinder"})
        self.assertIn("size_mm", comp["envelope"])
        self.assertIn("offset_mm", comp["envelope"])


if __name__ == "__main__":
    unittest.main()
