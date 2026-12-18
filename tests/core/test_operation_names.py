"""The names operations take, as formulas name things."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import (
    ComponentTypeContribution,
    ParameterField,
    RecordTypeContribution,
    StudioAPI,
)
from setuav_studio.model.component import Component
from setuav_studio.operations import OperationError, Session
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument


class _Wing(Component):
    COMPONENT_TYPE = "org.test:wing"
    span = ParameterField(label="Span", unit="mm", default=1000.0)


class _Tools:
    id = "org.test.tools"

    def activate(self, api: StudioAPI) -> None:
        api.register_record_type(
            RecordTypeContribution(
                "org.test.tools:hinge",
                "Hinge",
                fields=(
                    ParameterField(key="pin", label="Pin", default=2.0),
                    ParameterField(key="offset.x", label="Offset X", path="offset.x"),
                ),
            )
        )


def _session(*components: dict[str, Any]) -> Session:
    api = StudioAPI()
    api.register_component_type(ComponentTypeContribution("org.test:wing", "Wing", model=_Wing))
    PluginManager(api).activate(_Tools())
    api._host.set_project(
        ProjectDocument(Path("n.json"), "json", {"components": list(components), "parameters": {}})
    )
    return Session(api)


WING = {"id": "wing-1", "name": "Main Wing", "type": "org.test:wing", "parameters": {}}
TAIL = {"id": "tail", "name": "Tail", "type": "org.test:wing", "parameters": {}}


def test_components_and_records_are_named_as_formulas_name_them() -> None:
    session = _session(WING, TAIL)
    hinge = session.api.add_record("org.test.tools:hinge", "wing-1", id="wing-hinge")

    names = session.names
    assert names.item("main_wing").id == "wing-1"
    assert names.item("wing_1").id == "wing-1", "its id, hyphens as underscores"
    assert names.item("#wing-1").name == "main_wing"
    assert names.item("wing_hinge").data is not None and names.item("wing_hinge").id == hinge["id"]
    assert [item.name for item in names.items()] == ["main_wing", "tail", "wing_hinge"]


def test_a_field_is_named_after_its_item_nested_keys_included() -> None:
    session = _session(WING)
    session.api.add_record("org.test.tools:hinge", "wing-1", id="hinge")

    span = session.names.field("main_wing.span")
    assert (span.item.id, span.field.key, span.name) == ("wing-1", "span", "main_wing.span")
    assert session.names.field("hinge.offset.x").field.path == "offset.x"


@pytest.mark.parametrize(
    ("name", "code", "detail"),
    [
        ("main_wingg", "not_found", ("closest", ["main_wing"])),
        ("#wing-2", "not_found", ("closest", ["#wing-1"])),
        ("main_wing.spam", "not_found", ("closest", ["span"])),
        ("main_wing", "invalid_value", None),
        ("", "invalid_value", None),
    ],
)
def test_a_name_that_names_nothing_says_why(name: str, code: str, detail: Any) -> None:
    session = _session(WING)

    with pytest.raises(OperationError) as caught:
        if code == "invalid_value" and name:
            session.names.field(name)
        else:
            session.names.item(name) if "." not in name else session.names.field(name)
    assert caught.value.code == code
    if detail is not None:
        assert caught.value.details[detail[0]] == detail[1]


def test_without_a_project_there_are_no_names() -> None:
    with pytest.raises(OperationError) as caught:
        _ = Session(StudioAPI()).names
    assert caught.value.code == "no_project"


def test_a_name_two_things_share_in_a_file_asks_for_an_id() -> None:
    session = _session(TAIL)
    assert session.project is not None
    # Written by hand: Studio gives a record no id a component's name has.
    session.project.data["records"] = [
        {"id": "tail", "type": "org.test.tools:hinge", "parameters": {}}
    ]

    for name in ("tail", "#tail"):
        with pytest.raises(OperationError, match="share") as caught:
            session.names.item(name)
        assert caught.value.code == "conflict"


def test_an_analysis_is_named_as_shown_or_by_its_id() -> None:
    from setuav_studio.solver import SolverConfig

    session = _session(WING)
    cruise = SolverConfig(solver_id="org.test.aero", name="Cruise Analysis", config_id="c1")
    session.api.add_solver_config(cruise)

    assert session.names.analysis("Cruise Analysis").config_id == "c1"
    assert session.names.analysis("#c1").name == "Cruise Analysis"
    with pytest.raises(OperationError) as caught:
        session.names.analysis("Cruise Analysiss")
    assert (caught.value.code, caught.value.details["closest"]) == (
        "not_found",
        ["Cruise Analysis"],
    )
