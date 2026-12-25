"""Output solvers add their results, files included, to an output the project keeps."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, ClassVar
from zipfile import ZipFile

import pytest

from setuav_studio.api import NameTakenError, StudioAPI
from setuav_studio.project import (
    ProjectSaveError,
    create_project,
    open_project,
    save_project,
)
from setuav_studio.solver import SolverConfig, SolverResult, SolverStatus
from setuav_studio.solver.base import AbstractSolver
from setuav_studio.solver.results import TableDefinition


class _Parts(AbstractSolver):
    KIND = "output"
    LABEL = "3D Print"

    def run(self) -> SolverResult:
        assert self.directory is not None
        (self.directory / "assembly.step").write_text("parts")
        (self.directory / "scratch.glb").write_text("not kept")
        (self.directory / "design.json").write_text("{}")
        return SolverResult(
            solver_id="test.parts",
            config=self.config,
            status=SolverStatus.COMPLETED,
            artifacts={"STEP Assembly": "assembly.step"},
            data_files=["design.json"],
            tables={"bom": TableDefinition(id="bom", title="Printed Parts", data={"n": [1]})},
        )


class _Split(AbstractSolver):
    KIND = "output"
    LABEL = "Split Parts"
    INPUTS: ClassVar[dict[str, str]] = {"parts": "test.parts"}

    def run(self) -> SolverResult:
        assert self.directory is not None
        parts = self.input_directories["parts"] / "assembly.step"
        pieces = self.directory / "stl"
        pieces.mkdir()
        (pieces / "a.stl").write_text(parts.read_text() + " split")
        return SolverResult(
            solver_id="test.split",
            config=self.config,
            status=SolverStatus.COMPLETED,
            artifacts={"STLs": "stl"},
        )


class _Study(AbstractSolver):
    def run(self) -> SolverResult:
        return SolverResult(solver_id="test.study", config=self.config)


def _studio(path: Path) -> StudioAPI:
    """Studio with the test solvers and the project at ``path``, made if missing."""
    api = StudioAPI()
    api.register_solver("test.parts", _Parts)
    api.register_solver("test.split", _Split)
    api.register_solver("test.study", _Study)
    if not path.exists():
        save_project(create_project(path))
    api._host.set_project(open_project(path))
    return api


def _wait(api: StudioAPI) -> None:
    """Wait for the solvers, and for the callbacks a Qt shell defers."""
    from tests._common import get_qapp

    for _ in range(200):
        api.tasks.wait_for_done(0.05)
        get_qapp().processEvents()
        if not api.tasks.active_tasks:
            return
    raise AssertionError("the solvers did not end")


def _members(path: Path) -> set[str]:
    with ZipFile(path) as archive:
        return {n for n in archive.namelist() if n.startswith("outputs/")}


def test_an_output_keeps_its_results_files_in_the_project_file_at_once(tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    api = _studio(path)
    steps: list[tuple[str, str]] = []

    output_id = api.run_output(
        ["test.parts", "test.split"], on_step=lambda s, outcome, _d: steps.append((s, outcome))
    )
    _wait(api)

    assert steps == [("test.parts", "completed"), ("test.split", "completed")]
    assert api.outputs()[output_id]["name"] == "3D Print"
    parts, split = api.output_results(output_id)
    assert (parts.solver_id, split.solver_id) == ("test.parts", "test.split")
    assert _members(path) == {
        f"outputs/{parts.id}/assembly.step",
        f"outputs/{parts.id}/design.json",
        f"outputs/{split.id}/stl/a.stl",
    }, "only the artifacts and data files are kept, before the project is saved"
    assert parts.data_files == ["design.json"]
    assert (api.output_folder(split.id) / "stl" / "a.stl").read_text() == "parts split"
    assert api.get_solver_result(split.id) is not None
    assert api.project is not None and api.project.modified


def test_a_saved_output_opens_with_its_files(tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    api = _studio(path)
    output_id = api.run_output(["test.parts"])
    _wait(api)
    assert api.project is not None
    save_project(api.project)

    reopened = _studio(path)
    (parts,) = reopened.output_results(output_id)
    assert (reopened.output_folder(parts.id) / "assembly.step").read_text() == "parts"


def test_a_step_takes_its_inputs_from_the_output(tmp_path: Path) -> None:
    api = _studio(tmp_path / "plane.suav")
    output_id = api.run_output(["test.parts"])
    _wait(api)

    with pytest.raises(ValueError, match="needs 3D Print first"):
        api.run_output(["test.split"])
    assert api.run_output(["test.split"], output_id=output_id) == output_id
    _wait(api)

    _parts, split = api.output_results(output_id)
    assert (api.output_folder(split.id) / "stl" / "a.stl").read_text() == "parts split"


def test_running_a_step_again_replaces_it_and_what_takes_it(tmp_path: Path) -> None:
    api = _studio(tmp_path / "plane.suav")
    output_id = api.run_output(["test.parts", "test.split"])
    _wait(api)
    old_parts, _old_split = api.output_results(output_id)

    api.run_output(["test.parts"], output_id=output_id)
    _wait(api)

    (parts,) = api.output_results(output_id)
    assert parts.id != old_parts.id


def test_a_branch_shares_the_results_its_steps_take(tmp_path: Path) -> None:
    api = _studio(tmp_path / "plane.suav")
    first = api.run_output(["test.parts", "test.split"])
    _wait(api)
    parts, split = api.output_results(first)

    second = api.run_output(["test.split"], output_id=first, branch=True)
    _wait(api)

    assert second != first
    assert api.outputs()[second]["name"] == "Split Parts"
    shared, new_split = api.output_results(second)
    assert shared.id == parts.id and new_split.id != split.id
    assert [r.id for r in api.output_results(first)] == [parts.id, split.id]


def test_the_output_started_first_has_the_name(tmp_path: Path) -> None:
    second_made = threading.Event()

    class _Slow(_Parts):
        def run(self) -> SolverResult:
            assert second_made.wait(10)
            return super().run()

    api = _studio(tmp_path / "plane.suav")
    api.register_solver("test.slow", _Slow)
    first = api.run_output(["test.slow"], name="Print")
    second = api.run_output(["test.parts"], name="Print", on_step=lambda *_step: second_made.set())
    _wait(api)
    assert list(api.outputs()) == [second, first], "the second ended first"
    assert [api.outputs()[made]["name"] for made in (first, second)] == ["Print", "Print 2"]


def test_saving_drops_the_files_of_removed_outputs(tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    api = _studio(path)
    first = api.run_output(["test.parts"])
    second = api.run_output(["test.parts"])
    _wait(api)
    assert api.outputs()[second]["name"] == "3D Print 2"
    (kept,) = api.output_results(first)

    assert api.remove_output(second)
    assert api.project is not None
    save_project(api.project)

    assert _members(path) == {
        f"outputs/{kept.id}/assembly.step",
        f"outputs/{kept.id}/design.json",
    }


def test_a_step_is_deleted_with_what_was_made_from_it(tmp_path: Path) -> None:
    from setuav_studio.ui.panels.project_explorer import ProjectExplorer

    path = tmp_path / "plane.suav"
    api = _studio(path)
    first = api.run_output(["test.parts", "test.split"])
    second = api.run_output(["test.parts", "test.split"])
    with pytest.raises(KeyError):
        api.remove_output_result(first, "none")
    _wait(api)
    explorer = ProjectExplorer(api)
    asked: list[tuple[str, list[str]]] = []

    def confirm(title: str, details: list[str], **_kwargs: object) -> bool:
        asked.append((title, details[:-1]))
        return True

    explorer._ops.confirm_delete = confirm  # type: ignore[method-assign]
    parts, split = api.output_results(first)
    explorer._ops.delete_item(explorer._item_map[f"{first}:{split.id}"])
    assert [r.id for r in api.output_results(first)] == [parts.id]
    assert f"{first}:{split.id}" not in explorer._item_map

    # The last of an output's results takes the output with it.
    others = api.output_results(second)
    explorer._ops.delete_item(explorer._item_map[f"{second}:{others[0].id}"])
    assert list(api.outputs()) == [first]
    made = "Made from it, and deleted too: Split Parts."
    assert asked == [("Split Parts", []), ("3D Print", [made])]
    explorer.deleteLater()

    assert api.project is not None
    save_project(api.project)
    assert _members(path) == {
        f"outputs/{parts.id}/assembly.step",
        f"outputs/{parts.id}/design.json",
    }


def test_an_output_being_made_keeps_its_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = _studio(tmp_path / "plane.suav")
    output_id = api.run_output(["test.parts"])
    _wait(api)
    (parts,) = api.output_results(output_id)
    monkeypatch.setattr(api, "running_outputs", lambda: frozenset({output_id}))
    with pytest.raises(ValueError, match="being made"):
        api.remove_output_result(output_id, parts.id)
    assert [r.id for r in api.output_results(output_id)] == [parts.id]


def test_an_untitled_projects_outputs_go_into_its_first_save(tmp_path: Path) -> None:
    api = StudioAPI()
    api.register_solver("test.parts", _Parts)
    project = create_project(tmp_path / "Untitled.suav")
    project.untitled = True
    api._host.set_project(project)
    output_id = api.run_output(["test.parts"])
    _wait(api)
    (parts,) = api.output_results(output_id)

    target = tmp_path / "plane.suav"
    save_project(project, target)

    assert _members(target) == {
        f"outputs/{parts.id}/assembly.step",
        f"outputs/{parts.id}/design.json",
    }


def test_an_output_is_renamed_with_undo(tmp_path: Path) -> None:
    api = _studio(tmp_path / "plane.suav")
    first = api.run_output(["test.parts"])
    _wait(api)  # An output takes its name as its first step ends.
    second = api.run_output(["test.parts"])
    _wait(api)

    with pytest.raises(NameTakenError):
        api.rename_output(second, "3D Print")
    with pytest.raises(ValueError, match="empty"):
        api.rename_output(second, " ")
    api.rename_output(second, "Light Build")
    assert api.outputs()[second]["name"] == "Light Build"
    api.undo()
    assert api.outputs()[second]["name"] == "3D Print 2"
    assert list(api.outputs()) == [first, second]


def test_output_solvers_make_no_analyses(tmp_path: Path) -> None:
    api = _studio(tmp_path / "plane.suav")
    with pytest.raises(ValueError, match="makes outputs"):
        api.add_analysis("test.parts")
    with pytest.raises(ValueError, match="not an output solver"):
        api.run_output(["test.study"])

    assert api.project is not None
    api.project.add_solver_config(SolverConfig(solver_id="test.parts", name="Old Generate"))
    study = api.add_analysis("test.study")
    api._host.set_project(api.project)

    assert list(api.get_solver_configs()) == [study.config_id]


def test_the_tree_shows_each_output_with_its_steps_and_their_editors(tmp_path: Path) -> None:
    from unittest.mock import patch

    from PySide6.QtWidgets import QToolButton

    from setuav_studio.ui.dialog.message import MessageDialog
    from setuav_studio.ui.editor import OutputPropertyEditor, OutputResultPropertyEditor
    from setuav_studio.ui.panels.project_explorer import ProjectExplorer
    from tests._common import get_qapp, studio_api_with_ui

    app = get_qapp()
    api = studio_api_with_ui()
    api.register_solver("test.parts", _Parts)
    api.register_solver("test.split", _Split)
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    api._host.set_project(open_project(path))
    output_id = api.run_output(["test.parts", "test.split"])
    _wait(api)
    parts, split = api.output_results(output_id)

    explorer = ProjectExplorer(api)
    try:
        root = explorer.invisibleRootItem()
        groups = [root.child(i) for i in range(root.childCount())]
        (group,) = [g for g in groups if g is not None and g.text(0) == "Outputs"]
        output_item = group.child(0)
        assert output_item is not None and output_item.text(0) == "3D Print"
        steps = [output_item.child(i) for i in range(output_item.childCount())]
        assert [s.text(0) for s in steps if s is not None] == ["3D Print", "Split Parts"]
        parts_item = steps[0]
        table_item = parts_item.child(0) if parts_item is not None else None
        assert table_item is not None and table_item.text(0) == "Printed Parts"

        output_editor = OutputPropertyEditor(api, {"output_id": output_id})
        assert output_editor.steps_table.rowCount() == 2
        editor = OutputResultPropertyEditor(api, {"output_id": output_id, "result_id": split.id})
        target = tmp_path / "saved"
        target.mkdir()
        with patch(
            "setuav_studio.ui.editor.output.QFileDialog.getExistingDirectory",
            return_value=str(target),
        ):
            (button,) = [
                b for b in editor.findChildren(QToolButton) if b.toolTip() == "Save STLs As…"
            ]
            button.click()
        assert (target / "stl" / "a.stl").read_text() == "parts split"
        with (
            patch(
                "setuav_studio.ui.editor.output.QFileDialog.getExistingDirectory",
                return_value=str(target / "stl" / "a.stl"),
            ),
            patch.object(api, "show_status") as status,
        ):
            button.click()
        assert status.call_args.args[1] == "error"

        api.set_selection(explorer._element_map[output_item])
        with patch.object(MessageDialog, "question", return_value=MessageDialog.StandardButton.Yes):
            explorer.delete_selected()
        app.processEvents()
        assert api.outputs() == {}
        assert parts.id
    finally:
        explorer.deleteLater()


def test_open_all_tables_of_a_step_raises_nothing(tmp_path: Path) -> None:
    from unittest.mock import patch

    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMenu

    from setuav_studio.ui.panels.project_explorer import ProjectExplorer
    from setuav_studio.ui.viewport import StudioViewport
    from tests._common import get_qapp, studio_api_with_ui

    get_qapp()
    api = studio_api_with_ui()
    api.register_solver("test.parts", _Parts)
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    api._host.set_project(open_project(path))
    output_id = api.run_output(["test.parts"])
    _wait(api)
    (parts,) = api.output_results(output_id)
    opened: list[Any] = []
    api.on_selection_changed(opened.append)

    class Menu(QMenu):
        def exec(self, *_args: object) -> QAction:  # pyright: ignore[reportIncompatibleMethodOverride]
            return self.actions()[0]

    explorer = ProjectExplorer(api)
    viewport = StudioViewport(api=api)
    try:
        item = explorer._item_map[f"{output_id}:{parts.id}"]
        with patch("setuav_studio.ui.panels.project_explorer.context_menu.QMenu", Menu):
            explorer._context_menu.open_output_result_menu(
                item, explorer._element_map[item], QPoint(), can_edit=True
            )
        assert opened[-1]["kind"] == "analysis_tables_group"
        assert opened[-1]["result_id"] == parts.id
    finally:
        explorer.deleteLater()
        viewport.deleteLater()


def test_an_open_output_page_follows_the_units(tmp_path: Path) -> None:
    from setuav_studio.api.events import StudioEvents
    from setuav_studio.solver.results import SummaryItem
    from setuav_studio.ui.editor import OutputResultPropertyEditor
    from setuav_studio.units import get_unit_manager
    from tests._common import get_qapp, studio_api_with_ui

    class Weighed(_Parts):
        def run(self) -> SolverResult:
            result = super().run()
            result.summary = {"mass": SummaryItem("mass", 1250.0, quantity_id="mass")}
            return result

    get_qapp()
    api = studio_api_with_ui()
    api.register_solver("test.parts", Weighed)
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    api._host.set_project(open_project(path))
    output_id = api.run_output(["test.parts"])
    _wait(api)
    (result,) = api.output_results(output_id)
    get_unit_manager().set_display_unit("mass", "g")
    editor = OutputResultPropertyEditor(api, {"output_id": output_id, "result_id": result.id})
    ((table, _item),) = editor._summary_cells
    in_grams = editor._property_text(table, 0)

    get_unit_manager().set_display_unit("mass", "kg")
    api.publish(StudioEvents.UNITS_CHANGED, None)

    assert (in_grams, editor._property_text(table, 0)) == ("1250 g", "1.25 kg")
    editor.deleteLater()


def test_a_project_whose_path_names_no_suav_file_writes_no_archive_into_it(
    tmp_path: Path,
) -> None:
    api = StudioAPI()
    api.register_solver("test.parts", _Parts)
    other = tmp_path / "project.json"
    other.write_text("{}")
    project = create_project(tmp_path / "plane.suav")
    project.path = other
    api._host.set_project(project)
    output_id = api.run_output(["test.parts"])
    _wait(api)

    assert other.read_text() == "{}", "no archive is written into another file"
    (parts,) = api.output_results(output_id)
    assert (api.output_folder(parts.id) / "assembly.step").read_text() == "parts"


def test_an_output_that_cannot_be_written_leaves_the_project_file_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "plane.suav"
    api = _studio(path)
    before = path.read_bytes()

    def fail(*_args: object) -> None:
        raise OSError("No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(ZipFile, "write", fail)
        output_id = api.run_output(["test.parts"])
        _wait(api)

    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["plane.suav"]
    (parts,) = api.output_results(output_id)
    assert api.project is not None
    save_project(api.project)
    assert f"outputs/{parts.id}/assembly.step" in _members(path)


def test_a_read_only_projects_file_gets_no_output(tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    api = _studio(path)
    before = path.read_bytes()
    assert api.project is not None
    api.project.read_only = True

    output_id = api.run_output(["test.parts"])
    _wait(api)

    assert path.read_bytes() == before
    (parts,) = api.output_results(output_id)
    assert (api.output_folder(parts.id) / "assembly.step").read_text() == "parts"


def test_a_project_whose_file_was_moved_is_saved_with_its_outputs(tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    api = _studio(path)
    output_id = api.run_output(["test.parts"])
    _wait(api)
    path.rename(tmp_path / "moved.suav")

    assert api.project is not None
    save_project(api.project)

    (parts,) = api.output_results(output_id)
    assert f"outputs/{parts.id}/assembly.step" in _members(path)


def test_a_damaged_project_file_is_not_written_over(tmp_path: Path) -> None:
    path = tmp_path / "plane.suav"
    api = _studio(path)
    path.write_bytes(b"half a file")

    assert api.project is not None
    with pytest.raises(ProjectSaveError, match="is damaged"):
        save_project(api.project)
    assert path.read_bytes() == b"half a file"


def test_undoing_the_rename_of_a_removed_output_brings_nothing_back(tmp_path: Path) -> None:
    api = _studio(tmp_path / "plane.suav")
    output_id = api.run_output(["test.parts"])
    _wait(api)
    api.rename_output(output_id, "Light Build")
    api.remove_output(output_id)

    api.undo()

    assert api.outputs() == {}
