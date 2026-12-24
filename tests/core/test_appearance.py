"""Component colors: the model, the 3D surfaces, and the Transform tab."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from setuav_studio.api import StudioAPI
from setuav_studio.model.appearance import DEFAULT_COMPONENT_COLOR, component_color, hex_to_rgb
from setuav_studio.project import create_project
from setuav_studio.scene.primitives import BoxPrimitive, RingPrimitive
from setuav_studio.ui.viewport import FACE_COLORED, FACE_MONOCHROME
from setuav_studio.ui.viewport.primitives_mesh import build_primitive_solid_vertices
from tests._common import get_qapp, register_fixture_component_types, studio_api_with_ui
from tests.core.test_viewport import MockRenderer


class ComponentColorModelTests(unittest.TestCase):
    def test_default_and_own_component_colors(self) -> None:
        wing = {"id": "wing", "color": "#3366cc"}
        plain = {"id": "plain"}
        components = {"wing": wing, "plain": plain}

        self.assertEqual(component_color(plain, components), DEFAULT_COMPONENT_COLOR)
        self.assertEqual(component_color(wing, components), "#3366CC")
        with self.assertRaises(ValueError):
            component_color({"id": "bad", "color": "red"}, components)

    def test_a_subpart_without_a_color_takes_its_owners(self) -> None:
        cap = "org.setuav.core:tip-cap"
        components = {
            "wing": {"id": "wing", "color": "#3366CC"},
            "cap": {"id": "cap", "type": cap, "attach_to": "wing"},
            "red-cap": {"id": "red-cap", "type": cap, "attach_to": "wing", "color": "#FF0000"},
            "winglet": {"id": "winglet", "type": cap, "attach_to": "cap"},
            "motor": {"id": "motor", "type": "propulsor", "attach_to": "wing"},
        }

        def color(component_id: str) -> str:
            return component_color(components[component_id], components, {cap})

        self.assertEqual(color("cap"), "#3366CC")
        self.assertEqual(color("red-cap"), "#FF0000")
        self.assertEqual(color("winglet"), "#3366CC")
        # Only a subpart follows the component it attaches to.
        self.assertEqual(color("motor"), DEFAULT_COMPONENT_COLOR)


class SurfaceColorTests(unittest.TestCase):
    def test_component_color_paints_surfaces_unless_monochrome(self) -> None:
        box = BoxPrimitive(center=(0, 0, 0), size=(1, 1, 1), color=(1.0, 0.0, 0.0, 1.0))
        ring = RingPrimitive(center=(0, 0, 0), normal=(1, 0, 0), radius=1.0)
        body = (0.2, 0.4, 0.6)

        colored = build_primitive_solid_vertices([box, ring], FACE_COLORED, body_color=body)
        mono = build_primitive_solid_vertices([box], FACE_MONOCHROME, body_color=body)

        # Each vertex is position (3), normal (3), color (3).
        self.assertEqual(tuple(round(v, 6) for v in colored[6:9]), body)
        self.assertNotEqual(tuple(round(v, 6) for v in mono[6:9]), body)

    def test_viewport_gives_the_renderer_every_component_color(self) -> None:
        get_qapp()
        from setuav_studio.ui.viewport import StudioViewport

        api = studio_api_with_ui()
        with tempfile.TemporaryDirectory() as tmpdir:
            project = create_project(Path(tmpdir) / "plane.suav")
            project.data["components"] = [{"id": "wing"}, {"id": "fuse", "color": "#102030"}]
            api._host.set_project(project)
            renderer = MockRenderer()
            StudioViewport(api=api, renderer=renderer)

            self.assertEqual(
                renderer.component_colors,
                {"wing": hex_to_rgb(DEFAULT_COMPONENT_COLOR), "fuse": hex_to_rgb("#102030")},
            )
            api.set_component_color("wing", "#FF8800")
            self.assertEqual(renderer.component_colors["wing"], hex_to_rgb("#FF8800"))

    def test_viewport_paints_a_tip_cap_without_a_color_in_its_wings(self) -> None:
        get_qapp()
        from setuav_studio.ui.viewport import StudioViewport

        api = studio_api_with_ui()
        register_fixture_component_types(api)
        with tempfile.TemporaryDirectory() as tmpdir:
            project = create_project(Path(tmpdir) / "plane.suav")
            project.data["components"] = [
                {"id": "wing", "color": "#102030"},
                {"id": "cap", "type": "org.setuav.core:tip-cap", "attach_to": "wing"},
            ]
            api._host.set_project(project)
            renderer = MockRenderer()
            StudioViewport(api=api, renderer=renderer)

            self.assertEqual(renderer.component_colors["cap"], hex_to_rgb("#102030"))
            self.assertEqual(api.component_color("cap"), "#102030")


class TransformTabColorTests(unittest.TestCase):
    def test_appearance_shows_the_color_and_resets_it(self) -> None:
        get_qapp()
        from setuav_studio.ui.editor import TransformEditor

        api = StudioAPI()
        with tempfile.TemporaryDirectory() as tmpdir:
            project = create_project(Path(tmpdir) / "plane.suav")
            project.data["components"] = [{"id": "wing", "name": "Wing"}]
            api._host.set_project(project)
            wing = project.get_component("wing")
            assert wing is not None
            editor = TransformEditor(api, wing)
            self.addCleanup(editor.deleteLater)

            self.assertEqual(editor.color_button.text(), DEFAULT_COMPONENT_COLOR)
            self.assertFalse(editor.default_color_button.isEnabled())

            api.set_component_color("wing", "#00AA55")
            self.assertEqual(editor.color_button.text(), "#00AA55")
            self.assertTrue(editor.default_color_button.isEnabled())

            editor.default_color_button.click()
            self.assertNotIn("color", wing)
            self.assertEqual(editor.color_button.text(), DEFAULT_COMPONENT_COLOR)


if __name__ == "__main__":
    unittest.main()
