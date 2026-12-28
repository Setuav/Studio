"""Values shown outside property cells keep their precision in the active display unit."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

import shiboken6

from plugins.geometry.plugin import AirframeDesignPlugin
from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.project import ProjectDocument
from setuav_studio.testing import activate
from setuav_studio.units import get_unit_manager
from tests._common import get_qapp, studio_api_with_ui


def _fuselage() -> dict[str, Any]:
    return {
        "id": "fuselage-1",
        "name": "Fuselage",
        "type": "org.setuav.core:fuselage",
        "parameters": {
            "geometry": {
                "segments": [
                    {
                        "id": "seg_1",
                        "sections": [
                            {
                                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "profile": {"type": "circle", "diameter": 80.0},
                            },
                            {
                                "position": {"x": 255.0, "y": 0.0, "z": 0.0},
                                "profile": {"type": "ellipse", "width": 125.0, "height": 60.0},
                            },
                        ],
                    }
                ]
            }
        },
    }


class UnitDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()

    def setUp(self) -> None:
        get_unit_manager().set_display_unit("length", "m")

    def test_section_list_rows_split_width_and_height(self) -> None:
        from plugins.geometry.ui.editors.fuselage.profile_editor import (
            section_list_headers,
            section_list_row,
        )

        def row(profile: dict) -> tuple[str, ...]:
            return section_list_row(0, {"position": {"x": 255.0}, "profile": profile})

        self.assertEqual(section_list_headers()[2:], ["X", "Width", "Height"])
        self.assertEqual(
            row({"type": "super_ellipse", "width": 125.0, "height": 60.0, "n": 2.0}),
            ("1", "Super Ellipse", "0.255 m", "0.125 m", "0.06 m"),
        )
        self.assertEqual(row({"type": "circle", "diameter": 90.0})[3:], ("0.09 m", "0.09 m"))
        self.assertEqual(row({"type": "point"})[1:], ("Point", "0.255 m", "—", "—"))
        polygon = {
            "type": "polygon",
            "vertices": [
                {"y": -40.0, "z": -10.0, "radius": 0.0},
                {"y": 40.0, "z": -10.0, "radius": 0.0},
                {"y": 0.0, "z": 50.0, "radius": 0.0},
            ],
        }
        self.assertEqual(row(polygon)[3:], ("0.08 m", "0.06 m"))

    def test_fuselage_section_list(self) -> None:
        from plugins.geometry.ui.editors.fuselage import FuselageEditor

        # An editor's subscriptions end with it only when Studio has a user interface.
        api = studio_api_with_ui()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)
        fuselage = _fuselage()
        api._host.set_project(ProjectDocument(Path("test.suav"), {"components": [fuselage]}))

        editor = FuselageEditor(api, fuselage)
        self.addCleanup(shiboken6.delete, editor)
        texts = [
            item.text()
            for column in range(editor.sections_table.columnCount())
            if (item := editor.sections_table.item(1, column)) is not None
        ]
        self.assertEqual(texts, ["2", "Ellipse", "0.255 m", "0.125 m", "0.06 m"])

    def test_envelope_section_table(self) -> None:
        from setuav_studio.api import StudioEvents
        from setuav_studio.ui.editor.envelope import EnvelopeEditor

        api = StudioAPI()
        component = {
            "id": "box",
            "type": "org.setuav.core:battery",
            "envelope": {
                "shape": "box",
                "size_mm": {"x": 100.0, "y": 45.0, "z": 30.0},
                "offset_mm": {"x": 0.0, "y": 0.0, "z": 0.0},
                "sections": [
                    {"station_x_mm": 255.0, "width_mm": 45.0, "height_mm": 30.0},
                    {"station_x_mm": 355.0, "width_mm": 45.0, "height_mm": 30.0},
                ],
            },
        }
        api._host.set_project(ProjectDocument(Path("test.suav"), {"components": [component]}))
        editor = EnvelopeEditor(api, component)
        self.addCleanup(editor.deleteLater)
        item = editor.sections_table.item(0, 0)
        assert item is not None
        self.assertEqual(item.text(), "0.255")
        self.assertEqual(editor._sections_title.label.text(), "BBox Sections [m]")

        api.units.set_display_unit("length", "mm")
        api.publish(StudioEvents.UNITS_CHANGED)
        editor.resize(480, 800)
        editor.show()
        self.assertEqual(editor._sections_title.label.text(), "BBox Sections [mm]")
        table = editor.sections_table
        for column in range(table.columnCount()):
            self.assertGreaterEqual(table.columnWidth(column), table.sizeHintForColumn(column))

    def test_table_parameter_cells(self) -> None:
        from setuav_studio.ui.editor.component import _format_table_cell_value

        column = ParameterField(key="x", unit="mm", decimals=1)
        self.assertEqual(_format_table_cell_value(255.0, column), "0.255")

    def test_tip_cap_description_names_its_shape(self) -> None:
        from plugins.geometry.components import TipCap
        from plugins.geometry.ui.description import describe

        cap = {"type": TipCap.COMPONENT_TYPE, "parameters": {"geometry": {"type": "winglet"}}}
        self.assertEqual(describe("Tip Cap", cap), "Tip Cap (Winglet)")

    def test_geometry_editors_subscribe_and_clean_up_units_event(self) -> None:
        from PySide6.QtWidgets import QApplication

        from plugins.geometry.engine.lifting_surface_root_fairing import new_root_fairing_geometry
        from plugins.geometry.engine.lifting_surface_tips import new_tip_cap_geometry
        from plugins.geometry.ui.editors.control_surface import ControlSurfaceEditor
        from plugins.geometry.ui.editors.fuselage import FuselageEditor
        from plugins.geometry.ui.editors.lifting_surface import LiftingSurfaceEditor
        from plugins.geometry.ui.editors.root_fairing import RootFairingEditor
        from plugins.geometry.ui.editors.tip_cap import TipCapEditor
        from setuav_studio.api import StudioEvents
        from setuav_studio.project import open_project
        from tests._common import TEST_PROJECT_PATH

        project = open_project(TEST_PROJECT_PATH)
        fuselage = _fuselage()
        wing = project.get_component("main-wing")
        assert wing is not None
        wing["attach_to"] = fuselage["id"]
        cs: dict[str, Any] = {
            "id": "cs-1",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.5,
                    "eta_end": 0.9,
                    "chord_fraction": 0.25,
                }
            },
        }
        rf: dict[str, Any] = {
            "id": "rf-1",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "main-wing",
            "parameters": {"geometry": new_root_fairing_geometry("fairing")},
        }
        wl: dict[str, Any] = {
            "id": "wl-1",
            "name": "Tip Cap",
            "type": "org.setuav.core:tip-cap",
            "attach_to": "main-wing",
            "parameters": {"geometry": new_tip_cap_geometry("winglet")},
        }
        api = studio_api_with_ui()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)
        api._host.set_project(
            ProjectDocument(Path("test.suav"), {"components": [fuselage, wing, cs, rf, wl]})
        )

        before = len(api._event_subscribers.get(StudioEvents.UNITS_CHANGED, []))
        fus_editor = FuselageEditor(api, fuselage)
        wing_editor = LiftingSurfaceEditor(api, wing)
        cs_editor = ControlSurfaceEditor(api, cs)
        rf_editor = RootFairingEditor(api, rf)
        wl_editor = TipCapEditor(api, wl)

        # FuselageEditor, LiftingSurfaceEditor, its wing and section DriverPlanformTables,
        # ControlSurfaceEditor, RootFairingEditor, TipCapEditor.
        during = len(api._event_subscribers.get(StudioEvents.UNITS_CHANGED, []))
        self.assertEqual(during - before, 7)

        # Live unit switch updates displayed units via StudioEvents.UNITS_CHANGED.
        get_unit_manager().set_display_unit("length", "mm")
        get_unit_manager().units_changed.emit()
        texts = [
            item.text()
            for column in range(fus_editor.sections_table.columnCount())
            if (item := fus_editor.sections_table.item(1, column)) is not None
        ]
        self.assertIn("255.0 mm", texts)
        header = fus_editor.sections_table.horizontalHeaderItem(2)
        assert header is not None
        self.assertEqual(header.text(), "X")

        # Destroying editors automatically unsubscribes all unit listeners.
        from PySide6.QtCore import QCoreApplication, QEvent

        fus_editor.deleteLater()
        wing_editor.deleteLater()
        cs_editor.deleteLater()
        rf_editor.deleteLater()
        wl_editor.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
        after = len(api._event_subscribers.get(StudioEvents.UNITS_CHANGED, []))
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
