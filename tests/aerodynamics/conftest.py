"""Fixtures for the aerodynamics plugin tests."""

from __future__ import annotations

from pathlib import Path

import pytest

import plugins.aerodynamics
from setuav_studio.ui.style.icons import register_plugin_icons


@pytest.fixture(autouse=True)
def aerodynamics_icons() -> None:
    """The analysis tree and editors name the icons Studio loads when the plugin activates."""
    register_plugin_icons(
        "org.setuav.studio.aerodynamics",
        Path(plugins.aerodynamics.__file__).parent / "assets" / "icons",
    )
