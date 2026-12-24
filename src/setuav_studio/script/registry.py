"""The scripts registered with Studio, which run on any project, and the scripts of
projects this computer knows."""

from __future__ import annotations

import ast
import hashlib
from collections.abc import Iterable
from pathlib import Path

from setuav_studio.settings import app_data_dir, load_settings, save_settings

_REGISTERED_KEY = "scripts/registered"
_KNOWN_KEY = "scripts/known"
# As many texts are remembered; one that was forgotten is asked about again.
_KNOWN_LIMIT = 300


def scripts_folder() -> Path:
    """Where the user's scripts are saved unless they choose another folder; it is there."""
    folder = app_data_dir() / "scripts"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def registered_files() -> list[Path]:
    """The files of the registered scripts, wherever the user keeps them; one may be
    gone since."""
    return [Path(file) for file in load_settings().get(_REGISTERED_KEY, [])]


def set_registered_files(files: Iterable[Path]) -> None:
    save_settings({_REGISTERED_KEY: [str(file) for file in files]})


def description_of(file: Path) -> str:
    """The first line of what the script ``file`` says of itself, its docstring."""
    try:
        text = ast.get_docstring(ast.parse(file.read_text(encoding="utf-8")))
    except (OSError, SyntaxError, ValueError):
        return ""
    return text.partition("\n")[0] if text else ""


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def is_known(text: str) -> bool:
    """Whether a script of ``text`` ran on this computer."""
    return _digest(text) in load_settings().get(_KNOWN_KEY, [])


def make_known(text: str) -> None:
    """Remember that the user ran a script of ``text`` here."""
    known = [each for each in load_settings().get(_KNOWN_KEY, []) if each != _digest(text)]
    save_settings({_KNOWN_KEY: [*known, _digest(text)][-_KNOWN_LIMIT:]})


__all__ = [
    "description_of",
    "is_known",
    "make_known",
    "registered_files",
    "scripts_folder",
    "set_registered_files",
]
