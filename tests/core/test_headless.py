"""Studio's core and the core of its plugins run without Qt."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"
_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "fixed-wing"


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

_IMPORT_WITHOUT_QT = _BLOCK_QT + textwrap.dedent(
    """
    import importlib, traceback

    failed = False
    for name in sys.argv[1:]:
        try:
            importlib.import_module(name)
        except Exception:
            failed = True
            print(f"--- {name}")
            traceback.print_exc(file=sys.stdout)
    sys.exit(1 if failed else 0)
    """
)


# Activates the built-in plugins on a StudioAPI alone and runs an analysis.
_RUN_WITHOUT_QT = _BLOCK_QT + textwrap.dedent(
    """
    from pathlib import Path

    from plugins.aerodynamics import AerodynamicsPlugin
    from plugins.electrical_propulsion import ElectricalPropulsionPlugin
    from plugins.flight_performance.plugin import FlightPerformancePlugin
    from plugins.geometry import AirframeDesignPlugin
    from setuav_studio.api import StudioAPI
    from setuav_studio.plugin.manager import PluginManager
    from setuav_studio.project import open_project
    from setuav_studio.solver import SolverConfig, SolverStatus

    api = StudioAPI()
    manager = PluginManager(api)
    plugins = (
        AirframeDesignPlugin(),
        AerodynamicsPlugin(),
        ElectricalPropulsionPlugin(),
        FlightPerformancePlugin(),
    )
    for plugin in plugins:
        manager.activate(plugin)
        assert manager.is_active(plugin.id), plugin.id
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

    for plugin in reversed(plugins):
        manager.deactivate(plugin.id)
        assert not manager.is_active(plugin.id), plugin.id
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
    _run(_IMPORT_WITHOUT_QT, *_core_modules())


def test_built_in_plugins_run_an_analysis_without_qt() -> None:
    _run(_RUN_WITHOUT_QT, str(_FIXTURE))
