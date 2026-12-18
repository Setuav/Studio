"""A plugin's module runs in a process of its own, with the plugins importable."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginEnvironment, PluginManager, module_command
from setuav_studio.plugin.process import RUN_MODULE
from tests._plugin_wheels import write_wheel


def test_a_module_of_an_installed_plugin_runs_with_its_arguments(tmp_path: Path) -> None:
    wheels = tmp_path / "wheels"
    write_wheel(wheels, "acme-window", "1.0.0", plugin_id="com.acme.window")
    PluginEnvironment(find_links=[wheels], no_index=True).install("acme-window")
    # The plugin's window module, written beside the plugin's own module.
    site = PluginEnvironment().site_packages
    (site / "acme_window_main.py").write_text(
        "import sys\nprint('window', *sys.argv[1:])\n", "utf-8"
    )

    command = module_command("acme_window_main", "part.step", "--title=Wing")
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )

    assert command[-4:] == [RUN_MODULE, "acme_window_main", "part.step", "--title=Wing"]
    assert result.returncode == 0, result.stderr
    assert result.stdout == "window part.step --title=Wing\n"


def test_a_module_of_a_development_folder_runs(tmp_path: Path) -> None:
    package = tmp_path / "acme-dev" / "src" / "acme_dev"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", "utf-8")
    (package / "tool.py").write_text("print('from source')\n", "utf-8")
    PluginManager(StudioAPI()).add_development_folder(tmp_path / "acme-dev")

    result = subprocess.run(
        module_command("acme_dev.tool"),
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "from source\n"
