"""The rows and cells of a table field are edited through the API."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import (
    ComponentTypeContribution,
    ParameterField,
    RecordTypeContribution,
    StudioAPI,
    TableParameterField,
)
from setuav_studio.model.constraint import CONSTRAINT_TYPE
from setuav_studio.model.expression import get_expression
from setuav_studio.project import ProjectDocument
from tests._common import model_of


def _next_station(rows: Sequence[Mapping[str, Any]], index: int) -> dict[str, Any]:
    return {"x": float(index * 10), "chord": 50.0}


_STATIONS = TableParameterField(
    key="stations",
    label="Stations",
    path="geometry.stations",
    columns=(
        ParameterField(key="x", label="X", default=0.0),
        ParameterField(key="chord", label="Chord", default=100.0, min_value=1.0),
    ),
    min_rows=1,
    max_rows=3,
)


def _studio(table: TableParameterField = _STATIONS) -> tuple[StudioAPI, dict[str, Any]]:
    body: dict[str, Any] = {
        "id": "body",
        "name": "Body",
        "type": "org.test:body",
        "parameters": {"geometry": {"stations": [{"x": 0.0, "chord": 80.0}]}},
    }
    api = StudioAPI()
    api.register_component_type(
        ComponentTypeContribution("org.test:body", "Body", model=model_of(lambda _c: (table,)))
    )
    api._host.set_project(ProjectDocument(Path("rows.suav"), {"components": [body]}))
    return api, body


def _stations(body: dict[str, Any]) -> list[dict[str, Any]]:
    return body["parameters"]["geometry"]["stations"]


def test_a_row_is_added_of_the_columns_defaults_at_the_end_or_a_place() -> None:
    api, body = _studio()

    assert api.add_row(body, "stations") == 1
    assert api.add_row(body, "stations", 0) == 0

    assert _stations(body) == [
        {"x": 0.0, "chord": 100.0},
        {"x": 0.0, "chord": 80.0},
        {"x": 0.0, "chord": 100.0},
    ]
    api.undo()
    assert len(_stations(body)) == 2, "each row is one undo step"


def test_a_table_makes_its_new_rows_itself() -> None:
    api, body = _studio(
        TableParameterField(
            key="stations",
            label="Stations",
            path="geometry.stations",
            columns=_STATIONS.columns,
            new_row=_next_station,
        )
    )

    api.add_row(body, "stations")

    assert _stations(body)[1] == {"x": 10.0, "chord": 50.0}


def test_a_copied_row_keeps_its_formulas_and_follows_the_original() -> None:
    api, body = _studio()
    api.set_field(body, "stations", [{"x": 0.0, "chord": 80.0, "_expressions": {"chord": "=40*2"}}])

    assert api.duplicate_row(body, "stations", 0) == 1

    assert _stations(body)[1] == {"x": 0.0, "chord": 80.0, "_expressions": {"chord": "=40*2"}}


def test_a_row_moves_and_is_removed() -> None:
    api, body = _studio()
    api.add_row(body, "stations")

    api.move_row(body, "stations", 1, 0)
    assert [row["chord"] for row in _stations(body)] == [100.0, 80.0]

    api.remove_row(body, "stations", 0)
    assert _stations(body) == [{"x": 0.0, "chord": 80.0}]


def test_formulas_follow_the_rows_they_read() -> None:
    api, body = _studio()
    project = api.project
    assert project is not None
    project.data["parameters"] = {"first": "=body.stations[0].chord"}
    project.data["records"] = [
        {
            "id": "rule",
            "type": CONSTRAINT_TYPE,
            "parameters": {"expression": "body.stations[0].chord < limit"},
        }
    ]
    api.add_row(body, "stations")
    api.set_field(body, "stations[1].x", formula="body.stations[0].chord + body.stations[1].chord")
    before = deepcopy(project.data)

    def formulas() -> tuple[str, str, list[str | None]]:
        return (
            project.data["parameters"]["first"],
            project.data["records"][0]["parameters"]["expression"],
            [get_expression(row, "x") for row in _stations(body)],
        )

    api.add_row(body, "stations", 0)
    after = (
        "=body.stations[1].chord",
        "body.stations[1].chord < limit",
        [None, None, "=body.stations[1].chord + body.stations[2].chord"],
    )
    assert formulas() == after
    assert _stations(body)[2]["x"] == 180.0
    api.undo()
    assert project.data == before
    api.redo()
    assert formulas() == after

    api.move_row(body, "stations", 1, 0)
    assert formulas()[0] == "=body.stations[0].chord"
    api.remove_row(body, "stations", 1)
    assert formulas()[2] == [None, "=body.stations[0].chord + body.stations[1].chord"]
    api.duplicate_row(body, "stations", 0)
    assert formulas()[2] == [None, None, "=body.stations[0].chord + body.stations[2].chord"]
    api.remove_row(body, "stations", 2)
    api.set_parameter("last", formula="body.stations[1].chord")
    api.add_row(body, "stations")
    api.set_field(body, "stations[2].chord", 5.0)
    api.remove_row(body, "stations", 1)
    assert project.data["parameters"]["last"] == "=body.stations[deleted].chord"
    (problem,) = api.expression_diagnostics
    assert problem["path"] == "parameters.last"
    assert "body.stations[deleted] is a row that was deleted" in problem["message"]
    api.undo()
    assert project.data["parameters"]["last"] == "=body.stations[1].chord"
    assert not api.expression_diagnostics


def test_formulas_follow_the_rows_of_a_record_and_of_a_table_in_a_row() -> None:
    api, _body = _studio()
    inner = TableParameterField(key="holes", columns=(ParameterField(key="size", default=4.0),))
    api.register_record_type(
        RecordTypeContribution(
            id="org.test:lugs",
            name="Lugs",
            fields=(TableParameterField(key="lugs", columns=(inner,)),),
            targets=("org.test:body",),
        )
    )
    record = api.add_record("org.test:lugs", "body")
    for key in ("lugs", "lugs", "lugs[1].holes"):
        api.add_row(record, key)
    api.set_field(record, "lugs[1].holes[0].size", 6.0)
    api.set_parameter("hole", formula="body_lugs.lugs[1].holes[0].size")

    api.add_row(record, "lugs[1].holes", 0)
    api.add_row(record, "lugs[0].holes")
    api.move_row(record, "lugs", 1, 0)

    (hole,) = api.parameters()
    assert (hole["formula"], hole["value"]) == ("=body_lugs.lugs[0].holes[1].size", 6.0)


def test_the_row_limits_and_places_are_kept() -> None:
    api, body = _studio()

    with pytest.raises(ValueError, match="at least 1 rows"):
        api.remove_row(body, "stations", 0)
    with pytest.raises(ValueError, match="no row 2"):
        api.move_row(body, "stations", 0, 1)
    with pytest.raises(ValueError, match="no place 5"):
        api.add_row(body, "stations", 4)
    api.add_row(body, "stations")
    api.add_row(body, "stations")
    with pytest.raises(ValueError, match="at most 3 rows"):
        api.duplicate_row(body, "stations", 0)
    assert len(_stations(body)) == 3


def test_only_an_editable_table_takes_rows() -> None:
    api, body = _studio(TableParameterField(key="stations", label="Stations", readonly=True))

    with pytest.raises(ValueError, match="no table whose rows can be edited"):
        api.add_row(body, "stations")
    with pytest.raises(KeyError):
        api.add_row(body, "missing")


def test_a_records_table_takes_rows() -> None:
    api, _body = _studio()
    api.register_record_type(
        RecordTypeContribution(
            id="org.test:lugs",
            name="Lugs",
            fields=(
                TableParameterField(
                    key="lugs", label="Lugs", columns=(ParameterField(key="width", default=4.0),)
                ),
            ),
            targets=("org.test:body",),
        )
    )
    record = api.add_record("org.test:lugs", "body")

    api.add_row(record, "lugs")

    project = api.project
    assert project is not None
    live = project.get_record(record["id"])
    assert live is not None and live["parameters"]["lugs"] == [{"width": 4.0}]


def test_a_cell_is_checked_by_its_column_and_takes_a_formula() -> None:
    api, body = _studio()

    api.set_field(body, "stations[0].chord", 90.0)
    api.set_field(body, "stations[0].x", formula="body.stations[0].chord / 3")
    row = _stations(body)[0]
    assert (row["chord"], row["x"], row["_expressions"]) == (
        90.0,
        30.0,
        {"x": "=body.stations[0].chord / 3"},
    )
    with pytest.raises(ValueError, match="at least 1"):
        api.set_field(body, "stations[0].chord", 0.0)
    with pytest.raises(ValueError, match="no row 2"):
        api.set_field(body, "stations[1].chord", 5.0)
    with pytest.raises(KeyError, match="no column 'twist'"):
        api.set_field(body, "stations[0].twist", 5.0)
    api.undo()
    assert "_expressions" not in _stations(body)[0], "one step each"


def test_a_cell_formula_outside_its_limits_is_kept_and_reported() -> None:
    api, body = _studio()

    api.set_field(body, "stations[0].chord", formula="= -4")

    assert _stations(body)[0]["chord"] == -4.0
    (warning,) = api.expression_diagnostics
    assert (warning["path"], warning["severity"]) == (
        "parameters.geometry.stations[0].chord",
        "warning",
    )
    api.set_field(body, "stations[0].x", 5.0)
    assert _stations(body)[0]["chord"] == -4.0, "another edit keeps it"


def test_a_table_in_a_list_has_columns_by_row_and_a_column_may_apply_or_measure() -> None:
    def double(row: dict[str, Any], value: Any, _components: Any) -> None:
        row["half"] = value / 2.0

    def columns(row: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        if row.get("kind") == "wide":
            return (
                ParameterField(
                    key="width",
                    label="Width",
                    measure=lambda r, _c: r["half"] * 2.0,
                    apply=double,
                ),
            )
        return (ParameterField(key="x", label="X"),)

    table = TableParameterField(
        key="stations", label="Stations", path="geometry.parts.1.stations", row_columns=columns
    )
    api, body = _studio(table)
    body["parameters"]["geometry"] = {
        "parts": [{}, {"stations": [{"x": 1.0}, {"kind": "wide", "half": 5.0}]}]
    }

    def stations() -> list[dict[str, Any]]:
        return body["parameters"]["geometry"]["parts"][1]["stations"]

    assert api.get_field(body, "stations[1].width") == 10.0
    api.set_field(body, "stations[1].width", 30.0)
    assert stations()[1]["half"] == 15.0
    api.set_field(body, "stations[0].x", formula="= 2 + 3")
    assert stations()[0]["x"] == 5.0
    assert api.field_formula(body, "stations[0].x") == "= 2 + 3"
    with pytest.raises(KeyError, match="no column 'width'"):
        api.set_field(body, "stations[0].width", 1.0)
    api.undo()
    assert stations()[0]["x"] == 1.0


def test_a_table_in_a_row_of_another_is_named_by_the_row_and_its_column() -> None:
    sections = TableParameterField(
        key="sections",
        label="Sections",
        columns=(ParameterField(key="x", label="X", default=0.0),),
        min_rows=1,
    )
    segments = TableParameterField(
        key="segments", label="Segments", path="geometry.segments", columns=(sections,)
    )
    api, body = _studio(segments)
    body["parameters"]["geometry"] = {"segments": [{"sections": [{"x": 0.0}]}, {}]}

    def rows(segment: int) -> list[dict[str, Any]]:
        return body["parameters"]["geometry"]["segments"][segment]["sections"]

    assert api.add_row(body, "segments[0].sections") == 1
    api.set_field(body, "segments[0].sections[1].x", 5.0)
    assert rows(0) == [{"x": 0.0}, {"x": 5.0}]
    assert api.add_row(body, "segments[1].sections") == 0
    assert rows(1) == [{"x": 0.0}]
    with pytest.raises(ValueError, match="at least 1"):
        api.remove_row(body, "segments[1].sections", 0)
    with pytest.raises(KeyError, match="names no cell"):
        api.add_row(body, "segments[0]")
    api.undo()
    assert "sections" not in body["parameters"]["geometry"]["segments"][1]


def test_a_unique_column_names_each_row_once() -> None:
    table = TableParameterField(
        key="parts",
        label="Parts",
        path="geometry.parts",
        columns=(ParameterField(key="tag", label="Tag", field_type=str, unique=True),),
    )
    api, body = _studio(table)
    body["parameters"]["geometry"] = {"parts": [{"tag": "main"}]}

    api.duplicate_row(body, "parts", 0)
    api.duplicate_row(body, "parts", 0)

    parts = body["parameters"]["geometry"]["parts"]
    assert [p["tag"] for p in parts] == ["main", "main-copy-2", "main-copy"]
    with pytest.raises(ValueError, match="another row with the Tag 'main'"):
        api.set_field(body, "parts[1].tag", "main")
    with pytest.raises(ValueError, match="row 3: Tag cannot be empty"):
        api.set_field(body, "parts[2].tag", "")
    assert [p["tag"] for p in parts] == ["main", "main-copy-2", "main-copy"]


def test_rows_that_name_themselves_the_same_are_set_right_a_row_at_a_time() -> None:
    table = TableParameterField(
        key="parts",
        label="Parts",
        path="geometry.parts",
        columns=(ParameterField(key="tag", label="Tag", field_type=str, unique=True),),
    )
    api, body = _studio(table)
    body["parameters"]["geometry"] = {
        "parts": [{"tag": "a"}, {"tag": "a"}, {"tag": "b"}, {"tag": "b"}]
    }

    with pytest.raises(ValueError, match="rows 1 and 3 have the same Tag 'a'"):
        api.duplicate_row(body, "parts", 0)
    api.set_field(body, "parts[1].tag", "c")
    api.set_field(body, "parts[3].tag", "d")
    api.duplicate_row(body, "parts", 0)
