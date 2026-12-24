"""Scripts in VS Code: starting it on a folder it completes them in."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

# Where it is when its command is not on the path.
_PLACES = (
    "~/AppData/Local/Programs/Microsoft VS Code/bin/code.cmd",
    "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
)
# The stubs stand for a Studio that the Python of VS Code need not have.
_SETTINGS = '{\n  "reportMissingModuleSource": false\n}\n'


def find_vscode() -> str | None:
    """The command of VS Code; None when it is not installed."""
    places = (Path(place).expanduser() for place in _PLACES)
    return shutil.which("code") or next((str(each) for each in places if each.exists()), None)


def start_vscode(command: str, folder: Path, file: Path) -> None:
    """Open ``folder`` in VS Code with ``file``."""
    settings = folder / "pyrightconfig.json"
    if not settings.exists():
        settings.write_text(_SETTINGS, encoding="utf-8")
    environment = dict(os.environ)
    if getattr(sys, "frozen", False) and sys.platform == "linux":
        # The packaged Studio's libraries are not for other programs.
        environment.pop("LD_LIBRARY_PATH", None)
        if original := environment.pop("LD_LIBRARY_PATH_ORIG", None):
            environment["LD_LIBRARY_PATH"] = original
    subprocess.Popen(
        [command, str(folder), str(file)],
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


__all__ = ["find_vscode", "start_vscode"]
