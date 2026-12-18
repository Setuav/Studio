"""The parameter operations: the project's named numbers and formulas."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from setuav_studio.api import StudioAPI
from setuav_studio.operations import OperationError, Session
from setuav_studio.project import ProjectDocument


def _session() -> Session:
    api = StudioAPI()
    api._host.set_project(
        ProjectDocument(
            Path("plane.json"),
            "json",
            {
                "parameters": {"span": {"value": 1200.0, "quantity": "length"}},
                "components": [
                    {"id": "wing-1", "name": "Main Wing", "type": "org.test:wing", "mass": 300.0}
                ],
            },
        )
    )
    return Session(api)


def test_parameters_are_set_by_value_or_formula_and_listed_resolved() -> None:
    session = _session()

    half = session.run("parameter.set", name="half", formula="span / 2", quantity="length")
    assert (half["value"], half["formula"], half["unit"], half["error"]) == (
        600.0,
        "=span / 2",
        "mm",
        None,
    )
    load = session.run("parameter.set", name="load", formula="=main_wing.mass * 2")
    assert (load["value"], load["formula"], load["quantity"]) == (
        600.0,
        "=main_wing.mass * 2",
        None,
    )
    project = session.project
    assert project is not None
    assert project.data["parameters"]["load"] == "=wing_1.mass * 2", "stored by id"

    span = session.run("parameter.set", name="span", value=1500)
    assert (span["value"], span["quantity"]) == (1500.0, "length"), "keeps its quantity"
    assert [p["name"] for p in session.run("parameter.list")] == ["span", "half", "load"]
    assert next(p for p in session.run("parameter.list") if p["name"] == "half")["value"] == 750.0

    assert session.run("parameter.remove", name="load") == {"removed": "load"}
    assert "load" not in project.data["parameters"]
    session.api.undo()
    assert "load" in project.data["parameters"]


@pytest.mark.parametrize(
    ("inputs", "code"),
    [
        ({"name": "k", "value": "5"}, "invalid_value"),
        ({"name": "k", "value": float("inf")}, "invalid_value"),
        ({"name": "k", "formula": "nothing + 1"}, "invalid_value"),
        ({"name": "span", "formula": "span * 2"}, "invalid_value"),
        ({"name": "two words", "value": 1}, "invalid_value"),
        ({"name": "k", "value": 1, "formula": "2"}, "invalid_value"),
        ({"name": "k"}, "invalid_value"),
        ({"name": "span", "quantity": "colour"}, "invalid_value"),
        ({"name": "missing", "quantity": "mass"}, "not_found"),
    ],
)
def test_a_parameter_that_would_not_resolve_is_refused(
    inputs: dict[str, object], code: str
) -> None:
    session = _session()
    project = session.project
    assert project is not None
    before = copy.deepcopy(project.data)

    with pytest.raises(OperationError) as caught:
        session.run("parameter.set", **inputs)
    assert caught.value.code == code
    assert project.data == before
    with pytest.raises(OperationError) as caught:
        session.run("parameter.remove", name="nothing")
    assert caught.value.code == "not_found"
