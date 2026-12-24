"""The stubs editors complete scripts from."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from setuav_studio import Length, Project, analyses, components, records
from setuav_studio.script.typings import Typings
from setuav_studio.solver.results import (
    SolverResult,
    SummaryItem,
    TableColumn,
    TableDefinition,
)
from tests._common import TEST_PROJECT_PATH


@pytest.fixture
def project() -> Project:
    return Project.open(TEST_PROJECT_PATH)


def _names(stub: str, name: str) -> dict[str, str]:
    """What the class ``name`` of ``stub`` has, with the types of its attributes."""
    body = next(
        node.body
        for node in ast.parse(stub).body
        if isinstance(node, ast.ClassDef) and node.name == name
    )
    found = {node.name: "" for node in body if isinstance(node, ast.FunctionDef)}
    for node in body:
        if isinstance(node, ast.AnnAssign):
            found[ast.unparse(node.target)] = ast.unparse(node.annotation)
    return found


def test_the_stubs_have_every_type_with_its_fields(project: Project, tmp_path: Path) -> None:
    typings = Typings(project.session.api)
    files = typings.files(project=False)
    for name, kinds in (("components", components), ("records", records), ("analyses", analyses)):
        for kind in dir(kinds):
            names = _names(files[f"{name}.pyi"], kind)
            fields = {field.key.partition(".")[0] for field in getattr(kinds, kind).known_fields}
            assert fields <= names.keys(), kind
    assert _names(files["components.pyi"], "LiftingSurface")["span"] == "_Field[Length]"
    assert _names(files["analyses.pyi"], "LevelFlight").keys() >= {"run", "result", "alpha_step"}
    assert _names(files["__init__.pyi"], "Length").keys() >= {"mm", "m", "inch"}
    # A motor is searched for, with its values, and set to a propulsor.
    assert _names(files["components.pyi"], "Propulsor")["motor"] == "Entry"
    assert _names(files["catalog.pyi"], "_motors").keys() == {"search", "__iter__"}
    assert _names(files["catalog.pyi"], "_motors_entry")["mass"] == "Mass"
    # They are written once, and again only where they change.
    typings.write(files, tmp_path)
    times = {path: path.stat().st_mtime_ns for path in tmp_path.rglob("*.pyi")}
    typings.write(typings.files(project=True), tmp_path)
    changed = [path.name for path, time in times.items() if path.stat().st_mtime_ns != time]
    assert (len(times), changed) == (len(files), ["__init__.pyi"])


def test_the_stubs_have_the_projects_names_and_what_a_script_adds(project: Project) -> None:
    project.half_span = Length.mm(700)
    project.cruise = analyses.LevelFlight()
    config = next(iter(project.document.solver_configs.values()))
    table = TableDefinition(
        "Polar", columns=[TableColumn("speed", quantity_id="velocity")], data={"speed": [1]}
    )
    summary = {"stall_speed": SummaryItem("stall_speed", 9.0, quantity_id="velocity")}
    result = SolverResult("r", config, summary=summary, tables={"level-flight": table})
    project.document.add_solver_result(result)

    typings = Typings(project.session.api)
    text = "p = Project.active()\np.fin = LiftingSurface()\np.taper = Number(1)\nq.no = Number(1)\n"
    stub = typings.files(text, project=True)["__init__.pyi"]
    names = _names(stub, "Project")
    assert {
        key: names.get(key) for key in ("main_wing", "half_span", "cruise", "fin", "taper", "no")
    } == {
        "main_wing": "_Field[_components.LiftingSurface]",
        "half_span": "_Field[Length]",
        "cruise": "_Field[_cruise]",
        "fin": "_Field[_components.LiftingSurface]",
        "taper": "_Field[Number]",
        "no": None,
    }
    assert _names(stub, "_cruise_result") == {"tables": "_cruise_tables", "stall_speed": "Velocity"}
    assert _names(stub, "_cruise_level_flight")["speed"] == "_VelocityColumn"
    assert _names(stub, "_cruise_level_flight_row") == {"speed": "Velocity"}

    # A registered script is for any project.
    own = _names(typings.files(text, project=False)["__init__.pyi"], "Project")
    assert "main_wing" not in own and "fin" in own


def test_the_stubs_have_the_columns_of_the_tables_a_script_makes(project: Project) -> None:
    typings = Typings(project.session.api)
    text = (
        "one = Table(\n    'One',  # a=1\n    span=Column('Span', [f(x=1)]),\n    mass=[2],\n)\n"
        "Table('Two', cl=[1])\nTable('Again', cl=[2])\nTable('Empty')\nTable('Half', cd=[1], c"
    )
    assert typings.told_by(text)[1] == [("span", "mass"), ("cl",)]
    stub = typings.files(text, project=False)["__init__.pyi"]
    assert _names(stub, "_Table_0_row") == {"span": "_0_0", "mass": "_0_1"}
    assert [each for each in ast.parse(stub).body if getattr(each, "name", "") == "Table"][2:]
