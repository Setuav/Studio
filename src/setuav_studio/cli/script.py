"""``setuav-studio script``: runs a script without the user interface."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from setuav_studio.operations import OperationError
from setuav_studio.project.scripts import script_id


def main(argv: Sequence[str]) -> int:
    """Run ``setuav-studio script`` with ``argv``; return the process exit code. The
    process ends once the windows of the script's charts are closed."""
    from setuav_studio.script.active import Run
    from setuav_studio.script.execution import execute
    from setuav_studio.script.project import Project

    parser = argparse.ArgumentParser(
        prog="setuav-studio script",
        description="Run a Python script on a project. The project's file changes only when "
        "the script saves it.",
    )
    parser.add_argument("script", type=Path, metavar="SCRIPT.py")
    parser.add_argument(
        "project",
        nargs="?",
        type=Path,
        metavar="PROJECT.suav",
        help="what Project.active() is in the script",
    )
    arguments = parser.parse_args(argv)
    file = arguments.script.expanduser().resolve()
    try:
        text = file.read_text(encoding="utf-8")
        given = None if arguments.project is None else Project.open(arguments.project)
    except (OSError, UnicodeError, OperationError) as error:
        print(error, file=sys.stderr)
        return 1
    run = None if given is None else Run(given, script_id(file.name, registered=True))
    failure = execute(text, file, run)
    if failure is not None:
        sys.stdout.flush()
        print(f"{file.name}, {failure}", file=sys.stderr)
        return 1
    return 0
