"""The tab of a script: its editor, its run and what follows changes elsewhere."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from setuav_studio.api import StudioAPI, StudioEvents
from setuav_studio.operations import Session
from setuav_studio.project import open_project
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.panels.properties import PropertiesPanel
from setuav_studio.ui.panels.scripts import ScriptPanel, ScriptViews
from setuav_studio.ui.panels.scripts.completion import ScriptCompletion
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.shell.view_area import ViewArea
from setuav_studio.ui.style import carbon
from setuav_studio.ui.widget.code_editor import CodeEditor
from tests._common import TEST_PROJECT_PATH, studio_api_with_ui


@pytest.fixture
def api(qapp: QApplication, tmp_path: Path) -> StudioAPI:
    path = tmp_path / "plane.suav"
    path.write_bytes(TEST_PROJECT_PATH.read_bytes())
    api = studio_api_with_ui()
    api._host.set_project(open_project(path))
    return api


@pytest.fixture
def saves() -> list[str]:
    return []


@pytest.fixture
def views(api: StudioAPI, saves: list[str], view_area: ViewArea) -> ScriptViews:
    return ScriptViews(api, view_area, lambda: saves.append("saved"))


def _until(api: StudioAPI, holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not holds():
        assert time.monotonic() < deadline
        QApplication.processEvents()
        api.tasks.wait_for_done(0.02)


def _open(api: StudioAPI, views: ScriptViews, script: str) -> ScriptPanel:
    api.set_selection({"kind": "script", "id": script, "name": "x"})
    return views._panels[script]


def test_a_script_is_typed_run_and_marked_where_it_fails(
    api: StudioAPI, views: ScriptViews, saves: list[str]
) -> None:
    script = api.add_script("spans", "from setuav_studio import Length, Project\n")
    panel = _open(api, views, script)
    assert views._area.view_keys() == ["script:project/spans.py"]
    panel.editor.moveCursor(QTextCursor.MoveOperation.End)
    panel.editor.insertPlainText(
        "plane = Project.active()\n"
        "print('hello')\n"
        "plane.main_wing.span = Length.m(2)\n"
        "plane.save()\n"
    )
    # What is typed is in the project at once, to be saved with it.
    assert api.script_text(script) == panel.editor.toPlainText()
    assert api.project is not None and api.project.modified

    panel.run()
    assert (panel.run_button.isEnabled(), panel.stop_button.isEnabled()) == (False, True)
    _until(api, lambda: api.running_script is None)
    assert panel.output.toPlainText() == "hello\n"
    assert panel.status.text().startswith("Finished in") and saves == ["saved"]
    assert (panel.run_button.isEnabled(), panel.stop_button.isEnabled()) == (True, False)
    assert api.undo_text == "Run spans.py"

    panel.editor.insertPlainText("plane.fin\n")
    panel.run()
    _until(api, lambda: api.running_script is None)
    assert panel.status.text() == "Failed at line 6"
    assert panel.output.toPlainText().startswith("hello\nline 6: AttributeError: The project has")
    assert panel.editor._failed_line == 6
    panel.editor.insertPlainText("#")
    assert panel.editor._failed_line is None


def test_the_output_is_there_once_a_script_is_run_and_folds(
    api: StudioAPI, views: ScriptViews
) -> None:
    panel = _open(api, views, api.add_script("hello", "print('hello')\n"))
    views._area.resize(600, 500)
    views._area.show()
    title, output = panel.output_title, panel.output
    assert not title.isVisible() and not output.isVisible()
    panel.run()
    _until(api, lambda: api.running_script is None)
    assert title.isVisible() and output.isVisible()
    panel._splitter.setSizes([200, 200])
    code = panel.editor.height()

    title.click()
    assert title.isVisible() and not output.isVisible()
    QApplication.processEvents()
    assert panel.editor.height() == code + output.height()
    title.click()
    QApplication.processEvents()
    assert output.isVisible() and panel.editor.height() == code
    # Folded, it opens again with the next run.
    title.click()
    panel.run()
    _until(api, lambda: api.running_script is None)
    assert (output.isVisible(), output.toPlainText()) == (True, "hello\n")


def test_what_a_script_asks_for_is_typed_under_its_output(
    api: StudioAPI, views: ScriptViews
) -> None:
    text = "print(float(input('Margin: ') or 8) + 1)\ninput('Go on? ')\n"
    panel = _open(api, views, api.add_script("ask", text))
    views._area.show()
    panel.run()
    assert not panel.answer.isVisible()
    _until(api, panel.answer.isVisible)
    assert (panel.output.toPlainText(), panel.status.text()) == (
        "Margin: ",
        "Waiting for your answer",
    )
    # It is folded with the output.
    panel.output_title.click()
    assert not panel.answer.isVisible()
    panel.output_title.click()
    QTest.keyClicks(panel.answer, "10")
    QTest.keyClick(panel.answer, Qt.Key.Key_Return)
    assert (panel.answer.isVisible(), panel.status.text()) == (False, "Running…")
    _until(api, panel.answer.isVisible)
    assert (panel.output.toPlainText(), panel.answer.text()) == ("Margin: 10\n11.0\nGo on? ", "")
    panel.stop_button.click()
    _until(api, lambda: api.running_script is None)
    assert (panel.answer.isVisible(), panel.status.text()) == (False, "Stopped")


def test_a_script_that_came_with_the_project_is_run_once_the_user_says_so(
    api: StudioAPI, views: ScriptViews, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert api.project is not None
    api.project.data["scripts"] = {"theirs.py": {"text": "import time\ntime.sleep(30)\n"}}
    answers = [MessageDialog.StandardButton.Cancel, MessageDialog.StandardButton.Yes]
    monkeypatch.setattr(MessageDialog, "question", lambda *_a, **_k: answers.pop(0))
    views.run("project/theirs.py")
    assert api.running_script is None
    views.run("project/theirs.py")
    assert api.running_script == "project/theirs.py"
    panel = views._panels["project/theirs.py"]
    panel.stop_button.click()
    _until(api, lambda: api.running_script is None)
    assert (panel.status.text(), answers) == ("Stopped", [])


def _registered(api: StudioAPI, file: Path, text: str) -> str:
    file.write_text(text, encoding="utf-8")
    return api.register_script(file)


def test_a_window_follows_the_file_of_a_registered_script(
    api: StudioAPI, views: ScriptViews, tmp_path: Path
) -> None:
    file = tmp_path / "mine.py"
    script = _registered(api, file, "a = 1\n")
    views.edit(script)
    panel, window = views._panels[script], views._windows[script]
    assert window.isVisible() and not window.isModal() and window.windowTitle() == "mine.py"
    assert views._area.view_keys() == [] and panel.window() is window
    panel.editor.insertPlainText("# mine\n")
    assert file.read_text(encoding="utf-8") == "a = 1\n"
    _until(api, lambda: file.read_text(encoding="utf-8") == "# mine\na = 1\n")

    # Another editor writes the file.
    file.write_text("a = 2\n", encoding="utf-8")
    _until(api, lambda: panel.editor.toPlainText() == "a = 2\n")
    panel.editor.undo()
    assert panel.editor.toPlainText() == "# mine\na = 1\n"
    # Closing the window keeps what was just typed.
    window.close()
    assert file.read_text(encoding="utf-8") == "# mine\na = 1\n" and views._windows == {}

    views.edit(script)
    api.unregister_script(script)
    assert (views._panels, views._windows, file.exists()) == ({}, {}, True)


def test_a_registered_script_is_written_without_a_project(
    qapp: QApplication, view_area: ViewArea, tmp_path: Path
) -> None:
    api = studio_api_with_ui()
    views = ScriptViews(api, view_area, lambda: None)
    script = _registered(api, tmp_path / "tool.py", "")
    views.edit(script)
    panel = views._panels[script]
    panel.editor.insertPlainText("print('hello')\n")
    panel.run()
    assert (panel.run_button.isEnabled(), panel.run_button.toolTip()) == (
        False,
        "No project is open",
    )
    # It stays open as projects come, and runs on the one that is open.
    api._host.set_project(open_project(TEST_PROJECT_PATH))
    panel.run_button.click()
    _until(api, lambda: api.running_script is None)
    assert (panel.output.toPlainText(), panel.editor.isHidden()) == ("hello\n", False)
    api._host.set_project(open_project(TEST_PROJECT_PATH))
    assert views._panels == {script: panel}


def test_a_registered_script_runs_as_a_tool(
    api: StudioAPI, views: ScriptViews, tmp_path: Path
) -> None:
    script = _registered(api, tmp_path / "tool.py", "print('hello')\n")
    views.run(script)
    _until(api, lambda: api.running_script is None)
    panel = views._panels[script]
    # What it prints, without its code; that is shown to edit it, or where it fails.
    assert (panel.output.toPlainText(), panel.editor.isHidden()) == ("hello\n", True)
    api.set_selection({"kind": "script", "id": script, "name": "tool.py"})
    assert panel.editor.isHidden() and views._area.view_keys() == []
    views.edit(script)
    assert views._panels[script] is panel and not panel.editor.isHidden()
    views._windows[script].close()
    (tmp_path / "tool.py").write_text("nothing\n", encoding="utf-8")
    views.run(script)
    _until(api, lambda: api.running_script is None)
    panel = views._panels[script]
    assert (panel.editor._failed_line, panel.editor.isHidden()) == (1, False)


def test_a_script_goes_on_when_its_tab_is_closed(
    api: StudioAPI, views: ScriptViews, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []
    monkeypatch.setattr(api, "show_status", lambda text, *_args: shown.append(text))
    text = "import time\nprint('started', flush=True)\ntime.sleep(30)\n"
    script = api.add_script("long", text)
    panel = _open(api, views, script)
    panel.run()
    views._area.close_view("script:project/long.py")
    _until(api, lambda: panel.output.toPlainText() == "started\n")
    assert api.running_script == script and _open(api, views, script) is panel
    views._area.close_view("script:project/long.py")
    api.stop_script()
    _until(api, lambda: api.running_script is None)
    assert (views._panels, shown) == ({}, ["long.py: Stopped"])


def _typed(text: str, *keys: Qt.Key, select_all: bool = False) -> str:
    editor = CodeEditor()
    editor.setPlainText(text)
    editor.moveCursor(QTextCursor.MoveOperation.End)
    if select_all:
        editor.selectAll()
    for key in keys:
        control = Qt.KeyboardModifier.ControlModifier
        QTest.keyClick(
            editor, key, control if key == Qt.Key.Key_Slash else Qt.KeyboardModifier.NoModifier
        )
    return editor.toPlainText()


def test_keys_keep_the_indentation(qapp: QApplication) -> None:
    enter, tab, back = Qt.Key.Key_Return, Qt.Key.Key_Tab, Qt.Key.Key_Backspace
    assert _typed("for a in b:", enter) == "for a in b:\n    "
    assert _typed("    a = 1", enter) == "    a = 1\n    "
    assert _typed("for a in b:", enter, enter, back) == "for a in b:\n    \n"
    assert _typed("ab", tab) == "ab  "
    lines = "a\n    b\n"
    assert _typed(lines, tab, select_all=True) == "    a\n        b\n"
    assert _typed(lines, Qt.Key.Key_Backtab, select_all=True) == "a\nb\n"
    slash = Qt.Key.Key_Slash
    assert _typed(lines, slash, select_all=True) == "# a\n#     b\n"
    assert _typed(lines, slash, slash, select_all=True) == lines


def test_the_editor_proposes_names_as_they_are_typed(qapp: QApplication) -> None:
    editor = CodeEditor()
    asked: list[tuple[str, int, int]] = []

    def ask(text: str, line: int, column: int, answer: Callable[[list[str]], None]) -> None:
        asked.append((text, line, column))
        answer(["main_wing", "main_wing_spar", "mass", "_private"])

    editor.complete_with(ask)
    editor.show()
    editor.activateWindow()
    editor.setFocus()
    QApplication.processEvents()

    def proposed() -> list[str]:
        model = editor._completer.completionModel()
        names = [model.index(row, 0).data() for row in range(model.rowCount())]
        return names if editor._proposals.isVisible() else []

    for start in ("# ", "'", "1"):
        editor.setPlainText(start)
        editor.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClicks(editor, "." if start == "1" else "t.")
    assert asked == []
    editor.setPlainText("")
    QTest.keyClicks(editor, "t.")
    assert asked[-1] == ("t.", 1, 2) and proposed() == ["main_wing", "main_wing_spar", "mass"]
    QTest.keyClicks(editor, "ma")
    assert len(asked) == 3 and proposed() == ["main_wing", "main_wing_spar", "mass"]
    QTest.keyClicks(editor, "i")
    assert len(asked) == 3 and proposed() == ["main_wing", "main_wing_spar"]
    QTest.keyClick(editor._proposals, Qt.Key.Key_Down)
    QTest.keyClick(editor._proposals, Qt.Key.Key_Return)
    assert (editor.toPlainText(), proposed()) == ("t.main_wing_spar", [])
    editor.deleteLater()


def test_a_script_is_completed_with_the_project(view_area: ViewArea) -> None:
    api = Session.headless().api
    api._host.set_project(open_project(TEST_PROJECT_PATH))
    completion = ScriptCompletion(api, view_area)
    constant = api.add_parameter("chosen")

    def names(code: str, script: str = "project/a.py") -> list[str]:
        text = f"from setuav_studio import Length, Project\nplane = Project.active()\n{code}"
        found: list[list[str]] = []
        lines = text.split("\n")
        completion.ask(script, text, len(lines), len(lines[-1]), found.append)
        _until(api, lambda: bool(found))
        return found[0]

    assert names("plane.main_w") == ["main_wing"] and names("plane.cho") == [constant]
    assert {"mm", "m"} <= set(names("plane.main_wing.span."))
    assert "mm" in names("plane.cg.x.")
    assert "span" in names("copied = plane.copy()\ncopied.main_wing.sp")
    assert "root_chord" in names("plane.main_wing.sections[0].")
    assert names("plane.main_wing.sections.app") == ["append"]
    assert "tip_chord" in names("plane.main_wing.sections.append().")
    catalog = "from setuav_studio.catalog import motors\n"
    assert names(f"{catalog}motors.se") == ["search"]
    assert names(f"{catalog}for motor in motors.search('x'):\n    motor.k") == ["kv"]
    assert "motor" in names("plane.sunnysky_x2814.mot")
    # What the script adds is known in the lines below, and a type by its fields.
    assert names("plane.new_one = Length.mm(3)\nplane.new_") == ["new_one"]
    assert names("from setuav_studio.records import Constraint\nConstraint.severity.war") == [
        "warning"
    ]
    # The tables it makes have their columns, and those the units of what is put in them.
    tables = (
        "from setuav_studio import Column, Table\n"
        "from setuav_studio.components import LiftingSurface\n"
        "wings = plane.find(LiftingSurface)\n"
        "table = Table('A', span=Column('Span', [wing.span for wing in wings]), area=[1.0])\n"
        "other = Table('B', chord=[Length.mm(1)])\n"
        "for row in table:\n    "
    )
    assert {"span", "area", "to_csv"} <= set(found := names(f"{tables}table."))
    assert "chord" not in found and names(f"{tables}row.ar") == ["area"]
    assert {"mm", "m"} <= set(names(f"{tables}row.span."))
    assert "mm" in names(f"{tables}other[0].chord.")
    # A registered script is for any project.
    registered = "registered/a.py"
    assert names("plane.main_w", registered) == [] and "find" in names("plane.f", registered)


def test_a_script_is_edited_in_vs_code_too(
    api: StudioAPI, views: ScriptViews, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[Path, Path]] = []
    vscode = "setuav_studio.ui.panels.scripts.script_views"
    monkeypatch.setattr(f"{vscode}.find_vscode", lambda: "code")
    monkeypatch.setattr(
        f"{vscode}.start_vscode", lambda _code, folder, file: opened.append((folder, file))
    )
    script = api.add_script("spans", "a = 1\n")
    panel = _open(api, views, script)
    api.publish(StudioEvents.SCRIPT_VSCODE_ASKED, script)
    folder, file = opened.pop()
    assert (file.name, file.read_text(encoding="utf-8")) == ("spans.py", "a = 1\n")
    stubs = (folder / "typings/setuav_studio/__init__.pyi").read_text(encoding="utf-8")
    assert "    main_wing: " in stubs

    file.write_text("a = 2\n", encoding="utf-8")
    _until(api, lambda: panel.editor.toPlainText() == "a = 2\n")
    assert api.script_text(script) == "a = 2\n"
    panel.editor.insertPlainText("# ")
    assert file.read_text(encoding="utf-8") == "# a = 2\n"

    # What is saved there once the project is closed is asked about when it is open again.
    views.release()
    assert not file.exists()
    file.write_text("a = 3\n", encoding="utf-8")
    monkeypatch.setattr(
        MessageDialog, "question", lambda *_a, **_k: MessageDialog.StandardButton.Yes
    )
    views.open_in_vscode(script)
    assert api.script_text(script) == "a = 3\n"


def test_code_is_colored(qapp: QApplication) -> None:
    editor = CodeEditor()
    editor.setPlainText('def f(a):  # no\n    """one\n    two"""\n    return Length.m(1.5)')

    def color(line: int, word: str) -> str:
        block = editor.document().findBlockByNumber(line)
        start = block.text().index(word)
        layout = block.layout()
        assert layout is not None
        return next(
            each.format.foreground().color().name()  # type: ignore[attr-defined]
            for each in layout.formats()
            if each.start <= start < each.start + each.length  # type: ignore[attr-defined]
        )

    expected = {
        (0, "def"): "keyword",
        (0, "f("): "definition",
        (0, "# no"): "comment",
        (1, '"""'): "string",
        (2, "two"): "string",
        (3, "return"): "keyword",
        (3, "Length"): "type-name",
        (3, "m("): "function",
        (3, "1.5"): "number",
    }
    for (line, word), kind in expected.items():
        assert color(line, word) == carbon.color(f"syntax-{kind}").name(), word


