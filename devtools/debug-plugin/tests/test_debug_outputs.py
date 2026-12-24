"""The sample output and the mock analyses, from a script and from the toolbar."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from setuav_debug import DebugPlugin
from setuav_debug.outputs import start_output
from setuav_debug.probe import STEPS_SETTING
from setuav_debug.solver import SOLVER_ID_MOCK_FLIGHT, SOLVER_ID_MOCK_GENERATOR

from setuav_studio import Distance, Duration, Mass
from setuav_studio.operations import OperationError, Session
from setuav_studio.project import create_project
from setuav_studio.script import Project
from setuav_studio.settings import save_settings
from setuav_studio.testing import activate, studio


@pytest.fixture
def project(tmp_path: Path) -> Any:
    save_settings({STEPS_SETTING: 2})
    api = studio()
    api._host.set_project(create_project(tmp_path / "outputs.suav"))
    activate(DebugPlugin(), api)
    return Project(Session(api))


def test_a_script_makes_an_output_and_saves_its_files(project: Any, tmp_path: Path) -> None:
    from setuav_studio.components import Box
    from setuav_studio.operations import debug

    with pytest.warns(UserWarning, match="has no components"):
        debug.make_files(project, name="Empty")
    project.crate = Box()
    made = debug.make_files(project)

    assert (made.name, made.total_mass) == ("Sample Output", Mass.g(50))
    assert Duration.s(0) < made.making_time < Duration.min(1)
    made.save_files(tmp_path)
    assert (tmp_path / "Sample Files" / "notes" / "001.txt").read_text() == "crate: 50 g\n"
    assert "1 components, 50 g" in (tmp_path / "Sample Report" / "report.md").read_text()


def test_an_output_that_fails_keeps_its_first_step(project: Any) -> None:
    from setuav_studio.operations import debug

    api = project.session.api
    with pytest.raises(OperationError, match="this step always fails"):
        debug.make_files(project, fail=True)
    said: list[tuple[str, str]] = []
    api._host.bind_status_handler(lambda message, level, _timeout: said.append((level, message)))
    start_output(api, fail=True)
    project.session.wait_until(lambda: len(said) == 2, 20)
    assert [level for level, _message in said] == ["success", "error"]
    for output_id in api.outputs():
        assert [result.name for result in api.output_results(output_id)] == ["Sample Files"]


def test_the_mock_analysis_ends_as_it_is_set_to(project: Any) -> None:
    from setuav_studio.analyses import MockGenerator

    mock: Any = MockGenerator
    project.data = mock(duration=0, ending=mock.ending.warning)
    with pytest.warns(UserWarning, match="set to warn"):
        project.data.run()
    project.data.ending = mock.ending.error
    with pytest.raises(OperationError, match="set to end with an error"):
        project.data.run()


def test_a_mock_flight_takes_the_mock_analysis_it_is_added_on(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    api = studio(ui=True)
    api._host.set_project(create_project(tmp_path / "ui.suav"))
    plugin = DebugPlugin()
    activate(plugin, api)
    plugin._add_mock_flight()
    assert api.project is not None
    data, flight = api.project.solver_configs.values()
    assert (data.solver_id, flight.solver_id) == (SOLVER_ID_MOCK_GENERATOR, SOLVER_ID_MOCK_FLIGHT)
    api.set_field(data, "duration", 0.0)

    project: Any = Project(Session(api))
    result = project.mock_flight.run()
    assert result.endurance == Duration.min(30)
    assert Distance.km(30) < result.range < Distance.km(60)
