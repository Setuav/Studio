"""A project's outputs: what its output solvers made, files included.

An output is an entry of ``data["outputs"]``, by its id: ``{"name", "results"}``,
its results in the order they were made, each a solver result's dict. A
result's files are kept in the project's ``.suav`` file under
``outputs/<result id>/``, at the paths its ``artifacts`` and ``data_files``
give. Two outputs
may hold the same result, and so share its files.

While the project is open its output files are used from a local folder:
those a solver made this session, with what it left there besides its
artifacts, or those taken out of the ``.suav`` file when first asked for.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, is_zipfile

from setuav_studio.files import replacing

if TYPE_CHECKING:
    from setuav_studio.solver.results import SolverResult

    from .document import ProjectDocument

logger = logging.getLogger(__name__)

ARCHIVE_FOLDER = "outputs"


def outputs_of(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The outputs in project ``data`` by id, in the order they were made."""
    outputs = data.get("outputs")
    if not isinstance(outputs, dict):
        return {}
    return {str(k): o for k, o in outputs.items() if isinstance(o, dict)}


def result_dicts(output: dict[str, Any]) -> list[dict[str, Any]]:
    """The result dicts of ``output``, in the order they were made."""
    results = output.get("results")
    return [r for r in results if isinstance(r, dict)] if isinstance(results, list) else []


def kept_result_ids(data: dict[str, Any]) -> set[str]:
    """The ids of the results some output of project ``data`` holds."""
    return {str(r.get("id")) for o in outputs_of(data).values() for r in result_dicts(o)}


def kept_result_files(data: dict[str, Any]) -> dict[str, list[str]]:
    """The artifacts and data files of each result some output of project ``data``
    holds, by the result's id."""
    return {
        str(r.get("id")): [*(r.get("artifacts") or {}).values(), *(r.get("data_files") or [])]
        for o in outputs_of(data).values()
        for r in result_dicts(o)
    }


def _member_prefix(result_id: str) -> str:
    return f"{ARCHIVE_FOLDER}/{result_id}/"


def _artifact_files(folder: Path, artifacts: Iterable[str]) -> Iterator[Path]:
    """The files of ``artifacts``, paths in ``folder`` of a file or a whole folder."""
    for artifact in artifacts:
        path = folder / artifact
        if path.is_dir():
            yield from (p for p in sorted(path.rglob("*")) if p.is_file())
        elif path.is_file():
            yield path


class OutputFiles:
    """The local folders of an open project's output results, and keeping their
    files in its ``.suav`` file.

    Safe to use from a solver's thread: archive access is serialized.
    """

    def __init__(self, project: ProjectDocument) -> None:
        self._project = project
        self._root = tempfile.TemporaryDirectory(prefix="setuav-outputs-")
        self._lock = threading.Lock()
        self._deferred = False
        self._shared: Path | None = None

    def defer(self) -> None:
        """Write what is made from now on into the project's file only when it is saved:
        a script's project has what it made in its file only when the script saves it."""
        self._deferred = True

    def share(self, root: Path) -> None:
        """Use the local folders in ``root``, those of the same project open in another
        process, which keeps in the project's file what is made here."""
        self.defer()
        self._shared = root

    @property
    def root(self) -> Path:
        """The folder of the local folders."""
        return self._shared or Path(self._root.name)

    def _archive(self) -> Path | None:
        """The project's ``.suav`` file, or None while it has none: it is untitled,
        or not saved where its path names."""
        path = self._project.path
        return None if self._project.untitled or not is_zipfile(path) else path

    def new_folder(self) -> tuple[str, Path]:
        """A new result id and the empty local folder for its files."""
        from uuid import uuid4

        result_id = str(uuid4())
        folder = self.root / result_id
        folder.mkdir()
        return result_id, folder

    def folder(self, result_id: str) -> Path:
        """The local folder of result ``result_id``'s files, taken out of the
        project's file the first time; empty when it holds none."""
        folder = self.root / result_id
        with self._lock:
            if folder.is_dir():
                return folder
            folder.mkdir()
            path = self._archive()
            if path is None:
                return folder
            prefix = _member_prefix(result_id)
            with ZipFile(path) as archive:
                for info in archive.infolist():
                    if info.filename.startswith(prefix) and not info.is_dir():
                        target = folder / info.filename[len(prefix) :]
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(info) as source, target.open("wb") as out:
                            shutil.copyfileobj(source, out)
            return folder

    def keep(self, result: SolverResult) -> None:
        """Write the artifacts and data files of ``result``, made in its local
        folder, into the project's file now; an untitled project's at its first
        save, a deferred one's at its next, as when they cannot be written now, and a
        read-only one's never."""
        with self._lock:
            path = self._archive()
            if path is None or self._deferred or self._project.read_only:
                return
            try:
                self._append(path, result.id, [*result.artifacts.values(), *result.data_files])
            except (OSError, BadZipFile) as exc:
                logger.warning("The files of %s wait for the next save: %s", result.name, exc)

    def _append(self, path: Path, result_id: str, artifacts: list[str]) -> None:
        folder = self.root / result_id
        prefix = _member_prefix(result_id)
        with replacing(path) as written:
            shutil.copyfile(path, written)
            with ZipFile(written, "a", compression=ZIP_DEFLATED) as archive:
                present = set(archive.namelist())
                for file in _artifact_files(folder, artifacts):
                    member = prefix + file.relative_to(folder).as_posix()
                    if member not in present:
                        archive.write(file, member)

    def write_into(
        self, destination: ZipFile, source: ZipFile | None, kept: dict[str, list[str]]
    ) -> None:
        """Write the files ``kept`` of results, by their ids, into ``destination``, a new
        ``.suav`` file: those in ``source``, the project's file, and those only in the
        local folders. Called by saving, which drops the files of results no output
        holds anymore."""
        with self._lock:
            written: set[str] = set()
            if source is not None:
                for info in source.infolist():
                    parts = info.filename.split("/")
                    if parts[0] == ARCHIVE_FOLDER and len(parts) > 2 and parts[1] in kept:
                        destination.writestr(info, source.read(info.filename))
                        written.add(info.filename)
            for result_id, artifacts in kept.items():
                folder = self.root / result_id
                prefix = _member_prefix(result_id)
                for file in _artifact_files(folder, artifacts):
                    member = prefix + file.relative_to(folder).as_posix()
                    if member not in written:
                        destination.write(file, member)

    def close(self) -> None:
        """Remove the local folders; the project is closed."""
        self._root.cleanup()
