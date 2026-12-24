"""The unsaved project of a Studio that crashed is offered when Studio starts again."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from setuav_studio.api import StudioAPI
from setuav_studio.project import create_project, open_project, save_project
from setuav_studio.settings import app_data_dir
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.shell.recovery import left_over
from tests._common import get_qapp, read_archive, write_archive

_Button = MessageDialog.StandardButton
_POINT_MASS = "org.setuav.core:point-mass"

# A Studio that keeps an unsaved change and ends at once, closing nothing.
_CRASH = """
import os, sys
from PySide6.QtWidgets import QApplication
app = QApplication([])
from setuav_studio.api import StudioAPI
from setuav_studio.ui.shell import MainWindow
from setuav_studio.project import open_project
api = StudioAPI()
window = MainWindow(api)
if len(sys.argv) > 1:
    window.project_controller.activate_project(open_project(sys.argv[1]))
else:
    window.project_controller.new_untitled_project()
api.add_component("org.setuav.core:point-mass", name="Ballast")
window.project_controller.update_recovery()
os._exit(1)
"""


@pytest.fixture
def window() -> Iterator[MainWindow]:
    get_qapp()
    window = MainWindow(StudioAPI())
    yield window
    project = window.project_controller.project
    if project is not None:
        project.modified = False
    window.close()


def _crash(*arguments: str) -> None:
    ended = subprocess.run([sys.executable, "-c", _CRASH, *arguments], check=False, timeout=60)
    assert ended.returncode == 1


def _offer(window: MainWindow, answer: _Button) -> bool:
    with patch.object(MessageDialog, "question", return_value=answer):
        return window.project_controller.offer_recovery()


def _names(window: MainWindow) -> list[str]:
    project = window.project_controller.project
    assert project is not None
    return [c["name"] for c in project.data["components"]]


def test_the_unsaved_changes_of_a_crashed_studio_are_recovered(
    window: MainWindow, tmp_path: Path
) -> None:
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    _crash(str(path))
    assert open_project(path).data["components"] == [], "the project's file is not touched"

    assert _offer(window, _Button.Yes)

    controller = window.project_controller
    assert controller.project is not None
    assert controller.project.path == path
    assert controller.project.modified
    assert _names(window) == ["Ballast"]
    assert left_over() == [], "this Studio keeps it now"
    assert controller.save_project()
    assert [c["name"] for c in open_project(path).data["components"]] == ["Ballast"]
    assert list((app_data_dir() / "recovery").iterdir()) == []


def test_an_untitled_project_is_recovered_untitled(window: MainWindow) -> None:
    _crash()

    assert _offer(window, _Button.Yes)

    project = window.project_controller.project
    assert project is not None
    assert project.untitled
    assert _names(window) == ["Ballast"]


def test_later_keeps_the_changes_and_delete_drops_them(window: MainWindow) -> None:
    _crash()

    assert not _offer(window, _Button.Cancel)
    assert len(left_over()) == 1
    assert not _offer(window, _Button.Discard)
    assert left_over() == []


def test_a_running_studio_s_file_is_not_offered_and_goes_when_it_closes(
    window: MainWindow,
) -> None:
    controller = window.project_controller
    controller.new_untitled_project()
    window._api.add_component(_POINT_MASS, name="Ballast")
    controller.update_recovery()

    assert len(list((app_data_dir() / "recovery").glob("*.suav"))) == 1
    assert left_over() == []

    with patch.object(MessageDialog, "question", return_value=_Button.Discard):
        window.close()
    assert list((app_data_dir() / "recovery").iterdir()) == []


def test_a_file_that_cannot_be_read_is_set_aside_and_reported(window: MainWindow) -> None:
    folder = app_data_dir() / "recovery"
    folder.mkdir(parents=True)
    (folder / "x.suav").write_text("not a project")

    with patch.object(MessageDialog, "critical") as critical:
        assert not window.project_controller.offer_recovery()

    assert "x.bad" in critical.call_args.args[2]
    assert [p.name for p in folder.iterdir()] == ["x.bad"]


def test_a_recovered_project_that_cannot_be_saved_is_offered_again(
    window: MainWindow, tmp_path: Path
) -> None:
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    write_archive(path, {**read_archive(path), "data_versions": {"com.acme.tools": 1}})
    _crash(str(path))
    window._api.register_project_upgrades("com.acme.tools", ())

    assert _offer(window, _Button.Yes)

    project = window.project_controller.project
    assert project is not None and project.read_only
    assert len(left_over()) == 1
