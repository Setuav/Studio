"""Scripts run on a project: from the terminal, and by Studio in a process of their own."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from textwrap import dedent
from typing import Any

import pytest

from setuav_studio import Project
from setuav_studio.api.errors import NameTakenError, ProjectLockedError
from setuav_studio.project.scripts import script_result
from setuav_studio.script.launch import Ended
from setuav_studio.script.registry import description_of, make_known
from setuav_studio.solver.results import TableDefinition
from tests._common import TEST_PROJECT_PATH

# A script that makes an output of one file.
_MAKE_PARTS = """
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
"""


@pytest.fixture
def project(tmp_path: Path) -> Project:
    """The test project in a folder of its own."""
    path = tmp_path / "plane.suav"
    path.write_bytes(TEST_PROJECT_PATH.read_bytes())
    return Project.open(path)


def _run(
    project: Project, text: str, stop_at: str | None = None, answers: Iterable[str] = ()
) -> tuple[Ended | None, str]:
    """How the script ``text`` ended in Studio, and what it printed; stopped once it
    prints ``stop_at``, and given the next of ``answers`` when it asks."""
    lines = iter(answers)
    api, script = project.session.api, "project/try.py"
    printed: list[str] = []
    ends: list[Ended | None] = []

    def output(said: str) -> None:
        printed.append(said)
        if stop_at is not None and stop_at in "".join(printed):
            api.stop_script()

    if script not in api.scripts():
        api.add_script("try")
    api.set_script_text(script, dedent(text))
    api.run_script(
        script,
        on_output=output,
        on_ask=lambda: api.answer_script(next(lines)),
        on_end=ends.append,
    )
    assert (api.running_script, api.can_edit_project) == (script, False)
    with pytest.raises(ProjectLockedError, match=r"not edited while try\.py runs"):
        api.add_parameter("const")
    deadline = time.monotonic() + 60
    while not ends:
        assert time.monotonic() < deadline
        api.tasks.wait_for_done(0.05)
    assert (api.running_script, api.can_edit_project) == (None, True)
    return ends[0], "".join(printed)


def _design(project: Project) -> dict[str, Any]:
    """The project's data without its scripts."""
    return {key: value for key, value in project.design().items() if key != "scripts"}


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
    assert (
        printed.startswith("plane ğü\n")
        and "Warning, line 7: careful\n" in printed
        and printed.endswith("end")
    )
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
    # What it saved is out of date once the design is another.
    problems = [problem.target for problem in project.session.api.plugin_problems()]
    assert "project/try.py" not in problems
    project.main_wing.span = 1500
    (problem,) = [p for p in project.session.api.plugin_problems() if p.source == "Script"]
    assert (problem.target, problem.title) == ("project/try.py", "try.py")
    # It goes as the script runs again.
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
    before = project.design()
    ended, _ = _run(project, text)
    assert ended is not None and str(ended.failure).startswith(said)
    assert _design(project) == before


def test_a_script_asks_the_user_with_input(project: Project) -> None:
    text = """
        import sys
        from setuav_studio import Length, Project

        span = Length.m(float(input("Span (m): ")))
        Project.active().main_wing.name = input("Name: ")
        Project.active().main_wing.span = span
        print(repr(sys.stdin.readline()), span)
        """
    ended, printed = _run(project, text, answers=["1.5", "Kanat ğü", ""])
    assert ended is not None and ended.failure is None
    assert printed == "Span (m): Name: '\\n' 1500.0 mm\n"
    assert (project.main_wing.span, project.main_wing.name) == (1500, "Kanat ğü")


def test_what_the_user_types_is_read_apart_from_the_standard_input(project: Project) -> None:
    # On Windows a library may hang as it loads while a read of the standard input waits.
    ended, printed = _run(project, "import os\nprint(os.read(0, 1), input())\n", answers=["a"])
    assert ended is not None and ended.failure is None
    assert printed == "b'' a\n"


def test_a_stopped_script_ends_with_what_it_started(project: Project) -> None:
    before = project.design()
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
    assert _design(project) == before

    # The processes of its ``run_all`` end when it does, which closes their input.
    code = (
        "from setuav_studio.script.execution import end_with_parent as e; e(); __import__('time')"
    )
    process = subprocess.Popen([sys.executable, "-c", f"{code}.sleep(50)"], stdin=subprocess.PIPE)
    process.communicate(timeout=20)
    assert process.returncode == 1


