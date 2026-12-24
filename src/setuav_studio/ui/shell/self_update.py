"""Replacing the running Studio with a newer release.

Only a Studio that is one thing to replace can do it: the one the Windows installer put
in its folder, and the Linux AppImage. Any other is updated by hand.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEventLoop, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from shiboken6 import delete

from setuav_studio.settings import app_data_dir
from setuav_studio.task import CancellationToken

DOWNLOADS = "https://github.com/Setuav/Studio/releases/download"
TIMEOUT_MS = 30000


class WindowsInstallation:
    """The Studio that the Windows installer put in ``folder``."""

    asset = "windows-x86_64.exe"

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def install(self, installer: Path) -> None:
        """Start ``installer``, for which Windows asks for administrator rights. It waits
        until Studio is closed.

        @throws OSError It did not start, as when the user refuses the rights.
        """
        if sys.platform == "win32":
            # The folder is the last argument and takes no quotes, whatever is in it.
            os.startfile(installer, "runas", f"/UPDATE /D={self.folder}")

    def restart(self) -> None:
        """Nothing to do: the installer starts the new Studio."""


class AppImage:
    """The Studio that runs from the AppImage at ``path``."""

    asset = "linux-x86_64.AppImage"

    def __init__(self, path: Path) -> None:
        self.path = path

    def install(self, downloaded: Path) -> None:
        """Put ``downloaded`` in the place of the AppImage, under the name it has. The
        running Studio goes on with the file it was started from.

        @throws OSError The new file could not be written; the old one is still there.
        """
        new = self.path.with_name(f".{self.path.name}.new")
        try:
            shutil.copyfile(downloaded, new)
            shutil.copymode(self.path, new)
            new.replace(self.path)
        finally:
            new.unlink(missing_ok=True)

    def restart(self) -> None:
        """Start the AppImage, without what the running one put in the environment."""
        environment = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
        environment.pop("LD_LIBRARY_PATH", None)
        if (libraries := environment.pop("LD_LIBRARY_PATH_ORIG", None)) is not None:
            environment["LD_LIBRARY_PATH"] = libraries
        subprocess.Popen([self.path], env=environment, start_new_session=True)


def installation() -> WindowsInstallation | AppImage | None:
    """How the running Studio is installed; None for one that cannot replace itself."""
    if not getattr(sys, "frozen", False):
        return None
    program = Path(sys.executable)
    if sys.platform == "win32":
        installed = (program.parent / "uninstall.exe").is_file()
        return WindowsInstallation(program.parent) if installed else None
    # A Studio started from another AppImage, such as a terminal, has that one's variables.
    image, mounted = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if not image or not mounted or not program.is_relative_to(Path(mounted).resolve()):
        return None
    return AppImage(Path(image)) if os.access(Path(image).parent, os.W_OK) else None


def download(release: str, asset: str, token: CancellationToken) -> Path:
    """The file ``asset`` of ``release``, checked against the checksum beside it. One that
    was downloaded before is not downloaded again.

    @throws OSError It could not be read or written, or is damaged.
    """
    name = f"setuav-studio-{release}-{asset}"
    url = f"{DOWNLOADS}/{release}/{name}"
    listed = bytearray()
    _read(f"{url}.sha256", token, lambda data, _size: listed.extend(data))
    checksum = listed.decode().partition(" ")[0].strip()

    path = _folder() / name
    if path.is_file():
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() == checksum:
                return path

    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{name}.part")
    digest = hashlib.sha256()
    shown = -1
    with part.open("wb") as file:

        def write(data: bytes, size: int) -> None:
            nonlocal shown
            file.write(data)
            digest.update(data)
            if size and (percent := file.tell() * 100 // size) != shown:
                shown = percent
                token.report_progress(percent, 100)

        _read(url, token, write)
    if digest.hexdigest() != checksum:
        part.unlink()
        raise OSError(f"The downloaded file is damaged: {name}")
    return part.replace(path)


def forget_downloads() -> None:
    """Remove what was downloaded. A file still in use, such as the installer that has
    just started Studio, stays until the next time."""
    shutil.rmtree(_folder(), ignore_errors=True)


def _folder() -> Path:
    return app_data_dir() / "updates"


def _read(url: str, token: CancellationToken, receive: Callable[[bytes, int], None]) -> None:
    """Give ``receive`` what is at ``url``, piece by piece, with its whole size in bytes,
    0 while that is not known. Runs on the thread of a task."""
    # Qt's network, as Python finds no certificates in every package.
    network = QNetworkAccessManager()
    try:
        request = QNetworkRequest(QUrl(url))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "Setuav-Studio")
        request.setTransferTimeout(TIMEOUT_MS)
        reply = network.get(request)
        events = QEventLoop(network)
        reply.readyRead.connect(events.quit)
        reply.finished.connect(events.quit)
        while True:
            token.check_cancelled()
            if data := bytes(reply.readAll().data()):
                size = reply.header(QNetworkRequest.KnownHeaders.ContentLengthHeader)
                receive(data, int(size or 0))
            elif reply.isFinished():
                break
            else:
                events.exec()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            raise OSError(reply.errorString())
    finally:
        # On the thread it was made on, with the reply and the loop, its children.
        delete(network)


__all__ = ["AppImage", "WindowsInstallation", "download", "forget_downloads", "installation"]
