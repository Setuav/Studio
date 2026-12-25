from __future__ import annotations

import struct
import unittest
from array import array
from dataclasses import replace
from typing import Any, cast

from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget

from setuav_studio.scene import SceneObject
from setuav_studio.scene.primitives import (
    BoxPrimitive,
    CylinderPrimitive,
    LineSegmentsPrimitive,
    LoftPrimitive,
    PlanePrimitive,
    Point3D,
    RingPrimitive,
    TrianglesPrimitive,
    VisualPrimitive,
)
from setuav_studio.ui.viewport import StudioViewport
from setuav_studio.ui.viewport.mesh import PickMesh, build_primitive_solid_vertices
from tests._common import studio_api_with_ui


def _pick_mesh(_object_id: str, obj: SceneObject) -> PickMesh:
    vertices = array("f", build_primitive_solid_vertices(obj.primitives)).tobytes()
    return PickMesh(vertices, obj.primitives)


def _distance(primitive: VisualPrimitive, origin: Point3D, direction: Point3D) -> float | None:
    obj = SceneObject(object_id="one", component_id="one", primitives=[primitive])
    return _pick_mesh("one", obj).distance(origin, direction)


class MockRenderer(QWidget):
    """Mock OpenGL renderer to verify overlay synchronization and selection."""

    componentPicked = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.overlays: dict[str, list] = {}
        self.scene_objects: dict[str, SceneObject] = {}
        self.selected_component: str | None = None
        self.selected_section: tuple[str, int, int] | None = None
        self.selected_envelope: str | None = None
        self.fit_view_called: bool = False
        self.view_angles: tuple[float, float] | None = None
        self.orthographic: bool = True
        self.show_solid: bool = True
        self.show_wireframe: bool = True
        self.wire_mode: str = "feature"
        self.show_grid: bool = True
        self.transparent: bool = False
        self.face_style: str = "colored"
        self.on_top_overlays: set[str] = set()

    def update_theme_style(self) -> None:
        pass

    def set_scene_objects(self, objects: dict[str, SceneObject]) -> None:
        self.scene_objects = dict(objects)

    def set_component_colors(self, colors: dict[str, tuple[float, float, float]]) -> None:
        self.component_colors = dict(colors)

    def set_overlays(self, overlay_id: str, primitives: list | tuple, on_top: bool = False) -> None:
        self.overlays[overlay_id] = list(primitives)
        if on_top:
            self.on_top_overlays.add(overlay_id)

    def clear_overlays(self, overlay_id: str) -> None:
        self.overlays.pop(overlay_id, None)

    def set_selected_component(self, component_id: str | None) -> None:
        self.selected_component = component_id

    def set_selected_section(
        self,
        component_id: str | None,
        segment_index: int | None = None,
        section_index: int | None = None,
        color: tuple[float, float, float] | str | None = None,
    ) -> None:
        if component_id is not None and segment_index is not None and section_index is not None:
            self.selected_section = (component_id, segment_index, section_index)
        else:
            self.selected_section = None

    def set_selected_envelope(self, component_id: str | None) -> None:
        self.selected_envelope = component_id

    def fit_view(self) -> None:
        self.fit_view_called = True

    def set_view(self, azimuth: float, elevation: float) -> None:
        self.view_angles = (azimuth, elevation)

    def set_orthographic(self, enabled: bool) -> None:
        self.orthographic = enabled

    def set_show_solid(self, show: bool) -> None:
        self.show_solid = show

    def set_show_wireframe(self, show: bool) -> None:
        self.show_wireframe = show

    def set_wire_mode(self, mode: str) -> None:
        self.wire_mode = mode

    def set_show_grid(self, show: bool) -> None:
        self.show_grid = show

    def set_transparent(self, transparent: bool) -> None:
        self.transparent = transparent

    def set_face_style(self, face_style: str) -> None:
        self.face_style = face_style

    def capture_screenshot(
        self,
        width: int,
        height: int,
        transparent_background: bool = False,
    ) -> QImage:
        from PySide6.QtGui import QImage

        return QImage(width, height, QImage.Format.Format_ARGB32)