def test_the_files_a_script_makes_are_kept_with_the_project(project: Project) -> None:
    ended, _ = _run(project, _MAKE_PARTS)
    assert ended is not None and ended.failure is None
    (output_id,) = project.session.api.outputs()
    (result,) = project.session.api.output_results(output_id)
    path = project.document.path
    project.save()
    opened = Project.open(path)
    folder = opened.session.api.output_folder(result.id)
    assert (folder / "assembly.step").read_text() == "parts"


def test_the_first_output_a_script_makes_is_undone_without_the_others(project: Project) -> None:
    api = project.session.api
    assert "outputs" not in project.document.data
    others = {"by hand": {"name": "By Hand", "results": []}}
    ended, _ = _run(
        project,
        """
        from setuav_studio import Project

        data = Project.active().document.data
        data["outputs"]["a script's"] = {"name": "Script's", "results": []}
        """,
    )
    assert ended is not None and ended.failure is None
    project.document.data["outputs"].update(others)

    api.undo()

    assert api.outputs() == others


def test_an_output_a_script_deletes_comes_back_with_its_files(project: Project) -> None:
    _run(project, _MAKE_PARTS)
    api = project.session.api
    (output_id,) = api.outputs()
    (result,) = api.output_results(output_id)
    project.save()
    path = project.document.path

    opened = Project.open(path)
    api = opened.session.api
    _run(
        opened,
        """
        from setuav_studio import Project

        Project.active().document.data["outputs"].clear()
        """,
    )
    opened.save()
    api.undo()
    opened.save()

    assert list(api.outputs()) == [output_id]
    folder = Project.open(path).session.api.output_folder(result.id)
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


def test_scripts_are_kept_in_the_project(project: Project) -> None:
    api = project.session.api
    spans = api.add_script("spans", "print(1)\n")
    assert (spans, api.is_known_script(spans)) == ("project/spans.py", True)
    with pytest.raises(NameTakenError, match=r"a script Spans\.py already"):
        api.add_script("Spans.py")
    with pytest.raises(ValueError, match="is no name of a script"):
        api.add_script("../spans")
    assert api.free_script_name("spans.py") == "spans_2.py"
    project.document.data["script_results"] = {
        "script:project/spans.py": script_result(spans, {"T": TableDefinition("T")}, {}).to_dict()
    }
    assert api.can_undo is False

    # What it saved goes along with it.
    own = api.rename_script(spans, "wings")
    assert (own, api.scripts()) == ("project/wings.py", ["project/wings.py"])
    assert list(project.document.script_results) == ["script:project/wings.py"]
    api.set_script_text(own, "print(2)\n")
    project.save()

    opened = Project.open(project.document.path)
    again = opened.session.api
    assert (again.scripts(), again.script_text(own)) == ([own], "print(2)\n")
    # Written before the project was opened, and not run here: it may be another's.
    assert not again.is_known_script(own)
    make_known("print(2)\n")
    assert again.is_known_script(own)
    again.remove_script(own)
    assert (again.scripts(), opened.document.script_results) == ([], {})


def test_a_registered_script_stays_where_the_user_keeps_it(
    project: Project, tmp_path: Path
) -> None:
    api = project.session.api
    file = tmp_path / "balance.py"
    file.write_text('"""Where the battery goes.\n\nMore."""\n', encoding="utf-8")
    assert description_of(file) == "Where the battery goes."
    script = api.register_script(file)
    assert (script, api.register_script(file)) == ("registered/balance.py", script)
    assert (api.registered_scripts(), api.scripts()) == ([script], [])
    assert (api.script_file(script), api.is_known_script(script)) == (file, True)

    (tmp_path / "other").mkdir()
    another = tmp_path / "other" / "balance.py"
    another.write_text("", encoding="utf-8")
    with pytest.raises(NameTakenError, match=r"Another balance\.py is registered already"):
        api.register_script(another)
    with pytest.raises(ValueError, match="is no Python script"):
        api.register_script(project.document.path)

    # Of a registered one the project has only what it saved.
    saved = script_result(script, {"T": TableDefinition("T")}, {})
    project.document.add_solver_result(saved)
    api.remove_script(script)
    assert project.document.script_results == {} and api.has_script(script)
    file.unlink()
    assert (api.registered_scripts(), api.has_script(script)) == ([script], False)
    another.replace(file)
    api.unregister_script(script)
    assert (api.registered_scripts(), file.exists()) == ([], True)
