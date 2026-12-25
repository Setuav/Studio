"""Tests for Boom (Tube / Lofted), mirroring with its parent, and Core Transform Attachment Anchors."""

from __future__ import annotations

import math
import unittest
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox

from plugins.electrical_propulsion.components import Battery, Propulsor
from plugins.geometry.components import Boom
from plugins.geometry.engine import (
    BOOM_DEFAULTS,
    boom_parameters,
    build_boom_geometry,
    build_lifting_surface_geometry,
    build_project_geometry,
    compute_geometry_envelope,
    new_between_booms_anchor,
    new_boom_geometry,
    new_fuselage_tail_anchor,
    new_wing_surface_anchor,
)
from plugins.geometry.plugin import AirframeDesignPlugin
from plugins.geometry.ui.editors.boom import BoomEditor
from setuav_studio.api import StudioAPI
from setuav_studio.model.expression import get_expression
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument
from setuav_studio.testing import activate
from setuav_studio.ui.editor.transform import TransformEditor
from setuav_studio.ui.widget.table import ExpressionPropertyCell
from setuav_studio.utilities.transform import resolve_world_transform, rotate_vector
from tests._common import cell_widget, get_qapp


class BoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    @staticmethod
    def _boom_component(
        comp_id: str = "boom",
        *,
        y: float = 220.0,
        **geom_kwargs: Any,
    ) -> dict[str, Any]:
        return {
            "kind": "component",
            "id": comp_id,
            "name": "Boom",
            "type": "org.setuav.core:boom",
            "mass": 80.0,
            "transform": {
                "position": {"x": 200.0, "y": y, "z": 0.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "parameters": {"geometry": new_boom_geometry(**geom_kwargs)},
        }

    def test_parameters_validation(self) -> None:
        params = boom_parameters(new_boom_geometry())
        self.assertEqual(params, BOOM_DEFAULTS)
        self.assertEqual(params.construction, "tube")
        self.assertEqual(params.cross_section, "circle")
        self.assertAlmostEqual(params.aft_length, 500.0)

        with self.assertRaises(ValueError):
            boom_parameters({"construction": "printed"})
        with self.assertRaises(ValueError):
            boom_parameters({"cross_section": "hex"})
        with self.assertRaises(ValueError):
            boom_parameters({"length": 0.0})
        with self.assertRaises(ValueError):
            boom_parameters({"length": 300.0, "forward_extension": 350.0})
        with self.assertRaises(ValueError):
            boom_parameters({"diameter": 0.0})
        with self.assertRaises(ValueError):
            boom_parameters({"diameter": 12.0, "inner_diameter": 12.0})
        # A boom saved before tubes had a bore is solid; a lofted boom has none.
        self.assertEqual(boom_parameters({"diameter": 12.0}).inner_diameter, 0.0)
        boom_parameters({"construction": "lofted", "diameter": 8.0, "inner_diameter": 10.0})
        self.assertEqual(new_boom_geometry(diameter=20.0)["inner_diameter"], 18.0)

    def test_tube_round_square_and_lofted_boom_geometry(self) -> None:
        round_tube = self._boom_component(
            construction="tube",
            cross_section="circle",
            length=600.0,
            forward_extension=150.0,
            diameter=16.0,
        )
        rt_loft = build_boom_geometry(round_tube)[0]
        self.assertEqual(len(rt_loft.sections), 2)
        self.assertAlmostEqual(rt_loft.sections[0].points[0][0], -150.0, places=3)
        self.assertAlmostEqual(rt_loft.sections[1].points[0][0], 450.0, places=3)
        self.assertAlmostEqual(
            max(p[1] for p in rt_loft.sections[0].points)
            - min(p[1] for p in rt_loft.sections[0].points),
            16.0,
            delta=0.2,
        )

        sq_tube = self._boom_component(
            construction="tube",
            cross_section="square",
            length=500.0,
            forward_extension=0.0,
            diameter=15.0,
        )
        sq_loft = build_boom_geometry(sq_tube)[0]
        self.assertAlmostEqual(
            max(p[1] for p in sq_loft.sections[0].points)
            - min(p[1] for p in sq_loft.sections[0].points),
            15.0,
            delta=0.2,
        )
        self.assertAlmostEqual(
            max(p[2] for p in sq_loft.sections[0].points)
            - min(p[2] for p in sq_loft.sections[0].points),
            15.0,
            delta=0.2,
        )

        lofted = self._boom_component(
            construction="lofted",
            length=750.0,
            forward_extension=250.0,
            root_diameter=30.0,
            tip_diameter=20.0,
            aspect_ratio=1.5,
        )
        l_loft = build_boom_geometry(lofted)[0]
        root_pts = l_loft.sections[0].points
        tip_pts = l_loft.sections[1].points
        self.assertAlmostEqual(root_pts[0][0], -250.0, places=3)
        self.assertAlmostEqual(tip_pts[0][0], 500.0, places=3)
        self.assertAlmostEqual(
            max(p[2] for p in root_pts) - min(p[2] for p in root_pts), 45.0, delta=0.2
        )
        self.assertAlmostEqual(
            max(p[1] for p in tip_pts) - min(p[1] for p in tip_pts), 20.0, delta=0.2
        )

    def test_bilateral_mirror_scene_and_envelope(self) -> None:
        comp = self._boom_component(
            y=220.0,
            construction="tube",
            length=500.0,
            forward_extension=100.0,
            diameter=24.0,
        )
        comp["mirror"] = "XZ"
        env = compute_geometry_envelope(comp)
        self.assertIsNotNone(env)
        assert env is not None
        comp["envelope"] = env

        expected_vol = math.pi * (12.0**2) * 500.0
        self.assertAlmostEqual(env["volume_mm3"], expected_vol, delta=0.001 * expected_vol)
        self.assertAlmostEqual(env["size_mm"]["x"], 500.0, delta=0.5)
        self.assertAlmostEqual(env["offset_mm"]["x"], 150.0, delta=0.5)

        scene = build_project_geometry(
            ProjectDocument(Path("boom.suav"), {"components": [comp], "assemblies": []}),
            {"org.setuav.core:boom": build_boom_geometry},
        )
        self.assertEqual(len(scene.lofts), 2)
        ys = sorted(loft.sections[0].points[0][1] for loft in scene.lofts)
        self.assertLess(ys[0], -200.0)
        self.assertGreater(ys[1], 200.0)

    def test_boom_model_exposes_tube_and_lofted_properties(self) -> None:
        comp = self._boom_component(
            construction="tube",
            cross_section="square",
            length=700.0,
            forward_extension=150.0,
            diameter=18.0,
        )
        model: Any = Boom(comp)
        self.assertEqual(model.construction, "tube")
        self.assertEqual(model.cross_section, "square")
        self.assertEqual(model.length, 700.0)
        self.assertEqual(model.forward_extension, 150.0)
        self.assertEqual(model.aft_length, 550.0)
        self.assertEqual(model.diameter, 18.0)
        self.assertNotIn("wall_thickness", {f.key for f in Boom.fields_of(comp)})
        self.assertEqual(model.inner_diameter, 16.0)

    def test_boom_editor_tube_lofted_expressions_and_undo(self) -> None:
        api = StudioAPI()
        statuses: list[tuple[str, str, int]] = []
        api._host.bind_status_handler(
            lambda message, level, timeout: statuses.append((message, level, timeout))
        )
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("boom-editor.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()

            boom = project.get_component("boom")
            assert boom is not None
            editor = BoomEditor(api, boom)
            self.assertFalse(hasattr(editor, "placement_table"))
            # General: identity and the construction, which decides the cross-section.
            general = editor.general_table
            self.assertEqual(
                [editor._property_key(general, r) for r in range(general.rowCount())],
                ["name", "type", "construction"],
            )

            def geom_keys() -> list[str]:
                keys: list[str] = []
                for tbl in editor.property_tables:
                    for r in range(tbl.rowCount()):
                        if (item := tbl.item(r, 0)) is not None:
                            keys.append(str(item.data(Qt.ItemDataRole.UserRole)))
                return keys

            self.assertIn("diameter", geom_keys())
            self.assertNotIn("wall_thickness", geom_keys())
            self.assertIn("inner_diameter", geom_keys())
            self.assertNotIn("root_diameter", geom_keys())

            def type_into(table: Any, row: int, text: str) -> ExpressionPropertyCell:
                cell = cell_widget(table, row, 1, ExpressionPropertyCell)
                cell.line_edit.setText(text)
                cell._commit_line_edit(force=True)
                return cell

            type_into(editor.geometry_table, 0, "= 500 + 200")
            self.assertAlmostEqual(boom["parameters"]["geometry"]["length"], 700.0)
            self.assertEqual(
                get_expression(boom["parameters"]["geometry"], "length"), "= 500 + 200"
            )

            # A forward extension longer than the boom is refused and its cell marked.
            cell = type_into(editor.geometry_table, 1, "850")
            self.assertAlmostEqual(boom["parameters"]["geometry"]["forward_extension"], 0.0)
            self.assertTrue(cell._has_error)
            self.assertTrue(any(level == "error" for _, level, _ in statuses))

            api.set_field(boom, "construction", "lofted")
            self.assertIn("root_diameter", geom_keys())
            self.assertIn("tip_diameter", geom_keys())
            self.assertNotIn("diameter", geom_keys())
            self.assertNotIn("inner_diameter", geom_keys())

            api.undo()
            self.assertEqual(boom["parameters"]["geometry"]["construction"], "tube")
            self.assertIn("diameter", geom_keys())
            shiboken6.delete(editor)
        finally:
            manager.deactivate(plugin.id)

    def test_boom_fields_are_set_through_the_api_and_checked_as_a_whole(self) -> None:
        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("boom-fields.suav"), {"components": [], "assemblies": []}
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()
            boom = project.get_component("boom")
            assert boom is not None
            geometry = boom["parameters"]["geometry"]

            api.set_field(boom, "length", 800.0)
            api.set_field(boom, "forward_extension", 200.0)
            self.assertAlmostEqual(api.get_field(boom, "aft_length"), 600.0)
            with self.assertRaisesRegex(ValueError, "not set directly"):
                api.set_field(boom, "aft_length", 100.0)
            with self.assertRaisesRegex(ValueError, "inner_diameter"):
                api.set_field(boom, "inner_diameter", geometry["diameter"])
            with self.assertRaisesRegex(ValueError, "forward_extension"):
                api.set_field(boom, "length", 100.0)
            self.assertAlmostEqual(geometry["length"], 800.0)

            api.set_field(boom, "construction", "lofted")
            keys = [f.key for f in api.fields(boom)]
            self.assertIn("root_diameter", keys)
            self.assertNotIn("inner_diameter", keys)
        finally:
            manager.deactivate(plugin.id)

    def test_core_transform_anchor_span_length_and_offset_workflow(self) -> None:
        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("transform-anchor.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_fuselage()
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()

            boom = project.get_component("boom")
            wing = project.get_component("lifting-surface")
            assert boom is not None and wing is not None

            self.assertEqual(boom.get("attach_to"), wing["id"])
            self.assertEqual(boom.get("anchor", {}).get("type"), "wing_surface")
            # It mirrors with the wing.
            self.assertNotIn("mirror", boom)
            self.assertEqual(api.mirror_plane(boom), "XZ")

            base_pos = dict(boom["transform"]["position"])
            self.assertAlmostEqual(base_pos["y"], 175.0, delta=1.0)
            self.assertAlmostEqual(boom["anchor"]["span_position"], 175.0, delta=1.0)

            tf_editor = TransformEditor(api, boom)
            self.assertEqual(tf_editor.transform_table.verticalHeaderItem(0).text(), "Offset")
            for spin in tf_editor.position_spins.values():
                self.assertTrue(spin.isEnabled())

            # Switch Span Mode to Length -> set Span Position = 250 mm (half of 500 mm semi-span).
            wing_contrib = api.attachment_anchor("wing_surface")
            assert wing_contrib is not None
            tf_editor._on_anchor_combo_changed(wing_contrib, "span_mode", "length")
            fields = (
                wing_contrib.fields(boom["anchor"])
                if callable(wing_contrib.fields)
                else wing_contrib.fields
            )
            span_field = next(f for f in fields if f.key == "span_position")
            tf_editor._on_anchor_numeric_changed(wing_contrib, span_field, "250")
            self.assertAlmostEqual(boom["transform"]["position"]["y"], 250.0, delta=1.0)
            self.assertAlmostEqual(boom["anchor"]["eta"], 0.5, delta=0.01)

            # Switch back to Fraction -> stays at y = 250 mm without jumping.
            tf_editor._on_anchor_combo_changed(wing_contrib, "span_mode", "fraction")
            self.assertAlmostEqual(boom["transform"]["position"]["y"], 250.0, delta=1.0)

            # Editing Offset X/Z shifts transform.position relative to anchor base!
            pos_before_offset = dict(boom["transform"]["position"])
            tf_editor._on_transform_changed("offset", "x", "= -25")
            tf_editor._on_transform_changed("offset", "z", "-4")
            self.assertAlmostEqual(boom["anchor"]["offset"]["x"], -25.0)
            self.assertEqual(get_expression(boom["anchor"]["offset"], "x"), "= -25")
            self.assertAlmostEqual(
                boom["transform"]["position"]["x"], pos_before_offset["x"] - 25.0, delta=0.05
            )
            self.assertAlmostEqual(
                boom["transform"]["position"]["z"], pos_before_offset["z"] - 4.0, delta=0.05
            )

            # Switching Anchor back to Origin preserves resolved position and switches header.
            resolved_before = dict(boom["transform"]["position"])
            tf_editor._on_anchor_mode_changed("")
            self.assertNotIn("anchor", boom)
            self.assertEqual(tf_editor.transform_table.verticalHeaderItem(0).text(), "Position")
            self.assertAlmostEqual(
                boom["transform"]["position"]["x"], resolved_before["x"], delta=0.05
            )

            # Re-attached to the fuselage it is single, as the fuselage is.
            tf_editor._on_attach_to_changed("fuselage")
            self.assertIsNone(api.mirror_plane(boom))
            fuselage_anchor_ids = [
                a.id for a in api.attachment_anchors_for("org.setuav.core:fuselage")
            ]
            self.assertEqual(fuselage_anchor_ids, ["fuselage_nose", "fuselage_tail"])
            tf_editor._on_anchor_mode_changed("fuselage_nose")
            self.assertAlmostEqual(boom["transform"]["position"]["x"], 0.0, delta=0.5)
            tf_editor._on_anchor_mode_changed("fuselage_tail")
            self.assertAlmostEqual(boom["transform"]["position"]["x"], 600.0, delta=0.5)

            # Generic non-geometry component can use Wing Surface anchor, but Boom excludes it from Attached to.
            generic = {
                "kind": "component",
                "id": "sensor-box",
                "name": "Sensor Box",
                "type": "org.setuav.core:generic",
                "attach_to": wing["id"],
                "anchor": new_wing_surface_anchor(
                    span_mode="length", span_position=250.0, side="lower", offset=(0.0, 0.0, -5.0)
                ),
                "mass": 50.0,
                "transform": {
                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
                },
                "envelope": {
                    "shape": "box",
                    "size_mm": {"x": 40.0, "y": 40.0, "z": 20.0},
                    "offset_mm": {"x": 0.0, "y": 0.0, "z": 0.0},
                },
                "parameters": {},
            }
            project.data["components"].append(generic)
            api.derive_components()
            self.assertAlmostEqual(generic["transform"]["position"]["y"], 250.0, delta=1.0)
            self.assertLess(generic["transform"]["position"]["z"], -15.0)

            tf_editor._load_component(boom)
            attach_combo = cell_widget(tf_editor.reference_table, 1, 1, QComboBox)
            attach_ids = {attach_combo.itemData(i) for i in range(attach_combo.count())}
            self.assertIn("", attach_ids)
            self.assertIn("fuselage", attach_ids)
            self.assertIn("lifting-surface", attach_ids)
            self.assertNotIn("sensor-box", attach_ids)
        finally:
            manager.deactivate(plugin.id)

    def test_fuselage_tail_default_boom_insertion(self) -> None:
        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("tail-boom.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_fuselage()
            plugin._creation_controller.add_boom()

            boom = project.get_component("boom")
            assert boom is not None
            self.assertEqual(boom.get("attach_to"), "fuselage")
            self.assertEqual(boom.get("anchor"), new_fuselage_tail_anchor(offset=(-50.0, 0.0, 0.0)))
            self.assertAlmostEqual(boom["transform"]["position"]["x"], 550.0, delta=0.5)
            self.assertIsNone(api.mirror_plane(boom))
        finally:
            manager.deactivate(plugin.id)

    def test_between_booms_anchor_htail_and_inverted_vtail(self) -> None:
        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("between-booms.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()
            plugin._creation_controller.add_lifting_surface()

            boom = project.get_component("boom")
            htail = project.get_component("lifting-surface-2")
            assert boom is not None and htail is not None
            boom_y = float(boom["transform"]["position"]["y"])
            self.assertAlmostEqual(boom_y, 175.0, delta=1.0)

            # Attach htail between twin booms with 25 mm overhang -> auto-fits semi-span to 200 mm!
            htail["attach_to"] = boom["id"]
            htail["anchor"] = new_between_booms_anchor(fraction=1.0, fit_span="auto", overhang=25.0)
            api.derive_components()

            self.assertAlmostEqual(htail["transform"]["position"]["y"], -boom_y, delta=0.5)
            self.assertAlmostEqual(
                htail["parameters"]["geometry"]["sections"][0]["span"], boom_y + 25.0, delta=0.5
            )
            self.assertAlmostEqual(
                htail["parameters"]["geometry"]["planform"]["span"],
                2.0 * (boom_y + 25.0),
                delta=1.0,
            )

            # Verify scene geometry bridges symmetrically from -200 to +200 centered at y=0.
            scene = build_project_geometry(
                project,
                {
                    "org.setuav.core:boom": build_boom_geometry,
                    "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
                },
            )
            tail_ys = [
                p[1]
                for loft in scene.lofts
                if loft.owner_id == htail["id"]
                for sec in loft.sections
                for p in sec.points
            ]
            self.assertAlmostEqual(min(tail_ys), -(boom_y + 25.0), delta=1.0)
            self.assertAlmostEqual(max(tail_ys), boom_y + 25.0, delta=1.0)

            # Inverted V-tail (dihedral = -35°, overhang = 0): apex rises so tips sit on boom axis!
            htail["anchor"]["overhang"] = 0.0
            htail["parameters"]["geometry"]["sections"][0]["dihedral"] = -35.0
            htail["parameters"]["geometry"]["planform"]["dihedral"] = -35.0
            api.derive_components()

            expected_apex_z = boom_y * math.tan(math.radians(35.0))
            self.assertAlmostEqual(htail["transform"]["position"]["z"], expected_apex_z, delta=1.0)
            tip_profile = htail["parameters"]["geometry"]["profiles"][-1]
            # Root z + tip local z == 0 (exact boom axis Z!)
            self.assertAlmostEqual(
                htail["transform"]["position"]["z"] + float(tip_profile["position"]["z"]),
                0.0,
                delta=0.5,
            )
        finally:
            manager.deactivate(plugin.id)

    def test_a_tail_between_turned_booms_stays_on_the_centreline(self) -> None:
        api = StudioAPI()
        manager = activate(AirframeDesignPlugin(), api)
        try:
            project = ProjectDocument(Path("turned.suav"), {"components": [], "assemblies": []})
            api._host.set_project(project)
            boom = api.add_component("org.setuav.core:boom")
            api.attach_component(boom, None, preserve_world_transform=False)
            api.set_field(boom, "mirror", "XZ")
            api.place_component(boom, position={"x": 0.0, "y": 200.0, "z": 30.0})
            tail = api.add_component("org.setuav.core:lifting-surface", boom["id"])
            api.set_component_anchor(tail, "between_booms")
            # A rectangle: its leading edge meets the boom where its root is.
            api.set_field(tail, "tip_chord", api.get_field(tail, "root_chord"))
            api.set_field(tail, "sweep", 0.0)
            components = {c["id"]: c for c in project.data["components"]}
            for roll, pitch, yaw in ((0.0, 0.0, 3.0), (45.0, 0.0, 0.0), (0.0, 5.0, 0.0)):
                with self.subTest(roll=roll, pitch=pitch, yaw=yaw):
                    api.place_component(boom, rotation={"roll": roll, "pitch": pitch, "yaw": yaw})

                    x, y, z = resolve_world_transform(tail["id"], components)[0]
                    aft = boom["parameters"]["geometry"]["length"]
                    station = rotate_vector((aft, 0.0, 0.0), (roll, pitch, yaw))
                    self.assertAlmostEqual(y, 0.0, delta=0.002)
                    self.assertAlmostEqual(x, station[0], delta=0.002)
                    self.assertAlmostEqual(z, 30.0 + station[2], delta=0.002)
                    # It reaches from there to the boom.
                    self.assertAlmostEqual(
                        api.get_field(tail, "span"), 2.0 * (200.0 + station[1]), delta=0.002
                    )
        finally:
            manager.deactivate("org.setuav.studio.airframe_design")

    def test_attach_to_allowlist_for_all_component_types(self) -> None:
        from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin

        api = StudioAPI()
        airframe = AirframeDesignPlugin()
        prop = ElectricalPropulsionPlugin()
        manager = PluginManager(api)
        manager.activate(airframe)
        manager.activate(prop)
        try:
            project = ProjectDocument(
                Path("attach-rules.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert airframe._creation_controller is not None
            airframe._creation_controller.add_fuselage()
            airframe._creation_controller.add_lifting_surface()
            airframe._creation_controller.add_boom()
            airframe._creation_controller.add_pod()

            project.data["components"].extend(
                [
                    {
                        "kind": "component",
                        "id": "prop-1",
                        "name": "Motor",
                        "type": "org.setuav.core:propulsor",
                        "mass": 120.0,
                        "transform": {"position": {"x": 0, "y": 0, "z": 0}, "rotation": {}},
                        "parameters": Propulsor.default_parameters(),
                    },
                    {
                        "kind": "component",
                        "id": "bat-1",
                        "name": "Battery",
                        "type": "org.setuav.core:battery",
                        "mass": 400.0,
                        "transform": {"position": {"x": 0, "y": 0, "z": 0}, "rotation": {}},
                        "parameters": Battery.default_parameters(),
                    },
                    {
                        "kind": "component",
                        "id": "pm-1",
                        "name": "Avionics",
                        "type": "org.setuav.core:point-mass",
                        "mass": 50.0,
                        "transform": {"position": {"x": 0, "y": 0, "z": 0}, "rotation": {}},
                        "parameters": {},
                    },
                ]
            )

            def options_for(comp_id: str) -> set[str]:
                comp = project.get_component(comp_id)
                assert comp is not None
                ed = TransformEditor(api, comp)
                combo = cell_widget(ed.reference_table, 1, 1, QComboBox)
                return {str(combo.itemData(i)) for i in range(combo.count())}

            # Fuselage can only sit on Vehicle.
            self.assertEqual(options_for("fuselage"), {""})

            # Structural and leaf components never see Propulsor, Battery, or Point Mass as targets.
            for cid in ("lifting-surface", "boom", "pod", "prop-1", "bat-1", "pm-1"):
                opts = options_for(cid)
                self.assertIn("", opts)
                self.assertIn("fuselage", opts)
                self.assertNotIn("prop-1", opts)
                self.assertNotIn("bat-1", opts)
                self.assertNotIn("pm-1", opts)
        finally:
            manager.deactivate(prop.id)
            manager.deactivate(airframe.id)

    def test_anchor_properties_exposed_to_formulas_and_symbols(self) -> None:
        from setuav_studio.model.symbol import get_available_symbols_metadata

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("anchor-formula.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()
            plugin._creation_controller.add_pod()

            boom = project.get_component("boom")
            pod = project.get_component("pod")
            assert boom is not None and pod is not None

            # Verify anchor properties appear in project symbols for autocomplete & formula dialog.
            symbols = get_available_symbols_metadata(project.data, api=api)
            boom_entry = next(c for c in symbols["components"] if c["id"] == "boom")
            exprs = {p["expression"] for p in boom_entry["properties"]}
            self.assertIn("boom.anchor.eta", exprs)
            self.assertIn("boom.anchor.chord_fraction", exprs)
            self.assertIn("boom.anchor.span_position", exprs)
            self.assertIn("boom.offset_x", exprs)

            # Bind pod's Span Fraction to =boom.anchor.eta via TransformEditor and change boom's eta.
            pod_tf = TransformEditor(api, pod)
            wing_contrib = api.attachment_anchor("wing_surface")
            assert wing_contrib is not None
            fields = (
                wing_contrib.fields(pod["anchor"])
                if callable(wing_contrib.fields)
                else wing_contrib.fields
            )
            eta_field = next(f for f in fields if f.key == "eta")
            pod_tf._on_anchor_numeric_changed(wing_contrib, eta_field, "=boom.anchor.eta")
            self.assertAlmostEqual(pod["anchor"]["eta"], 0.35)
            self.assertEqual(get_expression(pod["anchor"], "eta"), "=boom.anchor.eta")

            # Moving boom's eta to 0.6 automatically pulls pod's eta and Y position along!
            boom_tf = TransformEditor(api, boom)
            boom_tf._on_anchor_numeric_changed(wing_contrib, eta_field, "0.6")
            self.assertAlmostEqual(pod["anchor"]["eta"], 0.6, places=4)
            self.assertAlmostEqual(pod["transform"]["position"]["y"], 300.0, delta=1.0)
        finally:
            manager.deactivate(plugin.id)

    def test_pod_station_between_pods_chord_align_and_planform_span(self) -> None:
        from plugins.geometry.engine.anchor import (
            new_between_pods_anchor,
            new_boom_station_anchor,
            new_pod_station_anchor,
        )
        from plugins.geometry.ui.editors.lifting_surface import LiftingSurfaceEditor

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("between-pods.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()
            plugin._creation_controller.add_pod()
            plugin._creation_controller.add_lifting_surface()

            boom = project.get_component("boom")
            pod = project.get_component("pod")
            vtail = project.get_component("lifting-surface-2")
            assert boom is not None and pod is not None and vtail is not None

            # Attach pod to boom tail via boom_station: it mirrors with the boom.
            pod["attach_to"] = boom["id"]
            pod["anchor"] = new_boom_station_anchor(fraction=1.0)
            api.derive_components()
            self.assertEqual(api.mirror_plane(pod), "XZ")
            boom_y = float(boom["transform"]["position"]["y"])
            self.assertAlmostEqual(boom_y, 175.0, delta=1.0)

            # Pod Station places a component at 0 / 0.5 / 1.0 of pod length.
            fin = {
                "kind": "component",
                "id": "pod-fin",
                "name": "Pod Fin",
                "type": "org.setuav.core:generic",
                "attach_to": pod["id"],
                "anchor": new_pod_station_anchor(fraction=0.0),
                "mass": 10.0,
                "transform": {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "rotation": {}},
                "parameters": {},
            }
            project.data["components"].append(fin)
            api.derive_components()
            x0 = float(fin["transform"]["position"]["x"])
            fin["anchor"]["fraction"] = 0.5
            api.derive_components()
            x_mid = float(fin["transform"]["position"]["x"])
            fin["anchor"]["fraction"] = 1.0
            api.derive_components()
            x1 = float(fin["transform"]["position"]["x"])
            self.assertGreater(x1, x_mid)
            self.assertGreater(x_mid, x0)
            self.assertAlmostEqual(x_mid, 0.5 * (x0 + x1), delta=0.5)

            # Bridge V-Tail between twin pods (Boom -> Pod -> V-Tail): resolves half_spacing through ancestor Boom!
            vtail["attach_to"] = pod["id"]
            vtail["anchor"] = new_between_pods_anchor(
                fraction=0.5,
                fit_span="auto",
                overhang=0.0,
                chord_align="leading_edge",
            )
            vtail["parameters"]["geometry"]["sections"][0]["dihedral"] = -35.0
            vtail["parameters"]["geometry"]["planform"]["dihedral"] = -35.0
            api.derive_components()

            self.assertAlmostEqual(vtail["transform"]["position"]["y"], -boom_y, delta=0.5)
            self.assertAlmostEqual(
                vtail["parameters"]["geometry"]["sections"][0]["span"], boom_y, delta=0.5
            )
            # Planform Span must equal 2 * boom_y (350 mm), NOT doubled to 700 mm!
            expected_span = 2.0 * boom_y
            root_chord = float(vtail["parameters"]["geometry"]["root"]["chord"])
            tip_chord = float(vtail["parameters"]["geometry"]["sections"][0]["tip"]["chord"])
            expected_area_dm2 = 0.5 * (root_chord + tip_chord) * expected_span / 10000.0

            editor = LiftingSurfaceEditor(api, vtail)
            self.assertAlmostEqual(
                editor.planform_table._current_values["span"], expected_span, delta=1.0
            )
            self.assertAlmostEqual(
                editor.planform_table._current_values["area"], expected_area_dm2, delta=0.1
            )
            shiboken6.delete(editor)

            scope = project.get_scope(api=api)
            vtail_model = scope["lifting_surface_2"]
            self.assertAlmostEqual(vtail_model.span, expected_span, delta=1.0)
            self.assertAlmostEqual(vtail_model.area, expected_area_dm2, delta=0.1)

            # Chord Align shifts V-Tail along pod axis by 0, -0.5 * tip_chord, -tip_chord!
            x_le = float(vtail["transform"]["position"]["x"])
            vtail["anchor"]["chord_align"] = "mid_chord"
            api.derive_components()
            x_mid_c = float(vtail["transform"]["position"]["x"])
            self.assertAlmostEqual(x_mid_c, x_le - 0.5 * tip_chord, delta=0.5)

            vtail["anchor"]["chord_align"] = "trailing_edge"
            api.derive_components()
            x_te = float(vtail["transform"]["position"]["x"])
            self.assertAlmostEqual(x_te, x_le - tip_chord, delta=0.5)
        finally:
            manager.deactivate(plugin.id)

    def test_between_anchors_hidden_when_target_not_mirrored(self) -> None:
        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("mirror-anchors.suav"),
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()
            plugin._creation_controller.add_pod()
            plugin._creation_controller.add_lifting_surface()

            boom = project.get_component("boom")
            pod = project.get_component("pod")
            tail = project.get_component("lifting-surface-2")
            assert boom is not None and pod is not None and tail is not None

            def anchor_options_for(target_id: str) -> set[str]:
                tail["attach_to"] = target_id
                tail.pop("anchor", None)
                ed = TransformEditor(api, tail)
                combo = cell_widget(ed.reference_table, 2, 1, QComboBox)
                return {str(combo.itemData(i)) for i in range(combo.count())}

            # A mirrored boom & pod expose Between Booms / Between Pods.
            self.assertEqual(api.mirror_plane(boom), "XZ")
            self.assertIn("between_booms", anchor_options_for(boom["id"]))
            self.assertIn("boom_station", anchor_options_for(boom["id"]))

            self.assertEqual(api.mirror_plane(pod), "XZ")
            self.assertIn("between_pods", anchor_options_for(pod["id"]))
            self.assertIn("pod_station", anchor_options_for(pod["id"]))

            # Single boom & pod, on a single wing, hide Between Booms / Between Pods.
            wing = project.get_component("lifting-surface")
            assert wing is not None
            api.set_field(wing, "mirror", "")
            self.assertIsNone(api.mirror_plane(boom))
            self.assertIsNone(api.mirror_plane(pod))

            boom_opts = anchor_options_for(boom["id"])
            self.assertIn("boom_station", boom_opts)
            self.assertNotIn("between_booms", boom_opts)

            pod_opts = anchor_options_for(pod["id"])
            self.assertIn("pod_station", pod_opts)
            self.assertNotIn("between_pods", pod_opts)
        finally:
            manager.deactivate(plugin.id)

    def test_a_wing_keeps_its_planform_when_attached_to_an_off_centre_boom(self) -> None:
        api = StudioAPI()
        manager = activate(AirframeDesignPlugin(), api)
        try:
            project = ProjectDocument(Path("span.suav"), {"components": [], "assemblies": []})
            api._host.set_project(project)
            wing = api.add_component("org.setuav.core:lifting-surface")
            boom = api.add_component("org.setuav.core:boom")
            api.attach_component(boom, None, preserve_world_transform=False)
            api.set_field(boom, "mirror", "XZ")
            api.set_field(wing, "mirror", "XZ")
            for component in (boom, wing):
                api.place_component(component, position={"x": 0.0, "y": 250.0, "z": 0.0})
            keys = ("span", "area", "aspect_ratio", "mac")
            before = [api.get_field(wing, key) for key in keys]
            panel = sum(s["span"] for s in wing["parameters"]["geometry"]["sections"])
            self.assertAlmostEqual(before[0], 2.0 * (panel + 250.0))

            api.attach_component(wing, boom["id"], preserve_world_transform=True)

            self.assertAlmostEqual(wing["transform"]["position"]["y"], 0.0)
            for key, value in zip(keys, before, strict=True):
                self.assertAlmostEqual(api.get_field(wing, key), value, msg=key)
        finally:
            manager.deactivate("org.setuav.studio.airframe_design")


if __name__ == "__main__":
    unittest.main()
