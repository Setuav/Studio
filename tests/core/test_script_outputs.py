"""What a script makes with a plugin's operation is an output of its project."""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import pytest

from setuav_studio import Duration, Mass, Project
from setuav_studio.api import OperationContribution, ParameterField
from setuav_studio.operations import OperationError
from setuav_studio.script.commands import Command
from setuav_studio.script.outputs import Output
from setuav_studio.script.typings import Typings
from setuav_studio.solver import AbstractSolver, SolverResult
from setuav_studio.solver.results import SummaryItem
from tests._common import TEST_PROJECT_PATH


class _Parts(AbstractSolver):
    KIND = "output"
    LABEL = "Parts"

    def run(self) -> SolverResult:
        assert self.directory is not None
        (self.directory / "assembly.step").write_text("parts")
        return SolverResult(
            "test.parts",
            self.config,
            name="Parts",
            artifacts={"STEP": "assembly.step"},
            summary={"mass": SummaryItem("mass", 900.0, unit="g", quantity_id="mass")},
        )


class _Slice(AbstractSolver):
    KIND = "output"
    LABEL = "Sliced Print"
    INPUTS: ClassVar[dict[str, str]] = {"parts": "test.parts"}

    def run(self) -> SolverResult:
        assert self.directory is not None
        if (self.directory.parent / "no slicer").exists():
            raise ValueError("no slicer is installed")
        (self.directory / "gcode").mkdir()
        (self.directory / "gcode" / "wing.gcode").write_text("G1")
        return SolverResult(
            "test.slice",
            self.config,
            name="Sliced Print",
            artifacts={"G-code": "gcode"},
            summary={
                "mass": SummaryItem("mass", 1000.0, unit="g", quantity_id="mass"),
                "time": SummaryItem("time", 90.0, unit="min", quantity_id="duration"),
            },
        )


def _print(session: Any, inputs: dict[str, Any]) -> dict[str, Any]:
    output_id = session.run_output(["test.parts", "test.slice"], name=inputs["name"] or "Print")
    made = session.run("output.get", output=f"#{output_id}")
    return {**made, "warnings": ["the wing is thin"]}


PRINT = OperationContribution(
    "test.print",
    "Print",
    "Print it.",
    _print,
    inputs=(ParameterField(key="name", label="Name", field_type=str, optional=True),),
    mutates=True,
    undoable=False,
    makes_output=True,
)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    path = tmp_path / "plane.suav"
    path.write_bytes(TEST_PROJECT_PATH.read_bytes())
    project = Project.open(path)
    api = project.session.api
    api.register_solver("test.parts", _Parts)
    api.register_solver("test.slice", _Slice)
    api.register_operation(PRINT)
    return project


def test_an_output_is_made_read_saved_and_deleted(
    project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = project.document.path
    before = path.stat().st_size
    with pytest.warns(UserWarning, match="the wing is thin"):
        made = Command(PRINT)(project, name="First Print")
    assert capsys.readouterr().err == "Making Parts\nMaking Sliced Print\n"
    assert path.stat().st_size == before, "the file changes only when the script saves it"

    # The last step's values, and those only one before it has.
    assert isinstance(made, Output) and made == project.first_print
    assert (made.name, made.mass, made.time) == ("First Print", Mass.kg(1), Duration.h(1.5))
    assert "time = 90.0 min" in repr(made)
    assert {"mass", "time", "save_files"} <= set(dir(made))
    assert "first_print" in dir(project)

    made.save_files(tmp_path / "files")
    assert (tmp_path / "files" / "Parts" / "assembly.step").read_text() == "parts"
    assert (tmp_path / "files" / "Sliced Print" / "gcode" / "wing.gcode").read_text() == "G1"

    project.save()
    opened = Project.open(path)
    opened.first_print.save_files(tmp_path / "again")
    assert (tmp_path / "again" / "Parts" / "assembly.step").read_text() == "parts"

    del project.first_print
    with pytest.raises(AttributeError, match="first_print"):
        _ = project.first_print
    with pytest.raises(OperationError, match="No output"):
        _ = made.mass


def test_an_output_that_fails_says_why_and_keeps_the_steps_before(project: Project) -> None:
    (project.document.output_files.root / "no slicer").touch()
    with pytest.raises(OperationError, match="Sliced Print failed: no slicer is installed"):
        Command(PRINT)(project)
    assert [step["step"] for step in project.session.run("output.list")[0]["steps"]] == ["Parts"]


def test_the_stubs_have_the_projects_outputs(project: Project) -> None:
    with pytest.warns(UserWarning):
        Command(PRINT)(project, name="First Print")
    stubs = Typings(project.session.api).files(project=True)
    assert "    first_print: _Field[_first_print_result]" in stubs["__init__.pyi"]
    assert "class _first_print_result(Output):" in stubs["__init__.pyi"]
    assert "    time: Duration" in stubs["__init__.pyi"]
    operations = stubs["operations/__init__.pyi"]
    assert "def print(self, project: Project, *, name: Any = ...) -> Output:" in operations
    for stub in stubs.values():
        compile(stub, "stub", "exec")
