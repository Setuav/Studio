"""Move the settings Studio used to keep in ``QSettings`` into the settings file."""

from __future__ import annotations

import re
from typing import Any

from PySide6.QtCore import QByteArray, QSettings

from setuav_studio.settings import load_settings, save_settings

# Studio's keys in QSettings; plugins move their own.
_MOVED_PREFIXES = (
    "units/",
    "plugins/",
    "general/",
    "appearance/",
    "main_window/",
    "studio_viewport_",
)
_MOVED_KEYS = ("recent_projects", "workbench_layout_version")
# Set once the settings were moved, so a setting removed later stays removed.
MOVED_MARKER = "settings/moved_from_qsettings"


def migrate_core_settings() -> None:
    """Copy Studio's settings from ``QSettings`` into the settings file, once.

    A key the file already holds keeps its value. Values come with their JSON
    types: Qt's settings file gives ``"true"`` and ``"10"`` as text, and a
    window's saved geometry and dock layout become base64 text.
    """
    stored = load_settings()
    if stored.get(MOVED_MARKER):
        return
    qsettings = QSettings()
    values = {
        key: json_value(qsettings.value(key))
        for key in qsettings.allKeys()
        if (key.startswith(_MOVED_PREFIXES) or key in _MOVED_KEYS) and key not in stored
    }
    save_settings({**values, MOVED_MARKER: True})


def json_value(value: Any) -> Any:
    """``value`` as read from ``QSettings``, as a JSON value of its type."""
    if isinstance(value, QByteArray):
        return bytes(value.toBase64().data()).decode("ascii")
    if isinstance(value, str):
        if value.lower() in ("true", "false"):
            return value.lower() == "true"
        return int(value) if re.fullmatch(r"-?\d+", value) else value
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)
