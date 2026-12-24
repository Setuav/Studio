"""Telling the user that a newer Studio is out."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from packaging.version import InvalidVersion, Version
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from setuav_studio.plugin.sources import studio_version
from setuav_studio.settings import load_settings, save_settings
from setuav_studio.ui.dialog.message import MessageDialog

if TYPE_CHECKING:
    from setuav_studio.ui.shell.window import MainWindow

logger = logging.getLogger(__name__)

RELEASES_PAGE = "https://github.com/Setuav/Studio/releases"
RELEASES_LIST = "https://api.github.com/repos/Setuav/Studio/releases?per_page=20"
CHECK_INTERVAL = timedelta(days=1)
TIMEOUT_MS = 15000
_CHECKED_KEY = "updates/checked"
_RELEASE_KEY = "updates/release"


def newest_release(tags: list[str], current: str) -> str | None:
    """The tag of the newest release after version ``current``, None when there is none.

    Release candidates count only for someone who runs one.
    """
    installed = Version(current)
    newer: dict[Version, str] = {}
    for tag in tags:
        try:
            version = Version(tag)
        except InvalidVersion:
            continue
        if version > installed and (installed.is_prerelease or not version.is_prerelease):
            newer[version] = tag
    return newer[max(newer)] if newer else None


class UpdateNotifier(QObject):
    """Looks for a newer Studio, once a day by itself and whenever it is asked.

    A release it finds is remembered, and stays on a button in the status bar
    until Studio is updated. Nothing is downloaded: the user gets the page of
    the release. A check nobody asked for fails without a word but in the log.
    """

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._network = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._asked = False
        self._release: str | None = None

    def start(self) -> None:
        """Show the release found before, and look again when the last look is a day old."""
        stored = load_settings()
        self._show_release(newest_release([str(stored.get(_RELEASE_KEY))], studio_version()))
        if _is_due(stored.get(_CHECKED_KEY)):
            self._look()

    def check(self) -> None:
        """Look now, and tell the result whatever it is."""
        self._asked = True
        self._window.status_manager.show_status_message("Checking for updates…", timeout_ms=0)
        self._look()

    def open(self) -> None:
        """Tell which release is out, and offer its page."""
        if self._release is None:
            return
        answer = MessageDialog.question(
            self._window,
            "Updates",
            f"Setuav Studio {Version(self._release)} is available; you have {studio_version()}.",
            MessageDialog.StandardButton.Open | MessageDialog.StandardButton.Close,
            MessageDialog.StandardButton.Open,
            button_labels={MessageDialog.StandardButton.Open: "Open Download Page"},
        )
        if answer == MessageDialog.StandardButton.Open:
            QDesktopServices.openUrl(QUrl(f"{RELEASES_PAGE}/tag/{self._release}"))

    def _look(self) -> None:
        if self._reply is not None:
            return
        request = QNetworkRequest(QUrl(RELEASES_LIST))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "Setuav-Studio")
        request.setTransferTimeout(TIMEOUT_MS)
        self._reply = self._network.get(request)
        self._reply.finished.connect(self._on_reply)

    def _on_reply(self) -> None:
        reply, self._reply = self._reply, None
        assert reply is not None
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self._finish(reply.errorString())
            return
        try:
            tags = [
                str(release["tag_name"]) for release in json.loads(bytes(reply.readAll().data()))
            ]
        except (ValueError, KeyError, TypeError) as exc:
            self._finish(f"GitHub's answer is not a list of releases ({exc!r})")
            return
        self._show_release(newest_release(tags, studio_version()))
        save_settings(
            {_CHECKED_KEY: datetime.now(UTC).isoformat(), _RELEASE_KEY: self._release or ""}
        )
        self._finish(None)

    def _finish(self, error: str | None) -> None:
        """End a look, telling its result when it was asked for."""
        asked, self._asked = self._asked, False
        if error is not None:
            logger.info("Could not check for updates: %s", error)
        if not asked:
            return
        self._window.status_manager.clear_status_message()
        if error is not None:
            MessageDialog.warning(self._window, "Updates", f"Could not check for updates:\n{error}")
        elif self._release is None:
            MessageDialog.information(
                self._window, "Updates", f"Setuav Studio {studio_version()} is up to date."
            )
        else:
            self.open()

    def _show_release(self, tag: str | None) -> None:
        self._release = tag
        self._window.status_manager.show_updates(
            f"Setuav Studio {Version(tag)} is available" if tag is not None else None
        )


def _is_due(checked: object) -> bool:
    """Whether the last look, stored as ``checked``, is a day old or was never made."""
    try:
        last = datetime.fromisoformat(str(checked))
        return not timedelta(0) <= datetime.now(UTC) - last < CHECK_INTERVAL
    except (ValueError, TypeError):
        return True


__all__ = ["RELEASES_PAGE", "UpdateNotifier", "newest_release"]
