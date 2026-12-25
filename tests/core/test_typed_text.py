"""Text typed in a property cell is kept or refused, never lost."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

import pytest
import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QWidget

from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.api.native import POINT_MASS_TYPE
from setuav_studio.project import create_project, open_project, save_project
from setuav_studio.solver import AbstractSolver, SolverResult
from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.editor import (
    ConstraintPropertyEditor,
    SolverConfigPropertyEditor,
    TransformEditor,
)
from setuav_studio.ui.panels.project_explorer.dialog_actions import add_constraint_action
from setuav_studio.ui.panels.properties import PropertiesPanel
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.widget.table import ExpressionPropertyCell, rename_from_cell
from tests._common import get_qapp, table_item


class _Sweep(AbstractSolver):
    LABEL = "Sweep"
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(key="speed", label="Speed", default=15.0),
        ParameterField(key="points", label="Points", field_type=int, default=3, max_value=9),
        ParameterField(key="mode", label="Mode", field_type=str, options=("up", "down")),
    ]

    def run(self) -> SolverResult:
        raise NotImplementedError


@pytest.fixture
def window(tmp_path: Path) -> Iterator[MainWindow]:
    """Studio with a saved project that has a point mass, "ballast", selected."""
    get_qapp()
    window = MainWindow(StudioAPI())
    path = tmp_path / "plane.suav"
    save_project(create_project(path))
    assert window.project_controller.open_project(str(path))
    api = window._api
    api.set_selection(api.add_component(POINT_MASS_TYPE, name="Ballast"))
    assert window.project_controller.save_project()
    window.show()
    window.activateWindow()
    QApplication.processEvents()
    yield window
    discard = MessageDialog.StandardButton.Discard
    with patch.object(MessageDialog, "question", return_value=discard):
        window.close()
    QApplication.processEvents()  # the layout is saved in the next turn
    shiboken6.delete(window)


def _transform(window: MainWindow) -> TransformEditor:
    """The Transform tab of the selected component, brought forward."""
    (panel,) = window.findChildren(PropertiesPanel)
    assert panel._component_tabs is not None
    panel._component_tabs.setCurrentIndex(1)
    QApplication.processEvents()
    (editor,) = panel.findChildren(TransformEditor)
    return editor


def _ballast(window: MainWindow) -> dict[str, Any]:
    project = window.project_controller.project
    assert project is not None
    (ballast,) = project.data["components"]
    return ballast


def _type(cell: ExpressionPropertyCell, text: str) -> None:
    """Type ``text`` in ``cell`` in place of what it shows, without leaving it."""
    cell.line_edit.setFocus()
    assert cell.line_edit.hasFocus()
    QTest.keyClicks(cell.line_edit, text)


def _focused() -> QLineEdit:
    field = QApplication.focusWidget()
    assert isinstance(field, QLineEdit)
    return field


def _click(window: MainWindow, widget: QWidget) -> None:
    """Click where ``widget`` is, as the mouse does: on what is there by then."""
    QTest.qWait(1)
    at = widget.mapTo(window, widget.rect().center())
    QTest.mouseClick(
        window.windowHandle(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        at,
    )


def _analysis_editor(window: MainWindow) -> SolverConfigPropertyEditor:
    """The editor of an analysis added to the project."""
    api = window._api
    api.register_solver("org.test.sweep", _Sweep)
    config = api.add_analysis("org.test.sweep")
    api.set_selection(
        {"kind": "analysis_config", "id": config.config_id, "config_id": config.config_id}
    )
    QApplication.processEvents()
    (editor,) = window.findChildren(SolverConfigPropertyEditor)
    return editor


def _cell(editor: SolverConfigPropertyEditor, label: str) -> ExpressionPropertyCell:
    (cell,) = [c for c in editor.findChildren(ExpressionPropertyCell) if c._label == label]
    return cell


def _saved_y(window: MainWindow) -> float:
    project = window.project_controller.project
    assert project is not None
    (ballast,) = open_project(project.path).data["components"]
    return ballast["transform"]["position"]["y"]


def test_saving_keeps_the_text_being_typed(
    window: MainWindow,
) -> None:
    cell = _transform(window).position_spins["y"]
    _type(cell, "7")

    window.action_manager.save_action.trigger()

    assert _saved_y(window) == 7.0
    project = window.project_controller.project
    assert project is not None and not project.modified
    assert cell.line_edit.hasFocus()


def test_closing_asks_about_the_text_being_typed(window: MainWindow) -> None:
    _type(_transform(window).position_spins["y"], "7")

    cancel = MessageDialog.StandardButton.Cancel
    with patch.object(MessageDialog, "question", return_value=cancel) as question:
        assert not window.close()
    question.assert_called_once()

    save = MessageDialog.StandardButton.Save
    with patch.object(MessageDialog, "question", return_value=save):
        assert window.project_controller.confirm_project_close()
    assert _saved_y(window) == 7.0


def test_run_analysis_runs_with_the_text_being_typed(window: MainWindow) -> None:
    editor = _analysis_editor(window)
    api = window._api
    cell = editor._property_cell(editor.parameter_tables[""], "speed")
    assert cell is not None
    _type(cell, "20")

    speeds: list[Any] = []

    def run(config_id: str, **_kwargs: Any) -> None:
        config = api.get_solver_config(config_id)
        assert config is not None
        speeds.append(api.get_field(config, "speed"))

    run_action = window.toolbar_manager.toolbar_actions["org.setuav.studio.toolbar.run_analysis"]
    with patch.object(api, "run_analysis", run):
        run_action.trigger()
    assert speeds == [20.0]


def test_another_change_leaves_the_text_being_typed(window: MainWindow) -> None:
    api = window._api
    position = _transform(window).position_spins["y"]
    _type(position, "7")
    api.notify_project_content_changed()
    assert (position.line_edit.text(), position.line_edit.hasFocus()) == ("7", True)

    editor = _analysis_editor(window)
    speed = editor._property_cell(editor.parameter_tables[""], "speed")
    assert speed is not None
    _type(speed, "20")
    api.notify_project_content_changed()
    assert (speed.line_edit.text(), speed.line_edit.hasFocus()) == ("20", True)

    editor.general_table.editItem(table_item(editor.general_table, 0, 1))
    name = _focused()
    QTest.keyClicks(name, "Cruise")
    api.notify_project_content_changed()
    assert name.text() == "Cruise"

    add_constraint_action(api)
    QApplication.processEvents()
    (constraint,) = window.findChildren(ConstraintPropertyEditor)
    rule = constraint.rule_table.cellWidget(0, 1).findChild(QLineEdit)
    assert rule is not None
    rule.setFocus()
    rule.setText("total_mass < 2")
    api.notify_project_content_changed()
    assert rule.text() == "total_mass < 2"
    rule.clearFocus()
    (record,) = api.records()
    assert api.get_field(record, "expression") == "total_mass < 2"


def test_a_value_changed_elsewhere_shows_when_nothing_was_typed(window: MainWindow) -> None:
    cell = _transform(window).position_spins["y"]
    cell.line_edit.setFocus()
    window._api.set_field(_ballast(window), "position_y", 9.0)
    assert cell.line_edit.text() == "9.0"
    cell.line_edit.clearFocus()
    assert cell.line_edit.text() == "9.0"


def test_a_click_that_ends_typing_reaches_what_it_was_on(window: MainWindow) -> None:
    window.resize(1500, 1000)
    editor = _transform(window)
    position = _ballast(window)["transform"]["position"]
    _type(editor.position_spins["y"], "7")
    _click(window, editor.position_spins["z"].line_edit)
    assert position["y"] == 7.0
    assert editor.position_spins["z"].line_edit.hasFocus()

    editor.position_spins["z"].line_edit.selectAll()
    QTest.keyClicks(editor.position_spins["z"].line_edit, "9")
    attached_to = next(c for c in editor.findChildren(QComboBox) if c.isVisible())
    _click(window, attached_to)
    assert position["z"] == 9.0
    popup = QApplication.activePopupWidget()
    assert popup is not None
    popup.close()


def test_tab_goes_to_the_next_value(window: MainWindow) -> None:
    _type(_transform(window).position_spins["x"], "5")
    for keys in ("6", "7", "8"):
        QTest.keyClick(_focused(), Qt.Key.Key_Tab)
        QTest.keyClicks(_focused(), keys)
    QTest.keyClick(_focused(), Qt.Key.Key_Return)

    transform = _ballast(window)["transform"]
    assert transform["position"] == {"x": 5.0, "y": 6.0, "z": 7.0}
    assert transform["rotation"]["roll"] == 8.0


def test_the_formula_assistant_starts_from_the_typed_text_and_sets_its_formula(
    window: MainWindow,
) -> None:
    cell = _transform(window).position_spins["x"]
    _type(cell, "5")
    given: list[str] = []

    def write_formula(dialog: AdvancedExpressionDialog) -> bool:
        given.append(dialog.expr_edit.text())
        dialog.show()
        dialog.activateWindow()
        QApplication.processEvents()
        dialog.expr_edit.setText("=2*21")
        dialog.hide()
        return True

    with patch.object(AdvancedExpressionDialog, "exec", write_formula):
        window.toolbar_manager.toolbar_actions[
            "org.setuav.studio.toolbar.expression_assistant"
        ].trigger()

    assert given == ["5.0"]
    assert _ballast(window)["transform"]["position"]["x"] == 42.0
    assert window._api.field_formula(_ballast(window), "position_x") == "=2*21"
    assert cell.line_edit.text() == "42.0"


def test_undo_undoes_the_text_being_typed_first(window: MainWindow) -> None:
    api = window._api
    api.set_selection(api.add_component(POINT_MASS_TYPE, name="Lead"))
    cell = _transform(window).position_spins["y"]
    _type(cell, "7")

    window.action_manager.undo_action.trigger()
    assert api.undo_text == "Add Lead"
    assert cell.line_edit.text() == "0.0"

    window.action_manager.undo_action.trigger()
    assert _ballast(window)["transform"]["position"]["y"] == 0.0


@pytest.mark.parametrize(
    ("read_only", "script", "reason"),
    [
        (True, None, "The project is read-only"),
        (False, "sizing.py", "The project is not edited while sizing.py runs"),
    ],
)
def test_a_project_that_takes_no_edits_refuses_the_typed_value(
    window: MainWindow, read_only: bool, script: str | None, reason: str
) -> None:
    api = window._api
    project = api.project
    assert project is not None
    cell = _transform(window).position_spins["y"]
    project.read_only = read_only
    api._locked_by = script
    with patch.object(api, "show_status") as status:
        _type(cell, "7")
        cell.line_edit.clearFocus()
        status.assert_called_with(reason, "error")
        assert not rename_from_cell(api, _ballast(window), "Lead")
    api._locked_by = None

    assert _ballast(window)["transform"]["position"]["y"] == 0.0
    assert _ballast(window)["name"] == "Ballast"
    assert cell.line_edit.text() == "0.0"
    assert cell.line_edit.toolTip() == reason
    assert not project.modified


def test_a_choice_a_read_only_project_refuses_goes_back(window: MainWindow) -> None:
    editor = _analysis_editor(window)
    project = window.project_controller.project
    assert project is not None
    project.read_only = True
    (mode,) = editor.findChildren(QComboBox)
    shown = mode.currentIndex()

    mode.setCurrentIndex(mode.findText("down"))

    assert mode.currentIndex() == shown


@pytest.mark.parametrize(
    ("typed", "stored", "error"),
    [
        ("5", 5, ""),
        ("4.6", 3, "Points takes a whole number, not 4.6"),
        ("=9.2 / 2", 5, ""),
    ],
)
def test_a_fraction_typed_for_a_whole_number_is_refused(
    window: MainWindow, typed: str, stored: int, error: str
) -> None:
    cell = _cell(_analysis_editor(window), "Points")
    _type(cell, typed)
    cell.line_edit.clearFocus()

    (config,) = window._api.get_solver_configs().values()
    points = config.parameters.get("points", 3)
    assert (points, type(points)) == (stored, int)
    assert cell.line_edit.text() == str(stored)
    assert cell._has_error is bool(error)
    if error:
        assert cell.line_edit.toolTip() == error
