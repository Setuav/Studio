"""A component's name is set through the API: never empty, never another's."""

from __future__ import annotations

from pathlib import Path

import pytest

from setuav_studio.api import NameTakenError, StudioAPI
from setuav_studio.project import ProjectDocument


def _api() -> StudioAPI:
    api = StudioAPI()
    components = [{"id": "wing", "name": "Wing"}, {"id": "tail", "name": "Tail"}]
    api._host.set_project(ProjectDocument(Path("plane.json"), "json", {"components": components}))
    return api


def _name(api: StudioAPI, component_id: str) -> str:
    project = api.project
    assert project is not None
    component = project.get_component(component_id)
    assert component is not None
    return component["name"]


def test_a_component_is_renamed_once_with_undo() -> None:
    api = _api()

    api.rename_component("wing", "  Main wing ")
    assert _name(api, "wing") == "Main wing"
    api.undo()
    assert _name(api, "wing") == "Wing"


def test_a_component_is_never_renamed_empty_or_to_another_s_name() -> None:
    api = _api()

    with pytest.raises(ValueError, match="cannot be empty"):
        api.rename_component("wing", "  ")
    with pytest.raises(NameTakenError, match="Tail"):
        api.rename_component("wing", "Tail")
    with pytest.raises(KeyError):
        api.rename_component("fin", "Fin")
    assert _name(api, "wing") == "Wing"
