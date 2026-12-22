"""Unit and integration tests for 3D scene building, meshes and widgets."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import Any
from unittest import mock

from PySide6.QtCore import Qt

from plugins.geometry.engine.data import LoftGeometry
from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
from plugins.geometry.engine.lifting_surface_geometry import (
    build_lifting_surface_geometry,
)
from plugins.geometry.engine.scene import GeometryProvider, build_project_geometry
from setuav_studio.project import open_project
from setuav_studio.scene import LoftPrimitive
from setuav_studio.ui.viewport.mesh import build_primitive_solid_vertices
from tests._common import TEST_PROJECT_PATH, get_qapp, studio_api_with_ui


class GeometrySceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_solid_mesh_contains_triangle_vertices(self) -> None:
        loft = LoftPrimitive(
            sections=(
                ((0, 0, 0), (0, 1, 0), (0, 0, 1)),
                ((1, 0, 0), (1, 1, 0), (1, 0, 1)),
            ),
            station_spacing=0.0,
        )
        vertices = build_primitive_solid_vertices([loft])
        self.assertGreater(len(vertices), 0)
        self.assertEqual(len(vertices) % 9, 0)
        self.assertEqual((len(vertices) // 9) % 3, 0)

    def test_numeric_spinbox_and_table_widget(self) -> None:
        """Verify NumericSpinBox focused-only mouse wheel handling and set_table_spinbox integration."""
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QTableWidget

        from setuav_studio.ui.widget.spinbox import (
            NumericSpinBox,
            set_table_spinbox,
        )

        # 1. Test NumericSpinBox widget
        spinbox = NumericSpinBox(decimals=1, step=1.0, suffix="mm")
        spinbox.setValue(100.0)
        self.assertEqual(spinbox.value(), 100.0)

        # Non-focused wheel event -> ignored so parent scroll area is not interrupted
        wheel_ev = QWheelEvent(
            QPointF(10, 10),
            QPointF(10, 10),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        spinbox.wheelEvent(wheel_ev)
        self.assertFalse(wheel_ev.isAccepted())
        self.assertEqual(spinbox.value(), 100.0)

        # Focused wheel event -> accepted and adjusts value
        spinbox.show()
        spinbox.setFocus()
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()
        if not spinbox._is_active_focus():
            spinbox.lineEdit().setFocus()
            QApplication.processEvents()
        wheel_ev.setAccepted(False)
        spinbox.wheelEvent(wheel_ev)
        if spinbox._is_active_focus():
            self.assertTrue(wheel_ev.isAccepted())
            self.assertEqual(spinbox.value(), 101.0)

        # 2. Test set_table_spinbox integration
        table = QTableWidget(3, 2)
        changed_vals = []
        sb = set_table_spinbox(
            table,
            0,
            1,
            50.0,
            step=2.0,
            decimals=1,
            suffix="mm",
            on_changed=lambda v: changed_vals.append(v),
            api=None,
        )
        self.assertIsNotNone(sb)
        self.assertEqual(table.cellWidget(0, 1), sb)
        self.assertEqual(sb.value(), 50.0)
        self.assertEqual(sb.suffix(), " mm")

        # Changing value triggers on_changed callback
        sb.setValue(54.0)
        self.assertIn(54.0, changed_vals)

    def test_nowheel_combobox_and_filter(self) -> None:
        """Verify NoWheelComboBox ignores mouse wheel events and ComboBoxWheelFilter intercepts them."""
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QComboBox

        from setuav_studio.ui.style.theme import ComboBoxWheelFilter
        from setuav_studio.ui.widget.spinbox import NoWheelComboBox

        # 1. Test NoWheelComboBox ignores wheelEvent
        combo = NoWheelComboBox()
        combo.addItems(["Option A", "Option B", "Option C"])
        combo.setCurrentIndex(0)

        wheel_ev = QWheelEvent(
            QPointF(10, 10),
            QPointF(10, 10),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        combo.wheelEvent(wheel_ev)
        self.assertFalse(wheel_ev.isAccepted())
        self.assertEqual(combo.currentIndex(), 0)

        # 2. Test ComboBoxWheelFilter intercepts standard QComboBox wheel events
        filter_obj = ComboBoxWheelFilter()
        std_combo = QComboBox()
        std_combo.addItems(["Option 1", "Option 2"])
        std_combo.setCurrentIndex(0)

        wheel_ev.setAccepted(True)
        res = filter_obj.eventFilter(std_combo, wheel_ev)
        self.assertTrue(res)
        self.assertFalse(wheel_ev.isAccepted())

    def test_3d_section_selection_highlight(self) -> None:
        """A selected wing section is ringed on the wing's scene object."""
        from plugins.geometry.engine.scene_objects import _collect_primitives
        from setuav_studio.scene import SceneObject
        from setuav_studio.ui.viewport.mesh import build_section_ring_vertices

        doc = open_project(TEST_PROJECT_PATH)
        providers: dict[str, GeometryProvider] = {
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry
        }
        geom_data = build_project_geometry(doc, providers)
        primitives, owners = _collect_primitives(geom_data.lofts)
        scene_objects = {
            object_id: SceneObject(
                object_id=object_id, component_id=owners[object_id], primitives=prims
            )
            for object_id, prims in primitives.items()
        }

        ring = build_section_ring_vertices(scene_objects, "main-wing", 0, 0)
        self.assertGreater(len(ring), 0)
        self.assertEqual(build_section_ring_vertices(scene_objects, "main-wing", 0, 99), [])

    def test_geometry_screenshot_transparent_background(self) -> None:
        """Verify screenshot transparent background action and capture parameter."""
        from setuav_studio.ui.viewport import StudioViewport

        api = studio_api_with_ui()
        viewport = StudioViewport(api=api)
        self.addCleanup(get_qapp().processEvents)
        self.addCleanup(viewport.deleteLater)

        renderer = viewport.viewer
        assert renderer is not None

        with mock.patch.object(renderer, "capture_screenshot") as mock_capture:
            mock_capture.return_value = None

            # 1. Capture with transparent bg False
            viewport.capture_screenshot(1920, 1080, transparent_background=False)
            mock_capture.assert_called_with(1920, 1080, transparent_background=False)

            # 2. Capture with transparent bg True
            viewport.capture_screenshot(1920, 1080, transparent_background=True)
            mock_capture.assert_called_with(1920, 1080, transparent_background=True)

    def test_provider_uniform_signature_and_bilateral_mirror_controls(self) -> None:
        from pathlib import Path

        from setuav_studio.project import ProjectDocument

        wing = {
            "kind": "component",
            "id": "wing-src",
            "type": "org.setuav.core:lifting-surface",
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 20.0, "y": 500.0, "z": 0.0},
                            "chord": 150.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        source_aileron = {
            "kind": "component",
            "id": "src-aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "wing-src",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "dimension",
                    "span_start": 200.0,
                    "span_end": 450.0,
                    "chord": 40.0,
                    "deflection": 15.0,
                }
            },
        }
        doc = ProjectDocument(
            Path("/tmp/scene-bilateral.suav"),
            {"components": [wing, source_aileron]},
        )
        seen_calls: list[tuple[str, list[dict]]] = []

        def tracking_wing_provider(
            component: dict, controls: list[dict] | None
        ) -> tuple[LoftGeometry, ...]:
            seen_calls.append((str(component.get("id")), controls or []))
            return build_lifting_surface_geometry(component, controls)

        scene_geom = build_project_geometry(
            doc, {"org.setuav.core:lifting-surface": tracking_wing_provider}
        )
        self.assertEqual(len(seen_calls), 2)
        self.assertTrue(all(len(ctrls) == 1 for _, ctrls in seen_calls))
        mirrored_aileron_loft = next(
            (
                loft
                for loft in scene_geom.lofts
                if loft.component_id == "wing-src:mirror:src-aileron"
            ),
            None,
        )
        self.assertIsNotNone(mirrored_aileron_loft)


