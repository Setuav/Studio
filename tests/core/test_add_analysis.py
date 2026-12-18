"""Adding an analysis with its solver's defaults for the project."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import pytest

from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.project import ProjectDocument
from setuav_studio.solver.base import AbstractSolver


class _Deflect(AbstractSolver):
    LABEL = "Deflect"
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(
            key="surface",
            label="Surface",
            field_type=str,
            default="",
            component_type="org.test:flap",
        ),
        ParameterField(key="angles", label="Angles", field_type=list, default=[1.0, 2.0]),
    ]

    def solve(self, *_args: Any, **_kwargs: Any) -> Any:
        raise NotImplementedError


def _api(components: list[dict[str, Any]]) -> StudioAPI:
    api = StudioAPI()
    api.register_solver("org.test.deflect", _Deflect)
    api._host.set_project(ProjectDocument(Path("plane.json"), "json", {"components": components}))
    return api


def test_an_analysis_names_the_first_component_its_fields_ask_for() -> None:
    api = _api(
        [{"id": "wing", "type": "org.test:wing"}, {"id": "left-flap", "type": "org.test:flap"}]
    )

    first = api.add_analysis("org.test.deflect")
    second = api.add_analysis("org.test.deflect", name="Flaps")
    third = api.add_analysis("org.test.deflect")

    assert first.parameters == {"surface": "left-flap", "angles": [1.0, 2.0]}
    assert [c.name for c in (first, second, third)] == ["Deflect", "Flaps", "Deflect 2"]
    assert first.parameters["angles"] is not _Deflect.PARAMETER_FIELDS[1].default
    project = api.project
    assert project is not None and project.solver_configs[first.config_id] == first


def test_without_such_a_component_the_default_stays() -> None:
    api = _api([])

    assert api.add_analysis("org.test.deflect").parameters["surface"] == ""
    assert _Deflect.default_parameters() == {"surface": "", "angles": [1.0, 2.0]}
    with pytest.raises(ValueError, match="Unknown solver"):
        api.add_analysis("org.test.nothing")
