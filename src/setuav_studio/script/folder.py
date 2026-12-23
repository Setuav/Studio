"""My Scripts: the user's own scripts, files of a folder that every project has, and the
scripts of projects this computer knows."""

from __future__ import annotations

import hashlib
from pathlib import Path

from setuav_studio.settings import load_settings, save_settings

_DEFAULT_FOLDER = Path.home() / "Documents" / "Setuav Scripts"
_FOLDER_KEY = "scripts/folder"
_KNOWN_KEY = "scripts/known"
# As many texts are remembered; one that was forgotten is asked about again.
_KNOWN_LIMIT = 300


def scripts_folder() -> Path:
    """The folder of My Scripts, which may not be there yet."""
    given = load_settings().get(_FOLDER_KEY)
    return Path(given) if given else _DEFAULT_FOLDER


def set_scripts_folder(folder: Path) -> None:
    save_settings({_FOLDER_KEY: str(folder)})


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def is_known(text: str) -> bool:
    """Whether a script of ``text`` ran on this computer."""
    return _digest(text) in load_settings().get(_KNOWN_KEY, [])


def make_known(text: str) -> None:
    """Remember that the user ran a script of ``text`` here."""
    known = [each for each in load_settings().get(_KNOWN_KEY, []) if each != _digest(text)]
    save_settings({_KNOWN_KEY: [*known, _digest(text)][-_KNOWN_LIMIT:]})


__all__ = ["is_known", "make_known", "scripts_folder", "set_scripts_folder"]