def _fuselage_project(profile: dict[str, Any]) -> SimpleNamespace:
    sections = [
        {"position": {"x": x, "y": 0.0, "z": 0.0}, "profile": dict(profile)} for x in (0.0, 300.0)
    ]
    return SimpleNamespace(
        data={
            "components": [
                {
                    "id": "body",
                    "type": "org.setuav.core:fuselage",
                    "parameters": {"geometry": {"segments": [{"sections": sections}]}},
                }
            ]
        }
    )


class AirframeSceneObjectsTests(unittest.TestCase):
    def _objects(self, project: Any) -> list[Any]:
        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from plugins.geometry.engine.scene_objects import airframe_scene_objects

        return airframe_scene_objects(
            project, {"org.setuav.core:fuselage": build_fuselage_geometry}
        )

    def test_valid_geometry_is_drawn(self) -> None:
        objects = self._objects(_fuselage_project({"type": "circle", "diameter": 80.0}))
        self.assertEqual([obj.object_id for obj in objects], ["body"])
        self.assertEqual(objects[0].layer, "geometry")

    def test_a_tip_cap_is_clicked_as_its_own_component(self) -> None:
        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from plugins.geometry.engine.scene_objects import airframe_scene_objects

        objects = airframe_scene_objects(
            open_project(TEST_PROJECT_PATH),
            {
                "org.setuav.core:fuselage": build_fuselage_geometry,
                "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
            },
        )
        # The fixture's winglet, starboard and mirrored port, picks and colors as itself.
        winglets = [obj for obj in objects if obj.object_id.endswith(":main-wing-winglet")]
        self.assertEqual(len(winglets), 2)
        self.assertEqual({obj.component_id for obj in winglets}, {"main-wing-winglet"})

    def test_invalid_geometry_raises_for_studio_to_report(self) -> None:
        with self.assertRaisesRegex(ValueError, "hexagon"):
            self._objects(_fuselage_project({"type": "hexagon"}))


