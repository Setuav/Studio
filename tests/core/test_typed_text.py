"""Text typed in a property cell is kept or refused, never lost."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.api.native import POINT_MASS_TYPE
from setuav_studio.project import create_project, open_project, save_project
from setuav_studio.solver import AbstractSolver, SolverResult
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.editor import SolverConfigPropertyEditor, TransformEditor
from setuav_studio.ui.panels.properties import PropertiesPanel
from setuav_studio.ui.shell import MainWindow
from setuav_studio.ui.widget.table import ExpressionPropertyCell
from tests._common import get_qapp


class _Sweep(AbstractSolver):
    LABEL = "Sweep"
    PARAMETER_FIELDS: ClassVar[list[ParameterField]] = [
        ParameterField(key="speed", label="Speed", default=15.0),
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
    if window.project_controller.project is not None:
        window.project_controller.project.modified = False
    window.close()


def _transform(window: MainWindow) -> TransformEditor:
    """The Transform tab of the selected component, brought forward."""
    (panel,) = window.findChildren(PropertiesPanel)
    assert panel._component_tabs is not None
    panel._component_tabs.setCurrentIndex(1)
    QApplication.processEvents()
    (editor,) = panel.findChildren(TransformEditor)
    return editor


def _type(cell: ExpressionPropertyCell, text: str) -> None:
    """Type ``text`` in ``cell`` in place of what it shows, without leaving it."""
    cell.line_edit.setFocus()
    assert cell.line_edit.hasFocus()
    QTest.keyClicks(cell.line_edit, text)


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
    api = window._api
    api.register_solver("org.test.sweep", _Sweep)
    config = api.add_analysis("org.test.sweep")
    api.set_selection(
        {"kind": "analysis_config", "id": config.config_id, "config_id": config.config_id}
    )
    (editor,) = window.findChildren(SolverConfigPropertyEditor)
    QApplication.processEvents()
    cell = editor._property_cell(editor.parameter_tables[""], "speed")
    assert cell is not None
    _type(cell, "20")

    speeds: list[Any] = []

    def run(_config_id: str, **_kwargs: Any) -> None:
        speeds.append(api.get_field(config, "speed"))

    run_action = window.toolbar_manager.toolbar_actions["org.setuav.studio.toolbar.run_analysis"]
    with patch.object(api, "run_analysis", run):
        run_action.trigger()
    assert speeds == [20.0]
