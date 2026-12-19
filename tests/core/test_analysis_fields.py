"""An analysis's fields, name and inputs are set through the API, as a component's."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import pytest

from setuav_studio.api import NameTakenError, ParameterField, StudioAPI
from setuav_studio.project import ProjectDocument
from setuav_studio.solver.base import AbstractSolver


class _Sweep(AbstractSolver):
    LABEL = "Sweep"
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(key="speed", label="Speed", default=20.0, min_value=1.0),
        ParameterField(key="steps", label="Steps", field_type=int, default=5, max_value=10),
    ]

    def run(self) -> Any:
        raise NotImplementedError


class _Range(AbstractSolver):
    LABEL = "Range"
    INPUTS: ClassVar[dict[str, str]] = {"sweep": "org.test.sweep"}

    def run(self) -> Any:
        raise NotImplementedError


def _api() -> StudioAPI:
    api = StudioAPI()
    api.register_solver("org.test.sweep", _Sweep)
    api.register_solver("org.test.range", _Range)
    api._host.set_project(ProjectDocument(Path("plane.json"), "json", {"components": []}))
    return api


def _stored(api: StudioAPI, config_id: str) -> dict[str, Any]:
    project = api.project
    assert project is not None
    return project.data["solver_configs"][config_id]


def test_an_analysis_field_is_checked_set_with_undo_and_takes_a_formula() -> None:
    api = _api()
    sweep = api.add_analysis("org.test.sweep")

    api.set_field(sweep, "speed", 25.0)
    assert api.get_field(sweep, "speed") == 25.0
    assert _stored(api, sweep.config_id)["parameters"]["speed"] == 25.0
    with pytest.raises(ValueError, match="at least 1"):
        api.set_field(sweep, "speed", 0.0)

    api.set_field(sweep, "speed", formula="= 10 * 3")
    assert (api.get_field(sweep, "speed"), api.field_formula(sweep, "speed")) == (30.0, "= 10 * 3")
    api.undo()
    api.undo()
    assert _stored(api, sweep.config_id)["parameters"]["speed"] == 20.0
    assert api.get_field(sweep, "speed") == 20.0, "a config read before names its analysis"
    assert api.field_formula(sweep, "speed") is None


def test_an_analysis_is_renamed_once_and_never_to_a_name_taken_or_empty() -> None:
    api = _api()
    sweep = api.add_analysis("org.test.sweep")
    api.add_analysis("org.test.range")

    api.rename_analysis(sweep.config_id, "  Cruise  ")
    assert _stored(api, sweep.config_id)["name"] == "Cruise"
    with pytest.raises(NameTakenError):
        api.rename_analysis(sweep.config_id, "Range")
    with pytest.raises(ValueError, match="cannot be empty"):
        api.rename_analysis(sweep.config_id, " ")
    with pytest.raises(KeyError):
        api.rename_analysis("missing", "X")


def test_an_analysis_takes_the_inputs_its_solver_declares() -> None:
    api = _api()
    sweep = api.add_analysis("org.test.sweep")
    other = api.add_analysis("org.test.range")
    flight = api.add_analysis("org.test.range")

    api.set_analysis_inputs(flight.config_id, {"sweep": sweep.config_id})
    assert _stored(api, flight.config_id)["inputs"] == {"sweep": sweep.config_id}
    with pytest.raises(KeyError, match="takes no input 'polar'; it takes sweep"):
        api.set_analysis_inputs(flight.config_id, {"polar": sweep.config_id})
    with pytest.raises(ValueError):
        api.set_analysis_inputs(flight.config_id, {"sweep": other.config_id})
    assert _stored(api, flight.config_id)["inputs"] == {"sweep": sweep.config_id}, "rolled back"


def test_an_analysis_formula_is_evaluated_again_as_its_field_takes_a_value() -> None:
    api = _api()
    project = api.project
    assert project is not None
    sweep = api.add_analysis("org.test.sweep")
    project.data["parameters"] = {"n": 3.0}
    api.set_field(sweep, "steps", formula="= n + 0.5")

    api.edit_project("More", lambda: project.data["parameters"].update(n=20.0))

    assert _stored(api, sweep.config_id)["parameters"]["steps"] == 20
    (warning,) = api.expression_diagnostics
    assert warning["path"] == f"solver_configs.{sweep.config_id}.parameters.steps"
    assert (warning["severity"], warning["message"]) == ("warning", "Steps is at most 10, not 20")
