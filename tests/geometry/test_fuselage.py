"""Unit and integration tests for fuselage geometry, lofts, sections, and editor."""

from __future__ import annotations

import math
import unittest
from typing import Any

from PySide6.QtWidgets import QComboBox

from plugins.geometry.engine.fuselage_geometry import (
    SECTION_SAMPLES,
    build_fuselage_geometry,
    sample_profile,
)
from setuav_studio.project import open_project
from setuav_studio.ui.widget.table import ExpressionPropertyCell
from tests._common import TEST_PROJECT_PATH, cell_widget, get_qapp, table_item


def _build_fuselage_component() -> dict[str, Any]:
    """Build a two-segment fuselage component for editor tests."""
    return {
        "id": "fuselage-1",
        "name": "Main Fuselage",
        "type": "org.setuav.core:fuselage",
        "mass": 500.0,
        "parameters": {
            "geometry": {
                "segments": [
                    {
                        "tag": "nose",
                        "loft": {"method": "smooth"},
                        "sections": [
                            {
                                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "profile": {"type": "circle", "diameter": 80.0},
                            },
                            {
                                "position": {"x": 300.0, "y": 0.0, "z": 0.0},
                                "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "profile": {"type": "circle", "diameter": 120.0},
                            },
                            {
                                "position": {"x": 700.0, "y": 0.0, "z": 0.0},
                                "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "profile": {"type": "circle", "diameter": 60.0},
                            },
                        ],
                    },
                    {
                        "tag": "tail",
                        "loft": {"method": "ruled"},
                        "sections": [
                            {
                                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "profile": {
                                    "type": "polygon",
                                    "vertices": [
                                        {"y": -50.0, "z": -50.0, "radius": 0.0},
                                        {"y": 50.0, "z": -50.0, "radius": 0.0},
                                        {"y": 0.0, "z": 50.0, "radius": 0.0},
                                    ],
                                },
                            },
                            {
                                "position": {"x": 100.0, "y": 0.0, "z": 0.0},
                                "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "profile": {
                                    "type": "triangle",
                                    "base_width": 60.0,
                                    "height": 40.0,
                                    "orientation": "up",
                                    "corner_radius": 2.0,
                                },
                            },
                        ],
                    },
                ]
            },
        },
    }


class FuselageGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_all_fuselage_profiles_use_matching_samples(self) -> None:
        profiles = (
            {"type": "circle", "diameter": 100},
            {"type": "ellipse", "width": 120, "height": 80},
            {"type": "rectangle", "width": 120, "height": 80, "corner_radius": 10},
            {
                "type": "trapezoid",
                "top_width": 80,
                "bottom_width": 120,
                "height": 90,
                "corner_radius": 5,
            },
            {
                "type": "triangle",
                "base_width": 100,
                "height": 90,
                "orientation": "down",
                "corner_radius": 4,
            },
            {
                "type": "polygon",
                "vertices": [
                    {"y": 60, "z": 0, "radius": 5},
                    {"y": 0, "z": 50, "radius": 5},
                    {"y": -60, "z": 0, "radius": 5},
                    {"y": 0, "z": -50, "radius": 5},
                ],
            },
        )
        for profile in profiles:
            with self.subTest(profile=profile["type"]):
                points = sample_profile(profile)
                self.assertEqual(len(points), SECTION_SAMPLES)
                self.assertTrue(all(math.isfinite(value) for point in points for value in point))

    def test_polygon_samples_cover_the_outline_wherever_the_origin_is(self) -> None:
        from plugins.geometry.engine.fuselage_geometry import compute_section_metrics

        def polygon(points: list[tuple[float, float]]) -> dict[str, Any]:
            return {
                "type": "polygon",
                "vertices": [{"y": y, "z": z, "radius": 0.0} for y, z in points],
            }

        outlines = {
            # The section origin lies outside this square.
            "offset square": [(100.0, 50.0), (200.0, 50.0), (200.0, 150.0), (100.0, 150.0)],
            # No point sees every edge of this L shape along a straight ray.
            "concave L": [
                (0.0, 0.0),
                (100.0, 0.0),
                (100.0, 30.0),
                (30.0, 30.0),
                (30.0, 100.0),
                (0.0, 100.0),
            ],
        }
        areas = {"offset square": 100.0 * 100.0, "concave L": 100.0 * 30.0 + 30.0 * 70.0}
        for label, outline in outlines.items():
            with self.subTest(label):
                points = sample_profile(polygon(outline))
                self.assertEqual(len(points), SECTION_SAMPLES)
                ys = [y for y, _ in points]
                zs = [z for _, z in points]
                self.assertAlmostEqual(min(ys), min(y for y, _ in outline), delta=1.0)
                self.assertAlmostEqual(max(ys), max(y for y, _ in outline), delta=1.0)
                self.assertAlmostEqual(min(zs), min(z for _, z in outline), delta=1.0)
                self.assertAlmostEqual(max(zs), max(z for _, z in outline), delta=1.0)
                area = compute_section_metrics(points)["area"]
                self.assertAlmostEqual(area, areas[label], delta=0.03 * areas[label])

    def test_invalid_profiles_raise(self) -> None:
        invalid = {
            "unknown type": {"type": "hexagon", "width": 100.0},
            "two vertices": {
                "type": "polygon",
                "vertices": [
                    {"y": 0.0, "z": 0.0, "radius": 0.0},
                    {"y": 1.0, "z": 0.0, "radius": 0},
                ],
            },
            "missing dimension": {"type": "circle"},
            "non-numeric dimension": {"type": "ellipse", "width": "wide", "height": 80.0},
        }
        for label, profile in invalid.items():
            with self.subTest(label), self.assertRaises(ValueError):
                sample_profile(profile)

    def test_fuselage_component_builds_one_loft_per_segment(self) -> None:
        component = {
            "id": "body",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "loft": {"method": "smooth"},
                            "sections": [
                                {
                                    "position": {"x": 0},
                                    "profile": {"type": "circle", "diameter": 0},
                                },
                                {
                                    "position": {"x": 500},
                                    "profile": {"type": "ellipse", "width": 200, "height": 150},
                                },
                                {
                                    "position": {"x": 1000},
                                    "profile": {"type": "circle", "diameter": 0},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        lofts = build_fuselage_geometry(component)
        self.assertEqual(len(lofts), 1)
        self.assertEqual(len(lofts[0].sections), 3)

    def test_fuselage_section_dialog_and_metrics(self) -> None:
        """Verify 2D fuselage section metrics calculation and dialog functionality."""
        from plugins.geometry.editors.fuselage import (
            FuselageCanvasWidget,
            FuselageSectionDialog,
        )
        from plugins.geometry.engine.fuselage_geometry import (
            compute_section_metrics,
            sample_profile,
        )
        from setuav_studio.api import StudioAPI

        # 1. Test geometric metrics calculation
        circle_pts = sample_profile({"type": "circle", "diameter": 100.0})
        m_circ = compute_section_metrics(circle_pts)
        self.assertAlmostEqual(m_circ["area"], math.pi * 50.0**2, delta=20.0)
        self.assertAlmostEqual(m_circ["perimeter"], math.pi * 100.0, delta=2.0)
        self.assertAlmostEqual(m_circ["width"], 100.0, places=1)
        self.assertAlmostEqual(m_circ["height"], 100.0, places=1)

        rect_pts = sample_profile(
            {"type": "rectangle", "width": 120.0, "height": 80.0, "corner_radius": 10.0}
        )
        m_rect = compute_section_metrics(rect_pts)
        self.assertGreater(m_rect["area"], 9000.0)
        self.assertAlmostEqual(m_rect["width"], 120.0, places=1)
        self.assertAlmostEqual(m_rect["height"], 80.0, places=1)
        self.assertAlmostEqual(m_rect["aspect_ratio"], 1.5, places=2)

        # 2. Test FuselageCanvasWidget rendering and zoom/pan
        canvas = FuselageCanvasWidget()
        canvas.resize(400, 300)
        canvas.set_section_data(
            profile={"type": "rectangle", "width": 120.0, "height": 80.0, "corner_radius": 10.0},
            prev_profile={"type": "circle", "diameter": 60.0},
            next_profile={"type": "circle", "diameter": 100.0},
            title_info="Sec 2/3",
            auto_fit=True,
        )
        self.assertGreater(len(canvas._active_points), 0)
        self.assertGreater(len(canvas._prev_points), 0)
        self.assertGreater(len(canvas._next_points), 0)
        self.assertGreater(canvas._scale, 0.0)

        # Zoom & Pan operations
        init_scale = canvas._scale
        canvas.zoom_in()
        self.assertGreater(canvas._scale, init_scale)
        canvas.zoom_out()
        canvas.fit_view()

        api = StudioAPI()
        fuse_comp = {
            "id": "fuselage-1",
            "name": "Main Fuselage",
            "type": "org.setuav.core:fuselage",
            "mass": 500.0,
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "id": "seg_1",
                            "name": "Nose to Tail",
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 80.0},
                                },
                                {
                                    "position": {"x": 300.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 120.0},
                                },
                                {
                                    "position": {"x": 700.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 60.0},
                                },
                            ],
                        }
                    ]
                },
            },
        }

        dlg = FuselageSectionDialog(api, fuse_comp)
        self.assertEqual(dlg.segment_combo.count(), 1)
        self.assertIn("Section 1 of 3", dlg.section_label.text())
        self.assertEqual(dlg.profile_type_combo.currentText(), "circle")

        dlg._on_next_section()
        self.assertEqual(dlg._section_index, 1)

        # Change profile type to ellipse and test Undo/Redo on isolated draft
        dlg._on_profile_type_changed("ellipse")
        sec_1 = dlg._component["parameters"]["geometry"]["segments"][0]["sections"][1]
        self.assertEqual(sec_1["profile"]["type"], "ellipse")
        self.assertEqual(
            fuse_comp["parameters"]["geometry"]["segments"][0]["sections"][1]["profile"]["type"],
            "circle",
        )
        self.assertTrue(dlg.undo_stack.canUndo())

        # Edit width property with undo
        w_spin = dlg.props_table.cellWidget(0, 1)
        if isinstance(w_spin, ExpressionPropertyCell):
            w_spin.setValue(140.0)
        else:
            dlg._on_prop_spin_changed("width", 140.0)
        self.assertAlmostEqual(sec_1["profile"]["width"], 140.0)

        dlg.undo_stack.undo()
        self.assertAlmostEqual(sec_1["profile"]["width"], 120.0)
        dlg.undo_stack.redo()
        self.assertAlmostEqual(sec_1["profile"]["width"], 140.0)

        # 4. Test Interactive Polygon Editing & Undo/Redo
        dlg._on_profile_type_changed("polygon")
        self.assertEqual(sec_1["profile"]["type"], "polygon")
        num_v_initial = len(sec_1["profile"]["vertices"])
        self.assertGreaterEqual(num_v_initial, 3)

        # Hit test vertex on canvas
        v0 = sec_1["profile"]["vertices"][0]
        v0_screen = dlg.canvas.world_to_screen(v0["y"], v0["z"])
        hit_idx = dlg.canvas._hit_test_vertex(v0_screen)
        self.assertEqual(hit_idx, 0)

        # Selection synchronization: Table row click -> Canvas selection
        dlg.vertices_table.selectRow(1)
        dlg._on_vertices_row_selected(1, 0)
        self.assertEqual(dlg.canvas.selected_vertex_index, 1)

        # Selection synchronization: Canvas click -> Table selection
        dlg.canvas.vertexSelected.emit(2)
        self.assertEqual(dlg.vertices_table.currentRow(), 2)

        # Move vertex with Undo/Redo
        orig_y = float(sec_1["profile"]["vertices"][0]["y"])
        dlg._on_canvas_vertex_drag_finished(0, orig_y, 0.0, orig_y + 25.0, 10.0)
        self.assertAlmostEqual(sec_1["profile"]["vertices"][0]["y"], orig_y + 25.0)

        dlg.undo_stack.undo()
        self.assertAlmostEqual(sec_1["profile"]["vertices"][0]["y"], orig_y)
        dlg.undo_stack.redo()
        self.assertAlmostEqual(sec_1["profile"]["vertices"][0]["y"], orig_y + 25.0)

        # Insert vertex on edge with Undo/Redo
        dlg.canvas.vertexInserted.emit(1, 30.0, 40.0)
        self.assertEqual(len(sec_1["profile"]["vertices"]), num_v_initial + 1)
        self.assertAlmostEqual(sec_1["profile"]["vertices"][1]["y"], 30.0)

        dlg.undo_stack.undo()
        self.assertEqual(len(sec_1["profile"]["vertices"]), num_v_initial)
        dlg.undo_stack.redo()
        self.assertEqual(len(sec_1["profile"]["vertices"]), num_v_initial + 1)

        # Delete vertex with Undo/Redo
        dlg._delete_polygon_vertex(1)
        self.assertEqual(len(sec_1["profile"]["vertices"]), num_v_initial)
        dlg.undo_stack.undo()
        self.assertEqual(len(sec_1["profile"]["vertices"]), num_v_initial + 1)
        dlg.undo_stack.redo()
        self.assertEqual(len(sec_1["profile"]["vertices"]), num_v_initial)

        # Toggle display options
        dlg.cb_prev.setChecked(False)
        self.assertFalse(dlg.canvas.show_previous)
        dlg.cb_prev.setChecked(True)
        self.assertTrue(dlg.canvas.show_previous)

        # Apply & Close commits the draft onto the live component.
        dlg._on_ok_clicked()
        self.assertEqual(
            fuse_comp["parameters"]["geometry"]["segments"][0]["sections"][1]["profile"]["type"],
            "polygon",
        )

    def test_fuselage_section_dialog_profile_type_transitions_keep_valid_fields(self) -> None:
        from plugins.geometry.editors.fuselage.section_dialog import FuselageSectionDialog
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        comp = _build_fuselage_component()
        comp["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"] = {
            "type": "ellipse",
            "width": 130.0,
            "height": 70.0,
        }
        dlg = FuselageSectionDialog(api, comp, segment_index=0, section_index=0)
        self.addCleanup(dlg.deleteLater)

        # Switching ellipse -> rectangle must seed corner_radius while preserving width/height.
        dlg._on_profile_type_changed("rectangle")
        sec = dlg._current_section()
        assert sec is not None
        self.assertEqual(sec["profile"]["type"], "rectangle")
        self.assertAlmostEqual(sec["profile"]["width"], 130.0)
        self.assertAlmostEqual(sec["profile"]["height"], 70.0)
        self.assertIn("corner_radius", sec["profile"])

        # Cycle through every other profile type without missing fields or stale foreign keys.
        for next_type in (
            "point",
            "super_ellipse",
            "trapezoid",
            "triangle",
            "polygon",
            "circle",
            "ellipse",
            "rectangle",
        ):
            dlg._on_profile_type_changed(next_type)
            self.assertEqual(sec["profile"]["type"], next_type)
            self.assertGreater(len(dlg.canvas._active_points), 0)

        self.assertNotIn("vertices", sec["profile"])
        self.assertNotIn("diameter", sec["profile"])

    def test_fuselage_editor_population(self) -> None:
        """Verify FuselageEditor loads general info, segments, sections, and transforms."""
        from plugins.geometry.editors.fuselage import FuselageEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        comp = _build_fuselage_component()
        editor = FuselageEditor(api, comp)

        # General section
        self.assertEqual(table_item(editor.general_table, 0, 1).text(), "Main Fuselage")
        self.assertEqual(table_item(editor.general_table, 1, 1).text(), "org.setuav.core:fuselage")

        # Segments table: tags, method combos
        self.assertEqual(editor.segments_table.rowCount(), 2)
        self.assertEqual(table_item(editor.segments_table, 0, 0).text(), "nose")
        self.assertEqual(table_item(editor.segments_table, 0, 1).text(), "3")
        self.assertEqual(
            cell_widget(editor.segments_table, 0, 2, QComboBox).currentData(), "smooth"
        )
        self.assertEqual(cell_widget(editor.segments_table, 1, 2, QComboBox).currentData(), "ruled")

        # First segment auto-loaded -> sections populated
        self.assertEqual(editor._segment_index, 0)
        self.assertEqual(editor.sections_table.rowCount(), 3)
        self.assertEqual(table_item(editor.sections_table, 0, 1).text(), "circle")
        self.assertIn("0", table_item(editor.sections_table, 0, 2).text())

        # Section properties for first section (circle): type + diameter + end fillet
        self.assertEqual(editor.section_properties_table.rowCount(), 3)
        self.assertAlmostEqual(
            cell_widget(editor.section_properties_table, 1, 1, ExpressionPropertyCell).value(),
            80.0,
        )

        # Transform spinboxes
        self.assertAlmostEqual(
            cell_widget(editor.transform_table, 0, 0, ExpressionPropertyCell).value(), 0.0
        )
        self.assertAlmostEqual(
            cell_widget(editor.transform_table, 1, 0, ExpressionPropertyCell).value(), 0.0
        )

        # Action states
        self.assertTrue(editor.add_segment_button.isEnabled())
        self.assertTrue(editor.delete_segment_button.isEnabled())  # 2 segments
        self.assertTrue(editor.add_section_button.isEnabled())
        self.assertTrue(editor.delete_section_button.isEnabled())  # 3 sections

    def test_fuselage_editor_segment_actions(self) -> None:
        """Verify add/duplicate/move/delete segment mutations."""
        from plugins.geometry.editors.fuselage import FuselageEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        comp = _build_fuselage_component()
        editor = FuselageEditor(api, comp)

        # Add inserts after the selected segment (index 0 -> 1)
        editor._add_segment()
        segments = comp["parameters"]["geometry"]["segments"]
        self.assertEqual([s["tag"] for s in segments], ["nose", "segment", "tail"])
        self.assertEqual(len(segments[1]["sections"]), 2)
        self.assertEqual(segments[1]["loft"]["method"], "smooth")
        self.assertEqual(editor.segments_table.currentRow(), 1)

        editor._duplicate_segment()
        segments = comp["parameters"]["geometry"]["segments"]
        self.assertEqual([s["tag"] for s in segments], ["nose", "segment", "segment-copy", "tail"])
        self.assertEqual(editor.segments_table.currentRow(), 2)

        editor._move_segment_up()
        segments = comp["parameters"]["geometry"]["segments"]
        self.assertEqual([s["tag"] for s in segments], ["nose", "segment-copy", "segment", "tail"])
        self.assertEqual(editor.segments_table.currentRow(), 1)

        editor._move_segment_down()
        segments = comp["parameters"]["geometry"]["segments"]
        self.assertEqual([s["tag"] for s in segments], ["nose", "segment", "segment-copy", "tail"])
        self.assertEqual(editor.segments_table.currentRow(), 2)

        editor._delete_segment()
        segments = comp["parameters"]["geometry"]["segments"]
        self.assertEqual([s["tag"] for s in segments], ["nose", "segment", "tail"])

    def test_fuselage_editor_section_actions(self) -> None:
        """Verify add/duplicate/move/delete section mutations and x interpolation."""
        from plugins.geometry.editors.fuselage import FuselageEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        comp = _build_fuselage_component()
        editor = FuselageEditor(api, comp)
        self.assertEqual(editor._section_index, 0)

        # Add: inserted after selection at midpoint of neighbours (0, 300) -> 150
        editor._add_section()
        sections = comp["parameters"]["geometry"]["segments"][0]["sections"]
        self.assertEqual(len(sections), 4)
        self.assertAlmostEqual(sections[1]["position"]["x"], 150.0)
        self.assertEqual(sections[1]["profile"]["type"], "circle")
        self.assertEqual(editor.sections_table.currentRow(), 1)

        # Duplicate
        editor._duplicate_section()
        sections = comp["parameters"]["geometry"]["segments"][0]["sections"]
        self.assertEqual(len(sections), 5)
        self.assertEqual(editor.sections_table.currentRow(), 2)
        self.assertAlmostEqual(sections[2]["position"]["x"], 150.0)

        # Move up / down
        editor._move_section_up()
        sections = comp["parameters"]["geometry"]["segments"][0]["sections"]
        self.assertEqual(editor.sections_table.currentRow(), 1)
        self.assertAlmostEqual(sections[1]["position"]["x"], 150.0)
        editor._move_section_down()
        sections = comp["parameters"]["geometry"]["segments"][0]["sections"]
        self.assertEqual(editor.sections_table.currentRow(), 2)
        self.assertAlmostEqual(sections[2]["position"]["x"], 150.0)

        # Delete (needs > 2 sections)
        editor._delete_section()
        sections = comp["parameters"]["geometry"]["segments"][0]["sections"]
        self.assertEqual(len(sections), 4)
        self.assertEqual(editor.sections_table.currentRow(), 2)

    def test_fuselage_editor_profile_transform_and_vertices(self) -> None:
        """Verify profile type change, numeric property, transform, and polygon vertex edits."""
        from plugins.geometry.editors.fuselage import FuselageEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        comp = _build_fuselage_component()
        editor = FuselageEditor(api, comp)

        # Profile type change circle -> ellipse
        editor._change_profile_type("ellipse")
        profile = comp["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"]
        self.assertEqual(profile["type"], "ellipse")
        self.assertEqual(
            editor.section_properties_table.rowCount(), 4
        )  # type, width, height, fillet_radius
        cell_widget(editor.section_properties_table, 1, 1, ExpressionPropertyCell).setValue(140.0)
        profile = comp["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"]
        self.assertAlmostEqual(profile["width"], 140.0)
        self.assertIn("140", table_item(editor.sections_table, 0, 3).text())
        self.assertIn("100", table_item(editor.sections_table, 0, 3).text())

        # Transform edit through the spinbox -> position committed
        cell_widget(editor.transform_table, 0, 0, ExpressionPropertyCell).setValue(25.0)
        self.assertAlmostEqual(
            comp["parameters"]["geometry"]["segments"][0]["sections"][0]["position"]["x"],
            25.0,
        )

        # Triangle orientation via segment 1
        editor.segments_table.selectRow(1)
        self.assertEqual(editor._segment_index, 1)
        editor.sections_table.selectRow(1)  # triangle section
        self.assertEqual(
            editor.section_properties_table.rowCount(), 6
        )  # type, base_width, height, orientation, corner_radius, fillet_radius
        editor._update_section_choice("orientation", "down")
        tri_profile = comp["parameters"]["geometry"]["segments"][1]["sections"][1]["profile"]
        self.assertEqual(tri_profile["orientation"], "down")

        # Polygon vertices
        editor.sections_table.selectRow(0)
        self.assertEqual(editor.vertices_table.rowCount(), 3)
        self.assertAlmostEqual(
            cell_widget(editor.vertices_table, 0, 0, ExpressionPropertyCell).value(), -50.0
        )
        editor._on_vertex_spin_changed(0, 0, 60.0)
        self.assertAlmostEqual(
            comp["parameters"]["geometry"]["segments"][1]["sections"][0]["profile"]["vertices"][0][
                "y"
            ],
            60.0,
        )

    def test_fuselage_editor_general_and_segment_edits(self) -> None:
        """Verify general name/mass edits and segment tag/loft choice edits."""
        from plugins.geometry.editors.fuselage import FuselageEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        comp = _build_fuselage_component()
        editor = FuselageEditor(api, comp)

        # Name edit
        table_item(editor.general_table, 0, 1).setText("Renamed Body")
        editor._update_general(0, 1)
        self.assertEqual(comp["name"], "Renamed Body")

        # Segment tag inline edit
        table_item(editor.segments_table, 0, 0).setText("nose-renamed")
        editor._update_segment_cell(0, 0)
        self.assertEqual(comp["parameters"]["geometry"]["segments"][0]["tag"], "nose-renamed")

        # Segment loft choice edits
        editor._update_segment_choice(0, "method", "ruled")
        self.assertEqual(comp["parameters"]["geometry"]["segments"][0]["loft"]["method"], "ruled")

    def test_fuselage_editor_property_expression_changes(self) -> None:
        """Verify editing section properties via expressions or numbers applies correctly."""
        from plugins.geometry.editors.fuselage import FuselageEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        doc = open_project(TEST_PROJECT_PATH)
        api._host.set_project(doc)

        comp = _build_fuselage_component()
        doc.data["components"].append(comp)
        editor = FuselageEditor(api, comp)

        def current_profile() -> dict[str, Any]:
            return comp["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"]

        # Section 0 is a circle (diameter = 80.0)
        self.assertAlmostEqual(current_profile()["diameter"], 80.0)

        # Change diameter via numeric input
        editor._on_property_expression_changed("diameter", "110.0")
        self.assertAlmostEqual(current_profile()["diameter"], 110.0)
        self.assertNotIn("_expressions", current_profile())
        self.assertIn("110", table_item(editor.sections_table, 0, 3).text())

        # Change diameter via expression
        editor._on_property_expression_changed("diameter", "=50 + 75")
        self.assertAlmostEqual(current_profile()["diameter"], 125.0)
        self.assertEqual(current_profile().get("_expressions", {}).get("diameter"), "=50 + 75")
        self.assertIn("125", table_item(editor.sections_table, 0, 3).text())

        # Verify undo works
        api.undo()
        self.assertAlmostEqual(current_profile()["diameter"], 110.0)
        self.assertNotIn("_expressions", current_profile())

    def test_fuselage_engine_helpers_and_metrics(self) -> None:
        """Verify fuselage engine calculation and data template helpers."""
        from plugins.geometry.engine.fuselage_geometry import (
            compute_section_metrics,
            create_default_section,
            create_default_segment,
            format_profile_size,
            get_default_profile,
        )

        # 1. Section metrics computation (unit square: -50..50)
        square_points = ((-50.0, -50.0), (50.0, -50.0), (50.0, 50.0), (-50.0, 50.0))
        metrics = compute_section_metrics(square_points)
        self.assertAlmostEqual(metrics["area"], 10000.0, places=1)
        self.assertAlmostEqual(metrics["perimeter"], 400.0, places=1)
        self.assertAlmostEqual(metrics["width"], 100.0, places=1)
        self.assertAlmostEqual(metrics["height"], 100.0, places=1)
        self.assertAlmostEqual(metrics["aspect_ratio"], 1.0, places=2)

        # 2. Template creators
        profile = get_default_profile("rectangle")
        self.assertEqual(profile["type"], "rectangle")
        self.assertEqual(profile["width"], 100.0)

        section = create_default_section(150.0, "ellipse")
        self.assertEqual(section["position"]["x"], 150.0)
        self.assertEqual(section["profile"]["type"], "ellipse")

        segment = create_default_segment("mid", 0.0, 300.0)
        self.assertEqual(segment["tag"], "mid")
        self.assertEqual(len(segment["sections"]), 2)
        self.assertEqual(segment["sections"][1]["position"]["x"], 300.0)

        # 3. Formatter
        self.assertEqual(format_profile_size({"type": "circle", "diameter": 80.0}), "D 80.0")
        self.assertEqual(
            format_profile_size({"type": "ellipse", "width": 120.0, "height": 60.0}), "120.0 × 60.0"
        )

    def test_fuselage_editor_refreshes_on_undo_and_dialog_keeps_vertex_formulas(self) -> None:
        from plugins.geometry.editors.fuselage import FuselageEditor, FuselageSectionDialog
        from setuav_studio.api import StudioAPI
        from setuav_studio.model.expression import set_expression

        api = StudioAPI()
        doc = open_project(TEST_PROJECT_PATH)
        api._host.set_project(doc)

        comp = _build_fuselage_component()
        poly_vertex = comp["parameters"]["geometry"]["segments"][1]["sections"][0]["profile"][
            "vertices"
        ][0]
        set_expression(poly_vertex, "y", "=-25 * 2")
        doc.data["components"].append(comp)

        editor = FuselageEditor(api, comp)
        self.addCleanup(editor.deleteLater)
        cell_widget(editor.section_properties_table, 1, 1, ExpressionPropertyCell).setValue(110.0)
        self.assertAlmostEqual(
            comp["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"]["diameter"],
            110.0,
        )

        api.undo()
        self.assertAlmostEqual(
            cell_widget(editor.section_properties_table, 1, 1, ExpressionPropertyCell).value(),
            80.0,
        )

        dlg = FuselageSectionDialog(api, comp, segment_index=1, section_index=0)
        self.addCleanup(dlg.deleteLater)
        v_y_cell = cell_widget(dlg.vertices_table, 0, 0, ExpressionPropertyCell)
        self.assertEqual(v_y_cell._raw_expression, "=-25 * 2")

    def test_fuselage_section_dialog_cancel_leaves_project_and_undo_stack_clean(self) -> None:
        from pathlib import Path

        from plugins.geometry.editors.fuselage import FuselageSectionDialog
        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument

        api = StudioAPI()
        comp = _build_fuselage_component()
        doc = ProjectDocument(Path("cancel_test.json"), "json", {"components": [comp]})
        api._host.set_project(doc)

        dlg = FuselageSectionDialog(api, comp, segment_index=0, section_index=0)
        self.addCleanup(dlg.deleteLater)
        dlg._on_profile_type_changed("ellipse")
        dlg._on_cancel_clicked()

        self.assertEqual(
            comp["parameters"]["geometry"]["segments"][0]["sections"][0]["profile"]["type"],
            "circle",
        )
        self.assertFalse(api.can_undo)
        self.assertFalse(doc.modified)

    def test_scale_fuselage_geometry_scales_all_profiles_radii_and_expressions(self) -> None:
        from plugins.geometry.engine.fuselage_geometry import (
            fuselage_extents,
            scale_fuselage_geometry,
        )
        from setuav_studio.model.expression import get_expression, set_expression

        comp: dict[str, Any] = {
            "id": "fuse",
            "name": "Fuse",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "loft": {"method": "smooth"},
                            "sections": [
                                {
                                    "position": {"x": 10.0, "y": 0.0, "z": 5.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                                {
                                    "position": {"x": 110.0, "y": 4.0, "z": -10.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "rectangle",
                                        "width": 120.0,
                                        "height": 80.0,
                                        "corner_radius": 20.0,
                                    },
                                },
                                {
                                    "position": {"x": 210.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "polygon",
                                        "vertices": [
                                            {"y": -40.0, "z": -20.0, "radius": 6.0},
                                            {"y": 40.0, "z": -20.0, "radius": 6.0},
                                            {"y": 0.0, "z": 30.0, "radius": 4.0},
                                        ],
                                    },
                                },
                            ],
                        }
                    ]
                }
            },
        }
        sections = comp["parameters"]["geometry"]["segments"][0]["sections"]
        set_expression(sections[1]["profile"], "width", "=base_w")

        length, width, height, min_x = fuselage_extents(comp)
        self.assertAlmostEqual(length, 200.0, places=1)
        self.assertAlmostEqual(width, 120.0, places=1)
        self.assertAlmostEqual(height, 105.0, places=1)
        self.assertAlmostEqual(min_x, 10.0, places=1)

        changed = scale_fuselage_geometry(
            comp, scale_x=1.5, scale_y=0.5, scale_z=0.75, scale_radius=0.5
        )
        self.assertTrue(changed)

        # Nose stays anchored at x=10.0; other X positions scale around it.
        self.assertAlmostEqual(sections[0]["position"]["x"], 10.0)
        self.assertAlmostEqual(sections[1]["position"]["x"], 160.0)
        self.assertAlmostEqual(sections[2]["position"]["x"], 310.0)
        self.assertAlmostEqual(sections[1]["position"]["y"], 2.0)
        self.assertAlmostEqual(sections[1]["position"]["z"], -7.5)

        # Non-uniform circle converts to ellipse with scaled width/height.
        self.assertEqual(sections[0]["profile"]["type"], "ellipse")
        self.assertAlmostEqual(sections[0]["profile"]["width"], 50.0)
        self.assertAlmostEqual(sections[0]["profile"]["height"], 75.0)

        # Rectangle width, height, corner_radius, and stored formula all scale.
        self.assertAlmostEqual(sections[1]["profile"]["width"], 60.0)
        self.assertAlmostEqual(sections[1]["profile"]["height"], 60.0)
        self.assertAlmostEqual(sections[1]["profile"]["corner_radius"], 10.0)
        self.assertEqual(get_expression(sections[1]["profile"], "width"), "=(base_w) * 0.5")

        # Polygon vertices and vertex radii scale cleanly.
        verts = sections[2]["profile"]["vertices"]
        self.assertAlmostEqual(verts[0]["y"], -20.0)
        self.assertAlmostEqual(verts[0]["z"], -15.0)
        self.assertAlmostEqual(verts[0]["radius"], 3.0)

    def test_scale_fuselage_dialog_syncs_scale_and_target_dimensions(self) -> None:
        from plugins.geometry.editors.fuselage.scale_dialog import ScaleFuselageDialog

        comp = _build_fuselage_component()
        dlg = ScaleFuselageDialog(comp)
        self.addCleanup(dlg.deleteLater)

        # Uniform mode: editing width target scales all 4 factors equally.
        dlg.target_y_spin.setValue(60.0)  # current max width is 120 mm -> 0.5x
        sx, sy, sz, sr = dlg.scale_factors()
        self.assertAlmostEqual(sx, 0.5, places=3)
        self.assertAlmostEqual(sy, 0.5, places=3)
        self.assertAlmostEqual(sz, 0.5, places=3)
        self.assertAlmostEqual(sr, 0.5, places=3)

        # Non-uniform mode: editing height does not alter length or width.
        dlg.uniform_checkbox.setChecked(False)
        dlg.scale_z_spin.setValue(0.8)
        sx2, sy2, sz2, sr2 = dlg.scale_factors()
        self.assertAlmostEqual(sx2, 0.5, places=3)
        self.assertAlmostEqual(sy2, 0.5, places=3)
        self.assertAlmostEqual(sz2, 0.8, places=3)
        self.assertAlmostEqual(sr2, 0.5, places=3)

    def test_rolling_end_fillets_geometry_clamp_and_editor(self) -> None:
        from plugins.geometry.editors.fuselage import FuselageEditor
        from plugins.geometry.engine import build_fuselage_geometry
        from setuav_studio.api import StudioAPI
        from setuav_studio.model.expression import get_expression

        cyl = {
            "id": "cyl-fuse",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "loft": {"method": "ruled"},
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 60.0},
                                    "fillet_radius": 10.0,
                                },
                                {
                                    "position": {"x": 200.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 60.0},
                                    "fillet_radius": 8.0,
                                },
                            ],
                        }
                    ]
                }
            },
        }
        lofts = build_fuselage_geometry(cyl)
        self.assertEqual(len(lofts), 1)
        loft = lofts[0]
        self.assertAlmostEqual(loft.sections[0].points[0][0], 0.0, places=3)
        self.assertAlmostEqual(loft.sections[-1].points[0][0], 200.0, places=3)
        front_w = max(p[1] for p in loft.sections[0].points) - min(
            p[1] for p in loft.sections[0].points
        )
        rear_w = max(p[1] for p in loft.sections[-1].points) - min(
            p[1] for p in loft.sections[-1].points
        )
        self.assertAlmostEqual(front_w, 40.0, delta=0.5)
        self.assertAlmostEqual(rear_w, 44.0, delta=0.5)
        self.assertEqual(sum(1 for s in loft.sections if s.is_station), 2)

        rect = {
            "id": "rect-fuse",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "loft": {"method": "smooth"},
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "rectangle",
                                        "width": 60.0,
                                        "height": 80.0,
                                        "corner_radius": 5.0,
                                    },
                                    "fillet_radius": 10.0,
                                },
                                {
                                    "position": {"x": 150.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "rectangle",
                                        "width": 60.0,
                                        "height": 80.0,
                                        "corner_radius": 5.0,
                                    },
                                    "fillet_radius": 999.0,
                                },
                            ],
                        }
                    ]
                }
            },
        }
        r_loft = build_fuselage_geometry(rect)[0]
        r_front_w = max(p[1] for p in r_loft.sections[0].points) - min(
            p[1] for p in r_loft.sections[0].points
        )
        r_front_h = max(p[2] for p in r_loft.sections[0].points) - min(
            p[2] for p in r_loft.sections[0].points
        )
        self.assertAlmostEqual(r_front_w, 40.0, delta=1.0)
        self.assertAlmostEqual(r_front_h, 60.0, delta=1.0)
        r_rear_w = max(p[1] for p in r_loft.sections[-1].points) - min(
            p[1] for p in r_loft.sections[-1].points
        )
        self.assertLess(r_rear_w, 5.0)

        api = StudioAPI()
        comp = _build_fuselage_component()
        editor = FuselageEditor(api, comp)
        self.assertIsNotNone(
            editor._property_cell(editor.section_properties_table, "fillet_radius")
        )
        editor._on_section_fillet_changed("= 6 + 2")
        sec0 = comp["parameters"]["geometry"]["segments"][0]["sections"][0]
        self.assertAlmostEqual(sec0["fillet_radius"], 8.0)
        self.assertEqual(get_expression(sec0, "fillet_radius"), "= 6 + 2")

        editor.sections_table.selectRow(1)
        self.assertIsNone(editor._property_cell(editor.section_properties_table, "fillet_radius"))

        editor.sections_table.selectRow(2)
        self.assertIsNotNone(
            editor._property_cell(editor.section_properties_table, "fillet_radius")
        )
        editor._on_section_fillet_changed("0")
        self.assertNotIn(
            "fillet_radius", comp["parameters"]["geometry"]["segments"][0]["sections"][2]
        )

        # 4. Unequally-spaced smooth body: adding a front fillet does NOT alter body spline shape!
        from setuav_studio.ui.viewport.loft_mesh import tessellated_loops

        def make_unequal(front_r: float) -> dict:
            return {
                "id": "unequal",
                "type": "org.setuav.core:fuselage",
                "parameters": {
                    "geometry": {
                        "segments": [
                            {
                                "tag": "main",
                                "loft": {"method": "smooth"},
                                "sections": [
                                    {
                                        "position": {"x": -30.0, "y": 0.0, "z": -12.0},
                                        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                        "profile": {"type": "circle", "diameter": 22.0},
                                        **({"fillet_radius": front_r} if front_r > 0 else {}),
                                    },
                                    {
                                        "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                        "profile": {"type": "circle", "diameter": 44.0},
                                    },
                                    {
                                        "position": {"x": 150.0, "y": 0.0, "z": 0.0},
                                        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                        "profile": {"type": "circle", "diameter": 16.0},
                                    },
                                ],
                            }
                        ]
                    }
                },
            }

        unfilleted_loft = build_fuselage_geometry(make_unequal(0.0))[0]
        filleted_loft = build_fuselage_geometry(make_unequal(4.0))[0]
        self.assertEqual(filleted_loft.station_spacing, 0.0)
        # Front cap must remain strictly in its original x=-30 plane despite the z=-12->0 slope.
        front_xs = [p[0] for p in filleted_loft.sections[0].points]
        self.assertAlmostEqual(max(front_xs) - min(front_xs), 0.0, places=6)
        self.assertAlmostEqual(front_xs[0], -30.0, places=6)

        unfilleted_loops = tessellated_loops(unfilleted_loft)
        filleted_loops = tessellated_loops(filleted_loft)

        # Behind the fillet shoulder (x >= 0), loop density and ring positions match filletsiz 1:1.
        body_unfilleted_xs = [lp[0][0] for lp in unfilleted_loops if lp[0][0] >= -1e-4]
        body_filleted_xs = [lp[0][0] for lp in filleted_loops if lp[0][0] >= -1e-4]
        self.assertEqual(len(body_filleted_xs), len(body_unfilleted_xs))
        for xf, xu in zip(body_filleted_xs, body_unfilleted_xs, strict=True):
            self.assertAlmostEqual(xf, xu, delta=1e-4)

        def width_at_x(loops: list, target_x: float) -> float:
            xs = [lp[0][0] for lp in loops]
            ws = [max(p[1] for p in lp) - min(p[1] for p in lp) for lp in loops]
            for i in range(len(xs) - 1):
                if xs[i] <= target_x <= xs[i + 1]:
                    u = (target_x - xs[i]) / max(xs[i + 1] - xs[i], 1e-9)
                    return ws[i] * (1.0 - u) + ws[i + 1] * u
            return ws[-1]

        for xq in (0.0, 25.0, 75.0, 120.0, 150.0):
            self.assertAlmostEqual(
                width_at_x(filleted_loops, xq),
                width_at_x(unfilleted_loops, xq),
                delta=0.05,
            )

    def test_point_and_super_ellipse_profiles_geometry_metrics_scaling_and_editors(self) -> None:
        from plugins.geometry.editors.fuselage import FuselageEditor
        from plugins.geometry.editors.fuselage.section_dialog import FuselageSectionDialog
        from plugins.geometry.engine.envelope import compute_geometry_envelope
        from plugins.geometry.engine.fuselage_geometry import (
            SECTION_SAMPLES,
            build_fuselage_geometry,
            compute_section_metrics,
            format_profile_size,
            sample_profile,
            scale_fuselage_geometry,
        )
        from setuav_studio.api import StudioAPI
        from setuav_studio.model.expression import get_expression

        # 1. Point profile samples to 128 origin points with zero area/dimensions.
        pt_samples = sample_profile({"type": "point"})
        self.assertEqual(len(pt_samples), SECTION_SAMPLES)
        self.assertTrue(all(p == (0.0, 0.0) for p in pt_samples))
        pt_metrics = compute_section_metrics(pt_samples)
        self.assertEqual(pt_metrics["area"], 0.0)
        self.assertEqual(pt_metrics["width"], 0.0)
        self.assertEqual(pt_metrics["height"], 0.0)
        self.assertEqual(format_profile_size({"type": "point"}), "Point")

        # 2. Super-ellipse: n=2 matches ellipse, n=1 matches diamond, n=4 matches squircle formula.
        a, b = 60.0, 40.0
        ell = sample_profile({"type": "super_ellipse", "width": 2 * a, "height": 2 * b, "n": 2.0})
        self.assertEqual(len(ell), SECTION_SAMPLES)
        self.assertAlmostEqual(compute_section_metrics(ell)["area"], math.pi * a * b, delta=25.0)

        dia = sample_profile({"type": "super_ellipse", "width": 2 * a, "height": 2 * b, "n": 1.0})
        self.assertAlmostEqual(compute_section_metrics(dia)["area"], 2.0 * a * b, delta=5.0)
        # Cardinal alignment (+a, 0), (0, +b), (-a, 0), (0, -b) matching CCW convention.
        self.assertAlmostEqual(dia[0][0], a, places=6)
        self.assertAlmostEqual(dia[0][1], 0.0, places=6)
        self.assertAlmostEqual(dia[SECTION_SAMPLES // 4][0], 0.0, places=6)
        self.assertAlmostEqual(dia[SECTION_SAMPLES // 4][1], b, places=6)
        self.assertAlmostEqual(dia[SECTION_SAMPLES // 2][0], -a, places=6)
        self.assertAlmostEqual(dia[3 * SECTION_SAMPLES // 4][1], -b, places=6)

        sq = sample_profile({"type": "super_ellipse", "width": 2 * a, "height": 2 * b, "n": 4.0})
        exact_sq_area = 4.0 * a * b * (math.gamma(1.25) ** 2) / math.gamma(1.5)
        self.assertAlmostEqual(compute_section_metrics(sq)["area"], exact_sq_area, delta=25.0)

        # Asymmetric top_n / bottom_n shifts vertical centroid toward the fuller half.
        asym = sample_profile(
            {
                "type": "super_ellipse",
                "width": 2 * a,
                "height": 2 * b,
                "n": 2.0,
                "top_n": 4.0,
                "bottom_n": 1.0,
            }
        )
        asym_metrics = compute_section_metrics(asym)
        self.assertAlmostEqual(asym_metrics["y_cg"], 0.0, places=6)
        self.assertGreater(asym_metrics["z_cg"], 3.0)
        self.assertAlmostEqual(
            asym_metrics["area"], 0.5 * (exact_sq_area + 2.0 * a * b), delta=25.0
        )

        # Non-positive exponents raise ValueError.
        with self.assertRaises(ValueError):
            sample_profile({"type": "super_ellipse", "width": 100.0, "height": 80.0, "n": 0.0})
        with self.assertRaises(ValueError):
            sample_profile(
                {"type": "super_ellipse", "width": 100.0, "height": 80.0, "n": 2.0, "top_n": -1.0}
            )

        # 3. Full Point -> SuperEllipse -> Point spindle loft, envelope & scaling.
        spindle = {
            "id": "spindle",
            "name": "Spindle",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "loft": {"method": "smooth"},
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "point"},
                                    "fillet_radius": 8.0,  # Ignored safely on zero-area point
                                },
                                {
                                    "position": {"x": 300.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "super_ellipse",
                                        "width": 120.0,
                                        "height": 80.0,
                                        "n": 3.0,
                                        "top_n": 4.0,
                                    },
                                },
                                {
                                    "position": {"x": 600.0, "y": 0.0, "z": 0.0},
                                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "point"},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        lofts = build_fuselage_geometry(spindle)
        self.assertEqual(len(lofts), 1)
        self.assertEqual(len(lofts[0].sections), 3)

        env = compute_geometry_envelope(spindle)
        assert env is not None
        mid_area = compute_section_metrics(
            sample_profile(
                spindle["parameters"]["geometry"]["segments"][0]["sections"][1]["profile"]
            )
        )["area"]
        # Two equal-length cones joined at x=300: V = 2 * (300/3) * A = 200 * A, CG_x = 300.
        self.assertAlmostEqual(env["volume_mm3"], 200.0 * mid_area, delta=50.0)
        self.assertAlmostEqual(env["offset_mm"]["x"], 300.0, delta=0.5)

        self.assertTrue(scale_fuselage_geometry(spindle, scale_x=1.0, scale_y=1.5, scale_z=2.0))
        mid_prof = spindle["parameters"]["geometry"]["segments"][0]["sections"][1]["profile"]
        self.assertAlmostEqual(mid_prof["width"], 180.0)
        self.assertAlmostEqual(mid_prof["height"], 160.0)
        self.assertAlmostEqual(mid_prof["n"], 3.0)
        self.assertAlmostEqual(mid_prof["top_n"], 4.0)

        # 4. FuselageEditor & FuselageSectionDialog support point and super_ellipse editing.
        api = StudioAPI()
        editor = FuselageEditor(api, spindle)
        self.addCleanup(editor.deleteLater)
        # First section is point -> Edge Fillet is hidden.
        self.assertIsNone(editor._property_cell(editor.section_properties_table, "fillet_radius"))
        # Select middle super_ellipse section, edit exponent with formula, clear top_n.
        editor.sections_table.selectRow(1)
        editor._on_property_expression_changed("n", "= 2 + 1.5")
        self.assertAlmostEqual(mid_prof["n"], 3.5)
        self.assertEqual(get_expression(mid_prof, "n"), "= 2 + 1.5")
        editor._on_property_expression_changed("top_n", "")
        self.assertNotIn("top_n", mid_prof)

        dlg = FuselageSectionDialog(api, spindle, segment_index=0, section_index=0)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.profile_type_combo.currentText(), "point")
        self.assertTrue(dlg.props_table.isHidden())
        dlg.canvas.resize(300, 240)
        dlg.canvas.grab()  # Verify point canvas paint path executes cleanly

        dlg._on_next_section()
        self.assertEqual(dlg.profile_type_combo.currentText(), "super_ellipse")
        self.assertFalse(dlg.props_table.isHidden())
        dlg._on_prop_spin_changed("bottom_n", "1.2")
        sec1 = dlg._current_section()
        assert sec1 is not None
        self.assertAlmostEqual(sec1["profile"]["bottom_n"], 1.2)
        dlg._on_prop_spin_changed("bottom_n", "")
        self.assertNotIn("bottom_n", sec1["profile"])
        dlg.undo_stack.undo()
        self.assertAlmostEqual(sec1["profile"]["bottom_n"], 1.2)

    def test_point_tangent_end_condition_geometry_and_editor(self) -> None:
        from plugins.geometry.editors.fuselage import FuselageEditor
        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from setuav_studio.api import StudioAPI
        from setuav_studio.model.expression import get_expression

        def make_nose(
            *,
            method: str = "smooth",
            start_cond: dict | None = None,
            end_cond: dict | None = None,
            rear_point: bool = False,
            rear_fillet: float = 0.0,
            two_section: bool = False,
        ) -> dict:
            loft: dict = {"method": method}
            if start_cond is not None:
                loft["start_condition"] = start_cond
            if end_cond is not None:
                loft["end_condition"] = end_cond
            sections: list[dict] = [
                {
                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "profile": {"type": "point"},
                },
                {
                    "position": {"x": 120.0, "y": 0.0, "z": 0.0},
                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "profile": {"type": "circle", "diameter": 100.0},
                },
            ]
            if not two_section:
                sections.append(
                    {
                        "position": {"x": 400.0, "y": 0.0, "z": 0.0},
                        "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                        "profile": (
                            {"type": "point"}
                            if rear_point
                            else {"type": "circle", "diameter": 60.0}
                        ),
                        **({"fillet_radius": rear_fillet} if rear_fillet > 0 else {}),
                    }
                )
            return {
                "id": "dome-fuse",
                "name": "Dome Fuselage",
                "type": "org.setuav.core:fuselage",
                "parameters": {
                    "geometry": {"segments": [{"tag": "main", "loft": loft, "sections": sections}]}
                },
            }

        # 1. 2-section Point -> Circle with point_tangent produces a smooth rounded dome.
        two_sec = build_fuselage_geometry(
            make_nose(start_cond={"type": "point_tangent", "weight": 1.0}, two_section=True)
        )[0]
        self.assertEqual(two_sec.station_spacing, 0.0)
        self.assertGreaterEqual(len(two_sec.sections), 14)
        self.assertEqual(
            [i for i, s in enumerate(two_sec.sections) if s.is_station],
            [0, len(two_sec.sections) - 1],
        )
        first_ring = two_sec.sections[1].points
        first_x = first_ring[0][0]
        first_r = abs(first_ring[0][1])
        # Near the apex, dr >> dx (dome leaves perpendicular to X axis).
        self.assertGreater(first_x, 0.0)
        self.assertLess(first_x / first_r, 0.25)

        # 2. Larger weight makes the dome fuller at the same station index.
        slim = build_fuselage_geometry(
            make_nose(start_cond={"type": "point_tangent", "weight": 0.6}, rear_point=True)
        )[0]
        full = build_fuselage_geometry(
            make_nose(
                start_cond={"type": "point_tangent", "weight": 1.6},
                end_cond={"type": "point_tangent", "weight": 1.0},
                rear_point=True,
            )
        )[0]
        self.assertGreater(abs(full.sections[2].points[0][1]), abs(slim.sections[2].points[0][1]))
        # Rear point_tangent end also curves perpendicular to X at the tail apex.
        tail_dx = 400.0 - full.sections[-2].points[0][0]
        tail_r = abs(full.sections[-2].points[0][1])
        self.assertGreater(tail_dx, 0.0)
        self.assertLess(tail_dx / tail_r, 0.35)

        # 3. PointTangent nose combines cleanly with a rolling-ball rear end fillet.
        combo = build_fuselage_geometry(
            make_nose(start_cond={"type": "point_tangent", "weight": 1.0}, rear_fillet=8.0)
        )[0]
        self.assertAlmostEqual(combo.sections[0].points[0][0], 0.0, places=6)
        self.assertAlmostEqual(combo.sections[-1].points[0][0], 400.0, places=6)
        self.assertLess(combo.sections[1].points[0][0] / abs(combo.sections[1].points[0][1]), 0.35)

        # 4. Ruled loft ignores point_tangent and keeps the raw control sections.
        ruled = build_fuselage_geometry(
            make_nose(method="ruled", start_cond={"type": "point_tangent", "weight": 1.0})
        )[0]
        self.assertEqual(ruled.interpolation, "linear")
        self.assertEqual(len(ruled.sections), 3)

        # 5. FuselageEditor exposes End Condition + Tangent Weight on point end sections.
        comp = make_nose(rear_point=True)
        api = StudioAPI()
        editor = FuselageEditor(api, comp)
        self.addCleanup(editor.deleteLater)
        # First section is point -> End Condition present, Tangent Weight hidden while Free.
        self.assertEqual(
            cell_widget(editor.section_properties_table, 1, 1, QComboBox).currentData(), "free"
        )
        self.assertIsNone(
            editor._property_cell(editor.section_properties_table, "end_condition_weight")
        )
        editor._on_end_condition_changed("point_tangent")
        loft_cfg = comp["parameters"]["geometry"]["segments"][0]["loft"]
        self.assertEqual(loft_cfg["start_condition"], {"type": "point_tangent", "weight": 1.0})
        self.assertIsNotNone(
            editor._property_cell(editor.section_properties_table, "end_condition_weight")
        )
        editor._on_end_condition_weight_changed("= 0.8 + 0.4")
        self.assertAlmostEqual(loft_cfg["start_condition"]["weight"], 1.2)
        self.assertEqual(get_expression(loft_cfg["start_condition"], "weight"), "= 0.8 + 0.4")
        editor._on_end_condition_changed("free")
        self.assertNotIn("start_condition", loft_cfg)

    def test_fuselage_section_dialog_undo_targets_edited_section_and_updates_label(self) -> None:
        from plugins.geometry.editors.fuselage import FuselageSectionDialog
        from setuav_studio.api import StudioAPI
        from setuav_studio.model.expression import get_expression, set_expression

        api = StudioAPI()
        comp = _build_fuselage_component()
        poly_vertex = comp["parameters"]["geometry"]["segments"][1]["sections"][0]["profile"][
            "vertices"
        ][0]
        set_expression(poly_vertex, "y", "=-50")

        dlg = FuselageSectionDialog(api, comp, segment_index=0, section_index=0)
        self.addCleanup(dlg.deleteLater)

        # 1. Edit section 0 diameter, navigate to section 1, then undo.
        dlg._on_prop_spin_changed("diameter", "120.0")
        sec0 = dlg._component["parameters"]["geometry"]["segments"][0]["sections"][0]
        sec1 = dlg._component["parameters"]["geometry"]["segments"][0]["sections"][1]
        self.assertAlmostEqual(sec0["profile"]["diameter"], 120.0)
        sec1_orig_diam = sec1["profile"]["diameter"]

        dlg._on_next_section()
        self.assertEqual(dlg._section_index, 1)
        dlg.undo_stack.undo()
        self.assertAlmostEqual(sec0["profile"]["diameter"], 80.0)
        self.assertAlmostEqual(sec1["profile"]["diameter"], sec1_orig_diam)

        # 2. Editing position X updates the section navigator label.
        dlg._on_transform_expression_changed("position", "x", "45.0")
        self.assertIn("45.0 mm", dlg.section_label.text())

        # 3. Dragging a formula-driven polygon vertex clears the stale formula, and undo restores it.
        dlg._on_segment_combo_changed(1)
        poly_sec = dlg._component["parameters"]["geometry"]["segments"][1]["sections"][0]
        dlg._on_canvas_vertex_drag_finished(0, -50.0, -30.0, -20.0, -10.0)
        self.assertAlmostEqual(poly_sec["profile"]["vertices"][0]["y"], -20.0)
        self.assertIsNone(get_expression(poly_sec["profile"]["vertices"][0], "y"))
        dlg.undo_stack.undo()
        self.assertAlmostEqual(poly_sec["profile"]["vertices"][0]["y"], -50.0)
        self.assertEqual(get_expression(poly_sec["profile"]["vertices"][0], "y"), "=-50")


if __name__ == "__main__":
    unittest.main()
