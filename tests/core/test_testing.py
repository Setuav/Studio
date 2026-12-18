"""The plugin test helpers in setuav_studio.testing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import Problem, StudioAPI
from setuav_studio.testing import activate, check_imports_without_qt, check_lifecycle, studio
from tests._common import get_qapp


@pytest.fixture(autouse=True)
def qapp() -> Any:
    return get_qapp()


@pytest.mark.parametrize(
    "module", ["geometry", "aerodynamics", "electrical_propulsion", "flight_performance"]
)
def test_the_built_in_plugins_deactivate_cleanly(module: str) -> None:
    from importlib import import_module

    plugin_cls = type(import_module(f"plugins.{module}").PLUGIN)

    check_lifecycle(plugin_cls, studio(ui=True))
    check_lifecycle(plugin_cls, studio())


class _LeakyPlugin:
    """Registers a solver and reports problems under another id whenever a
    project opens, after activate returned."""

    id = "org.test.leaky"
    api: StudioAPI

    def activate(self, api: StudioAPI) -> None:
        self.api = api
        api.on_project_changed(self._on_project)

    def _on_project(self, _project: object) -> None:
        self.api.register_solver("org.test.late", object)
        self.api.set_problems("org.test.other", [Problem("p", "Problem", "Late")])


def test_a_registration_left_after_deactivation_fails_the_check(tmp_path: Path) -> None:
    from setuav_studio.plugin import PluginManager
    from setuav_studio.project import create_project

    check_lifecycle(_LeakyPlugin, studio())
    assert not PluginManager(StudioAPI()).is_disabled("org.test.leaky"), "left enabled"

    with pytest.raises(AssertionError) as raised:
        check_lifecycle(_LeakyPlugin, studio(), project=create_project(tmp_path / "a.suav"))
    assert "'solvers': ['org.test.late']" in str(raised.value)
    assert "'problems': ['org.test.other']" in str(raised.value)


def test_activate_brings_the_built_in_plugins_a_plugin_requires() -> None:
    class _Analysis:
        id = "org.test.analysis"
        requires = ("org.setuav.studio.flight_performance",)

        def activate(self, api: StudioAPI) -> None: ...

    manager = activate(_Analysis(), studio())

    for plugin_id in (
        "org.setuav.studio.airframe_design",
        "org.setuav.studio.aerodynamics",
        "org.setuav.studio.electrical_propulsion",
        "org.setuav.studio.flight_performance",
        "org.test.analysis",
    ):
        assert manager.is_active(plugin_id)


def test_activate_finds_the_built_in_plugin_that_provides_a_requirement() -> None:
    class _CoreUser:
        id = "org.test.core_user"
        requires = ("org.setuav.core",)

        def activate(self, api: StudioAPI) -> None: ...

    manager = activate(_CoreUser(), studio())
    check_lifecycle(_CoreUser, studio())

    assert manager.is_active("org.setuav.studio.airframe_design")
    assert manager.is_active("org.test.core_user")


def test_check_imports_without_qt_names_the_modules_that_need_it() -> None:
    check_imports_without_qt(["setuav_studio.api", "setuav_studio.testing"])
    with pytest.raises(AssertionError, match=r"setuav_studio\.ui\.api"):
        check_imports_without_qt(["setuav_studio.ui.api"])
