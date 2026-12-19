"""Tests for the mirror rule: a component mirrors across a plane of the vehicle."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QComboBox

from setuav_studio.api import ComponentTypeContribution, StudioAPI
from setuav_studio.model.mirror import mirror_plane, plane_conflict, reflect_point
from setuav_studio.project import ProjectDocument
from setuav_studio.ui.editor import TransformEditor
from tests._common import get_qapp

_WING = "test:wing"
_FLAP = "test:flap"
_MASS = "test:mass"


def _components() -> list[dict[str, Any]]:
    return [
        {"id": "body", "name": "Body", "type": _MASS},
        {"id": "wing", "name": "Wing", "type": _WING, "attach_to": "body", "mirror": "XZ"},
        {"id": "flap", "name": "Flap", "type": _FLAP, "attach_to": "wing"},
        {"id": "tail", "name": "Tail", "type": _WING, "attach_to": "body"},
    ]


class MirrorRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.by_id = {str(c["id"]): c for c in _components()}

    def test_what_attaches_to_a_mirrored_component_mirrors_across_its_plane(self) -> None:
        self.assertEqual(mirror_plane(self.by_id["wing"], self.by_id), "XZ")
        self.assertEqual(mirror_plane(self.by_id["flap"], self.by_id), "XZ")
        self.assertIsNone(mirror_plane(self.by_id["tail"], self.by_id))
        self.assertIsNone(mirror_plane(self.by_id["body"], self.by_id))

    def test_a_mirror_that_is_no_plane_is_refused(self) -> None:
        self.by_id["tail"]["mirror"] = True
        with self.assertRaisesRegex(ValueError, "Tail mirrors across True"):
            mirror_plane(self.by_id["tail"], self.by_id)

    def test_a_chain_mirrors_across_one_plane(self) -> None:
        wing, body = self.by_id["wing"], self.by_id["body"]
        self.by_id["flap"]["mirror"] = "XZ"
        self.assertIsNone(plane_conflict(wing, "XZ", self.by_id))
        self.assertIsNone(plane_conflict(wing, None, self.by_id))
        self.assertRegex(str(plane_conflict(body, "XY", self.by_id)), "one plane")

    def test_a_point_reflects_across_its_plane(self) -> None:
        self.assertEqual(reflect_point((1.0, 2.0, 3.0), "XZ"), (1.0, -2.0, 3.0))
        self.assertEqual(reflect_point((1.0, 2.0, 3.0), "XY"), (1.0, 2.0, -3.0))
        self.assertEqual(reflect_point((1.0, 2.0, 3.0), "YZ"), (-1.0, 2.0, 3.0))


class MirrorFieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = StudioAPI()
        for type_id, mirrors in ((_WING, True), (_FLAP, False), (_MASS, False)):
            self.api.register_component_type(
                ComponentTypeContribution(id=type_id, name=type_id, mirrors=mirrors)
            )
        self.project = ProjectDocument(Path("mirror.json"), "json", {"components": _components()})
        self.api._host.set_project(self.project)

    def _get(self, component_id: str) -> dict[str, Any]:
        component = self.project.get_component(component_id)
        assert component is not None
        return component

    def test_a_type_that_mirrors_sets_its_plane_and_what_attaches_follows(self) -> None:
        wing, flap = self._get("wing"), self._get("flap")
        self.assertEqual(self.api.get_field(wing, "mirror"), "XZ")
        self.api.set_field(wing, "mirror", "XY")
        self.assertEqual(wing["mirror"], "XY")
        self.assertEqual(self.api.mirror_plane(flap), "XY")
        self.api.set_field(wing, "mirror", "")
        self.assertNotIn("mirror", wing)
        self.assertIsNone(self.api.mirror_plane(flap))
        self.api.undo()
        self.assertEqual(wing["mirror"], "XY")

    def test_an_inherited_plane_is_shown_read_only_and_cannot_be_set(self) -> None:
        (field,) = self.api.mirror_fields(self._get("flap"))
        self.assertTrue(field.readonly)
        self.assertEqual(field.tooltip, "Mirrors with Wing across XZ")
        self.assertEqual(self.api.get_field(self._get("flap"), "mirror"), "XZ")
        with self.assertRaisesRegex(ValueError, "Symmetry is not set directly"):
            self.api.set_field(self._get("flap"), "mirror", "XY")

    def test_a_type_that_does_not_mirror_has_no_symmetry_of_its_own(self) -> None:
        self.assertEqual(self.api.mirror_fields(self._get("body")), ())
        self.assertNotIn("mirror", [f.key for f in self.api.fields(self._get("body"))])

    def test_the_transform_tab_shows_and_sets_the_symmetry(self) -> None:
        tail = self._get("tail")
        editor = TransformEditor(self.api, tail)
        self.addCleanup(editor.deleteLater)
        table = editor.reference_table
        row = next(r for r in range(table.rowCount()) if editor._property_key(table, r) == "mirror")
        combo = table.cellWidget(row, 1)
        assert isinstance(combo, QComboBox)
        self.assertEqual(combo.currentData(), "")
        combo.setCurrentIndex(combo.findData("YZ"))
        self.assertEqual(tail["mirror"], "YZ")


if __name__ == "__main__":
    unittest.main()
