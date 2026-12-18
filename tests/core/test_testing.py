"""The plugin test helpers in setuav_studio.testing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from setuav_studio.api import StudioAPI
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
    """Registers a solver whenever a project opens, after activate returned."""

    id = "org.test.leaky"

    def activate(self, api: StudioAPI) -> None:
        api.on_project_changed(lambda _project: api.register_solver("org.test.late", object))


def test_a_registration_left_after_deactivation_fails_the_check(tmp_path: Path) -> None:
    from setuav_studio.project import create_project

    check_lifecycle(_LeakyPlugin, studio())
    with pytest.raises(AssertionError, match=r"solvers.*org\.test\.late"):
        check_lifecycle(_LeakyPlugin, studio(), project=create_project(tmp_path / "a.suav"))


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


def test_check_imports_without_qt_names_the_modules_that_need_it() -> None:
    check_imports_without_qt(["setuav_studio.api", "setuav_studio.testing"])
    with pytest.raises(AssertionError, match=r"setuav_studio\.ui\.api"):
        check_imports_without_qt(["setuav_studio.ui.api"])
