"""Scripts run on a project: from the terminal, and by Studio in a process of their own."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from textwrap import dedent

import pytest

from setuav_studio import Project
from setuav_studio.script.launch import Ended
from tests._common import TEST_PROJECT_PATH


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """The test project in a folder of its own."""
    path = tmp_path / "plane.suav"
    path.write_bytes(TEST_PROJECT_PATH.read_bytes())
    return Project.open(path)


def _run(
    project: Project, text: str, stop_at: str | None = None, name: str = "try.py"
) -> tuple[Ended | None, str]:
    """How the script ``text`` ended in Studio, and what it printed; stopped once it
    prints ``stop_at``."""
    api = project.session.api
    printed: list[str] = []
    ends: list[Ended | None] = []

    def output(said: str) -> None:
        printed.append(said)
        if stop_at is not None and stop_at in "".join(printed):
            api.stop_script()

    folder = project.document.path.parent
    api.run_script(f"project/{name}", dedent(text), folder, on_output=output, on_end=ends.append)
    assert api.running_script == f"project/{name}"
    deadline = time.monotonic() + 60
    while not ends:
        assert time.monotonic() < deadline
        api.tasks.wait_for_done(0.05)
    assert api.running_script is None
    return ends[0], "".join(printed)


def test_what_a_script_changes_is_one_step_of_the_project(project: Project) -> None:
    before = project.main_wing.span
    ended, printed = _run(
        project,
        """
        import warnings
        from setuav_studio import Length, Project, Table, save

        plane = Project.active()
        print(plane.document.name, "ğü")
        warnings.warn("careful")
        plane.half = Length.mm(700)
        plane.main_wing.span = 2 * plane.half
        table = Table("Spans", span=[plane.main_wing.span])
        table.to_csv("spans.csv")
        save(table)
        plane.save()
        print("end", end="")
        """,
    )
    assert ended is not None and (ended.failure, ended.saves) == (None, True)
    assert printed.startswith("plane ğü\n") and "careful" in printed and printed.endswith("end")
    assert project.main_wing.span == 1400
    kept = project.document.get_solver_result("script:project/try.py")
    assert kept is not None and list(kept.tables) == ["Spans"]
    folder = project.document.path.parent
    assert (folder / "spans.csv").is_file()
    # Studio saves the project, not the script.
    assert Project.open(folder / "plane.suav").main_wing.span == before

    project.session.api.undo()
    assert (project.main_wing.span, project.document.script_results) == (before, {})
    project.session.api.redo()
    # What it saved before goes as it runs again.
    ended, _ = _run(project, "print('nothing saved')")
    assert ended is not None and not project.document.script_results


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (
            "from setuav_studio import Length, Project\n"
            "plane = Project.active()\n"
            "plane.main_wing.span = Length.m(2)\n"
            "plane.main_wing.spam = 1\n",
            "line 4: AttributeError: main_wing has no field 'spam'",
        ),
        ("a = 1\nb = (\n", "line 2: SyntaxError: '(' was never closed"),
        ("import sys\nsys.exit('no wing')\n", "line 2: no wing"),
        ("import os\nos._exit(3)\n", "The script's process ended with code 3"),
    ],
)
def test_a_script_that_fails_changes_nothing_and_says_where(
    project: Project, text: str, said: str
) -> None:
    before = project.document.snapshot().data
    ended, _ = _run(project, text)
    assert ended is not None and str(ended.failure).startswith(said)
    assert project.document.data == before


def test_a_stopped_script_ends_with_what_it_started(project: Project) -> None:
    before = project.document.snapshot().data
    ended, printed = _run(
        project,
        """
        import time
        from setuav_studio import Length, Project

        Project.active().main_wing.span = Length.m(2)
        print("running")
        time.sleep(50)
        """,
        stop_at="running",
    )
    assert (ended, printed) == (None, "running\n")
    assert project.document.data == before

    # The processes of its ``run_all`` end when it does, which closes their input.
    code = (
        "from setuav_studio.script.execution import end_with_parent as e; e(); __import__('time')"
    )
    process = subprocess.Popen([sys.executable, "-c", f"{code}.sleep(50)"], stdin=subprocess.PIPE)
    process.communicate(timeout=20)
    assert process.returncode == 1


def test_the_files_a_script_makes_are_kept_with_the_project(project: Project) -> None:
    ended, _ = _run(
        project,
        """
        from setuav_studio import Project
        from setuav_studio.solver import AbstractSolver, SolverResult

        class Parts(AbstractSolver):
            KIND = "output"
            LABEL = "Parts"

            def run(self):
                (self.directory / "assembly.step").write_text("parts")
                return SolverResult("test.parts", self.config, artifacts={"STEP": "assembly.step"})

        session = Project.active().session
        session.api.register_solver("test.parts", Parts)
        session.api.run_output(["test.parts"])
        session.api.tasks.wait_for_done()
        """,
    )
    assert ended is not None and ended.failure is None
    (output_id,) = project.session.api.outputs()
    (result,) = project.session.api.output_results(output_id)
    path = project.document.path
    project.save()
    opened = Project.open(path)
    folder = opened.session.api.output_folder(result.id)
    assert (folder / "assembly.step").read_text() == "parts"


def test_a_script_is_run_from_the_terminal(project: Project) -> None:
    folder = project.document.path.parent
    script = folder / "wider.py"
    script.write_text(
        "from setuav_studio import Length, Project\n"
        "plane = Project.active()\n"
        "plane.main_wing.span = Length.m(2)\n"
        "plane.save()\n"
        "print(plane.main_wing.span)\n"
        "plane.fin.height = 1\n",
        encoding="utf-8",
    )
    command = [sys.executable, "-m", "setuav_studio", "script"]
    ran = subprocess.run(
        [*command, str(script), str(project.document.path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert (ran.returncode, ran.stdout) == (1, "2000.0 mm\n")
    assert ran.stderr.startswith("wider.py, line 6: AttributeError: The project has no 'fin'")
    assert Project.open(project.document.path).main_wing.span == 2000
