"""Running a script for Studio, in a process of its own on a copy of the project."""

from __future__ import annotations

import codecs
import contextlib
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

from .execution import ASKS, ENDED, Failure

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


def asked_of(project: ProjectDocument, script: str, text: str, file: Path) -> str:
    """What :func:`run_apart` runs: ``text``, the code of ``script``, as of ``file``, on
    ``project`` as it is now."""
    from setuav_studio.project.document import project_json

    return project_json(
        {
            "script": script,
            "text": text,
            "file": str(file),
            "path": str(project.path),
            "untitled": project.untitled,
            "data": project.data,
            "outputs": str(project.output_files.root),
        }
    )


#: What a run waits for: what the script prints, as bytes, up to None at the end of its
#: process, and the lines the user types for it.
Exchange = queue.SimpleQueue[bytes | str | None]


def run_apart(
    asked: str,
    folder: Path,
    exchange: Exchange,
    on_output: Callable[[str, bool], None],
    token: CancellationToken,
) -> Ended:
    """Run what is ``asked`` in a process that works in ``folder``, until the script ends;
    ``token`` stops it. ``on_output`` gets what it prints as it comes, and whether it then
    waits for a line, which is to be put in ``exchange``.

    The process may go on after that, with the windows of the script's charts.
    """
    from setuav_studio.plugin import module_command

    mark = f"\x1e{uuid.uuid4().hex}"
    with tempfile.TemporaryDirectory(prefix="setuav-script-") as own:
        file = Path(own) / "script.json"
        file.write_text(asked, encoding="utf-8")
        process = subprocess.Popen(
            module_command("setuav_studio.cli.job", "script", str(file), mark),
            cwd=folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        ended = threading.Event()
        threading.Thread(target=_read, args=(process, exchange, ended), daemon=True).start()
        try:
            if _output_to_end(process, exchange, mark, on_output, token):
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


def _read(process: subprocess.Popen[bytes], exchange: Exchange, ended: threading.Event) -> None:
    """Put what ``process`` prints in ``exchange`` until the script ``ended``, then drop it,
    to the end of the process."""
    assert process.stdin is not None and process.stdout is not None
    with process.stdin, process.stdout:
        while chunk := os.read(process.stdout.fileno(), 65536):
            if not ended.is_set():
                exchange.put(chunk)
        process.wait()
    exchange.put(None)


def _output_to_end(
    process: subprocess.Popen[bytes],
    exchange: Exchange,
    mark: str,
    on_output: Callable[[str, bool], None],
    token: CancellationToken,
) -> bool:
    """Give ``on_output`` what the script prints up to its end, and ``process`` what the
    user types; False when the process ends without the mark of the script's end."""
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    kept = ""
    while True:
        try:
            given = exchange.get(timeout=0.1)
        except queue.Empty:
            token.check_cancelled()
            continue
        token.check_cancelled()
        if isinstance(given, str):
            _type(process, given)
            continue
        kept += decoder.decode(given or b"", final=given is None)
        while mark in kept[:-1]:
            text, _, kept = kept.partition(mark)
            sign, kept = kept[0], kept[1:]
            if text or sign == ASKS:
                on_output(text, sign == ASKS)
            if sign == ENDED:
                return True
        # What may be the start of a mark waits for the rest of it.
        ready = len(kept) if given is None or mark[0] not in kept else kept.rindex(mark[0])
        text, kept = kept[:ready], kept[ready:]
        if text:
            on_output(text, False)
        if given is None:
            return False


def _type(process: subprocess.Popen[bytes], line: str) -> None:
    assert process.stdin is not None
    # A process that has just ended takes no line; its end is what comes next.
    with contextlib.suppress(OSError, ValueError):
        process.stdin.write(f"{line}\n".encode())
        process.stdin.flush()


__all__ = ["Ended", "Exchange", "asked_of", "run_apart"]