class TestStudioViewport(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        # Each test has a settings file of its own (tests/conftest.py).
        self.viewport = StudioViewport()
        self.mock_renderer = MockRenderer()
        self.viewport.attach_renderer(self.mock_renderer)

    def test_initial_state(self) -> None:
        self.assertEqual(self.viewport.layers(), ["default", "mass"])
        self.assertEqual(self.viewport.object_ids(), [])
        self.assertIs(self.viewport.renderer, self.mock_renderer)

    def test_add_box(self) -> None:
        self.viewport.add_layer("geometry")
        obj = self.viewport.add_box(
            object_id="box-1",
            center=(0.0, 0.0, 0.0),
            size=(100.0, 50.0, 20.0),
            name="Test Box",
            layer="geometry",
            component_id=None,
        )
        self.assertIsInstance(obj, SceneObject)
        self.assertEqual(obj.object_id, "box-1")
        self.assertEqual(obj.layer, "geometry")
        self.assertEqual(obj.name, "Test Box")
        self.assertEqual(len(obj.primitives), 1)
        self.assertIsInstance(obj.primitives[0], BoxPrimitive)
        self.assertIn("geometry", self.viewport.layers())
        self.assertEqual(self.viewport.object_ids(), ["box-1"])
        self.assertEqual(list(self.mock_renderer.scene_objects), ["box-1"])

    def test_add_cylinder(self) -> None:
        self.viewport.add_layer("propulsion")
        obj = self.viewport.add_cylinder(
            object_id="cyl-1",
            start=(0.0, 0.0, 0.0),
            end=(0.0, 100.0, 0.0),
            radius=15.0,
            layer="propulsion",
            component_id=None,
        )
        self.assertEqual(obj.object_id, "cyl-1")
        self.assertIsInstance(obj.primitives[0], CylinderPrimitive)
        self.assertEqual(self.viewport.object_ids(layer="propulsion"), ["cyl-1"])

    def test_add_ring(self) -> None:
        obj = self.viewport.add_ring(
            object_id="ring-1",
            center=(10.0, 20.0, 30.0),
            radius=25.0,
            component_id=None,
        )
        self.assertEqual(obj.object_id, "ring-1")
        self.assertIsInstance(obj.primitives[0], RingPrimitive)

    def test_add_plane(self) -> None:
        obj = self.viewport.add_plane(
            object_id="plane-1",
            center=(0.0, 0.0, 0.0),
            width=50.0,
            height=50.0,
            component_id=None,
        )
        self.assertEqual(obj.object_id, "plane-1")
        self.assertIsInstance(obj.primitives[0], PlanePrimitive)

    def test_add_lines(self) -> None:
        obj = self.viewport.add_lines(
            object_id="lines-1",
            lines=[((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))],
            component_id=None,
        )
        self.assertEqual(obj.object_id, "lines-1")
        self.assertIsInstance(obj.primitives[0], LineSegmentsPrimitive)

    def test_add_triangles(self) -> None:
        obj = self.viewport.add_triangles(
            object_id="tri-1",
            triangles=[((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))],
            component_id=None,
        )
        self.assertEqual(obj.object_id, "tri-1")
        self.assertIsInstance(obj.primitives[0], TrianglesPrimitive)

    def test_add_points(self) -> None:
        obj = self.viewport.add_points(
            object_id="points-1",
            points=[(10.0, 20.0, 30.0), (40.0, 50.0, 60.0)],
            component_id=None,
        )
        self.assertEqual(obj.object_id, "points-1")
        prim = obj.primitives[0]
        self.assertIsInstance(prim, LineSegmentsPrimitive)
        assert isinstance(prim, LineSegmentsPrimitive)
        # Each point creates 3 crosshair segments (6 total for 2 points)
        self.assertEqual(len(prim.lines), 6)

    def test_add_arrows(self) -> None:
        obj = self.viewport.add_arrows(
            object_id="arrow-1",
            arrows=[((0.0, 0.0, 0.0), (0.0, 0.0, 50.0))],
            component_id=None,
        )
        self.assertEqual(obj.object_id, "arrow-1")
        self.assertIsInstance(obj.primitives[0], LineSegmentsPrimitive)

    def test_add_loft(self) -> None:
        self.viewport.add_layer("geometry")
        section1 = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 5.0, 0.0))
        section2 = ((0.0, 50.0, 0.0), (8.0, 50.0, 0.0), (0.0, 54.0, 0.0))
        obj = self.viewport.add_loft(
            object_id="wing-loft",
            sections=[section1, section2],
            name="Main Wing Loft",
            layer="geometry",
            component_id=None,
        )
        self.assertEqual(obj.object_id, "wing-loft")
        self.assertEqual(obj.name, "Main Wing Loft")
        prim = obj.primitives[0]
        self.assertIsInstance(prim, LoftPrimitive)
        assert isinstance(prim, LoftPrimitive)
        self.assertEqual(len(prim.sections), 2)

    def test_layer_visibility(self) -> None:
        self.viewport.add_layer("geometry")
        self.viewport.add_layer("structures")
        self.viewport.add_box(
            "box-geom", (0, 0, 0), (10, 10, 10), layer="geometry", component_id=None
        )
        self.viewport.add_box(
            "box-structures", (10, 0, 0), (10, 10, 10), layer="structures", component_id=None
        )

        # Both visible by default
        self.assertEqual(len(self.mock_renderer.scene_objects), 2)
        self.assertTrue(self.viewport.is_layer_visible("structures"))

        # Hide structures layer
        self.viewport.set_layer_visible("structures", False)
        self.assertFalse(self.viewport.is_layer_visible("structures"))
        self.assertEqual(len(self.mock_renderer.scene_objects), 1)

        # Re-enable
        self.viewport.set_layer_visible("structures", True)
        self.assertEqual(len(self.mock_renderer.scene_objects), 2)

    def test_unregistered_layers_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "'nowhere' is not registered"):
            self.viewport.add_box("b", (0, 0, 0), (1, 1, 1), layer="nowhere", component_id=None)
        with self.assertRaisesRegex(ValueError, "'nowhere' is not registered"):
            self.viewport.set_layer_visible("nowhere", False)
        with self.assertRaisesRegex(ValueError, "'nowhere' is not registered"):
            self.viewport.is_layer_visible("nowhere")
        with self.assertRaisesRegex(ValueError, "'nowhere' is not registered"):
            self.viewport.set_overlays("o", [], layer="nowhere")
        self.assertEqual(self.viewport.layers(), ["default", "mass"])

    def test_remove_and_clear(self) -> None:
        self.viewport.add_layer("l1")
        self.viewport.add_layer("l2")
        self.viewport.add_box("b1", (0, 0, 0), (5, 5, 5), layer="l1", component_id=None)
        self.viewport.add_box("b2", (10, 0, 0), (5, 5, 5), layer="l1", component_id=None)
        self.viewport.add_box("b3", (20, 0, 0), (5, 5, 5), layer="l2", component_id=None)

        self.assertEqual(len(self.viewport.object_ids()), 3)

        # Remove single
        self.assertTrue(self.viewport.remove("b1"))
        self.assertFalse(self.viewport.remove("b1"))
        self.assertEqual(len(self.viewport.object_ids()), 2)

        # Clear layer
        self.viewport.clear(layer="l1")
        self.assertEqual(self.viewport.object_ids(), ["b3"])

        # Clear all
        self.viewport.clear()
        self.assertEqual(self.viewport.object_ids(), [])
        self.assertEqual(self.mock_renderer.scene_objects, {})

    def test_overlays_follow_their_layer(self) -> None:
        ring = RingPrimitive(center=(0.0, 0.0, 0.0))
        with self.assertRaises(ValueError):
            self.viewport.set_overlays("marks", [ring], layer="analysis")

        self.viewport.add_layer("analysis", name="CFD Analysis")
        self.viewport.set_overlays("marks", [ring], layer="analysis")
        self.assertEqual(self.mock_renderer.overlays["marks"], [ring])

        self.viewport.set_layer_visible("analysis", False)
        self.assertNotIn("marks", self.mock_renderer.overlays)
        self.viewport.set_overlays("marks", [ring, ring], layer="analysis")
        self.assertNotIn("marks", self.mock_renderer.overlays, "a hidden layer draws nothing")

        self.viewport.set_layer_visible("analysis", True)
        self.assertEqual(self.mock_renderer.overlays["marks"], [ring, ring])

        self.viewport.remove_layer("analysis")
        self.assertNotIn("marks", self.mock_renderer.overlays)

    def test_add_and_remove_layer(self) -> None:
        # Explicitly add layer
        layer = self.viewport.add_layer("analysis", name="CFD Analysis", visible=True)
        self.assertEqual(layer.layer_id, "analysis")
        self.assertEqual(layer.name, "CFD Analysis")
        self.assertTrue(self.viewport.has_layer("analysis"))
        self.assertIs(self.viewport.get_layer("analysis"), layer)
        self.assertIn("analysis", self.viewport.layers())

        # Add objects into this layer
        self.viewport.add_box("box-a1", (0, 0, 0), (1, 1, 1), layer="analysis", component_id=None)
        self.viewport.add_box("box-a2", (2, 0, 0), (1, 1, 1), layer="analysis", component_id=None)
        self.assertEqual(self.viewport.object_ids(layer="analysis"), ["box-a1", "box-a2"])

        # Remove layer (and all its objects)
        self.assertTrue(self.viewport.remove_layer("analysis"))
        self.assertFalse(self.viewport.has_layer("analysis"))
        self.assertNotIn("analysis", self.viewport.layers())
        self.assertNotIn("box-a1", self.viewport.object_ids())
        self.assertNotIn("box-a2", self.viewport.object_ids())

        # Remove non-existent layer returns False
        self.assertFalse(self.viewport.remove_layer("non_existent"))

    def test_selection_direct_api(self) -> None:
        changed_events: list[object] = []
        self.viewport.selection_changed.connect(changed_events.append)

        self.assertIsNone(self.viewport.selected_component_id())
        self.viewport.set_selected("box-1")
        self.assertEqual(self.viewport.selected_component_id(), "box-1")
        self.assertEqual(self.mock_renderer.selected_component, "box-1")
        self.assertEqual(changed_events, ["box-1"])

        # Deselect
        self.viewport.set_selected(None)
        self.assertIsNone(self.viewport.selected_component_id())
        self.assertIsNone(self.mock_renderer.selected_component)
        self.assertEqual(changed_events, ["box-1", None])

    def test_section_selection_direct_api(self) -> None:
        self.assertIsNone(self.viewport.selected_section())
        self.viewport.set_selected_section("main-wing", 0, 2)
        self.assertEqual(self.viewport.selected_section(), ("main-wing", 0, 2))
        self.assertEqual(self.mock_renderer.selected_section, ("main-wing", 0, 2))

        self.viewport.set_selected_section(None)
        self.assertIsNone(self.viewport.selected_section())
        self.assertIsNone(self.mock_renderer.selected_section)

    def test_build_section_ring_vertices_cyan_only(self) -> None:
        from setuav_studio.scene.primitives import LoftPrimitive
        from setuav_studio.scene.scene_object import SceneObject
        from setuav_studio.ui.viewport.mesh import build_section_ring_vertices

        # Wing with 3 station loops
        loop0 = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.1), (0.0, 0.0, 0.1))
        loop1 = ((0.0, 5.0, 0.0), (0.8, 5.0, 0.0), (0.8, 5.0, 0.08), (0.0, 5.0, 0.08))
        loop2 = ((0.0, 10.0, 0.0), (0.5, 10.0, 0.0), (0.5, 10.0, 0.05), (0.0, 10.0, 0.05))

        prim = LoftPrimitive(sections=(loop0, loop1, loop2))
        scene_objs = {
            "main-wing": SceneObject(
                object_id="main-wing", component_id="main-wing", primitives=[prim]
            ),
        }

        cyan_color = (0.0, 0.85, 1.0)
        verts = build_section_ring_vertices(
            scene_objs,
            "main-wing",
            0,
            1,  # Select station 1
            color=cyan_color,
        )

        # 4 points closed loop = 4 line segments = 8 vertices * 6 floats (x,y,z,r,g,b) = 48 floats
        self.assertEqual(len(verts), 48)
        # Verify color is cyan on all vertices
        for i in range(0, len(verts), 6):
            r, g, b = verts[i + 3], verts[i + 4], verts[i + 5]
            self.assertAlmostEqual(r, 0.0)
            self.assertAlmostEqual(g, 0.85)
            self.assertAlmostEqual(b, 1.0)

    def test_renderer_pick_signal_forwards_to_viewport(self) -> None:
        picked_events: list[str] = []
        self.viewport.component_picked.connect(picked_events.append)

        self.mock_renderer.componentPicked.emit("fuselage")
        self.assertEqual(self.viewport.selected_component_id(), "fuselage")
        self.assertEqual(picked_events, ["fuselage"])

        # Emitting non-string or empty deselects
        self.mock_renderer.componentPicked.emit(None)
        self.assertIsNone(self.viewport.selected_component_id())
        self.assertEqual(picked_events, ["fuselage", ""])

    def test_bi_directional_sync_with_studio_api(self) -> None:
        import tempfile
        from pathlib import Path

        from setuav_studio.project import create_project

        api = studio_api_with_ui()
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_path = Path(tmpdir) / "test.suav"
            project = create_project(proj_path)
            project.data["components"] = [
                {"id": "wing_1", "name": "Main Wing"},
                {"id": "fuse_1", "name": "Fuselage"},
            ]
            api._host.set_project(project)

            viewport = StudioViewport(api=api)
            self.assertIs(api.ui.viewport, viewport)

            # API selection (e.g. Tree clicked) -> Viewport selects
            api.set_selection({"id": "wing_1", "name": "Main Wing"})
            self.assertEqual(viewport.selected_component_id(), "wing_1")

            # Viewport pick (e.g. 3D clicked) -> API selection updates
            viewport.component_picked.emit("fuse_1")
            self.assertEqual(api.current_selection, {"id": "fuse_1", "name": "Fuselage"})

            # A pick of a component the project lacks is an out-of-sync scene
            with self.assertRaisesRegex(ValueError, "missing"):
                viewport._on_component_picked_to_api("missing")

    def test_opened_project_shows_the_aircraft_cg_over_the_model(self) -> None:
        """The aircraft CG marker exists as soon as a project opens and is drawn on top."""
        import tempfile
        from pathlib import Path

        from setuav_studio.project import create_project

        api = studio_api_with_ui()
        with tempfile.TemporaryDirectory() as tmpdir:
            project = create_project(Path(tmpdir) / "test.suav")
            project.data["components"] = [
                {
                    "id": "ballast",
                    "name": "Ballast",
                    "type": "org.setuav.core:point-mass",
                    "mass": 100.0,
                    "transform": {
                        "position": {"x": 250.0, "y": 0.0, "z": 0.0},
                        "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
                    },
                }
            ]
            api._host.set_project(project)
            renderer = MockRenderer()
            StudioViewport(api=api, renderer=renderer)

            self.assertIn("aircraft_cg", renderer.overlays)
            self.assertIn("aircraft_cg", renderer.on_top_overlays)

    def test_grid_lies_below_the_model_in_theme_colors(self) -> None:
        """The reference grid is a floor under the model, colored from the theme."""
        from PySide6.QtGui import QColor

        from setuav_studio.ui.style.theme import tokens
        from setuav_studio.ui.viewport.widget import OpenGLViewer, _grid_colors

        viewer = OpenGLViewer()
        self.assertEqual(viewer._grid_height(), 0.0)
        box = BoxPrimitive(center=(0.0, 0.0, -40.0), size=(100.0, 100.0, 20.0))
        viewer.set_scene_objects(
            {"wing": SceneObject(object_id="wing", component_id="wing", primitives=[box])}
        )
        self.assertLess(viewer._grid_height(), -50.0)

        background = QColor(tokens()["plot"])
        rgb = (background.redF(), background.greenF(), background.blueF())
        minor, major = _grid_colors()
        distance = [
            sum(abs(c - b) for c, b in zip(color, rgb, strict=True)) for color in (minor, major)
        ]
        self.assertGreater(distance[0], 0.0)
        self.assertGreater(distance[1], distance[0])
        viewer.deleteLater()

    def test_a_viewer_without_opengl_says_so_in_a_label(self) -> None:
        """The message does not need the OpenGL it says is missing."""
        from unittest.mock import patch

        from setuav_studio.ui.viewport import widget

        viewer = widget.OpenGLViewer()
        self.addCleanup(viewer.deleteLater)
        with (
            patch.object(widget, "QOpenGLFunctions_3_3_Core", side_effect=RuntimeError("no 3.3")),
            self.assertLogs(widget.logger, "ERROR"),
        ):
            viewer.initializeGL()
        QApplication.processEvents()
        self.assertFalse(viewer._error_label.isHidden())
        self.assertIn("no 3.3", viewer._error_label.text())

    def test_equal_primitives_reuse_their_vertices(self) -> None:
        """Rebuilt scene objects with the same primitives are not tessellated again."""
        from setuav_studio.ui.viewport.widget import OpenGLViewer

        viewer = OpenGLViewer()
        builds: list[str] = []

        def build() -> list[float]:
            builds.append("built")
            return [1.0]

        box = BoxPrimitive(center=(0.0, 0.0, 0.0), size=(1.0, 1.0, 1.0))
        first = viewer._object_vertices("solid", "wing", [box], "colored", build)
        again = viewer._object_vertices(
            "solid",
            "wing",
            [BoxPrimitive(center=(0.0, 0.0, 0.0), size=(1.0, 1.0, 1.0))],
            "colored",
            build,
        )
        self.assertIs(first, again)
        moved = BoxPrimitive(center=(5.0, 0.0, 0.0), size=(1.0, 1.0, 1.0))
        viewer._object_vertices("solid", "wing", [moved], "colored", build)
        viewer._object_vertices("solid", "wing", [moved], "monochrome", build)
        self.assertEqual(len(builds), 3)
        viewer.deleteLater()

    def test_an_unchanged_scene_uploads_its_cached_vertex_bytes(self) -> None:
        """A second upload joins the cached bytes of every object, annotations
        included, and sends the same buffers."""
        from unittest.mock import patch

        from setuav_studio.ui.viewport import widget
        from setuav_studio.ui.viewport.primitives_mesh import build_primitive_annotation_vertices

        viewer = widget.OpenGLViewer()
        ring = RingPrimitive(center=(0.0, 0.0, 0.0), normal=(1.0, 0.0, 0.0), radius=5.0)
        box = BoxPrimitive(center=(0.0, 0.0, 0.0), size=(10.0, 10.0, 10.0))
        viewer.set_scene_objects(
            {
                "wing": SceneObject(object_id="wing", component_id="wing", primitives=[box, ring]),
                "tail": SceneObject(object_id="tail", component_id="tail", primitives=[ring]),
            }
        )
        uploads: list[list[bytes]] = []

        def upload() -> None:
            sent: list[bytes] = []
            uploads.append(sent)
            with patch.object(
                widget.OpenGLViewer,
                "_allocate",
                staticmethod(lambda _buffer, data, stride: sent.append(data) or 0),
            ):
                viewer._upload_meshes()

        upload()
        builders = (
            "build_primitive_solid_vertices",
            "build_primitive_wire_vertices",
            "build_primitive_annotation_vertices",
        )
        with (
            patch.object(widget, builders[0], side_effect=AssertionError),
            patch.object(widget, builders[1], side_effect=AssertionError),
            patch.object(widget, builders[2], side_effect=AssertionError),
        ):
            upload()
        self.assertEqual(uploads[0], uploads[1])
        annotations = widget._float_bytes(
            build_primitive_annotation_vertices([box, ring, ring], face_style=viewer._face_style)
        )
        self.assertIn(annotations, uploads[1])
        viewer.deleteLater()

    def test_objects_follow_the_component_they_draw(self) -> None:
        """Selection, hover picking and envelopes follow ``SceneObject.component_id``."""
        from setuav_studio.ui.viewport.mesh import build_envelope_wire_vertices, hit_test_scene

        box = BoxPrimitive(center=(0.0, 0.0, 0.0), size=(10.0, 10.0, 10.0))
        objects = {
            "wing:mirror": SceneObject(
                object_id="wing:mirror", component_id="wing", primitives=[box]
            ),
            "wing:aileron-1": SceneObject(
                object_id="wing:aileron-1", component_id="aileron-1", primitives=[box]
            ),
            "marker": SceneObject(object_id="marker", component_id=None, primitives=[box]),
        }
        hit = hit_test_scene(
            {"wing:mirror": objects["wing:mirror"]}, _pick_mesh, (0, 0, 50), (0, 0, -1)
        )
        self.assertEqual(hit, "wing")
        self.assertIsNone(
            hit_test_scene({"marker": objects["marker"]}, _pick_mesh, (0, 0, 50), (0, 0, -1))
        )
        self.assertTrue(build_envelope_wire_vertices(objects, "aileron-1"))
        self.assertEqual(
            build_envelope_wire_vertices(objects, "aileron-1"),
            build_envelope_wire_vertices(
                {"wing:aileron-1": objects["wing:aileron-1"]}, "aileron-1"
            ),
        )
        self.assertEqual(build_envelope_wire_vertices(objects, "fuselage"), [])

    def test_camera_controls(self) -> None:
        # fit_view
        self.assertFalse(self.mock_renderer.fit_view_called)
        self.viewport.fit_view()
        self.assertTrue(self.mock_renderer.fit_view_called)

        # set_view and view_angles
        self.viewport.set_view(45.0, 30.0)
        self.assertEqual(self.viewport.view_angles(), (45.0, 30.0))
        self.assertEqual(self.mock_renderer.view_angles, (45.0, 30.0))

        # set_view_preset ("top" clamps to 89.0 to avoid gimbal lock)
        self.viewport.set_view_preset("top")
        self.assertEqual(self.viewport.view_angles(), (0.0, 89.0))
        self.viewport.set_view_preset("iso")
        self.assertEqual(self.viewport.view_angles(), (210.0, 20.0))

        with self.assertRaises(ValueError):
            self.viewport.set_view_preset(cast(Any, "invalid_preset"))

        # orthographic projection
        self.assertTrue(self.viewport.is_orthographic())
        self.viewport.set_orthographic(False)
        self.assertFalse(self.viewport.is_orthographic())
        self.assertFalse(self.mock_renderer.orthographic)

    def test_display_controls(self) -> None:
        # Solid surface
        self.assertTrue(self.viewport.is_show_solid())
        self.viewport.set_show_solid(False)
        self.assertFalse(self.viewport.is_show_solid())
        self.assertFalse(self.mock_renderer.show_solid)

        # Wireframe
        self.assertTrue(self.viewport.is_show_wireframe())
        self.viewport.set_show_wireframe(False)
        self.assertFalse(self.viewport.is_show_wireframe())
        self.assertFalse(self.mock_renderer.show_wireframe)

        # Wire mode
        self.assertEqual(self.viewport.wire_mode(), "feature")
        self.viewport.set_wire_mode("full")
        self.assertEqual(self.viewport.wire_mode(), "full")
        self.assertEqual(self.mock_renderer.wire_mode, "full")

        with self.assertRaises(ValueError):
            self.viewport.set_wire_mode(cast(Any, "invalid"))

        # Grid
        self.assertTrue(self.viewport.is_show_grid())
        self.viewport.set_show_grid(False)
        self.assertFalse(self.viewport.is_show_grid())
        self.assertFalse(self.mock_renderer.show_grid)

        # Transparent
        self.assertFalse(self.viewport.is_transparent())
        self.viewport.set_transparent(True)
        self.assertTrue(self.viewport.is_transparent())
        self.assertTrue(self.mock_renderer.transparent)

        # Face style
        self.assertEqual(self.viewport.face_style(), "colored")
        self.viewport.set_face_style("monochrome")
        self.assertEqual(self.viewport.face_style(), "monochrome")
        self.assertEqual(self.mock_renderer.face_style, "monochrome")

        with self.assertRaises(ValueError):
            self.viewport.set_face_style(cast(Any, "invalid"))

    def test_capture_screenshot(self) -> None:
        image = self.viewport.capture_screenshot(800, 600, transparent_background=True)
        self.assertIsNotNone(image)
        assert image is not None
        self.assertEqual(image.width(), 800)
        self.assertEqual(image.height(), 600)

    def test_key_press_fit_view(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeyEvent

        self.mock_renderer.fit_view_called = False
        event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_F, Qt.KeyboardModifier.NoModifier)
        self.viewport.keyPressEvent(event)
        self.assertTrue(self.mock_renderer.fit_view_called)

    def test_viewport_hud(self) -> None:
        hud = self.viewport.hud
        self.assertIsNotNone(hud)

        # Test solid button toggles viewport
        hud.solid_button.setChecked(False)
        self.assertFalse(self.viewport.is_show_solid())
        hud.solid_button.setChecked(True)
        self.assertTrue(self.viewport.is_show_solid())

        # Test transparency toggle
        hud.trans_button.setChecked(True)
        self.assertTrue(self.viewport.is_transparent())
        hud.trans_button.setChecked(False)
        self.assertFalse(self.viewport.is_transparent())

        # Test shading style buttons
        hud.mono_button.click()
        self.assertEqual(self.viewport.face_style(), "monochrome")
        hud.colored_button.click()
        self.assertEqual(self.viewport.face_style(), "colored")

        # Test fit via viewport / ViewCube
        self.mock_renderer.fit_view_called = False
        self.viewport.fit_view()
        self.assertTrue(self.mock_renderer.fit_view_called)
        self.assertIsNotNone(self.viewport.view_cube)

        # Test theme update
        self.viewport.update_theme_style()

    def test_the_view_cube_stands_clear_of_the_bar(self) -> None:
        bar, cube = self.viewport.hud, self.viewport.view_cube
        for width in (1400, bar.sizeHint().width() + 60):
            self.viewport.resize(width, 600)
            self.viewport._reposition_hud()
            self.assertFalse(bar.geometry().intersects(cube.geometry()), width)
            self.assertTrue(self.viewport.rect().contains(cube.geometry()), width)

    def test_viewport_hud_layers(self) -> None:
        hud = self.viewport.hud
        self.assertIsNotNone(hud.layers_button)
        self.assertIsNotNone(hud.layers_menu)

        # Initial layers are the viewport's own: 'default' and 'mass'
        action_map = {action.data(): action for action in hud.layers_menu.actions()}
        self.assertEqual(set(action_map), {"default", "mass"})
        self.assertTrue(action_map["default"].isCheckable())
        self.assertTrue(action_map["default"].isChecked())
        self.assertTrue(action_map["mass"].isChecked())

        # A plugin's layer appears once the plugin registers it
        self.viewport.add_layer("geometry", name="Geometry")
        action_map = {action.data(): action for action in hud.layers_menu.actions()}

        # Test clicking geometry action toggles layer visibility in viewport
        visibility_events: list[tuple[str, bool]] = []
        self.viewport.layer_visibility_changed.connect(
            lambda lid, vis: visibility_events.append((lid, vis))
        )

        action_map["geometry"].trigger()
        self.assertFalse(self.viewport.is_layer_visible("geometry"))
        self.assertEqual(visibility_events[-1], ("geometry", False))

        # Toggling back from viewport updates action state
        self.viewport.set_layer_visible("geometry", True)
        self.assertTrue(self.viewport.is_layer_visible("geometry"))
        self.assertTrue(action_map["geometry"].isChecked())
        self.assertEqual(visibility_events[-1], ("geometry", True))

        # Adding a layer dynamically updates the layers menu
        layers_changed_events: list[bool] = []
        self.viewport.layers_changed.connect(lambda: layers_changed_events.append(True))

        self.viewport.add_layer("aerodynamics", name="Aerodynamics")
        self.assertTrue(len(layers_changed_events) > 0)
        action_map = {action.data(): action for action in hud.layers_menu.actions()}
        self.assertIn("aerodynamics", action_map)
        self.assertEqual(action_map["aerodynamics"].text(), "Aerodynamics")
        self.assertTrue(action_map["aerodynamics"].isChecked())

        # Removing a layer updates the layers menu
        self.viewport.remove_layer("aerodynamics")
        action_map = {action.data(): action for action in hud.layers_menu.actions()}
        self.assertNotIn("aerodynamics", action_map)

    def test_studio_api_viewport_property(self) -> None:
        api = studio_api_with_ui()
        self.assertIsNone(api.ui.viewport)
        api.ui._host.bind_viewport(self.viewport)
        self.assertIs(api.ui.viewport, self.viewport)

    def test_viewport_settings_persistence(self) -> None:
        from setuav_studio.settings import load_settings

        self.viewport.set_orthographic(False)
        self.viewport.set_show_grid(False)
        self.viewport.set_show_solid(False)
        self.viewport.set_wire_mode("full")
        self.viewport.set_face_style("monochrome")

        stored = load_settings()
        assert stored["studio_viewport_orthographic"] is False
        assert stored["studio_viewport_show_grid"] is False
        assert stored["studio_viewport_show_solid"] is False
        assert stored["studio_viewport_wire_mode"] == "full"
        assert stored["studio_viewport_face_style"] == "monochrome"
        again = StudioViewport()
        assert not again.is_orthographic() and not again.is_show_grid()
        assert again.wire_mode() == "full" and again.face_style() == "monochrome"

    def test_primitive_mesh_generation_display_modes(self) -> None:
        from setuav_studio.ui.viewport.mesh import (
            _SOLID_GREY,
            _WIRE_GREY,
            FACE_COLORED,
            FACE_MONOCHROME,
            WIRE_FEATURE,
            WIRE_FULL,
            build_primitive_annotation_vertices,
            build_primitive_solid_vertices,
            build_primitive_wire_vertices,
        )

        box = BoxPrimitive(
            center=(0.0, 0.0, 0.0),
            size=(10.0, 10.0, 10.0),
            color=(1.0, 0.0, 0.0, 1.0),
            wireframe=True,
            solid=True,
        )
        line = LineSegmentsPrimitive(
            lines=(((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)),),
            color=(0.0, 1.0, 0.0, 1.0),
        )
        loft = LoftPrimitive(
            sections=(
                ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 5.0, 0.0)),
                ((0.0, 10.0, 0.0), (8.0, 10.0, 0.0), (0.0, 14.0, 0.0)),
            ),
            color=(0.2, 0.4, 0.8, 1.0),
            wireframe=True,
            solid=True,
        )
        primitives = [box, line, loft]

        # 1. Colored solid vertices
        solid_col = build_primitive_solid_vertices(primitives, face_style=FACE_COLORED)
        self.assertGreater(len(solid_col), 0)

        # 2. Monochrome solid vertices
        solid_mono = build_primitive_solid_vertices(primitives, face_style=FACE_MONOCHROME)
        self.assertEqual(len(solid_mono), len(solid_col))
        self.assertAlmostEqual(solid_mono[6], _SOLID_GREY[0])
        self.assertAlmostEqual(solid_mono[7], _SOLID_GREY[1])
        self.assertAlmostEqual(solid_mono[8], _SOLID_GREY[2])

        # 3. Feature vs Full wireframe vertices
        wire_feat = build_primitive_wire_vertices(primitives, wire_mode=WIRE_FEATURE)
        wire_full = build_primitive_wire_vertices(primitives, wire_mode=WIRE_FULL)
        self.assertGreater(len(wire_full), len(wire_feat))

        # 4. Monochrome wireframe vertices
        wire_mono = build_primitive_wire_vertices(
            primitives, face_style=FACE_MONOCHROME, wire_mode=WIRE_FEATURE
        )
        self.assertAlmostEqual(wire_mono[3], _WIRE_GREY[0])
        self.assertAlmostEqual(wire_mono[4], _WIRE_GREY[1])
        self.assertAlmostEqual(wire_mono[5], _WIRE_GREY[2])

        # 5. Annotation vertices (for line primitives and rings)
        anno_col = build_primitive_annotation_vertices(primitives, face_style=FACE_COLORED)
        self.assertEqual(len(anno_col), 12)  # 2 points * 6 floats for line segment

        # 6. Highlight vertices (for selected / hovered primitives)
        from setuav_studio.ui.viewport.mesh import SELECTED_WIRE, build_primitive_highlight_vertices

        hl_verts = build_primitive_highlight_vertices(primitives, color=SELECTED_WIRE)
        self.assertGreater(len(hl_verts), 0)
        # Box has 12 edges * 2 vertices * 6 floats = 144 floats
        # Line has 1 edge * 2 vertices * 6 floats = 12 floats
        # Loft has multiple wireframe loops
        self.assertAlmostEqual(hl_verts[3], SELECTED_WIRE[0])
        self.assertAlmostEqual(hl_verts[4], SELECTED_WIRE[1])
        self.assertAlmostEqual(hl_verts[5], SELECTED_WIRE[2])

    def test_only_scrolling_up_or_down_zooms(self) -> None:
        from setuav_studio.ui.viewport.widget import OpenGLViewer

        viewer = OpenGLViewer()
        distance = viewer._distance

        def scroll(x: int, y: int) -> None:
            viewer.wheelEvent(
                QWheelEvent(
                    QPointF(10, 10),
                    QPointF(10, 10),
                    QPoint(0, 0),
                    QPoint(x, y),
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                    Qt.ScrollPhase.NoScrollPhase,
                    False,
                )
            )

        scroll(120, 0)
        self.assertEqual(viewer._distance, distance)
        scroll(0, 120)
        self.assertLess(viewer._distance, distance)

    def test_opengl_viewer_primitive_selection_highlight(self) -> None:
        from setuav_studio.ui.viewport.widget import OpenGLViewer

        viewer = OpenGLViewer()
        box_obj = SceneObject(
            object_id="test.box",
            component_id="test.box",
            layer="debug",
            name="Test Box",
            primitives=[
                BoxPrimitive(
                    center=(0.0, 0.0, 0.0),
                    size=(100.0, 100.0, 100.0),
                    color=(0.2, 0.6, 1.0, 1.0),
                )
            ],
        )
        viewer.set_scene_objects({"test.box": box_obj})
        self.assertEqual(len(viewer._build_highlight_vertices()), 0)

        # Select the box
        viewer.set_selected_component("test.box")
        hl = b"".join(viewer._build_highlight_vertices())
        self.assertEqual(len(hl) // 4, 12 * 2 * 6)  # 12 line edges * 2 endpoints * 6 floats
        # Drawn in the theme's accent, as Carbon marks what is selected.
        from PySide6.QtGui import QColor

        from setuav_studio.ui.style.theme import accent_color

        accent = QColor(accent_color())
        red, green, blue = struct.unpack_from("3f", hl, 3 * 4)
        self.assertAlmostEqual(red, accent.redF(), places=5)
        self.assertAlmostEqual(green, accent.greenF(), places=5)
        self.assertAlmostEqual(blue, accent.blueF(), places=5)

        # Deselect
        viewer.set_selected_component(None)
        self.assertEqual(len(viewer._build_highlight_vertices()), 0)
        viewer.deleteLater()

    def test_a_ray_meets_each_kind_of_primitive(self) -> None:
        # 1. BoxPrimitive
        box = BoxPrimitive(
            center=(0.0, 0.0, 0.0),
            size=(20.0, 20.0, 20.0),
        )
        # Ray from z=100 looking down (-z)
        dist = _distance(box, (0.0, 0.0, 100.0), (0.0, 0.0, -1.0))
        self.assertIsNotNone(dist)
        assert dist is not None
        self.assertAlmostEqual(dist, 90.0)  # hits top face at z=10

        # Ray missing box
        miss = _distance(box, (50.0, 50.0, 100.0), (0.0, 0.0, -1.0))
        self.assertIsNone(miss)

        # 2. CylinderPrimitive
        cyl = CylinderPrimitive(
            start=(0.0, 0.0, 0.0),
            end=(0.0, 0.0, 50.0),
            radius=10.0,
        )
        # Ray hitting top cap at z=50 from z=100
        dist_cyl = _distance(cyl, (0.0, 0.0, 100.0), (0.0, 0.0, -1.0))
        self.assertIsNotNone(dist_cyl)
        assert dist_cyl is not None
        self.assertAlmostEqual(dist_cyl, 50.0)

        # Ray hitting cylinder side wall from x=50, y=0, z=25 looking towards -x
        dist_side = _distance(cyl, (50.0, 0.0, 25.0), (-1.0, 0.0, 0.0))
        self.assertIsNotNone(dist_side)
        assert dist_side is not None
        self.assertAlmostEqual(dist_side, 40.0)  # hits at x=10

        # 3. PlanePrimitive
        plane = PlanePrimitive(
            center=(0.0, 0.0, 0.0),
            normal=(0.0, 0.0, 1.0),
            width=20.0,
            height=20.0,
        )
        dist_plane = _distance(plane, (0.0, 0.0, 50.0), (0.0, 0.0, -1.0))
        self.assertIsNotNone(dist_plane)
        assert dist_plane is not None
        self.assertAlmostEqual(dist_plane, 50.0)

        # 4. RingPrimitive
        ring = RingPrimitive(
            center=(0.0, 0.0, 0.0),
            normal=(0.0, 0.0, 1.0),
            radius=15.0,
        )
        dist_ring = _distance(ring, (5.0, 0.0, 50.0), (0.0, 0.0, -1.0))
        self.assertIsNotNone(dist_ring)
        assert dist_ring is not None
        self.assertAlmostEqual(dist_ring, 50.0)

        # Ring miss (outside radius)
        miss_ring = _distance(ring, (30.0, 0.0, 50.0), (0.0, 0.0, -1.0))
        self.assertIsNone(miss_ring)

        # 5. TrianglesPrimitive
        tri = TrianglesPrimitive(
            triangles=(((-10.0, -10.0, 0.0), (10.0, -10.0, 0.0), (0.0, 10.0, 0.0)),)
        )
        dist_tri = _distance(tri, (0.0, 0.0, 50.0), (0.0, 0.0, -1.0))
        self.assertIsNotNone(dist_tri)
        assert dist_tri is not None
        self.assertAlmostEqual(dist_tri, 50.0)

        # 6. LoftPrimitive: the smooth surface between its sections, and its closed ends
        square = ((0.0, -1.0, -1.0), (0.0, 1.0, -1.0), (0.0, 1.0, 1.0), (0.0, -1.0, 1.0))
        loft = LoftPrimitive(
            sections=tuple(
                tuple((x, y * half, z * half) for _x, y, z in square)
                for x, half in ((0.0, 10.0), (100.0, 40.0), (200.0, 10.0))
            )
        )
        top = _distance(loft, (50.0, 3.0, 100.0), (0.0, 0.0, -1.0))
        assert top is not None
        self.assertLess(top, 100.0 - 25.0 - 1.0)  # straight sides would be 25 high there
        end = _distance(loft, (-50.0, 3.0, 2.0), (1.0, 0.0, 0.0))
        assert end is not None
        self.assertAlmostEqual(end, 50.0, places=4)
        self.assertIsNone(_distance(loft, (300.0, 0.0, 100.0), (0.0, 0.0, -1.0)))

        # 7. A line or a shape without a surface is not met.
        self.assertIsNone(_distance(replace(box, solid=False), (0.0, 0.0, 100.0), (0.0, 0.0, -1.0)))

    def test_hit_test_scene_ordering_and_visibility(self) -> None:
        from setuav_studio.ui.viewport.mesh import hit_test_scene

        box_near = SceneObject(
            object_id="box.near",
            component_id="box.near",
            primitives=[BoxPrimitive(center=(0.0, 0.0, 40.0), size=(20.0, 20.0, 20.0))],
        )
        box_far = SceneObject(
            object_id="box.far",
            component_id="box.far",
            primitives=[BoxPrimitive(center=(0.0, 0.0, 0.0), size=(20.0, 20.0, 20.0))],
        )
        scene_objs = {"box.near": box_near, "box.far": box_far}

        # Ray from z=100 pointing down - hits box_near first
        hit = hit_test_scene(scene_objs, _pick_mesh, (0.0, 0.0, 100.0), (0.0, 0.0, -1.0))
        self.assertEqual(hit, "box.near")

        # Ray from z=-100 pointing up - hits box_far first
        hit_up = hit_test_scene(scene_objs, _pick_mesh, (0.0, 0.0, -100.0), (0.0, 0.0, 1.0))
        self.assertEqual(hit_up, "box.far")

        # When near box is hidden, hits box_far
        box_near.visible = False
        hit_hidden = hit_test_scene(scene_objs, _pick_mesh, (0.0, 0.0, 100.0), (0.0, 0.0, -1.0))
        self.assertEqual(hit_hidden, "box.far")

        # Ray completely missing
        hit_miss = hit_test_scene(scene_objs, _pick_mesh, (500.0, 500.0, 100.0), (0.0, 0.0, -1.0))
        self.assertIsNone(hit_miss)

    def test_opengl_viewer_primitive_picking(self) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QVector3D

        from setuav_studio.ui.viewport.widget import OpenGLViewer

        viewer = OpenGLViewer()
        viewer.resize(800, 600)
        viewer._target = QVector3D(0.0, 0.0, 0.0)
        box_obj = SceneObject(
            object_id="comp:debug_box",
            component_id="comp:debug_box",
            primitives=[
                BoxPrimitive(
                    center=(0.0, 0.0, 0.0),
                    size=(200.0, 200.0, 200.0),
                    color=(0.2, 0.6, 1.0, 1.0),
                )
            ],
        )
        viewer.set_scene_objects({"comp:debug_box": box_obj})

        picked_ids: list[str | None] = []
        viewer.componentPicked.connect(picked_ids.append)

        # Pick at center of screen (where camera looks at target (0,0,0))
        viewer._pick(QPoint(400, 300))
        self.assertEqual(len(picked_ids), 1)
        self.assertEqual(picked_ids[0], "comp:debug_box")

        # Pick far away corner (miss)
        viewer._pick(QPoint(10, 10))
        self.assertEqual(len(picked_ids), 2)
        self.assertIsNone(picked_ids[1])

        # Test hover picking
        viewer._pick_hover(QPoint(400, 300))
        self.assertEqual(viewer._hovered_component_id, "comp:debug_box")

        viewer._pick_hover(QPoint(10, 10))
        self.assertIsNone(viewer._hovered_component_id)

        # The moved box is picked where it is drawn now.
        moved = replace(
            box_obj, primitives=[BoxPrimitive((0.0, 0.0, 5000.0), (200.0, 200.0, 200.0))]
        )
        viewer.set_scene_objects({"comp:debug_box": moved})
        viewer._pick_hover(QPoint(400, 300))
        self.assertIsNone(viewer._hovered_component_id)

        viewer.deleteLater()

    def test_hovering_builds_no_surface_and_draws_only_a_change(self) -> None:
        from unittest.mock import patch

        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent, QVector3D

        from setuav_studio.ui.viewport import widget

        viewer = widget.OpenGLViewer()
        viewer.resize(800, 600)
        box = BoxPrimitive(center=(0.0, 0.0, 0.0), size=(200.0, 200.0, 200.0))
        viewer.set_scene_objects(
            {"box": SceneObject(object_id="box", component_id="box", primitives=[box])}
        )
        viewer._target = QVector3D(0.0, 0.0, 0.0)

        def move(x: float, y: float) -> None:
            position = QPointF(x, y)
            none = Qt.MouseButton.NoButton
            viewer.mouseMoveEvent(
                QMouseEvent(
                    QEvent.Type.MouseMove,
                    position,
                    position,
                    none,
                    none,
                    Qt.KeyboardModifier.NoModifier,
                )
            )

        with (
            patch.object(viewer, "update") as update,
            patch.object(
                widget,
                "build_primitive_solid_vertices",
                side_effect=widget.build_primitive_solid_vertices,
            ) as build,
        ):
            move(400.0, 300.0)
            self.assertEqual(viewer._hovered_component_id, "box")
            self.assertEqual(update.call_count, 1)
            move(402.0, 300.0)
            move(404.0, 301.0)
            self.assertEqual(update.call_count, 1)
            self.assertEqual(build.call_count, 1)
            move(10.0, 10.0)
            self.assertEqual(update.call_count, 2)
        viewer.deleteLater()

    def test_primitive_envelope_wire_vertices(self) -> None:
        from setuav_studio.ui.viewport.mesh import build_envelope_wire_vertices

        box_obj = SceneObject(
            object_id="box-1",
            component_id="box-1",
            primitives=[
                BoxPrimitive(
                    center=(0.0, 0.0, 0.0),
                    size=(100.0, 80.0, 60.0),
                )
            ],
            envelope={
                "shape": "box",
                "size_mm": {"x": 120.0, "y": 90.0, "z": 70.0},
                "offset_mm": {"x": 10.0, "y": 0.0, "z": 5.0},
            },
        )
        cyl_obj = SceneObject(
            object_id="cyl-1",
            component_id="cyl-1",
            primitives=[
                CylinderPrimitive(
                    start=(0.0, 0.0, 0.0),
                    end=(0.0, 0.0, 100.0),
                    radius=25.0,
                )
            ],
        )
        scene_objs = {"box-1": box_obj, "cyl-1": cyl_obj}
        color = (0.15, 1.0, 0.25)

        # 1. Select box-1 envelope: returns 12 box edges = 144 floats
        env_box = build_envelope_wire_vertices(
            scene_objs,
            selected_envelope_component_id="box-1",
            color=color,
        )
        self.assertEqual(len(env_box), 12 * 2 * 6)
        self.assertAlmostEqual(env_box[3], color[0])
        self.assertAlmostEqual(env_box[4], color[1])
        self.assertAlmostEqual(env_box[5], color[2])

        # 2. Select cyl-1 envelope (auto-envelope from cylinder primitive)
        env_cyl = build_envelope_wire_vertices(
            scene_objs,
            selected_envelope_component_id="cyl-1",
            color=color,
        )
        self.assertGreater(len(env_cyl), 0)
        self.assertAlmostEqual(env_cyl[3], color[0])

        # 3. None selected: returns 0 floats
        env_none = build_envelope_wire_vertices(
            scene_objs,
            selected_envelope_component_id=None,
            color=color,
        )
        self.assertEqual(len(env_none), 0)

    def test_plane_wire_and_highlight_p3_matches_solid_corners(self) -> None:
        from setuav_studio.ui.viewport.primitives_mesh import (
            build_primitive_highlight_vertices,
            build_primitive_solid_vertices,
            build_primitive_wire_vertices,
        )

        # Normal with non-zero z in v basis vector (e.g. (1, 1, 1)) exposes p3 Z-sign bug.
        plane = PlanePrimitive(
            center=(1.0, 2.0, 3.0),
            normal=(1.0, 1.0, 1.0),
            width=20.0,
            height=10.0,
        )
        solid = build_primitive_solid_vertices([plane])
        # Solid stride is 9 floats/vertex; 2 triangles -> 6 vertices. Unique corners = {p0,p1,p2,p3}.
        solid_pts = {
            (round(solid[i], 5), round(solid[i + 1], 5), round(solid[i + 2], 5))
            for i in range(0, len(solid), 9)
        }
        self.assertEqual(len(solid_pts), 4)

        wire = build_primitive_wire_vertices([plane])
        wire_pts = {
            (round(wire[i], 5), round(wire[i + 1], 5), round(wire[i + 2], 5))
            for i in range(0, len(wire), 6)
        }
        self.assertEqual(wire_pts, solid_pts)

        highlight = build_primitive_highlight_vertices([plane], (1.0, 0.5, 0.0))
        highlight_pts = {
            (round(highlight[i], 5), round(highlight[i + 1], 5), round(highlight[i + 2], 5))
            for i in range(0, len(highlight), 6)
        }
        self.assertEqual(highlight_pts, solid_pts)

    def test_rotated_box_corners_preserve_center_y(self) -> None:
        from setuav_studio.ui.viewport.raycast import _box_corners

        center = (10.0, 50.0, -5.0)
        corners = _box_corners(center, (20.0, 10.0, 6.0), (15.0, 20.0, 45.0))
        self.assertEqual(len(corners), 8)
        mean = tuple(sum(c[axis] for c in corners) / 8.0 for axis in range(3))
        for axis in range(3):
            self.assertAlmostEqual(mean[axis], center[axis], places=6)

        box = BoxPrimitive(center=center, size=(20.0, 10.0, 6.0), rotation=(15.0, 20.0, 45.0))
        hit = _distance(box, (10.0, 50.0, 50.0), (0.0, 0.0, -1.0))
        self.assertIsNotNone(hit)

    def test_loft_surface_smooth_normals_and_crease_split(self) -> None:
        import math

        from setuav_studio.ui.viewport.loft_mesh import _add_loft_surface

        # 1. Smooth 36-segment cylinder: adjacent quads meet at 10 deg (< 38 deg crease),
        #    so shared vertices receive identical smooth radial normals.
        n = 36
        ring0 = tuple(
            (0.0, 20.0 * math.cos(2.0 * math.pi * i / n), 20.0 * math.sin(2.0 * math.pi * i / n))
            for i in range(n)
        )
        ring1 = tuple((100.0, p[1], p[2]) for p in ring0)
        smooth_verts: list[float] = []
        _add_loft_surface(smooth_verts, (ring0, ring1), (0.5, 0.5, 0.5))
        # Quad 0 corner p01 (vertex index 1) and quad 1 corner p00 (vertex index 6) share ring0[1].
        n_q0_p01 = smooth_verts[1 * 9 + 3 : 1 * 9 + 6]
        n_q1_p00 = smooth_verts[6 * 9 + 3 : 6 * 9 + 6]
        for a, b in zip(n_q0_p01, n_q1_p00, strict=True):
            self.assertAlmostEqual(a, b, places=5)

        # 2. Sharp 4-sided square prism: adjacent faces meet at 90 deg (> 38 deg crease),
        #    so shared corner vertices keep distinct orthogonal face normals.
        sq0 = ((0.0, 10.0, -10.0), (0.0, 10.0, 10.0), (0.0, -10.0, 10.0), (0.0, -10.0, -10.0))
        sq1 = tuple((100.0, p[1], p[2]) for p in sq0)
        sharp_verts: list[float] = []
        _add_loft_surface(sharp_verts, (sq0, sq1), (0.5, 0.5, 0.5))
        s_q0_p01 = sharp_verts[1 * 9 + 3 : 1 * 9 + 6]
        s_q1_p00 = sharp_verts[6 * 9 + 3 : 6 * 9 + 6]
        dot = sum(a * b for a, b in zip(s_q0_p01, s_q1_p00, strict=True))
        self.assertAlmostEqual(dot, 0.0, places=5)

    def test_deleted_viewport_detaches_project_listeners(self) -> None:
        from pathlib import Path

        from PySide6.QtCore import QCoreApplication, QEvent

        from setuav_studio.project import ProjectDocument

        app = QApplication.instance() or QApplication([])
        api = studio_api_with_ui()
        vp = StudioViewport(api=api)
        self.assertGreater(len(api._project_listeners), 0)
        self.assertGreater(len(api._project_content_listeners), 0)

        vp.deleteLater()
        QCoreApplication.sendPostedEvents(vp, QEvent.Type.DeferredDelete)
        app.processEvents()
        self.assertEqual(api._project_listeners, [])
        self.assertEqual(api._project_content_listeners, [])

        # Setting a new project after viewport destruction must not invoke deleted listeners.
        api._host.set_project(ProjectDocument(Path("p.suav"), {"components": []}))

    def test_component_cg_marker_lies_in_the_mirror_plane(self) -> None:
        from setuav_studio.scene.cg_marker import build_component_cg_primitives
        from setuav_studio.scene.primitives import BoxPrimitive, LineSegmentsPrimitive

        components = [
            {
                "id": "fuselage",
                "type": "org.setuav.core:fuselage",
                "transform": {"position": {"x": 0.0, "y": 20.0, "z": 0.0}},
            },
            {
                "id": "main-wing",
                "type": "org.setuav.core:lifting-surface",
                "attach_to": "fuselage",
                "mass": 200.0,
                "transform": {"position": {"x": 100.0, "y": 0.0, "z": 0.0}},
                "local_cg_mm": {"x": 50.0, "y": 250.0, "z": 0.0},
                "mirror": "XZ",
            },
            {
                "id": "twin-motor",
                "type": "org.setuav.core:propulsor",
                "attach_to": "fuselage",
                "mass": 0.0,
                "transform": {"position": {"x": 80.0, "y": 300.0, "z": 0.0}},
                "mirror": "XZ",
            },
        ]

        wing_prims = build_component_cg_primitives("main-wing", components, set())
        gold_dots = [
            p for p in wing_prims if isinstance(p, BoxPrimitive) and p.size == (3.5, 3.5, 3.5)
        ]
        self.assertEqual(len(gold_dots), 1)
        # A wing mirrored across XZ has its combined CG in the vehicle's XZ plane.
        self.assertAlmostEqual(gold_dots[0].center[0], 150.0, places=5)
        self.assertAlmostEqual(gold_dots[0].center[1], 0.0, places=5)
        # Non-zero half-span offset (250 mm) must also draw the faint mirror tie-line.
        tie_lines = [
            p
            for p in wing_prims
            if isinstance(p, LineSegmentsPrimitive)
            and len(p.color) == 4
            and abs(p.color[3] - 0.30) < 1e-6
        ]
        self.assertEqual(len(tie_lines), 1)

        # A mirrored propulsor of no mass centers in the plane too.
        prop_prims = build_component_cg_primitives("twin-motor", components, set())
        prop_dots = [
            p for p in prop_prims if isinstance(p, BoxPrimitive) and p.size == (3.5, 3.5, 3.5)
        ]
        self.assertEqual(len(prop_dots), 1)
        self.assertAlmostEqual(prop_dots[0].center[0], 80.0, places=5)
        self.assertAlmostEqual(prop_dots[0].center[1], 0.0, places=5)

    def test_triangle_and_line_primitive_envelopes_center_on_geometry_bounds(self) -> None:
        from setuav_studio.ui.viewport.envelope_mesh import build_envelope_wire_vertices

        tri_obj = SceneObject(
            object_id="tri-1",
            component_id="comp-tri",
            primitives=[
                TrianglesPrimitive(
                    triangles=(
                        ((100.0, 200.0, 300.0), (160.0, 200.0, 300.0), (100.0, 240.0, 320.0)),
                    )
                )
            ],
        )
        tri_env = tri_obj.compute_envelope()
        assert tri_env is not None
        self.assertEqual(tri_env["offset_mm"], {"x": 130.0, "y": 220.0, "z": 310.0})

        tri_wire = build_envelope_wire_vertices({"tri-1": tri_obj}, "comp-tri")
        xs = [tri_wire[i] for i in range(0, len(tri_wire), 6)]
        ys = [tri_wire[i + 1] for i in range(0, len(tri_wire), 6)]
        zs = [tri_wire[i + 2] for i in range(0, len(tri_wire), 6)]
        self.assertAlmostEqual((min(xs) + max(xs)) * 0.5, 130.0, places=5)
        self.assertAlmostEqual((min(ys) + max(ys)) * 0.5, 220.0, places=5)
        self.assertAlmostEqual((min(zs) + max(zs)) * 0.5, 310.0, places=5)

        line_obj = SceneObject(
            object_id="line-1",
            component_id="comp-line",
            primitives=[LineSegmentsPrimitive(lines=(((50.0, -40.0, 10.0), (90.0, -20.0, 30.0)),))],
        )
        line_env = line_obj.compute_envelope()
        assert line_env is not None
        self.assertEqual(line_env["offset_mm"], {"x": 70.0, "y": -30.0, "z": 20.0})

    def test_light_theme_uses_dark_wireframe_and_prop_ring_edges(self) -> None:
        from setuav_studio.ui.style import carbon
        from setuav_studio.ui.viewport.constants import FACE_COLORED, FACE_MONOCHROME
        from setuav_studio.ui.viewport.primitives_mesh import (
            build_primitive_annotation_vertices,
            build_primitive_wire_vertices,
        )

        previous = carbon.current_theme()
        self.addCleanup(carbon.set_theme, previous)

        box = [BoxPrimitive(center=(0.0, 0.0, 0.0), size=(10.0, 10.0, 10.0))]
        ring = [
            RingPrimitive(
                center=(0.0, 0.0, 0.0),
                normal=(1.0, 0.0, 0.0),
                radius=20.0,
                color=(1.0, 1.0, 1.0, 1.0),
            )
        ]

        carbon.set_theme("g100")
        dark_wire = build_primitive_wire_vertices(box, face_style=FACE_MONOCHROME)
        dark_ring = build_primitive_annotation_vertices(ring, face_style=FACE_COLORED)
        self.assertGreater(dark_wire[3], 0.7)
        self.assertGreater(dark_ring[3], 0.9)

        for light_theme in ("white", "g10"):
            with self.subTest(theme=light_theme):
                carbon.set_theme(light_theme)
                light_wire = build_primitive_wire_vertices(box, face_style=FACE_MONOCHROME)
                light_ring = build_primitive_annotation_vertices(ring, face_style=FACE_COLORED)
                self.assertLess(light_wire[3], 0.4)
                self.assertLess(light_ring[3], 0.4)
