"""Tests of the notice that a newer Studio is out."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginEnvironment, PluginInstallError, PluginManager
from setuav_studio.settings import load_settings, save_settings
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.shell import MainWindow, updates
from tests._plugin_wheels import write_wheel


class _GitHub(HTTPServer):
    """Answers with ``answer``, counting the times it was asked."""

    answer: bytes = b"[]"
    asked = 0


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        assert isinstance(self.server, _GitHub)
        self.server.asked += 1
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.server.answer)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> Iterator[_GitHub]:
    server = _GitHub(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(updates, "RELEASES_LIST", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setattr(updates, "studio_version", lambda: "0.4.0rc3")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the dialogs said, each closed at once."""
    texts: list[str] = []

    def run(dialog: MessageDialog) -> MessageDialog.StandardButton:
        texts.append(dialog.message_label.text())
        return MessageDialog.StandardButton.Close

    monkeypatch.setattr(MessageDialog, "run", run)
    return texts


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    window = MainWindow(StudioAPI())
    qtbot.addWidget(window)
    return window


def _releases(*tags: str) -> bytes:
    return json.dumps([{"tag_name": tag} for tag in tags]).encode()


def test_a_release_candidate_is_news_only_for_who_runs_one() -> None:
    tags = ["v0.4.1-rc.1", "v0.4.0", "v0.4.0-rc.3", "v0.3.1", "nightly"]

    assert updates.newest_release(tags, "0.4.0rc3") == "v0.4.1-rc.1"
    assert updates.newest_release(tags, "0.3.1") == "v0.4.0"
    assert updates.newest_release(tags, "0.4.0") is None


def test_a_newer_release_is_found_once_a_day_and_remembered(
    qtbot: QtBot, github: _GitHub, said: list[str], window: MainWindow
) -> None:
    github.answer = _releases("v0.4.0", "v0.4.0-rc.3")
    button = window.status_manager.updates_button

    window.update_notifier.start()
    assert button.isHidden()
    qtbot.waitUntil(lambda: not button.isHidden())
    assert button.toolTip() == "Setuav Studio 0.4.0 is available; you have 0.4.0rc3."
    assert said == []

    again = MainWindow(StudioAPI())
    qtbot.addWidget(again)
    again.update_notifier.start()
    assert not again.status_manager.updates_button.isHidden()
    again.status_manager.updates_button.click()
    assert said == ["Setuav Studio 0.4.0 is available; you have 0.4.0rc3."]
    assert github.asked == 1

    save_settings({"updates/checked": (datetime.now(UTC) - timedelta(days=2)).isoformat()})
    again.update_notifier.start()
    qtbot.waitUntil(lambda: github.asked == 2)


def test_newer_plugins_are_told_until_they_are_installed(
    qtbot: QtBot,
    github: _GitHub,
    said: list[str],
    window: MainWindow,
    tmp_path: Path,
) -> None:
    wheels = tmp_path / "wheels"
    write_wheel(wheels, "acme-notice", "1.0.0", plugin_id="com.acme.notice")
    environment = PluginEnvironment(tmp_path / "plugins", find_links=[wheels], no_index=True)
    environment.install("acme-notice")
    write_wheel(wheels, "acme-notice", "1.1.0", plugin_id="com.acme.notice")
    window.action_manager.bind_plugin_manager(PluginManager(window._api, environment))

    window.update_notifier.check()
    qtbot.waitUntil(lambda: said == ["acme-notice 1.1.0 is available."], timeout=30000)
    button = window.status_manager.updates_button
    assert not button.isHidden() and button.toolTip() == "acme-notice 1.1.0 is available."

    environment.update()
    window.update_notifier.refresh()
    assert button.isHidden()


def test_a_release_found_stays_when_the_plugins_cannot_be_checked(
    qtbot: QtBot, github: _GitHub, said: list[str], window: MainWindow, tmp_path: Path
) -> None:
    github.answer = _releases("v0.4.0")
    environment = PluginEnvironment(tmp_path / "plugins", no_index=True)

    def fail() -> dict[str, str]:
        raise PluginInstallError("no such index")

    environment.requested = lambda: ["acme-notice"]  # type: ignore[method-assign]
    environment.updates = fail  # type: ignore[method-assign]
    window.action_manager.bind_plugin_manager(PluginManager(window._api, environment))

    window.update_notifier.check()
    qtbot.waitUntil(lambda: len(said) == 1, timeout=30000)

    assert "Could not check for updates" in said[0]
    again = MainWindow(StudioAPI())
    qtbot.addWidget(again)
    again.update_notifier.start(look=False)
    assert again.update_notifier._release == "v0.4.0"


def test_the_notice_goes_once_studio_is_updated(
    github: _GitHub, monkeypatch: pytest.MonkeyPatch, window: MainWindow
) -> None:
    save_settings({"updates/checked": datetime.now(UTC).isoformat(), "updates/release": "v0.4.0"})
    monkeypatch.setattr(updates, "studio_version", lambda: "0.4.0")

    window.update_notifier.start()

    assert window.status_manager.updates_button.isHidden()
    assert github.asked == 0


def test_a_check_that_was_asked_for_always_answers(
    qtbot: QtBot, github: _GitHub, said: list[str], window: MainWindow
) -> None:
    window.action_manager.updates_action.trigger()
    qtbot.waitUntil(lambda: len(said) == 1)
    assert said[0] == "Setuav Studio 0.4.0rc3 and the installed plugins are up to date."

    github.answer = b"<html>"
    window.action_manager.updates_action.trigger()
    qtbot.waitUntil(lambda: len(said) == 2)
    assert said[1].startswith("Could not check for updates:")


def test_a_check_of_its_own_fails_silently_and_is_tried_at_the_next_start(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    said: list[str],
    window: MainWindow,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(updates, "RELEASES_LIST", "http://127.0.0.1:9/")
    caplog.set_level("INFO")

    window.update_notifier.start()
    qtbot.waitUntil(lambda: "Could not check for updates" in caplog.text)

    assert said == []
    assert "updates/checked" not in load_settings()