class NumberFieldTests(unittest.TestCase):
    def test_missing_key_uses_caller_default(self) -> None:
        from plugins.geometry.engine.transforms import number_field

        self.assertEqual(number_field({}, "x", 0.0), 0.0)
        self.assertEqual(number_field({"x": 3}, "x", 0.0), 3.0)

    def test_missing_key_without_default_raises(self) -> None:
        from plugins.geometry.engine.transforms import number_field

        with self.assertRaises(ValueError):
            number_field({}, "chord")

    def test_non_numeric_value_raises(self) -> None:
        from plugins.geometry.engine.transforms import number_field, transform_matrix

        for value in ("12", None, True, [1.0]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                number_field({"x": value}, "x", 0.0)
        with self.assertRaises(ValueError):
            transform_matrix({"position": {"x": "left"}})


if __name__ == "__main__":
    unittest.main()


def test_an_edit_builds_only_the_shapes_it_changes() -> None:
    providers: dict[str, GeometryProvider] = {
        "org.setuav.core:fuselage": build_fuselage_geometry,
        "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
    }
    project = open_project(TEST_PROJECT_PATH)
    components = project.data["components"]
    fuselage = next(c for c in components if c["type"] == "org.setuav.core:fuselage")
    wing = next(c for c in components if c["type"] == "org.setuav.core:lifting-surface")

    def lofts() -> dict[str, LoftGeometry]:
        return {
            loft.component_id: loft for loft in build_project_geometry(project, providers).lofts
        }

    before = lofts()
    fuselage["mass"] = 987.0
    wing["name"] = "Renamed"
    renamed = lofts()
    assert renamed.keys() == before.keys()
    assert all(renamed[key] is loft for key, loft in before.items())

    wing["parameters"]["geometry"]["profiles"][-1]["chord"] *= 0.9
    changed = lofts()
    assert changed[fuselage["id"]] is before[fuselage["id"]]
    assert changed[wing["id"]] != before[wing["id"]]


def test_mirrored_controls_follow_their_symmetry_mode() -> None:
    from plugins.geometry.engine.scene import _mirrored_controls

    controls = [
        {"id": "a", "type": "aileron", "deflection": 5.0},
        {"id": "f", "type": "flap", "deflection": 5.0},
        {"id": "s", "type": "aileron", "deflection": 5.0, "symmetry_mode": "symmetric"},
        {"id": "x", "type": "flap", "deflection": 5.0, "symmetry_mode": "antisymmetric"},
        {"id": "n", "type": "flap", "deflection": 5.0, "symmetry_mode": "none"},
    ]
    mirrored = {control["id"]: control["deflection"] for control in _mirrored_controls(controls)}
    assert mirrored == {"a": -5.0, "f": 5.0, "s": 5.0, "x": -5.0}


def test_mirrored_control_surface_envelope_reflects_across_outermost_bilateral_ancestor() -> None:
    from pathlib import Path

    from plugins.geometry.engine.boom_geometry import build_boom_geometry
    from plugins.geometry.engine.envelope import sync_component_envelope
    from plugins.geometry.engine.lifting_surface_geometry import build_lifting_surface_geometry
    from plugins.geometry.engine.lifting_surface_layout import build_profiles
    from plugins.geometry.engine.scene import build_project_geometry
    from setuav_studio.project import ProjectDocument

    root = {"chord": 150.0, "airfoil": "0012"}
    sections = [
        {
            "span": 200.0,
            "sweep": 0.0,
            "dihedral": 0.0,
            "twist": 0.0,
            "tip": {"chord": 100.0, "airfoil": "0012"},
        }
    ]
    boom = {
        "id": "boom",
        "type": "org.setuav.core:boom",
        "transform": {
            "position": {"x": 0.0, "y": 300.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        },
        "mirror": "XZ",
        "parameters": {
            "geometry": {
                "construction": "tube",
                "length": 500.0,
                "diameter": 12.0,
                "symmetry": "bilateral",
            }
        },
    }
    fin = {
        "id": "fin",
        "type": "org.setuav.core:lifting-surface",
        "attach_to": "boom",
        "transform": {
            "position": {"x": 400.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 90.0, "pitch": 0.0, "yaw": 0.0},
        },
        "mirror": "XZ",
        "parameters": {
            "geometry": {
                "sweep_location": 0.25,
                "twist_location": 0.25,
                "section_align": "xz",
                "root": root,
                "sections": sections,
                "profiles": build_profiles(root, sections, 0.25, "xz"),
            }
        },
    }
    rudder = {
        "id": "rudder",
        "type": "org.setuav.core:control-surface",
        "attach_to": "fin",
        "transform": {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        },
        "parameters": {
            "geometry": {
                "type": "rudder",
                "sizing_mode": "ratio",
                "eta_start": 0.1,
                "eta_end": 0.9,
                "chord_fraction": 0.3,
                "hinge_mode": "constant_ratio",
                "deflection": 0.0,
                "symmetry_mode": "symmetric",
            }
        },
    }
    sync_component_envelope(fin)
    sync_component_envelope(rudder, fin)
    proj = ProjectDocument(Path("t.suav"), {"components": [boom, fin, rudder]})
    geom = build_project_geometry(
        proj,
        {
            "org.setuav.core:boom": build_boom_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        },
    )
    rudder_env = next(e for e in geom.envelopes if e.component_id == "rudder")
    ys = [p[1] for seg in rudder_env.lines for p in seg]
    assert min(ys) < -290.0
    assert max(ys) > 290.0
