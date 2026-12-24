"""Let an installed Studio update itself, and require that the new one starts.

It takes the program, installed on Windows or an AppImage on Linux, and the file of the
release it updates to. A plugin in the program presses the buttons.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from textwrap import dedent

TIMEOUT_SECONDS = 300
RELEASE = "v99.0.0"
PROJECT = """
    [project]
    name = "update-smoke"
    version = "1.0.0"

    [project.entry-points."setuav_studio.plugins"]
    "org.setuav.update-smoke" = "update_smoke:Plugin"
"""
# The Studio started first updates itself; the one after it only says that it runs.
PLUGIN = """
    import os
    import time
    from pathlib import Path

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from setuav_studio.ui.dialog.message import MessageDialog
    from setuav_studio.ui.shell import MainWindow, self_update

    LOG = Path({log!r})


    def say(text):
        with LOG.open("a", encoding="utf-8") as file:
            file.write(f"{{time.strftime('%H:%M:%S')}} {{text}}\\n")


    def answer(dialog):
        say(dialog.message_label.text())
        buttons = MessageDialog.StandardButton
        for button in (buttons.Open, buttons.Yes):
            if dialog.button_box.button(button) is not None:
                return button
        return buttons.Close


    def update():
        (window,) = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow)]
        window.status_manager.updates_button.click()


    class Plugin:
        id = "org.setuav.update-smoke"

        def activate(self, api):
            first = not LOG.exists()
            say(f"started {{os.getpid()}}")
            if first:
                self_update.DOWNLOADS = {downloads!r}
                MessageDialog.run = answer
                QTimer.singleShot(3000, update)

        def deactivate(self, api):
            pass
"""


def _said(log: Path) -> str:
    return log.read_text("utf-8") if log.exists() else ""


def _started(log: Path) -> list[int]:
    """The Studios with the plugin that were started, by process id."""
    lines = [line.split() for line in _said(log).splitlines()]
    return [int(words[2]) for words in lines if words[1] == "started"]


def _running() -> list[int]:
    """The Studios that run on Windows, by process id."""
    listed = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Setuav Studio.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = [line.split('","') for line in listed.splitlines() if line.startswith('"')]
    return [int(row[1]) for row in rows]


def _wait_for(what: str, happened: Callable[[], object], log: Path) -> None:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while not happened():
        if time.monotonic() > deadline:
            raise SystemExit(f"{what} did not happen. Studio said:\n{_said(log)}")
        time.sleep(0.5)
    with log.open("a", encoding="utf-8") as file:
        file.write(f"{time.strftime('%H:%M:%S')} {what}\n")


def main() -> int:
    program, new = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    windows = os.name == "nt"
    left_over = program.parent / "_internal" / "left-over.txt"
    uninstaller = program.parent / "uninstall.exe"

    with tempfile.TemporaryDirectory(
        prefix="setuav-update-smoke-", ignore_cleanup_errors=True
    ) as temporary:
        folder = Path(temporary)
        release = folder / "releases" / RELEASE
        release.mkdir(parents=True)
        asset = "windows-x86_64.exe" if windows else "linux-x86_64.AppImage"
        file = release / f"setuav-studio-{RELEASE}-{asset}"
        file.write_bytes(new.read_bytes())
        checksum = hashlib.sha256(file.read_bytes()).hexdigest()
        file.with_name(f"{file.name}.sha256").write_text(f"{checksum}  {file.name}\n", "utf-8")
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(SimpleHTTPRequestHandler, directory=str(release.parent)),
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()

        log = folder / "log.txt"
        plugin = folder / "plugin"
        (plugin / "src" / "update_smoke").mkdir(parents=True)
        (plugin / "pyproject.toml").write_text(dedent(PROJECT), "utf-8")
        (plugin / "src" / "update_smoke" / "__init__.py").write_text(
            dedent(PLUGIN).format(log=str(log), downloads=f"http://127.0.0.1:{server.server_port}"),
            "utf-8",
        )
        data = folder / "data"
        data.mkdir()
        settings = {
            "plugins/development_folders": [str(plugin)],
            "updates/checked": datetime.now(UTC).isoformat(),
            "updates/release": RELEASE,
        }
        (data / "settings.json").write_text(json.dumps(settings), "utf-8")

        if windows:
            left_over.write_text("of the version before", "utf-8")
            installed = uninstaller.stat().st_mtime
        old = subprocess.Popen(
            [str(program)], env={**os.environ, "SETUAV_STUDIO_DATA_DIR": str(data)}
        )
        try:
            _wait_for("The end of the old Studio", lambda: old.poll() is not None, log)
            if windows:
                _wait_for("The removal of the old files", lambda: not left_over.exists(), log)
                # The installer writes it after the files of Studio.
                _wait_for(
                    "The end of the installation",
                    lambda: uninstaller.exists() and uninstaller.stat().st_mtime > installed,
                    log,
                )
                # Explorer starts the new one, without this script's data folder.
                _wait_for("The start of the new Studio", _running, log)
            else:
                _wait_for("The start of the new Studio", lambda: len(_started(log)) == 2, log)
                if program.read_bytes() != new.read_bytes():
                    raise SystemExit("The AppImage is not the new one")
        finally:
            old.kill()
            for process in _running() if windows else _started(log)[1:]:
                os.kill(process, 9)
            server.shutdown()
        print(_said(log))
    print(f"Update smoke test passed: {program}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
