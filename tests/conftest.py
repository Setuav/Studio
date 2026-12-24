"""Global pytest fixtures and environment setup for Setuav Studio tests."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from collections.abc import Generator
from typing import TYPE_CHECKING

import pytest
import shiboken6
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

if TYPE_CHECKING:
    from setuav_studio.ui.shell.view_area import ViewArea

# Ensure headless environment variables are set before any Qt or Matplotlib imports
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_OPENGL", "software")
os.environ.setdefault("QSG_RHI_BACKEND", "software")
os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
os.environ.setdefault(
    "MPLCONFIGDIR",
    os.path.join(tempfile.gettempdir(), "setuav-studio-matplotlib"),
)

# Keep Qt settings written by tests (recent projects, layouts) out of the user's
# configuration and independent between test runs.
_SETTINGS_DIR = tempfile.mkdtemp(prefix="setuav-studio-test-settings-")
atexit.register(shutil.rmtree, _SETTINGS_DIR, ignore_errors=True)
# What a test module imports as it is collected, before the fixtures: the types of
# scripts are of the plugins Studio loads, which its settings say.
os.environ["SETUAV_STUDIO_DATA_DIR"] = _SETTINGS_DIR
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, _SETTINGS_DIR)


@pytest.fixture(autouse=True)
def isolated_app_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Give every test its own empty settings file and plugins directory."""
    monkeypatch.setenv("SETUAV_STUDIO_DATA_DIR", str(tmp_path_factory.mktemp("app-data")))


@pytest.fixture(autouse=True)
def si_display_units(isolated_app_data: None) -> None:
    """Start every test with SI display units."""
    from setuav_studio.units import get_unit_manager

    get_unit_manager().set_active_preset("si")


@pytest.fixture(scope="session")
def qapp() -> Generator[QApplication, None, None]:
    """Ensure a singleton QApplication instance exists for tests."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    yield app


@pytest.fixture
def view_area(qapp: QApplication) -> Generator[ViewArea, None, None]:
    """A view area without a window. Qt deletes it, with its tabs: left to the garbage
    collector, a tab bar is told of its tabs after its buttons are gone, and crashes."""
    from setuav_studio.ui.shell.view_area import ViewArea

    area = ViewArea()
    yield area
    shiboken6.delete(area)
