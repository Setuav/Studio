"""The registered scripts' windows, of the Tools menu."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from setuav_studio.api import StudioAPI
from setuav_studio.project import open_project
from setuav_studio.script.registry import scripts_folder
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.dialog.scripts import ManageScriptsDialog, RunScriptDialog
from tests._common import TEST_PROJECT_PATH, studio_api_with_ui


@pytest.fixture
def api(qapp: QApplication) -> StudioAPI:
    api = studio_api_with_ui()
    api._host.set_project(open_project(TEST_PROJECT_PATH))
    return api


def _rows(dialog: ManageScriptsDialog | RunScriptDialog) -> list[tuple[str, str]]:
    table = dialog.table
    items = [table.topLevelItem(row) for row in range(table.topLevelItemCount())]
    return [(item.text(0), item.text(1)) for item in items if item is not None]


def test_scripts_are_added_edited_and_removed(
    api: StudioAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = [tmp_path / "spans.py", tmp_path / "balance.py", tmp_path / "notes.txt"]
    for file, text in zip(files, ("a = 1\n", '"""Balance it."""\n', ""), strict=True):
        file.write_text(text, encoding="utf-8")
    warned: list[str] = []
    monkeypatch.setattr(MessageDialog, "warning", lambda _p, _t, text: warned.append(text))
    chosen = iter(files)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(next(chosen)), ""))
    dialog = ManageScriptsDialog(api)
    assert not dialog.edit_button.isEnabled() and not dialog.remove_button.isEnabled()
    for _file in files:
        dialog.add_button.click()
    assert _rows(dialog) == [("balance", "Balance it."), ("spans", "")]
    assert (dialog.script(), warned) == ("registered/balance.py", ["notes.txt is no Python script"])

    dialog.remove_button.click()
    assert _rows(dialog) == [("spans", "")] and files[1].exists()
    dialog.edit_button.click()
    assert (dialog.result(), dialog.script()) == (
        QDialog.DialogCode.Accepted,
        "registered/spans.py",
    )
    dialog.deleteLater()


def test_a_new_script_is_kept_in_studios_folder_and_opened(
    api: StudioAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    offered: list[Path] = []

    def save_name(_parent: object, _title: str, path: str, _filter: str) -> tuple[str, str]:
        offered.append(Path(path))
        return path, ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save_name)
    dialog = ManageScriptsDialog(api)
    dialog.new_button.click()
    script = "registered/script.py"
    assert (dialog.result(), dialog.script()) == (QDialog.DialogCode.Accepted, script)
    assert offered == [scripts_folder() / "script.py"] == [api.script_file(script)]
    assert _rows(dialog) == [("script", "What the script does.")]
    assert "Project.active()" in api.script_text(script)
    dialog.deleteLater()

    # Another folder is as good, but not another script of the name.
    warned: list[str] = []
    monkeypatch.setattr(MessageDialog, "warning", lambda _p, _t, text: warned.append(text))
    elsewhere = tmp_path / "script.py"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(elsewhere), ""))
    dialog = ManageScriptsDialog(api)
    dialog.new_button.click()
    assert warned == ["Another script.py is registered already"] and not elsewhere.exists()
    dialog.deleteLater()


def test_a_script_is_chosen_to_run(api: StudioAPI, tmp_path: Path) -> None:
    dialog = RunScriptDialog(api)
    assert not dialog.run_button.isEnabled() and "Manage Scripts" in dialog.note.text()
    dialog.deleteLater()

    file = tmp_path / "spans.py"
    file.write_text("a = 1\n", encoding="utf-8")
    api.register_script(file)
    dialog = RunScriptDialog(api)
    assert dialog.note.text() == ""
    dialog.run_button.click()
    assert (dialog.result(), dialog.script()) == (
        QDialog.DialogCode.Accepted,
        "registered/spans.py",
    )
    dialog.deleteLater()

    # One whose file is gone is not run, nor any without a project.
    file.unlink()
    dialog = RunScriptDialog(api)
    assert _rows(dialog) == [("spans", "The file is not there")]
    assert not dialog.run_button.isEnabled()
    dialog.deleteLater()
    file.write_text("a = 1\n", encoding="utf-8")
    dialog = RunScriptDialog(studio_api_with_ui())
    assert (dialog.run_button.isEnabled(), dialog.note.text()) == (False, "No project is open")
    dialog.deleteLater()
