"""Adding a component through its type's ``create``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import ComponentTypeContribution, StudioAPI
from setuav_studio.api.native import POINT_MASS_TYPE
from setuav_studio.project import ProjectDocument


def _api() -> tuple[StudioAPI, ProjectDocument]:
    api = StudioAPI()

    def new_flap(_project: Any, target: dict[str, Any] | None) -> dict[str, Any]:
        assert target is not None
        return {"mass": 5.0, "id": "ignored", "name": "ignored"}

    api.register_component_type(
        ComponentTypeContribution("org.test:wing", "Wing", create=lambda _p, _t: {"mass": 100.0})
    )
    api.register_component_type(
        ComponentTypeContribution(
            "org.test:flap",
            "Flap",
            subpart=True,
            attachable_targets=("org.test:wing",),
            create=new_flap,
        )
    )
    api.register_component_type(
        ComponentTypeContribution(
            "org.test:pod", "Pod", create=lambda _p, _t: {"attach_to": "gone"}
        )
    )
    api.register_component_type(ComponentTypeContribution("org.test:imported", "Imported"))
    project = ProjectDocument(Path("plane.json"), "json", {"components": []})
    api._host.set_project(project)
    return api, project


def test_a_component_is_made_by_its_type_and_named_by_studio() -> None:
    api, project = _api()

    first = api.add_component("org.test:wing")
    second = api.add_component("org.test:wing", name="Tail")
    third = api.add_component("org.test:wing")

    assert [(c["id"], c["name"]) for c in (first, second, third)] == [
        ("wing", "Wing"),
        ("tail", "Tail"),
        ("wing-2", "Wing 2"),
    ]
    assert (first["type"], first["kind"], first["mass"]) == ("org.test:wing", "component", 100.0)
    assert len(project.data["components"]) == 3
    api.undo()
    assert len(project.data["components"]) == 2, "one undo step"


def test_a_subpart_goes_on_its_owner_and_takes_its_id() -> None:
    api, _project = _api()
    api.add_component("org.test:wing", name="Main Wing")

    flap = api.add_component("org.test:flap", "main-wing")

    assert (flap["id"], flap["name"], flap["attach_to"]) == ("main-wing-flap", "Flap", "main-wing")
    with pytest.raises(ValueError, match="needs a component to be part of"):
        api.add_component("org.test:flap")
    api.add_component(POINT_MASS_TYPE)
    with pytest.raises(ValueError, match="Nothing attaches to a Point Mass"):
        api.add_component("org.test:wing", "point-mass")
    with pytest.raises(ValueError, match="Nothing attaches to a Flap, a part of another component"):
        api.add_component("org.test:flap", "main-wing-flap")
    with pytest.raises(KeyError):
        api.add_component("org.test:flap", "missing")


def test_a_type_without_create_or_a_bad_choice_is_refused() -> None:
    api, project = _api()

    with pytest.raises(ValueError, match="not added this way"):
        api.add_component("org.test:imported")
    with pytest.raises(ValueError, match="Unknown component type"):
        api.add_component("org.test:nothing")
    with pytest.raises(ValueError, match="missing component"):
        api.add_component("org.test:pod")
    assert project.data["components"] == []
