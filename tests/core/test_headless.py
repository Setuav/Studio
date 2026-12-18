"""Studio's core and the core of its plugins run without Qt."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "src"

# Modules still on their way out of Qt; a step that frees one removes it here.
_NOT_YET_HEADLESS = (
    "setuav_studio.api",
    "setuav_studio.model",
    "setuav_studio.project",
    "setuav_studio.scene.cg_marker",
    "setuav_studio.solver",
    "setuav_studio.task",
    "setuav_studio.utilities",
    "plugins",
)


def _core_modules() -> list[str]:
    """Every module outside the Qt user interface: ``ui`` packages, assets and the GUI entry."""
    modules: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        parts = list(path.relative_to(_SRC).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        if "ui" in parts or "assets" in parts or parts[-1] == "__main__":
            continue
        name = ".".join(parts)
        if not any(name == p or name.startswith(p + ".") for p in _NOT_YET_HEADLESS):
            modules.append(name)
    return modules


_IMPORT_WITHOUT_QT = textwrap.dedent(
    """
    import importlib, sys, traceback

    class _NoQt:
        def find_spec(self, name, path=None, target=None):
            if name.partition(".")[0] in ("PySide6", "shiboken6", "OpenGL"):
                raise ImportError(f"{name} is not available without Qt")

    sys.meta_path.insert(0, _NoQt())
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


def test_core_modules_import_without_qt() -> None:
    modules = _core_modules()
    result = subprocess.run(
        [sys.executable, "-c", _IMPORT_WITHOUT_QT, *modules],
        capture_output=True,
        text=True,
        cwd=_SRC,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
