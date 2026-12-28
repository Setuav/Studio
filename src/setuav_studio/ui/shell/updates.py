"""Telling the user that a newer Studio, or newer plugins, are out, and updating Studio."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from packaging.version import InvalidVersion, Version
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from setuav_studio.plugin.sources import studio_version
from setuav_studio.settings import load_settings, save_settings
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.shell import self_update

if TYPE_CHECKING:
    from setuav_studio.ui.shell.window import MainWindow

    _Installation = self_update.WindowsInstallation | self_update.AppImage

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
    it is updated. From there Studio updates itself when it can, and otherwise
    opens the page of the release; plugins are updated in the Plugin Manager.
    A check nobody asked for fails without a word but in the log.
    """

    def __init__(self, window: MainWindow) -> None:
        super().__init__(window)
        self._window = window
        self._network = QNetworkAccessManager(self)
        self._looking = False
        self._asked = False
        self._downloading = False
        self._release: str | None = None
        self._plugins: dict[str, str] = {}

    def start(self, *, look: bool = True) -> None:
        """Begin a session of Studio. With ``look``, show what was found before, and look
        again when the last look is a day old."""
        stored = load_settings()
        self._release = newest_release([str(stored.get(_RELEASE_KEY))], studio_version())
        if self._release is None:
            self_update.forget_downloads()
        if not look:
            return
        plugins = stored.get(_PLUGINS_KEY)
        self._plugins = plugins if isinstance(plugins, dict) else {}
        self.refresh()
        if _is_due(stored.get(_CHECKED_KEY)):
            self._look()

    def check(self) -> None:
        """Look now, and tell the result whatever it is."""
        self._asked = True
        self._window.status_manager.show_status_message(
            self.tr("Checking for updates…"), timeout_ms=0
        )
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
        """Tell what is out, and offer to update Studio and the Plugin Manager."""
        buttons = MessageDialog.StandardButton
        shown = buttons.Close
        if self.newer_plugins():
            shown |= buttons.Apply
        installation = self_update.installation()
        if self._release is not None and not self._downloading:
            shown |= buttons.Open
        answer = MessageDialog.question(
            self._window,
            self.tr("Updates"),
            "\n".join(self._found()),
            shown,
            next(b for b in (buttons.Open, buttons.Apply, buttons.Close) if b & shown),
            button_labels={
                buttons.Open: self.tr("Update and Restart")
                if installation
                else self.tr("Open Download Page"),
                buttons.Apply: self.tr("Open Plugin Manager"),
            },
        )
        if answer == buttons.Open and installation is not None:
            self._update(installation)
        elif answer == buttons.Open:
            QDesktopServices.openUrl(QUrl(f"{RELEASES_PAGE}/tag/{self._release}"))
        elif answer == buttons.Apply:
            self._window.action_manager.open_plugin_manager()

    def _found(self) -> list[str]:
        """What was found and is not installed yet, a line each."""
        lines = [
            self.tr("{name} {version} is available.").format(name=name, version=version)
            for name, version in self.newer_plugins().items()
        ]
        if self._release is not None:
            version = Version(self._release)
            line = (
                self.tr("Setuav Studio {version} is being downloaded; you have {current}.")
                if self._downloading
                else self.tr("Setuav Studio {version} is available; you have {current}.")
            )
            lines.insert(0, line.format(version=version, current=studio_version()))
        return lines

    def _update(self, installation: _Installation) -> None:
        """Download the release found while the user works on, then offer to install it."""
        release = self._release
        assert release is not None
        self._downloading = True
        self.refresh()
        self._window._api.tasks.submit(
            self.tr("Downloading Setuav Studio {version}").format(version=Version(release)),
            lambda token: self_update.download(release, installation.asset, token),
            on_finished=lambda file: self._on_downloaded(installation, release, file),
            on_error=lambda error: self._on_download_ended(str(error)),
            on_cancelled=lambda: self._on_download_ended(None),
        )

    def _on_download_ended(self, error: str | None) -> None:
        self._downloading = False
        self.refresh()
        if error is not None:
            MessageDialog.warning(
                self._window,
                self.tr("Updates"),
                self.tr("Studio was not updated:\n{error}").format(error=error),
            )

    def _on_downloaded(self, installation: _Installation, release: str, file: Path) -> None:
        self._on_download_ended(None)
        buttons = MessageDialog.StandardButton
        answer = MessageDialog.question(
            self._window,
            self.tr("Updates"),
            self.tr("Setuav Studio {version} is ready. Close Studio and install it now?").format(
                version=Version(release)
            ),
            buttons.Yes | buttons.Close,
            buttons.Yes,
            button_labels={buttons.Yes: self.tr("Restart Now"), buttons.Close: self.tr("Later")},
        )
        if answer == buttons.Yes and self._window.close_after(
            lambda: self._install(installation, file)
        ):
            installation.restart()

    def _install(self, installation: _Installation, file: Path) -> bool:
        """Put the new Studio in place; False when it cannot be, and this one stays."""
        try:
            installation.install(file)
        except OSError as exc:
            self._on_download_ended(str(exc))
            return False
        return True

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
            self._finish(
                self.tr("GitHub's answer is not a list of releases ({error})").format(
                    error=repr(exc)
                )
            )
            return
        self._release = newest_release(tags, studio_version())
        save_settings({_RELEASE_KEY: self._release or ""})
        manager = self._window.action_manager.plugin_manager
        if manager is None or not manager.environment.requested():
            self._on_plugins({})
            return
        self._window._api.tasks.submit(
            self.tr("Checking for plugin updates"),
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
            MessageDialog.warning(
                self._window,
                self.tr("Updates"),
                self.tr("Could not check for updates:\n{error}").format(error=error),
            )
        elif not self._found():
            MessageDialog.information(
                self._window,
                self.tr("Updates"),
                self.tr("Setuav Studio {version} and the installed plugins are up to date.").format(
                    version=studio_version()
                ),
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
