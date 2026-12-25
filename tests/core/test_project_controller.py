"""Opening and saving projects in Studio's window loses no work."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from setuav_studio.api import StudioAPI
from setuav_studio.project import create_project, open_project, save_project
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.dialog.problems import ProblemsDialog
from setuav_studio.ui.dialog.save_file import QFileDialog
from setuav_studio.ui.shell import MainWindow
from tests._common import get_qapp


@pytest.fixture
def window() -> Iterator[MainWindow]:
    get_qapp()
    window = MainWindow(StudioAPI())
    yield window
    project = window.project_controller.project
    if project is not None:
        project.modified = False
    window.close()


def _names(path: Path) -> list[str]:
    return [c["name"] for c in open_project(path).data["components"]]


def test_opening_the_open_project_again_shows_what_was_saved(
    window: MainWindow, tmp_path: Path
) -> None:
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    controller = window.project_controller
    assert controller.open_project(str(path))
    window._api.add_component("org.setuav.core:point-mass", name="Ballast")

    save = MessageDialog.StandardButton.Save
    with patch.object(MessageDialog, "question", return_value=save):
        assert controller.open_project(str(path))

    assert _names(path) == ["Ballast"]
    assert controller.project is not None
    assert [c["name"] for c in controller.project.data["components"]] == ["Ballast"]


@pytest.mark.parametrize("typed", ["plane", "plane 0.4"])
def test_a_name_typed_without_its_end_writes_over_no_project(
    window: MainWindow, tmp_path: Path, typed: str
) -> None:
    path = tmp_path / f"{typed}.suav"
    project = create_project(path)
    project.data["components"] = [
        {"id": "a", "name": "Ballast", "type": "org.setuav.core:point-mass", "parameters": {}}
    ]
    save_project(project)
    controller = window.project_controller
    controller.new_untitled_project()

    chosen = (str(tmp_path / typed), "")
    with (
        patch.object(QFileDialog, "getSaveFileName", return_value=chosen),
        patch.object(MessageDialog, "warning") as warning,
    ):
        assert not controller.save_project_as()
        assert not controller.new_project()

    assert warning.call_count == 2
    assert _names(path) == ["Ballast"]


@pytest.mark.parametrize("answer", ["Cancel", "Save", "Discard"])
def test_a_file_another_program_changed_is_not_written_over_unasked(
    window: MainWindow, tmp_path: Path, answer: str
) -> None:
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    controller = window.project_controller
    assert controller.open_project(str(path))
    window._api.add_component("org.setuav.core:point-mass", name="Mine")

    other = open_project(path)
    other.data["components"] = [
        {"id": "a", "name": "Theirs", "type": "org.setuav.core:point-mass", "parameters": {}}
    ]
    save_project(other)

    chosen = (str(tmp_path / "copy.suav"), "")
    button = MessageDialog.StandardButton[answer]
    with (
        patch.object(MessageDialog, "question", return_value=button) as question,
        patch.object(QFileDialog, "getSaveFileName", return_value=chosen),
    ):
        assert controller.save_project() is (answer != "Cancel")
        assert question.call_count == 1

        assert _names(path) == (["Mine"] if answer == "Discard" else ["Theirs"])
        if answer == "Save":
            assert _names(tmp_path / "copy.suav") == ["Mine"]
        if answer != "Cancel":
            window._api.add_component("org.setuav.core:point-mass", name="Second")
            assert controller.save_project()
            assert question.call_count == 1, "it is the project's own file again"


def test_the_problems_window_follows_the_project(window: MainWindow, tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    assert window.project_controller.open_project(str(path))
    window.status_manager.open_problems_window()
    dialog = window.findChild(ProblemsDialog)
    assert dialog is not None and dialog.isVisible()

    def listed() -> list[str]:
        items = (dialog.problem_table.item(r, 2) for r in range(dialog.problem_table.rowCount()))
        return [item.text() for item in items if item is not None]

    assert listed() == []
    window._api.set_parameter("span", 2.0)
    window._api.set_parameter("half", formula="span / 2")
    assert listed() == []
    window._api.remove_parameter("span")
    assert listed() == ["Expression Error (parameters.half)"]
    window._api.undo()
    assert listed() == []
    dialog.close()
