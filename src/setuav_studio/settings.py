"""Application settings kept in one JSON file, readable without Qt."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ORGANIZATION = "Setware"
APPLICATION = "Setuav Studio"


def app_data_dir() -> Path:
    """The per-user directory where Setuav Studio keeps its settings and plugins.

    ``SETUAV_STUDIO_DATA_DIR`` overrides it; otherwise it is the platform's
    application data directory, where Qt's ``AppDataLocation`` puts it.
    """
    if override := os.environ.get("SETUAV_STUDIO_DATA_DIR"):
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / ORGANIZATION / APPLICATION


def settings_file() -> Path:
    """The JSON file holding the settings."""
    return app_data_dir() / "settings.json"


def load_settings() -> dict[str, Any]:
    """Every stored setting by key; empty when nothing was saved yet."""
    path = settings_file()
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object")
    return data


def save_settings(values: Mapping[str, Any]) -> None:
    """Store ``values`` over the saved settings, keeping the other keys."""
    _write({**load_settings(), **values})


def remove_settings(*keys: str) -> None:
    """Remove ``keys`` from the saved settings; a key not stored is ignored."""
    stored = load_settings()
    if any(key in stored for key in keys):
        _write({key: value for key, value in stored.items() if key not in keys})


def _write(merged: Mapping[str, Any]) -> None:
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
    ) as handle:
        json.dump(merged, handle, indent=2, sort_keys=True)
    Path(handle.name).replace(path)


__all__ = ["app_data_dir", "load_settings", "remove_settings", "save_settings", "settings_file"]
