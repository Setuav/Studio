"""The analysis operations: adding, setting and running analyses, and their results."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import pytest

from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.operations import OperationError, Session
from setuav_studio.project import ProjectDocument
from setuav_studio.solver import SolverResult, SolverStatus
from setuav_studio.solver.base import AbstractSolver
from setuav_studio.solver.results import SummaryItem, TableColumn, TableDefinition


class _Build(AbstractSolver):
    LABEL = "Build"
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(key="scale", label="Scale", default=1.0, min_value=0.0, exclusive_min=True),
    ]
    fail = False

    def run(self) -> SolverResult:
        if _Build.fail:
            raise RuntimeError("no engine")
        assert self.project is not None
        parts = (
            float(self.project.data["parameters"]["span"])
            / 100
            * float(self.config.parameters["scale"])
        )
        table = TableDefinition(
            id="parts",
            columns=[TableColumn(key="i"), TableColumn(key="length", unit="mm")],
            data={"i": [1, 2, 3], "length": [10.0, 20.0, 30.0]},
        )
        return SolverResult(
            solver_id="test.build",
            config=self.config,
            status=SolverStatus.COMPLETED,
            summary={"parts": SummaryItem(key="parts", value=parts, label="Parts")},
            tables={"parts": table},
        )


class _Split(AbstractSolver):
    LABEL = "Split"
    INPUTS: ClassVar[dict[str, str]] = {"parts": "test.build"}

    def run(self) -> SolverResult:
        parts = float(self.inputs["parts"].summary["parts"].value)
        return SolverResult(
            solver_id="test.split",
            config=self.config,
            status=SolverStatus.COMPLETED,
            summary={"pieces": SummaryItem(key="pieces", value=parts * 2)},
        )


@pytest.fixture
def session() -> Session:
    _Build.fail = False
    api = StudioAPI()
    api.register_solver("test.build", _Build)
    api.register_solver("test.split", _Split)
    data = {"components": [], "parameters": {"span": 1200.0}}
    api._host.set_project(ProjectDocument(Path("plane.json"), "json", data))
    return Session(api)


def test_an_analysis_chain_is_added_set_run_and_read(session: Session) -> None:
    assert [a["solver"] for a in session.run("types.list")["analyses"]] == [
        "test.build",
        "test.split",
    ]
    session.run("analysis.add", solver="test.build")
    split = session.run("analysis.add", solver="test.split", name="Pieces")
    assert (split["name"], split["inputs"], split["result"]) == ("Pieces", {}, "none")

    set_split = session.run("analysis.set", analysis="Pieces", inputs={"parts": "Build"})
    assert set_split["inputs"] == {"parts": "Build"}
    build = session.run("analysis.set", analysis="Build", values={"scale": 2})
    assert build["fields"][0]["value"] == 2.0

    ran = session.run("analysis.run", analysis="Pieces", timeout=30)
    assert [(s["analysis"], s["outcome"]) for s in ran["steps"]] == [
        ("Build", "completed"),
        ("Pieces", "completed"),
    ]
    assert ran["result"]["summary"]["pieces"]["value"] == 48.0
    assert {a["name"]: a["result"] for a in session.run("analysis.list")} == {
        "Build": "current",
        "Pieces": "current",
    }

    results = session.run("analysis.results", analysis="Build", table="parts", limit=2)
    assert results["state"] == "current"
    assert results["tables"][0]["rows"] == 3
    assert results["rows"] == [{"i": 1, "length": 10.0}, {"i": 2, "length": 20.0}]
    session.run("parameter.set", name="span", value=1500)
    assert session.run("analysis.results", analysis="Build")["state"] == "stale"


def test_an_analysis_that_fails_or_is_set_wrong_is_reported(session: Session) -> None:
    session.run("analysis.add", solver="test.build")
    session.run("analysis.add", solver="test.split")

    with pytest.raises(OperationError) as caught:
        session.run("analysis.results", analysis="Build")
    assert caught.value.code == "not_found"
    _Build.fail = True
    with pytest.raises(OperationError) as caught:
        session.run("analysis.run", analysis="Build", timeout=30)
    assert caught.value.code == "failed"
    assert caught.value.details["steps"] == [
        {"analysis": "Build", "outcome": "failed", "error": "no engine"}
    ]

    for inputs, code in [
        ({"analysis": "Build", "values": {"scale": 0}}, "invalid_value"),
        ({"analysis": "Build", "values": {"scael": 1}}, "not_found"),
        ({"analysis": "Build", "name": "Split"}, "conflict"),
        ({"analysis": "Split", "inputs": {"part": "Build"}}, "not_found"),
        ({"analysis": "Split", "inputs": {"parts": "Split"}}, "invalid_value"),
        ({"analysis": "Bild"}, "not_found"),
    ]:
        with pytest.raises(OperationError) as caught:
            session.run("analysis.set", **inputs)
        assert caught.value.code == code, inputs
    assert session.run("analysis.get", analysis="Split")["inputs"] == {}, "nothing was kept"
    with pytest.raises(OperationError) as caught:
        session.run("analysis.add", solver="test.nothing")
    assert caught.value.code == "invalid_value"
