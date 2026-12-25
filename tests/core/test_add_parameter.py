"""A new project parameter is named by the API, free in the formula scope."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import StudioAPI
from setuav_studio.api.undo import apply_json_changes, changes_as_json
from setuav_studio.project import ProjectDocument


def test_a_new_parameter_takes_the_first_name_free_in_the_formula_scope() -> None:
    api = StudioAPI()
    data = {"parameters": {"param_1": 2.0}, "components": [{"id": "param_2", "name": "P"}]}
    api._host.set_project(ProjectDocument(Path("plane.suav"), data))

    assert api.add_parameter() == "param_3"
    assert api.add_parameter("const") == "const_1"
    assert data["parameters"] == {"param_1": 2.0, "param_3": 0.0, "const_1": 0.0}
    api.undo()
    assert "const_1" not in data["parameters"]


def _project(parameters: dict[str, Any]) -> tuple[StudioAPI, dict[str, Any]]:
    api = StudioAPI()
    components = [{"id": "wing-1", "name": "Main Wing", "mass": 300.0, "parameters": {}}]
    data = {"parameters": parameters, "components": components}
    api._host.set_project(ProjectDocument(Path("plane.suav"), data))
    return api, data


@pytest.mark.parametrize(
    "name", ["two words", "lambda", "a-b", "total_mass", "wing_1", "wing-1", "main_wing"]
)
def test_a_name_formulas_cannot_use_or_that_is_taken_is_refused(name: str) -> None:
    api, data = _project({"a_b": 1.0, "r": 2.0})
    before = deepcopy(data)

    with pytest.raises(ValueError, match=r"name formulas can use|already"):
        api.set_parameter(name, 3.0)
    with pytest.raises(ValueError, match=r"name formulas can use|already"):
        api.rename_parameter("r", name)
    assert data == before


def test_a_parameter_is_not_renamed_to_a_built_in_that_formulas_read() -> None:
    api, data = _project({"r": 2.0, "circumference": "=pi*r"})
    before = deepcopy(data)

    with pytest.raises(ValueError, match="'pi' already means something else in '=pi\\*r'"):
        api.rename_parameter("r", "pi")
    assert data == before
    api.rename_parameter("r", "e")
    assert data["parameters"]["circumference"] == "=pi*e", "no formula read it"


def test_a_parameter_can_take_the_name_formulas_miss() -> None:
    api, data = _project({"const_1": 2.0, "area": "=pi*r**2"})

    api.rename_parameter("const_1", "r")
    assert data["parameters"]["area"] == "=pi*r**2"
    assert next(p for p in api.parameters() if p["name"] == "area")["error"] is None


def test_a_project_that_has_a_taken_name_keeps_it() -> None:
    api, data = _project({"total_mass": 5.0, "a-b": 1.0, "a_b": 2.0})

    api.set_parameter("total_mass", 6.0)
    api.set_parameter("a-b", 3.0)
    api.rename_parameter("a-b", "c")
    assert data["parameters"] == {"total_mass": 6.0, "c": 3.0, "a_b": 2.0}


def test_constants_keep_their_order_when_renamed_and_when_undone() -> None:
    api, data = _project({"a": 1.0, "b": 2.0, "c": 3.0})

    api.remove_parameter("a")
    api.undo()
    assert list(data["parameters"]) == ["a", "b", "c"]
    api.redo()
    api.undo()
    api.rename_parameter("b", "z")
    assert list(data["parameters"]) == ["a", "z", "c"]
    api.undo()
    assert list(data["parameters"]) == ["a", "b", "c"]
    api.redo()
    assert list(data["parameters"]) == ["a", "z", "c"]


def test_a_scripts_changes_keep_the_order_of_the_constants() -> None:
    before: dict[str, Any] = {"parameters": {"a": 1.0, "b": 2.0, "c": 3.0}}
    after: dict[str, Any] = {"parameters": {"a": 1.0, "z": 2.0, "c": 3.0}}

    changes = json.loads(json.dumps(changes_as_json(before, after)))
    apply_json_changes(before, changes)

    assert before == after
    assert list(before["parameters"]) == ["a", "z", "c"]
