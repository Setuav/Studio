"""A plugin's scene provider: Studio keeps its 3D Viewer layer in step with the project."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import SceneContribution, StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument
from setuav_studio.scene import BoxPrimitive, SceneObject
from tests._common import get_qapp, studio_api_with_ui
from tests.core.test_viewport import MockRenderer


def _boxes(project: ProjectDocument) -> list[SceneObject]:
    """A box per component of type org.test:box; a negative size is an error."""
    objects = []
    for component in project.data["components"]:
        if component.get("type") != "org.test:box":
            continue
        if component.get("size", 1) < 0:
            raise ValueError(f"{component['id']} has a negative size")
        objects.append(
            SceneObject(
                object_id=component["id"],
                component_id=component["id"],
                primitives=[BoxPrimitive(center=(0.0, 0.0, 0.0), size=(1.0, 1.0, 1.0))],
            )
        )
    return objects


class _Boxes:
    id = "org.test.boxes"

    def activate(self, api: StudioAPI) -> None:
        api.register_scene_provider(SceneContribution("org.test.boxes", "Boxes", _boxes))


def _studio() -> tuple[StudioAPI, Any, list[tuple[str, str]]]:
    from setuav_studio.ui.viewport import StudioViewport

    get_qapp()
    api = studio_api_with_ui()
    api._host.set_project(ProjectDocument(Path("boxes.suav"), {"components": []}))
    viewport = StudioViewport()
    viewport.attach_renderer(MockRenderer())
    api.ui._host.bind_viewport(viewport)
    statuses: list[tuple[str, str]] = []
    api._host.bind_status_handler(lambda text, level, _ms: statuses.append((level, text)))
    return api, viewport, statuses


def _add(api: StudioAPI, component: dict[str, Any]) -> None:
    project = api.project
    assert project is not None
    api.edit_project("Add", lambda: project.data["components"].append(component))


def test_the_layer_follows_the_project() -> None:
    api, viewport, _statuses = _studio()
    manager = PluginManager(api)
    manager.activate(_Boxes())
    assert viewport.has_layer("org.test.boxes")

    _add(api, {"id": "a", "type": "org.test:box"})
    _add(api, {"id": "b", "type": "org.test:box"})
    _add(api, {"id": "c", "type": "other"})
    assert viewport.object_ids(layer="org.test.boxes") == ["a", "b"]

    api.undo()
    api.undo()
    assert viewport.object_ids(layer="org.test.boxes") == ["a"]
    assert viewport.get_object("a").layer == "org.test.boxes", "put on the provider's layer"

    manager.deactivate("org.test.boxes")
    assert not viewport.has_layer("org.test.boxes")
    viewport.deleteLater()


def test_a_value_error_empties_the_layer_and_is_reported() -> None:
    api, viewport, statuses = _studio()
    PluginManager(api).activate(_Boxes())
    _add(api, {"id": "a", "type": "org.test:box"})

    _add(api, {"id": "bad", "type": "org.test:box", "size": -1})

    assert viewport.object_ids(layer="org.test.boxes") == []
    assert ("error", "Cannot draw Boxes: bad has a negative size") in statuses
    viewport.deleteLater()


def test_a_failing_provider_leaves_the_other_layers_up_to_date() -> None:
    api, viewport, _statuses = _studio()

    def failing(project: ProjectDocument) -> list[SceneObject]:
        if project.data["components"]:
            raise TypeError("provider bug")
        return []

    api.register_scene_provider(SceneContribution("org.test.failing", "Failing", failing))
    PluginManager(api).activate(_Boxes())
    with pytest.raises(TypeError, match="provider bug"):
        _add(api, {"id": "a", "type": "org.test:box"})

    assert viewport.object_ids(layer="org.test.boxes") == ["a"]
    viewport.deleteLater()


def test_without_a_user_interface_nothing_is_drawn() -> None:
    calls: list[object] = []

    def objects(project: ProjectDocument) -> list[SceneObject]:
        calls.append(project)
        return []

    api = StudioAPI()
    api._host.set_project(ProjectDocument(Path("p.suav"), {"components": []}))
    api.register_scene_provider(SceneContribution("org.test.layer", "Layer", objects))

    assert calls == []
    with pytest.raises(ValueError, match="already registered"):
        api.register_scene_provider(SceneContribution("org.test.layer", "Again", objects))


def test_a_layer_takes_only_its_own_objects() -> None:
    _api, viewport, _statuses = _studio()
    viewport.add_layer("mine")

    with pytest.raises(ValueError, match="not on layer 'mine'"):
        viewport.set_layer_objects("mine", [SceneObject(object_id="x", component_id=None)])
    viewport.deleteLater()


def test_set_layer_objects_rejects_object_id_owned_by_another_layer() -> None:
    """Ö3: another layer must not silently overwrite an existing object_id."""
    _api, viewport, _statuses = _studio()
    viewport.add_layer("a")
    viewport.add_layer("b")
    viewport.set_layer_objects("a", [SceneObject(object_id="w1", component_id="w1", layer="a")])

    with pytest.raises(ValueError, match="already on layer 'a'"):
        viewport.set_layer_objects("b", [SceneObject(object_id="w1", component_id="w1", layer="b")])
    assert viewport.object_ids(layer="a") == ["w1"]
    assert viewport.object_ids(layer="b") == []
    viewport.deleteLater()
