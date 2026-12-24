"""Studio's core and the core of its plugins run without Qt."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

from setuav_studio.testing import check_imports_without_qt
from tests._common import TEST_PROJECT_PATH

_SRC = Path(__file__).resolve().parents[2] / "src"


def _core_modules() -> list[str]:
    """Every module outside the Qt user interface: ``ui`` packages, assets and the GUI entry."""
    modules: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        parts = list(path.relative_to(_SRC).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        if "ui" in parts or "assets" in parts or parts[-1] == "__main__":
            continue
        modules.append(".".join(parts))
    return modules


_BLOCK_QT = textwrap.dedent(
    """
    import sys

    class _NoQt:
        def find_spec(self, name, path=None, target=None):
            if name.partition(".")[0] in ("PySide6", "shiboken6", "OpenGL"):
                raise ImportError(f"{name} is not available without Qt")

    sys.meta_path.insert(0, _NoQt())
    """
)

# Discovers the plugins on a StudioAPI alone, as a script would, and runs an analysis.
_RUN_WITHOUT_QT = _BLOCK_QT + textwrap.dedent(
    """
    from pathlib import Path

    from setuav_studio.api import StudioAPI
    from setuav_studio.plugin.manager import PluginManager
    from setuav_studio.project import open_project
    from setuav_studio.solver import SolverConfig, SolverStatus

    BUILT_IN = (
        "org.setuav.studio.airframe_design",
        "org.setuav.studio.aerodynamics",
        "org.setuav.studio.electrical_propulsion",
        "org.setuav.studio.flight_performance",
    )

    api = StudioAPI()
    manager = PluginManager(api)
    issues = manager.discover()
    assert not [i for i in issues if i.source.startswith("plugins")], issues
    for plugin_id in BUILT_IN:
        assert manager.is_active(plugin_id), plugin_id
    api._host.set_project(open_project(Path(sys.argv[1])))

    solver_cls = api.get_solver_class("org.setuav.propulsion.airspeed_sweep")
    config = SolverConfig(
        solver_id="org.setuav.propulsion.airspeed_sweep",
        name="Airspeed Sweep",
        parameters=solver_cls.default_parameters(),
    )
    results = []
    api.run_solver(solver_cls(config), on_complete=results.append)
    assert api.tasks.wait_for_done(30)
    assert [r.status for r in results] == [SolverStatus.COMPLETED], results

    for plugin_id in reversed(BUILT_IN):
        manager.deactivate(plugin_id)
        assert not manager.is_active(plugin_id), plugin_id
    """
)


def _run(script: str, *args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", script, *args],
        capture_output=True,
        text=True,
        cwd=_SRC,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_core_modules_import_without_qt() -> None:
    check_imports_without_qt(_core_modules())


def test_importing_studio_loads_no_plugin() -> None:
    """Whoever imports it first may be a plugin, which then is not there to be found yet."""
    code = "import sys, setuav_studio; print([m for m in sys.modules if m.startswith('plugins.')])"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=True
    )
    assert result.stdout.strip() == "[]"


def test_built_in_plugins_run_an_analysis_without_qt() -> None:
    _run(_RUN_WITHOUT_QT, str(TEST_PROJECT_PATH))
