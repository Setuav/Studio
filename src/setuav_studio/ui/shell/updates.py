"""Telling the user that a newer Studio, or newer plugins, are out."""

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
_PLUGINS_KEY = "updates/plugins"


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
    """Looks for a newer Studio and newer versions of the installed plugins, once a day by
    itself and whenever it is asked.

    What it finds is remembered, and stays on a button in the status bar until
    it is updated. Nothing is installed: the user gets the page of the release
    and the Plugin Manager. A check nobody asked for fails without a word but
    in the log.
    """

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._network = QNetworkAccessManager(self)
        self._looking = False
        self._asked = False
        self._release: str | None = None
        self._plugins: dict[str, str] = {}

    def start(self) -> None:
        """Show what was found before, and look again when the last look is a day old."""
        stored = load_settings()
        self._release = newest_release([str(stored.get(_RELEASE_KEY))], studio_version())
        plugins = stored.get(_PLUGINS_KEY)
        self._plugins = plugins if isinstance(plugins, dict) else {}
        self.refresh()
        if _is_due(stored.get(_CHECKED_KEY)):
            self._look()

    def check(self) -> None:
        """Look now, and tell the result whatever it is."""
        self._asked = True
        self._window.status_manager.show_status_message("Checking for updates…", timeout_ms=0)
        self._look()

    def newer_plugins(self) -> dict[str, str]:
        """The versions found of the installed plugin packages that are newer than theirs."""
        manager = self._window.action_manager.plugin_manager
        if manager is None or not self._plugins:
            return {}
        return {
            package.name: self._plugins[package.name]
            for package in manager.environment.packages()
            if package.name in self._plugins
            and Version(self._plugins[package.name]) > Version(package.version)
        }

    def refresh(self) -> None:
        """Show the button in the status bar while something found is not installed yet."""
        self._window.status_manager.show_updates("\n".join(self._found()) or None)

    def open(self) -> None:
        """Tell what is out, and offer the page of the release and the Plugin Manager."""
        buttons = MessageDialog.StandardButton
        shown = buttons.Close
        if self.newer_plugins():
            shown |= buttons.Apply
        if self._release is not None:
            shown |= buttons.Open
        answer = MessageDialog.question(
            self._window,
            "Updates",
            "\n".join(self._found()),
            shown,
            buttons.Open if self._release is not None else buttons.Apply,
            button_labels={
                buttons.Open: "Open Download Page",
                buttons.Apply: "Open Plugin Manager",
            },
        )
        if answer == buttons.Open:
            QDesktopServices.openUrl(QUrl(f"{RELEASES_PAGE}/tag/{self._release}"))
        elif answer == buttons.Apply:
            self._window.action_manager.open_plugin_manager()

    def _found(self) -> list[str]:
        """What was found and is not installed yet, a line each."""
        lines = [
            f"{name} {version} is available." for name, version in self.newer_plugins().items()
        ]
        if self._release is not None:
            version = Version(self._release)
            lines.insert(0, f"Setuav Studio {version} is available; you have {studio_version()}.")
        return lines

    def _look(self) -> None:
        if self._looking:
            return
        self._looking = True
        request = QNetworkRequest(QUrl(RELEASES_LIST))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "Setuav-Studio")
        request.setTransferTimeout(TIMEOUT_MS)
        reply = self._network.get(request)
        reply.finished.connect(lambda: self._on_reply(reply))

    def _on_reply(self, reply: QNetworkReply) -> None:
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
        self._release = newest_release(tags, studio_version())
        manager = self._window.action_manager.plugin_manager
        if manager is None or not manager.environment.requested():
            self._on_plugins({})
            return
        self._window._api.tasks.submit(
            "Checking for plugin updates",
            lambda _token: manager.environment.updates(),
            on_finished=self._on_plugins,
            on_error=lambda error: self._finish(str(error)),
            on_cancelled=lambda: self._finish("cancelled"),
        )

    def _on_plugins(self, newer: dict[str, str]) -> None:
        self._plugins = newer
        save_settings(
            {
                _CHECKED_KEY: datetime.now(UTC).isoformat(),
                _RELEASE_KEY: self._release or "",
                _PLUGINS_KEY: newer,
            }
        )
        self._finish(None)

    def _finish(self, error: str | None) -> None:
        """End a look: show what is known, and tell the result when it was asked for."""
        self._looking = False
        self.refresh()
        asked, self._asked = self._asked, False
        if error is not None:
            logger.info("Could not check for updates: %s", error)
        if not asked:
            return
        self._window.status_manager.clear_status_message()
        if error is not None:
            MessageDialog.warning(self._window, "Updates", f"Could not check for updates:\n{error}")
        elif not self._found():
            MessageDialog.information(
                self._window,
                "Updates",
                f"Setuav Studio {studio_version()} and the installed plugins are up to date.",
            )
        else:
            self.open()


def _is_due(checked: object) -> bool:
    """Whether the last look, stored as ``checked``, is a day old or was never made."""
    try:
        last = datetime.fromisoformat(str(checked))
        return not timedelta(0) <= datetime.now(UTC) - last < CHECK_INTERVAL
    except (ValueError, TypeError):
        return True


__all__ = ["RELEASES_PAGE", "UpdateNotifier", "newest_release"]
