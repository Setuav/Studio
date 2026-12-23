"""The field operations: reading and setting components' and records' fields."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from setuav_studio.api import (
    ComponentTypeContribution,
    ParameterField,
    RecordTypeContribution,
    StudioAPI,
    TableParameterField,
)
from setuav_studio.model.component import Component
from setuav_studio.operations import OperationError, Session
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument


class _Wing(Component):
    COMPONENT_TYPE = "org.test:wing"
    span = ParameterField(
        label="Span", unit="mm", default=1000.0, min_value=0.0, exclusive_min=True
    )
    airfoil = ParameterField(
        label="Airfoil", field_type=str, options=("naca", "clark"), default="naca"
    )
    stations = TableParameterField(
        label="Stations",
        columns=(
            ParameterField(key="chord", label="Chord", unit="mm", default=100.0, min_value=0.0),
        ),
        min_rows=1,
    )


class _Tools:
    id = "org.test.tools"

    def activate(self, api: StudioAPI) -> None:
        api.register_record_type(
            RecordTypeContribution(
                "org.test.tools:hinge",
                "Hinge",
                fields=(ParameterField(key="pin", label="Pin", unit="mm", default=2.0),),
                targets=("org.test:wing",),
            )
        )


def _session() -> Session:
    api = StudioAPI()
    api.register_component_type(ComponentTypeContribution("org.test:wing", "Wing", model=_Wing))
    PluginManager(api).activate(_Tools())
    project = ProjectDocument(
        Path("plane.suav"),
        {
            "components": [
                {
                    "id": "wing-1",
                    "name": "Main Wing",
                    "type": "org.test:wing",
                    "parameters": {"span": 800.0},
                },
                {"id": "tail", "name": "Tail", "type": "org.test:wing", "parameters": {}},
            ]
        },
    )
    api._host.set_project(project)
    api.add_record("org.test.tools:hinge", target="wing-1")
    return Session(api)


def test_fields_are_listed_with_their_values_and_formulas() -> None:
    session = _session()

    span, airfoil, stations, *placement = session.run("field.list", item="main_wing")
    assert [f["name"] for f in placement][:2] == ["main_wing.position_x", "main_wing.position_y"]
    assert placement[3]["unit"] == "°", "then its rotation"
    assert (span["name"], span["value"], span["unit"], span["formula"]) == (
        "main_wing.span",
        800.0,
        "mm",
        None,
    )
    assert (airfoil["value"], airfoil["options"]) == ("naca", ["naca", "clark"])
    assert stations["kind"] == "table"
    assert session.run("field.get", field="tail.span")["value"] == 1000.0
    record = session.api.records()[0]
    pin = session.run("field.get", field=f"{record['id'].replace('-', '_')}.pin")
    assert (pin["value"], pin["unit"]) == (2.0, "mm")


def test_a_field_takes_a_value_in_its_unit_or_a_formula() -> None:
    session = _session()

    assert session.run("field.set", field="main_wing.span", value=950)["value"] == 950.0
    tail = session.run("field.set", field="tail.span", formula="main_wing.span / 2")
    assert tail["formula"] == "=main_wing.span / 2"
    project = session.project
    assert project is not None
    stored = project.get_component("tail")
    assert stored is not None and "wing_1" in stored["parameters"]["_expressions"]["span"], (
        "stored by id"
    )
    rows = session.run("field.set", field="tail.stations", value=[{"chord": 120}, {"chord": 80.5}])[
        "value"
    ]
    assert rows == [{"chord": 120.0}, {"chord": 80.5}]
    chord = session.run("field.set", field="tail.stations[1].chord", formula="main_wing.span / 10")
    assert (chord["name"], chord["value"]) == ("tail.stations[1].chord", 95.0)
    listed = [f["name"] for f in session.run("field.list", item="tail")]
    assert listed[2:5] == ["tail.stations", "tail.stations[0].chord", "tail.stations[1].chord"]
    assert session.run("field.set", field="main_wing.span", value=900)["formula"] is None


@pytest.mark.parametrize(
    ("inputs", "code"),
    [
        ({"field": "main_wing.span", "value": "900 mm"}, "invalid_value"),
        ({"field": "main_wing.span", "value": 0}, "invalid_value"),
        ({"field": "main_wing.airfoil", "value": "eppler"}, "invalid_value"),
        ({"field": "main_wing.stations", "value": []}, "invalid_value"),
        ({"field": "main_wing.stations", "value": [{"chord": -1}]}, "invalid_value"),
        ({"field": "main_wing.span"}, "invalid_value"),
        ({"field": "main_wing.span", "value": 1, "formula": "2"}, "invalid_value"),
        ({"field": "main_wing.spam", "value": 1}, "not_found"),
        ({"field": "main_wing.stations[7].chord", "value": 1}, "not_found"),
    ],
)
def test_a_value_the_field_does_not_take_is_refused(inputs: dict[str, object], code: str) -> None:
    session = _session()
    project = session.project
    assert project is not None
    before = copy.deepcopy(project.data)

    with pytest.raises(OperationError) as caught:
        session.run("field.set", **inputs)
    assert caught.value.code == code
    assert project.data == before


def test_rows_are_added_and_removed() -> None:
    session = _session()
    session.run("field.set", field="tail.stations", value=[{"chord": 120}])
    assert session.run("row.add", table="tail.stations") == {"table": "tail.stations", "index": 1}
    session.run("field.set", field="tail.stations[1].chord", value=70)
    assert session.run("row.remove", table="tail.stations", index=0) == {
        "table": "tail.stations",
        "rows": 1,
    }
    assert session.run("field.get", field="tail.stations[0].chord")["value"] == 70
    for table, index, code in (
        ("tail.stations", 0, "invalid_value"),  # It keeps one.
        ("tail.stations", 4, "invalid_value"),
        ("tail.span", 0, "invalid_value"),
        ("tail.ribs", 0, "not_found"),
    ):
        with pytest.raises(OperationError) as caught:
            session.run("row.remove", table=table, index=index)
        assert caught.value.code == code
