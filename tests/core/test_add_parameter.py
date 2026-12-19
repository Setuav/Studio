"""A new project parameter is named by the API, free in the formula scope."""

from __future__ import annotations

from pathlib import Path

from setuav_studio.api import StudioAPI
from setuav_studio.project import ProjectDocument


def test_a_new_parameter_takes_the_first_name_free_in_the_formula_scope() -> None:
    api = StudioAPI()
    data = {"parameters": {"param_1": 2.0}, "components": [{"id": "param_2", "name": "P"}]}
    api._host.set_project(ProjectDocument(Path("plane.json"), "json", data))

    assert api.add_parameter() == "param_3"
    assert api.add_parameter("const") == "const_1"
    assert data["parameters"] == {"param_1": 2.0, "param_3": 0.0, "const_1": 0.0}
    api.undo()
    assert "const_1" not in data["parameters"]
