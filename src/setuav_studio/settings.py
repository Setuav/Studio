"""Application settings kept in one JSON file, readable without Qt."""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ORGANIZATION = "Setware"
APPLICATION = "Setuav Studio"

logger = logging.getLogger(__name__)
_pending_warning: str | None = None


def take_settings_warning() -> str | None:
    """Return and clear the warning from backing up an unreadable settings file, if any."""
    global _pending_warning
    warning, _pending_warning = _pending_warning, None
    return warning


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
    """Every stored setting by key; empty when nothing was saved yet.

    If the file cannot be read or does not contain a JSON object, it is moved to
    ``settings.json.bad`` (overwriting any previous backup), a warning is logged
    and stored for the UI to show, and defaults (empty dict) are returned.
    """
    global _pending_warning
    path = settings_file()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{path} does not hold a JSON object")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        backup = path.with_name(f"{path.name}.bad")
        try:
            path.replace(backup)
        except OSError as move_exc:
            warning = (
                f"Settings file {path} could not be read ({exc}) and could not be "
                f"backed up to {backup} ({move_exc}); started with defaults."
            )
        else:
            warning = (
                f"Settings file could not be read; started with defaults, "
                f"old file backed up to: {backup}"
            )
        _pending_warning = warning
        logger.warning("%s (%s)", warning, exc)
        return {}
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
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as handle:
            tmp_path = Path(handle.name)
            json.dump(merged, handle, indent=2, sort_keys=True)
        tmp_path.replace(path)
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


__all__ = [
    "app_data_dir",
    "load_settings",
    "remove_settings",
    "save_settings",
    "settings_file",
    "take_settings_warning",
]
