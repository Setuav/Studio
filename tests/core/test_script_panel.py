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
from setuav_studio.project import open_project
from setuav_studio.script.folder import scripts_folder
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.panels.properties import PropertiesPanel
from setuav_studio.ui.panels.scripts import ScriptPanel, ScriptViews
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


def test_a_tab_follows_its_script(api: StudioAPI, views: ScriptViews) -> None:
    script = api.add_script("mine", "a = 1\n", mine=True)
    file = scripts_folder() / "mine.py"
    panel = _open(api, views, script)
    panel.editor.insertPlainText("# mine\n")
    assert file.read_text(encoding="utf-8") == "a = 1\n"
    _until(api, lambda: file.read_text(encoding="utf-8") == "# mine\na = 1\n")

    # Another editor writes the file, and one more comes to the folder.
    file.write_text("a = 2\n", encoding="utf-8")
    _until(api, lambda: panel.editor.toPlainText() == "a = 2\n")
    panel.editor.undo()
    assert panel.editor.toPlainText() == "# mine\na = 1\n"
    # Closing the tab keeps what was just typed.
    views._area.close_view("script:mine/mine.py")
    assert file.read_text(encoding="utf-8") == "# mine\na = 1\n"

    _open(api, views, script)
    api.remove_script(script)
    assert views._area.view_keys() == [] and not file.exists()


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
        properties = window._panels["studio:properties"][1].findChild(PropertiesPanel)
        new_script = window.toolbar_manager.toolbar_actions["org.setuav.studio.toolbar.new_script"]
        assert properties is not None

        def takes_edits() -> set[bool]:
            undo = window.action_manager.undo_action
            return {undo.isEnabled(), properties.isEnabled(), new_script.isEnabled()}

        assert takes_edits() == {True}
        api.publish(StudioEvents.SCRIPT_RUN_ASKED, script)
        assert takes_edits() == {False}
        # Another project does not wait for it.
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        assert api.can_edit_project
        _until(api, lambda: api.running_script is None)
    finally:
        window.deleteLater()
