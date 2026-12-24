"""The record operations: listing, adding and removing records."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from setuav_studio.api import (
    ComponentTypeContribution,
    ParameterField,
    RecordTypeContribution,
    StudioAPI,
)
from setuav_studio.operations import OperationError, Session
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument


class _Tools:
    id = "org.test.tools"

    def activate(self, api: StudioAPI) -> None:
        api.register_record_type(
            RecordTypeContribution(
                "org.test.tools:hinge",
                "Hinge",
                fields=(
                    ParameterField(key="pin", label="Pin", unit="mm", default=2.0, min_value=0.5),
                    ParameterField(
                        key="style",
                        label="Style",
                        field_type=str,
                        options=("pin", "film"),
                        default="pin",
                    ),
                ),
                targets=("org.test:wing",),
                single=True,
            )
        )
        api.register_record_type(
            RecordTypeContribution(
                "org.test.tools:printer", "Printer", fields=(), project_wide=True
            )
        )


def _session() -> Session:
    api = StudioAPI()
    api.register_component_type(ComponentTypeContribution("org.test:wing", "Wing"))
    api.register_component_type(ComponentTypeContribution("org.test:body", "Body"))
    PluginManager(api).activate(_Tools())
    api._host.set_project(
        ProjectDocument(
            Path("plane.suav"),
            {
                "components": [
                    {"id": "main-wing", "name": "Main Wing", "type": "org.test:wing"},
                    {"id": "body", "name": "Body", "type": "org.test:body"},
                ]
            },
        )
    )
    return Session(api)


def test_records_are_added_with_checked_values_and_removed() -> None:
    session = _session()

    hinge = session.run(
        "record.add",
        type="org.test.tools:hinge",
        target="main_wing",
        values={"pin": 3, "style": "film"},
    )
    printer = session.run("record.add", type="org.test.tools:printer")
    assert (hinge["name"], hinge["target"], hinge["label"]) == (
        "main_wing_hinge",
        "main_wing",
        "Hinge",
    )
    assert session.run("field.get", field="main_wing_hinge.pin")["value"] == 3.0
    assert printer["target"] is None
    assert [r["name"] for r in session.run("record.list")] == ["main_wing_hinge", "printer"]
    assert [r["name"] for r in session.run("record.list", target="main_wing")] == [
        "main_wing_hinge"
    ]
    assert [r["name"] for r in session.run("record.list", type="org.test.tools:printer")] == [
        "printer"
    ]

    renamed = session.run("record.rename", record="main_wing_hinge", name="Root Hinge")
    assert (renamed["name"], renamed["label"]) == ("main_wing_hinge", "Root Hinge")
    with pytest.raises(OperationError, match=r"component\.update names it"):
        session.run("record.rename", record="main_wing", name="Wing")
    assert session.run("record.remove", record="main_wing_hinge") == {"removed": "main_wing_hinge"}
    assert [r["name"] for r in session.run("record.list")] == ["printer"]
    with pytest.raises(OperationError) as caught:
        session.run("record.remove", record="main_wing")
    assert caught.value.code == "invalid_value"


@pytest.mark.parametrize(
    "inputs",
    [
        {"type": "org.test.tools:hinge", "target": "main_wing", "values": {"pin": 0.1}},
        {"type": "org.test.tools:hinge", "target": "main_wing", "values": {"style": "glue"}},
        {"type": "org.test.tools:hinge", "target": "main_wing", "values": {"pins": 3}},
        {"type": "org.test.tools:hinge", "target": "body"},
        {"type": "org.test.tools:hinge"},
        {"type": "org.test.tools:printer", "target": "body"},
        {"type": "org.test.tools:nothing"},
    ],
)
def test_a_record_that_cannot_be_is_not_added(inputs: dict[str, object]) -> None:
    session = _session()
    project = session.project
    assert project is not None
    before = copy.deepcopy(project.data)

    with pytest.raises(OperationError) as caught:
        session.run("record.add", **inputs)
    assert caught.value.code == "invalid_value"
    assert project.data == before, "nothing is left behind"
