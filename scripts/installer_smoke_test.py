"""Install Studio on Windows over an installed version, as an update does."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

TIMEOUT_SECONDS = 600


def _install(installer: Path, folder: Path) -> int:
    # The folder is the last argument and takes no quotes: the installer reads
    # the rest of the command line as its path.
    command = f'"{installer}" /S /D={folder}'
    return subprocess.run(command, timeout=TIMEOUT_SECONDS, check=False).returncode


def _check_project_files_open_with(program: Path) -> None:
    import winreg

    kind = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, ".suav")
    command = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, rf"{kind}\shell\open\command")
    if command.lower() != f'"{program}" "%1"'.lower():
        raise SystemExit(f"Windows opens .suav files with {command!r}")


def main() -> int:
    installer, folder = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    program = folder / "Setuav Studio.exe"
    left_over = folder / "_internal" / "left-over.txt"

    if _install(installer, folder) != 0 or not program.is_file():
        raise SystemExit(f"The installer did not install {program}")
    _check_project_files_open_with(program)

    left_over.write_text("of the version before", "utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        running = subprocess.Popen(
            [str(program)], env={**os.environ, "SETUAV_STUDIO_DATA_DIR": data}
        )
        try:
            if _install(installer, folder) == 0:
                raise SystemExit("The installer went ahead while Studio was running")
            if not left_over.is_file():
                raise SystemExit("The installer removed files of a running Studio")
        finally:
            running.kill()
            running.wait()

    if _install(installer, folder) != 0 or not program.is_file():
        raise SystemExit("The installer did not install over the version before")
    if left_over.exists():
        raise SystemExit("The installer left files of the version before")
    print(f"Installer smoke test passed: {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
