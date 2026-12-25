"""``setuav-studio plugin new``: the project a plugin starts from."""

from __future__ import annotations

import keyword
import re
from importlib import metadata
from pathlib import Path

from packaging.version import Version

from setuav_studio.plugin.sources import STUDIO_DISTRIBUTION, studio_version

_PLUGIN_ID = re.compile(r"^[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)+$")
_PROJECT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*$")


def studio_specifier(version: str) -> str:
    """The ``setuav-studio`` versions a plugin made on Studio ``version`` runs on.

    Plugins follow Studio's minor releases before 1.0 and its major releases after.
    """
    v = Version(version)
    lower = str(v) if v.is_prerelease else f"{v.major}.{v.minor}"
    upper = f"{v.major}.{v.minor + 1}" if v.major == 0 else f"{v.major + 1}"
    return f">={lower},<{upper}"


def new_plugin_project(folder: Path, plugin_id: str) -> Path:
    """Write a plugin project named after ``folder``, with tests, and return its folder."""
    name = folder.name
    if not _PROJECT_NAME.match(name):
        raise ValueError(f"{name!r} is not a valid package name; use letters, digits and -")
    if not _PLUGIN_ID.match(plugin_id):
        raise ValueError(
            f"{plugin_id!r} is not a plugin id; use a reverse domain name such as com.acme.tools"
        )
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} is not empty")

    package = re.sub(r"[-_.]+", "_", name).lower()
    if keyword.iskeyword(package):
        raise ValueError(f"{name!r} is a Python keyword; it cannot name the package")
    title = re.sub(r"[-_.]+", " ", name).title()
    version = studio_version()
    python = metadata.metadata(STUDIO_DISTRIBUTION)["Requires-Python"] or ">=3.12"
    files = {
        "pyproject.toml": _PYPROJECT.format(
            name=name,
            title=title,
            python=python,
            studio=STUDIO_DISTRIBUTION,
            specifier=studio_specifier(version),
            plugin_id=plugin_id,
            package=package,
        ),
        "README.md": _README.format(name=name, title=title, package=package),
        ".gitignore": "__pycache__/\n.venv/\ndist/\n",
        f"src/{package}/__init__.py": f'"""{title}: a Setuav Studio plugin."""\n',
        f"src/{package}/plugin.py": _PLUGIN.format(title=title, plugin_id=plugin_id),
        "tests/conftest.py": _CONFTEST,
        "tests/test_plugin.py": _TEST.format(package=package),
    }
    for relative, text in files.items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return folder


_PYPROJECT = """\
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "{name}"
version = "0.1.0"
description = "{title}: a Setuav Studio plugin."
requires-python = "{python}"
dependencies = ["{studio}{specifier}"]

[project.entry-points."setuav_studio.plugins"]
"{plugin_id}" = "{package}.plugin:Plugin"

[tool.hatch.build.targets.wheel]
packages = ["src/{package}"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]

[tool.ruff]
src = ["src"]
"""

_README = """\
# {title}

A Setuav Studio plugin.

## Develop

In Setuav Studio, open **Tools → Plugin Manager** and add this folder under
**Development Folders**; Studio loads the plugin from `src/` without
installing it.

Run the tests with the Python environment of a Setuav Studio source checkout:

```console
uv run --project path/to/setuav-studio pytest
```

## Translate

```console
uv run --project path/to/setuav-studio setuav-studio plugin translate tr
```

collects the texts of the plugin in `translations/tr.ts`. Translate them there, in Qt
Linguist or a text editor, and run the command again.

## Build and install

```console
uv build
setuav-studio plugin install dist/{package}-0.1.0-py3-none-any.whl
```

Publish the wheel to a package index, such as PyPI with `uv publish`, and
people install it by name: `setuav-studio plugin install {name}`.
"""

_PLUGIN = '''\
"""The {title} plugin."""

from __future__ import annotations

from setuav_studio.api import StudioAPI, ToolContribution


class Plugin:
    id = "{plugin_id}"
    translations = "translations"

    def activate(self, api: StudioAPI) -> None:
        # Studio undoes what activate registers when the plugin is turned off.
        if api.has_ui:
            api.ui.register_tool(
                ToolContribution(
                    group="{title}",
                    title="Say Hello",
                    callback=lambda: say_hello(api),
                )
            )


def say_hello(api: StudioAPI) -> None:
    api.show_status("Hello from {title}.", "info", 3000)
'''

_CONFTEST = '''\
"""Each test gets its own Studio data folder and, for user interface tests, Qt
with its own settings."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def studio_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Keep Studio's settings and installed plugins out of the user's folder."""
    folder = tmp_path / "studio-data"
    monkeypatch.setenv("SETUAV_STUDIO_DATA_DIR", str(folder))
    yield folder


@pytest.fixture(scope="session")
def qapp(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """The Qt application, its settings kept out of the user's."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path_factory.mktemp("qt-settings")),
    )
    return QApplication.instance() or QApplication([])
'''

_TEST = '''\
"""The plugin activates, deactivates cleanly, and its core runs without Qt."""

from __future__ import annotations

from typing import Any

from setuav_studio.testing import check_imports_without_qt, check_lifecycle, studio

from {package}.plugin import Plugin


def test_the_plugin_deactivates_cleanly_without_a_user_interface() -> None:
    check_lifecycle(Plugin, studio())


def test_the_plugin_deactivates_cleanly_with_a_user_interface(qapp: Any) -> None:
    check_lifecycle(Plugin, studio(ui=True))


def test_the_plugin_imports_without_qt() -> None:
    check_imports_without_qt(["{package}.plugin"])
'''

__all__ = ["new_plugin_project", "studio_specifier"]
