"""Running a plugin's Python module in a process of its own.

A plugin that needs a separate process, a window of its own for example,
starts it with :func:`module_command`, which works in the packaged Studio
too, where ``sys.executable`` is Studio itself rather than a Python.
"""

from __future__ import annotations

import runpy
import sys
from collections.abc import Sequence

RUN_MODULE = "--run-module"


def module_command(module: str, *args: str) -> list[str]:
    """The command that runs ``module`` as ``__main__`` with ``args``.

    It runs on Studio's Python, with the installed plugins and the
    development folders importable as in Studio.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, RUN_MODULE, module, *args]
    return [sys.executable, "-m", "setuav_studio", RUN_MODULE, module, *args]


def run_module(argv: Sequence[str]) -> int:
    """Run ``argv[0]`` as ``__main__`` with the rest as its arguments: the
    receiving end of :func:`module_command`."""
    if not argv:
        print(f"usage: setuav-studio {RUN_MODULE} MODULE [ARGUMENT ...]", file=sys.stderr)
        return 2
    from .environment import PluginEnvironment
    from .manager import PluginManager
    from .sources import development_source_root

    PluginEnvironment.from_settings().activate()
    for folder in PluginManager._load_development_folders():
        source_root = str(development_source_root(folder))
        if source_root not in sys.path:
            sys.path.insert(0, source_root)
    module, *args = argv
    sys.argv = [module, *args]
    runpy.run_module(module, run_name="__main__", alter_sys=True)
    return 0


__all__ = ["module_command", "run_module"]
