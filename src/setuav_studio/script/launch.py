"""Running a script for Studio, in a process of its own on a copy of the project."""

from __future__ import annotations

import codecs
import json
import os
import queue
import subprocess
import tempfile
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .execution import Failure

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument
    from setuav_studio.task import CancellationToken


@dataclass(frozen=True)
class Ended:
    """How a script's run ended: ``failure`` is None when it got to its end."""

    failure: Failure | None = None
    #: What it changed in the project, for ``apply_json_changes``.
    changes: tuple[list[Any], ...] = ()
    #: Whether it asked for the project to be saved.
    saves: bool = False


def asked_of(project: ProjectDocument, script: str, text: str, folder: Path) -> str:
    """What :func:`run_apart` runs: ``text``, the script ``script`` of ``folder``, on
    ``project`` as it is now."""
    from setuav_studio.project.document import project_json

    return project_json(
        {
            "script": script,
            "text": text,
            "file": str(folder / script.partition("/")[2]),
            "path": str(project.path),
            "untitled": project.untitled,
            "data": project.data,
            "outputs": str(project.output_files.root),
        }
    )


def run_apart(
    asked: str, folder: Path, on_output: Callable[[str], None], token: CancellationToken
) -> Ended:
    """Run what is ``asked`` in a process that works in ``folder``, giving what it prints
    to ``on_output`` as it comes, until the script ends; ``token`` stops it.

    The process may go on after that, with the windows of the script's charts.
    """
    from setuav_studio.plugin import module_command

    mark = f"\x1e{uuid.uuid4().hex}"
    with tempfile.TemporaryDirectory(prefix="setuav-script-") as exchange:
        file = Path(exchange) / "script.json"
        file.write_text(asked, encoding="utf-8")
        process = subprocess.Popen(
            module_command("setuav_studio.cli.job", "script", str(file), mark),
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        chunks: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        ended = threading.Event()
        threading.Thread(target=_read, args=(process, chunks, ended), daemon=True).start()
        try:
            if _output_to_mark(chunks, mark, on_output, token):
                given: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
            else:
                code = process.wait()
                given = {"failure": {"message": f"The script's process ended with code {code}"}}
        except BaseException:
            process.kill()
            raise
        finally:
            ended.set()
    if "failure" in given:
        return Ended(Failure(**given["failure"]))
    return Ended(None, tuple(given["changes"]), given["saves"])


def _read(
    process: subprocess.Popen[bytes],
    chunks: queue.SimpleQueue[bytes | None],
    ended: threading.Event,
) -> None:
    """Put what ``process`` prints in ``chunks`` until the script ``ended``, then drop it,
    to the end of the process."""
    assert process.stdin is not None and process.stdout is not None
    with process.stdin, process.stdout:
        while chunk := os.read(process.stdout.fileno(), 65536):
            if not ended.is_set():
                chunks.put(chunk)
        process.wait()
    chunks.put(None)


def _output_to_mark(
    chunks: queue.SimpleQueue[bytes | None],
    mark: str,
    on_output: Callable[[str], None],
    token: CancellationToken,
) -> bool:
    """Give the text of ``chunks`` to ``on_output`` up to ``mark``; False when they end
    without it."""
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    kept = ""
    while True:
        try:
            chunk = chunks.get(timeout=0.1)
        except queue.Empty:
            token.check_cancelled()
            continue
        token.check_cancelled()
        kept += decoder.decode(chunk or b"", final=chunk is None)
        text, marked, _ = kept.partition(mark)
        if not marked and chunk is not None and mark[0] in kept:
            # What may be the start of the mark waits for the rest of it.
            text = kept[: kept.rindex(mark[0])]
        kept = kept[len(text) :]
        if text:
            on_output(text)
        if marked or chunk is None:
            return bool(marked)


__all__ = ["Ended", "asked_of", "run_apart"]
