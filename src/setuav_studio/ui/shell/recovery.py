"""The open project's unsaved changes, kept for after a crash."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from PySide6.QtCore import QLockFile

from setuav_studio.project import ProjectDocument, open_project
from setuav_studio.project.document import write_project_json
from setuav_studio.settings import app_data_dir

# The member of a recovery file that says which project it is of.
_ORIGIN = "recovery.json"


def _folder() -> Path:
    return app_data_dir() / "recovery"


def _lock_of(path: Path) -> QLockFile:
    """The lock a Studio holds while it runs and ``path`` is its recovery file."""
    lock = QLockFile(str(path.with_suffix(".lock")))
    # Free only once the Studio that holds it is gone, however long it runs.
    lock.setStaleLockTime(0)
    return lock


class RecoveryFile:
    """The unsaved project of this running Studio, in a ``.suav`` file among Studio's
    data; the project's own file is not touched. The files of outputs are not in it."""

    def __init__(self) -> None:
        self._path = _folder() / f"{uuid4()}.suav"
        self._lock = _lock_of(self._path)

    def keep(self, project: ProjectDocument) -> None:
        """Write ``project`` as it is now."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._lock.isLocked() and not self._lock.tryLock(0):
            raise OSError(f"Cannot lock the recovery file {self._path}")
        temporary = self._path.with_suffix(".tmp")
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            write_project_json(archive, project.data)
            origin = {
                "path": str(project.path),
                "untitled": project.untitled,
                "file_checksum": project.file_checksum,
            }
            archive.writestr(_ORIGIN, json.dumps(origin))
        temporary.replace(self._path)

    def clear(self) -> None:
        """Remove what was kept: the project is saved, or closed."""
        self._path.unlink(missing_ok=True)
        self._lock.unlock()


def left_over() -> list[Path]:
    """The recovery files of Studios that ended without closing, the last one first."""
    found = []
    for path in _folder().glob("*.suav"):
        lock = _lock_of(path)
        if lock.tryLock(0):
            lock.unlock()
            found.append(path)
    return sorted(found, key=lambda path: path.stat().st_mtime, reverse=True)


def read_recovery(path: Path) -> ProjectDocument:
    """The project kept in the recovery file ``path``, under its own name.

    @throws ProjectOpenError The file cannot be read by this Studio.
    """
    project = open_project(path, recompute=False)
    with ZipFile(path) as archive:
        origin = json.loads(archive.read(_ORIGIN))
    project.path = Path(origin["path"])
    project.untitled = origin["untitled"]
    project.file_checksum = origin.get("file_checksum")
    return project


__all__ = ["RecoveryFile", "left_over", "read_recovery"]
