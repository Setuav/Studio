"""Running a script in this process, on a project or on none."""

from __future__ import annotations

import io
import json
import os
import queue
import sys
import threading
import traceback
import types
import warnings
from copy import deepcopy
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, TextIO

from .active import Run, begin, settle


@dataclass(frozen=True)
class Failure:
    """Why a script did not run to its end."""

    message: str
    #: The line of the script that failed, None when none of its did.
    line: int | None = None
    #: The whole traceback, that of Studio's own code included.
    details: str = ""

    def __str__(self) -> str:
        return self.message if self.line is None else f"line {self.line}: {self.message}"


def execute(text: str, file: Path, run: Run | None) -> Failure | None:
    """Run the script ``text`` of ``file`` to its end, as ``run``; None when it gets
    there. What the script saved in the project before goes first."""
    if run is not None:
        begin(run)
    module = types.ModuleType("__main__")
    module.__file__ = str(file)
    sys.modules["__main__"] = module
    sys.path.insert(0, str(file.parent))
    warnings.formatwarning = _said_of(file)
    try:
        exec(compile(text, str(file), "exec", dont_inherit=True), module.__dict__)
    except SystemExit as end:
        if end.code in (None, 0):
            return None
        said = f"It ended with code {end.code}" if isinstance(end.code, int) else str(end.code)
        return Failure(said, _line_in(file, end))
    except Exception as error:
        said = error.msg if isinstance(error, SyntaxError) else str(error)
        name = type(error).__name__
        details = "".join(traceback.format_exception(error))
        return Failure(f"{name}: {said}" if said else name, _line_in(file, error), details)
    return None


def _said_of(file: Path) -> Any:
    """How a warning is printed: one at a line of the script ``file`` as a failure is."""
    usual = warnings.formatwarning

    def said(message: Any, category: Any, where: str, line: int, source: Any = None) -> str:
        if where == str(file):
            return f"Warning, line {line}: {message}\n"
        return usual(message, category, where, line, source)

    return said


def _line_in(file: Path, error: BaseException) -> int | None:
    """The line of the script ``file`` that ``error`` is of."""
    if isinstance(error, SyntaxError) and error.filename == str(file):
        return error.lineno
    lines = [
        line
        for frame, line in traceback.walk_tb(error.__traceback__)
        if frame.f_code.co_filename == str(file)
    ]
    return lines[-1] if lines else None


def _take_input() -> int:
    """The pipe that is the input of this process, whose input is empty from now on.

    On Windows a library may hang as it loads while a read of the standard input waits.
    """
    pipe = os.dup(0)
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)
    os.close(empty)
    if sys.platform == "win32":
        import ctypes
        import msvcrt

        # Libraries ask Windows for the standard input, which ``dup2`` does not tell.
        standard_input = ctypes.c_void_p(msvcrt.get_osfhandle(0))
        if not ctypes.WinDLL("kernel32", use_last_error=True).SetStdHandle(-10, standard_input):
            raise ctypes.WinError(ctypes.get_last_error())
    return pipe


def end_with_parent(typed: queue.SimpleQueue[str] | None = None) -> threading.Event:
    """End this process when the one that started it does, or closes the pipe that is
    the input here; not once the event given is set. ``typed`` gets the lines written to
    that pipe."""
    done = threading.Event()
    pipe = _take_input()

    def wait() -> None:
        kept = b""
        while given := os.read(pipe, 65536):
            *lines, kept = (kept + given).split(b"\n")
            if typed is not None:
                for line in lines:
                    typed.put(f"{line.decode()}\n")
        if not done.is_set():
            os._exit(1)

    threading.Thread(target=wait, daemon=True).start()
    return done


#: What follows the mark in the output of a script Studio runs: that the script waits for
#: a line, or has ended.
ASKS, ENDED = "?", "."


class _Typed(io.TextIOBase):
    """The input of a script Studio runs: the lines the user types under its output, each
    asked for with ``mark``."""

    def __init__(self, lines: queue.SimpleQueue[str], mark: str, output: TextIO) -> None:
        self._lines = lines
        self._mark = mark
        self._output = output

    def readline(self, _size: int | None = -1, /) -> str:
        print(self._mark, end=ASKS, file=self._output, flush=True)
        return self._lines.get()


def run_for_studio(file: Path, mark: str) -> None:
    """Run the script Studio wrote to ``file`` on a copy of its project, and write there
    what the script changed, or why it failed; then print ``mark``, as it does each time
    the script asks for a line.

    The process goes on as long as the windows of the script's charts are open.
    """
    from setuav_studio.api.undo import changes_as_json
    from setuav_studio.project.document import project_json

    from .project import Project

    # One stream, so what the script prints and its warnings come in their order.
    sys.stdout = sys.stderr = output = open(  # noqa: SIM115
        1, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False
    )
    typed: queue.SimpleQueue[str] = queue.SimpleQueue()
    done = end_with_parent(typed)
    sys.stdin = _Typed(typed, mark, output)
    asked: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
    project = Project.of(Path(asked["path"]), asked["data"], untitled=asked["untitled"])
    project.document.output_files.share(Path(asked["outputs"]))
    before = deepcopy(project.document.data)
    run = Run(project, asked["script"], in_studio=True)
    failure = execute(asked["text"], Path(asked["file"]), run)
    if failure is None:
        settle(run)
        changes = changes_as_json(before, project.document.data)
        given = {"changes": changes, "saves": run.saves}
    else:
        given = {"failure": asdict(failure)}
    file.write_text(project_json(given), encoding="utf-8")
    done.set()
    print(mark, end=ENDED, file=output, flush=True)


__all__ = ["ASKS", "ENDED", "Failure", "end_with_parent", "execute", "run_for_studio"]