def test_the_window_takes_no_edits_while_a_script_runs(qapp: QApplication) -> None:
    api = StudioAPI()
    window = MainWindow(api)
    try:
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        api.add_parameter("const")
        script = api.add_script("wait", "import time\ntime.sleep(30)\n")
        # The toolbar's commands are for the selected script.
        actions = window.toolbar_manager.toolbar_actions
        named = [
            actions[f"org.setuav.studio.toolbar.{n}"] for n in ("run_script", "save_script_as")
        ]
        assert [action.isEnabled() for action in named] == [False, False]
        api.set_selection({"kind": "script", "id": script, "name": "wait.py"})
        assert [action.isEnabled() for action in named] == [True, True]
        properties = window._panels["studio:properties"][1].findChild(PropertiesPanel)
        new_script = actions["org.setuav.studio.toolbar.new_script"]
        assert properties is not None

        def takes_edits() -> set[bool]:
            undo = window.action_manager.undo_action
            return {undo.isEnabled(), properties.isEnabled(), new_script.isEnabled()}

        assert takes_edits() == {True}
        named[0].trigger()
        assert api.running_script == script and takes_edits() == {False}
        # Another project does not wait for it.
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        assert api.can_edit_project
        _until(api, lambda: api.running_script is None)
    finally:
        window.deleteLater()
