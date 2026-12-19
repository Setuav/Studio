"""Tests for single-segment section-based Pod engine, model, standalone editor, and mirroring."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtWidgets import QComboBox

from plugins.geometry.engine import (
    build_boom_geometry,
    build_pod_geometry,
    build_project_geometry,
    compute_geometry_envelope,
    create_default_section,
    new_boom_geometry,
    new_boom_station_anchor,
    new_pod_geometry,
    pod_extent_mm,
    pod_half_height_z,
    pod_segment,
)
from plugins.geometry.models import PodModel
from plugins.geometry.plugin import AirframeDesignPlugin
from plugins.geometry.ui.editors.fuselage import FuselageEditor
from plugins.geometry.ui.editors.pod import PodEditor
from setuav_studio.api import StudioAPI
from setuav_studio.model.expression import get_expression
from setuav_studio.project import ProjectDocument
from setuav_studio.testing import activate
from setuav_studio.ui.editor.transform import TransformEditor
from setuav_studio.ui.widget.table import ExpressionPropertyCell
from setuav_studio.utilities.mass_balance import resolve_aircraft_mass_properties
from tests._common import get_qapp


class PodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    @staticmethod
    def _pod_component(
        comp_id: str = "pod",
        *,
        y: float = 220.0,
        attach_to: str | None = None,
        anchor: dict[str, Any] | None = None,
        **geom_kwargs: Any,
    ) -> dict[str, Any]:
        return {
            "kind": "component",
            "id": comp_id,
            "name": "Pod",
            "type": "org.setuav.core:pod",
            **({"attach_to": attach_to} if attach_to else {}),
            **({"anchor": anchor} if anchor else {}),
            "mass": 90.0,
            "transform": {
                "position": {"x": 100.0, "y": y, "z": 0.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "parameters": {"geometry": new_pod_geometry(**geom_kwargs)},
        }

    def test_single_segment_validation_and_extents(self) -> None:
        geom = new_pod_geometry()
        seg = pod_segment(geom)
        self.assertEqual(len(geom["segments"]), 1)
        self.assertEqual(len(seg["sections"]), 4)
        self.assertEqual(seg["loft"]["method"], "smooth")

        length, width, height, cx = pod_extent_mm(geom)
        self.assertAlmostEqual(length, 280.0, delta=0.5)
        self.assertAlmostEqual(width, 56.0, delta=0.5)
        self.assertAlmostEqual(height, 56.0, delta=0.5)
        self.assertAlmostEqual(cx, 140.0, delta=0.5)
        self.assertAlmostEqual(pod_half_height_z(geom), 28.0, delta=0.5)

        with self.assertRaises(ValueError):
            new_pod_geometry(symmetry="invalid")
        with self.assertRaises(ValueError):
            new_pod_geometry(loft_method="cubic")
        with self.assertRaises(ValueError):
            new_pod_geometry(sections=[create_default_section(0.0, "circle")])
        with self.assertRaises(ValueError):
            pod_segment({"mirror": "yes", "segments": []})

    def test_free_mixed_profile_sections_and_half_height(self) -> None:
        s0 = create_default_section(0.0, "circle")
        s0["profile"]["diameter"] = 36.0
        s1 = create_default_section(100.0, "rectangle")
        s1["profile"] = {"type": "rectangle", "width": 50.0, "height": 80.0, "corner_radius": 6.0}
        s2 = create_default_section(240.0, "ellipse")
        s2["profile"] = {"type": "ellipse", "width": 30.0, "height": 40.0}

        pod = self._pod_component(loft_method="ruled", sections=[s0, s1, s2], mirror=False)
        lofts = build_pod_geometry(pod)
        self.assertEqual(len(lofts), 1)
        self.assertEqual(len(lofts[0].sections), 3)
        self.assertAlmostEqual(pod_half_height_z(pod["parameters"]["geometry"]), 40.0, delta=0.5)

    def test_bilateral_mirror_under_bilateral_boom_places_port_copy_at_minus_y(self) -> None:
        boom = {
            "kind": "component",
            "id": "boom",
            "name": "Boom",
            "type": "org.setuav.core:boom",
            "mass": 80.0,
            "transform": {
                "position": {"x": 200.0, "y": 300.0, "z": -10.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "parameters": {"geometry": new_boom_geometry(length=500.0, mirror=True)},
        }
        boom_env = compute_geometry_envelope(boom)
        assert boom_env is not None
        boom["envelope"] = boom_env

        pod = self._pod_component(
            "pod",
            y=0.0,
            attach_to="boom",
            anchor=new_boom_station_anchor(fraction=1.0),
            mirror=True,
        )
        pod["transform"]["position"] = {"x": 500.0, "y": 0.0, "z": 0.0}
        pod_env = compute_geometry_envelope(pod)
        assert pod_env is not None
        pod["envelope"] = pod_env
        self.assertGreater(pod_env["volume_mm3"], 0.0)
        self.assertAlmostEqual(pod_env["size_mm"]["x"], 280.0, delta=1.0)

        project = ProjectDocument(
            Path("pod-mirror.json"),
            "json",
            {"components": [boom, pod], "assemblies": []},
        )
        scene = build_project_geometry(
            project,
            {
                "org.setuav.core:boom": build_boom_geometry,
                "org.setuav.core:pod": build_pod_geometry,
            },
        )
        pod_lofts = [loft for loft in scene.lofts if loft.owner_id == "pod"]
        self.assertEqual(len(pod_lofts), 2)
        ys = sorted(
            sum(p[1] for p in loft.sections[0].points) / len(loft.sections[0].points)
            for loft in pod_lofts
        )
        self.assertAlmostEqual(ys[0], -300.0, delta=0.5)
        self.assertAlmostEqual(ys[1], 300.0, delta=0.5)

        mb = resolve_aircraft_mass_properties(project)
        self.assertAlmostEqual(mb.cg_body_m[1], 0.0, delta=1e-4)

    def test_pod_model_exposes_section_extents(self) -> None:
        comp = self._pod_component(symmetry="auto", mirror=True, loft_method="ruled")
        model = PodModel(comp)
        self.assertEqual(model.symmetry, "auto")
        self.assertTrue(model.mirror)
        self.assertEqual(model.loft_method, "ruled")
        self.assertEqual(len(model.sections), 4)
        self.assertAlmostEqual(model.length, 280.0, delta=0.5)
        props = model.get_exposed_properties()
        self.assertEqual(props["section_count"], 4)
        self.assertAlmostEqual(props["max_width"], 56.0, delta=0.5)

    def test_standalone_pod_editor_sections_profiles_expressions_and_undo(self) -> None:
        # PodEditor must be standalone (not inheriting FuselageEditor) and single-segment.
        self.assertFalse(issubclass(PodEditor, FuselageEditor))

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("pod-editor.json"),
                "json",
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None
            plugin._creation_controller.add_lifting_surface()
            plugin._creation_controller.add_boom()
            plugin._creation_controller.add_pod()

            pod = project.get_component("pod")
            assert pod is not None
            self.assertEqual(pod.get("attach_to"), "lifting-surface")
            self.assertEqual(pod.get("anchor", {}).get("type"), "wing_surface")
            self.assertIs(pod["parameters"]["geometry"]["mirror"], True)

            editor = PodEditor(api, pod)
            self.assertFalse(hasattr(editor, "segments_table"))
            self.assertEqual(editor.sections_table.rowCount(), 4)
            # General holds the identity; symmetry and loft shape the Body.
            self.assertEqual(editor.general_table.rowCount(), 2)
            self.assertEqual(
                [editor._property_key(editor.body_table, r) for r in range(2)],
                ["symmetry", "loft"],
            )

            props = editor.section_properties_table

            def choose(table: Any, key: str, value: str) -> None:
                row = next(
                    r for r in range(table.rowCount()) if editor._property_key(table, r) == key
                )
                combo = table.cellWidget(row, 1)
                assert isinstance(combo, QComboBox)
                combo.setCurrentIndex(combo.findData(value))

            def type_into(key: str, text: str) -> ExpressionPropertyCell:
                cell = editor._property_cell(props, key)
                assert isinstance(cell, ExpressionPropertyCell)
                cell.line_edit.setText(text)
                cell._commit_line_edit(force=True)
                return cell

            def section(index: int) -> dict[str, Any]:
                return pod_segment(pod["parameters"]["geometry"])["sections"][index]

            # Add, duplicate, move, and delete sections.
            editor._add_section()
            self.assertEqual(len(editor._sections()), 5)
            self.assertEqual(editor._section_index, 1)
            editor._duplicate_section()
            self.assertEqual(len(editor._sections()), 6)
            editor._move_section(-1)
            self.assertEqual(editor._section_index, 1)
            editor._delete_section()
            self.assertEqual(len(editor._sections()), 5)

            choose(editor.body_table, "loft", "ruled")
            self.assertEqual(pod_segment(pod["parameters"]["geometry"])["loft"]["method"], "ruled")

            # The selected section's profile becomes a rectangle; its height a formula.
            index = editor._section_index
            choose(props, "type", "rectangle")
            self.assertEqual(section(index)["profile"]["type"], "rectangle")
            type_into("height", "= 60 + 12")
            self.assertAlmostEqual(section(index)["profile"]["height"], 72.0)
            self.assertEqual(get_expression(section(index)["profile"], "height"), "= 60 + 12")
            # A negative width is refused and its cell marked.
            self.assertTrue(type_into("width", "-5")._has_error)

            # Section X position from a formula.
            x_cell = editor.transform_table.cellWidget(0, 0)
            assert isinstance(x_cell, ExpressionPropertyCell)
            x_cell.line_edit.setText("= 80 + 15")
            x_cell._commit_line_edit(force=True)
            self.assertAlmostEqual(section(index)["position"]["x"], 95.0)
            self.assertEqual(get_expression(section(index)["position"], "x"), "= 80 + 15")

            # Edge Fillet appears on first/last sections only, hidden on interior sections.
            editor.sections_table.selectRow(0)
            type_into("fillet_radius", "6")
            self.assertAlmostEqual(section(0)["fillet_radius"], 6.0)
            editor.sections_table.selectRow(2)
            self.assertIsNone(editor._property_cell(props, "fillet_radius"))
            last = len(editor._sections()) - 1
            editor.sections_table.selectRow(last)
            type_into("fillet_radius", "= 4 + 2")
            self.assertAlmostEqual(section(last)["fillet_radius"], 6.0)
            self.assertEqual(get_expression(section(last), "fillet_radius"), "= 4 + 2")
            filleted_lofts = build_pod_geometry(pod)
            self.assertEqual(len(filleted_lofts), 1)
            self.assertGreater(len(filleted_lofts[0].sections), 15)

            # An end section turned to a point hides Edge Fillet and shows its condition.
            editor.sections_table.selectRow(0)
            choose(props, "type", "point")
            self.assertEqual(section(0)["profile"], {"type": "point"})
            self.assertIsNone(editor._property_cell(props, "fillet_radius"))
            choose(props, "start_condition", "point_tangent")
            pod_loft = pod_segment(pod["parameters"]["geometry"])["loft"]
            self.assertEqual(pod_loft["start_condition"], {"type": "point_tangent", "weight": 1.0})
            type_into("start_condition_weight", "= 1 + 0.5")
            self.assertAlmostEqual(pod_loft["start_condition"]["weight"], 1.5)
            self.assertEqual(get_expression(pod_loft["start_condition"], "weight"), "= 1 + 0.5")
            choose(props, "start_condition", "free")
            self.assertNotIn("start_condition", pod_segment(pod["parameters"]["geometry"])["loft"])

            editor.sections_table.selectRow(1)
            choose(props, "type", "super_ellipse")
            type_into("n", "= 2 + 1")
            type_into("top_n", "4.5")
            self.assertAlmostEqual(section(1)["profile"]["n"], 3.0)
            self.assertEqual(get_expression(section(1)["profile"], "n"), "= 2 + 1")
            self.assertAlmostEqual(section(1)["profile"]["top_n"], 4.5)
            type_into("top_n", "")
            self.assertIsNone(section(1)["profile"].get("top_n"))
            self.assertEqual(len(build_pod_geometry(pod)), 1)
            shiboken6.delete(editor)

            # Attach to boom via core TransformEditor + boom_station anchor + Offset Z.
            tf_editor = TransformEditor(api, pod)
            tf_editor._on_attach_to_changed("boom")
            tf_editor._on_anchor_mode_changed("boom_station")
            self.assertAlmostEqual(pod["transform"]["position"]["x"], 500.0, delta=0.5)
            tf_editor._on_transform_changed("position", "z", "-15")
            self.assertAlmostEqual(pod["transform"]["position"]["z"], -15.0, delta=0.5)

            api.undo()
            self.assertAlmostEqual(pod["transform"]["position"]["z"], 0.0, delta=0.5)
        finally:
            manager.deactivate(plugin.id)

    def test_a_polygon_section_is_reshaped_and_checked_through_the_row_api(self) -> None:
        from plugins.geometry.engine.polygon_profile import polygon_diameter

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            pod = self._pod_component()
            project = ProjectDocument(Path("pod-rows.json"), "json", {"components": [pod]})
            api._host.set_project(project)
            profile = lambda: pod["parameters"]["geometry"]["segments"][0]["sections"][1]["profile"]  # noqa: E731

            api.set_cell(pod, "sections", 1, "type", "polygon")
            self.assertEqual(profile()["sides"], 6)
            api.set_cell(pod, "sections", 1, "sides", 8)
            self.assertEqual(profile()["sides"], 8)
            self.assertEqual(len(profile()["vertices"]), 8)
            api.set_cell(pod, "sections", 1, "diameter", 60.0)
            self.assertAlmostEqual(api.get_cell(pod, "sections", 1, "diameter"), 60.0)
            self.assertAlmostEqual(polygon_diameter(profile()), 60.0)
            with self.assertRaisesRegex(ValueError, "formula"):
                api.set_cell(pod, "sections", 1, "diameter", formula="= 50")
            # A polygon that cannot be built is refused, from a formula too; it stays.
            width = profile()["width"]
            with self.assertRaisesRegex(ValueError, "must be positive"):
                api.set_cell(pod, "sections", 1, "width", formula="= 0 - 5")
            self.assertEqual(profile()["width"], width)
            with self.assertRaisesRegex(KeyError, "no column 'diameter'"):
                api.set_cell(pod, "sections", 0, "type", "point")
                api.set_cell(pod, "sections", 0, "diameter", 10.0)
            with self.assertRaisesRegex(ValueError, "at least 2"):
                api.remove_row(pod, "sections", 0)
                api.remove_row(pod, "sections", 0)
                api.remove_row(pod, "sections", 0)
        finally:
            manager.deactivate(plugin.id)

    def test_pod_editor_polygon_sizes_respect_active_length_unit(self) -> None:
        from plugins.geometry.engine.polygon_profile import new_polygon_profile
        from setuav_studio.units import get_unit_manager

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        um = get_unit_manager()
        try:
            pod = self._pod_component()
            profile = new_polygon_profile()
            profile["width"] = 50.8
            profile["corner_radius"] = 12.7
            pod["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"] = profile
            project = ProjectDocument(Path("pod-poly.json"), "json", {"components": [pod]})
            api._host.set_project(project)
            editor = PodEditor(api, pod)

            um.set_display_unit("length", "in")
            um.units_changed.emit()
            table = editor.section_properties_table
            width = editor._property_cell(table, "width")
            radius = editor._property_cell(table, "corner_radius")
            assert width is not None and radius is not None
            self.assertEqual(width.unit_label.text(), "in")
            self.assertAlmostEqual(float(width.line_edit.text()), 2.0)
            self.assertAlmostEqual(float(radius.line_edit.text()), 0.5)
            self.assertFalse(hasattr(editor, "vertices_table"))
            shiboken6.delete(editor)
        finally:
            um.set_active_preset("si")
            manager.deactivate(plugin.id)

    def test_add_pod_fallback_defaults_without_wing(self) -> None:
        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        try:
            project = ProjectDocument(
                Path("pod-fallback.json"),
                "json",
                {"components": [], "assemblies": []},
            )
            api._host.set_project(project)
            assert plugin._creation_controller is not None

            plugin._creation_controller.add_pod()
            pod1 = project.get_component("pod")
            assert pod1 is not None
            self.assertNotIn("attach_to", pod1)
            self.assertIs(pod1["parameters"]["geometry"]["mirror"], False)

            plugin._creation_controller.add_boom()
            plugin._creation_controller.add_pod()
            pod2 = project.get_component("pod-2")
            assert pod2 is not None
            self.assertEqual(pod2.get("attach_to"), "boom")
            self.assertEqual(pod2.get("anchor", {}).get("type"), "boom_station")
            self.assertIs(pod2["parameters"]["geometry"]["mirror"], True)
        finally:
            manager.deactivate(plugin.id)


if __name__ == "__main__":
    unittest.main()
