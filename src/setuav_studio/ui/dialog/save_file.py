"""Asking for the file to write."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QFileDialog, QWidget

from .message import MessageDialog

translate = QCoreApplication.translate


def ask_save_file(
    parent: QWidget | None, title: str, initial: str, kind: str, suffix: str
) -> Path | None:
    """The file the user chooses to write, of the ``kind`` a file dialog takes, its name
    ending with ``suffix``; None when they choose none."""
    path, _ = QFileDialog.getSaveFileName(parent, title, initial, kind)
    if not path:
        return None
    if path.lower().endswith(suffix):
        return Path(path)
    file = Path(f"{path}{suffix}")
    if file.exists():  # The user was asked about the name as typed.
        MessageDialog.warning(
            parent,
            title,
            translate("save_file", "There is a {name} already.").format(name=file.name),
        )
        return None
    return file
