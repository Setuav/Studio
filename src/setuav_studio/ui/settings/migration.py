"""Move the settings Studio used to keep in ``QSettings`` into the settings file."""

from __future__ import annotations

from PySide6.QtCore import QSettings

from setuav_studio.settings import load_settings, save_settings

_MOVED_PREFIXES = ("units/", "plugins/")


def migrate_core_settings() -> None:
    """Copy the display units and plugin choices from ``QSettings``, once.

    Studio reads them from the settings file since it stopped depending on Qt
    for them; this runs while the file holds none of them, whatever else it holds.
    """
    if any(key.startswith(_MOVED_PREFIXES) for key in load_settings()):
        return
    qsettings = QSettings()
    values = {
        key: qsettings.value(key) for key in qsettings.allKeys() if key.startswith(_MOVED_PREFIXES)
    }
    if values:
        save_settings(values)
