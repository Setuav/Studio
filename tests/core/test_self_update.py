"""Tests of Studio replacing itself with a newer release."""

from __future__ import annotations

import hashlib
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from setuav_studio.api import StudioAPI
from setuav_studio.project import ProjectDocument
from setuav_studio.settings import app_data_dir, save_settings
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.shell import MainWindow, self_update, updates

_RELEASE = "v0.4.0"
_FILE = f"/{_RELEASE}/setuav-studio-{_RELEASE}-linux-x86_64.AppImage"
_NEW = b"the new Studio" * 100_000
_READY = "Setuav Studio 0.4.0 is ready. Close Studio and install it now?"
_Button = MessageDialog.StandardButton


class _Downloads(HTTPServer):
    """Serves ``files`` by path, and lists the ``asked`` ones."""

    files: dict[str, bytes]
    asked: list[str]


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        assert isinstance(self.server, _Downloads)
        self.server.asked.append(self.path)
        data = self.server.files.get(self.path)
        self.send_response(200 if data is not None else 404)
        self.send_header("Content-Length", str(len(data or b"")))
        self.end_headers()
        self.wfile.write(data or b"")

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Downloads]:
    server = _Downloads(("127.0.0.1", 0), _Handler)
    checksum = f"{hashlib.sha256(_NEW).hexdigest()}  studio\r\n".encode()
    server.files, server.asked = {_FILE: _NEW, f"{_FILE}.sha256": checksum}, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(self_update, "DOWNLOADS", f"http://127.0.0.1:{server.server_port}")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The AppImages started anew."""
    images: list[Path] = []
    monkeypatch.setattr(self_update.AppImage, "restart", lambda image: images.append(image.path))
    return images


@pytest.fixture
def image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The AppImage the running Studio, 0.3.0, comes from; 0.4.0 is out."""
    path = tmp_path / "Studio.AppImage"
    path.write_bytes(b"the old Studio")
    path.chmod(0o755)
    monkeypatch.setattr(self_update, "installation", lambda: self_update.AppImage(path))
    monkeypatch.setattr(updates, "studio_version", lambda: "0.3.0")
    monkeypatch.setattr(updates, "_is_due", lambda _checked: False)
    save_settings({"updates/release": _RELEASE})
    return path


@pytest.fixture
def window(qtbot: QtBot, image: Path) -> MainWindow:
    window = MainWindow(StudioAPI())
    qtbot.addWidget(window)
    window.show()
    window.update_notifier.start()
    return window


def _answer(monkeypatch: pytest.MonkeyPatch, *answers: MessageDialog.StandardButton) -> list[str]:
    """Answer the dialogs in turn, the rest with Close; return what they say."""
    texts: list[str] = []
    left = list(answers)

    def run(dialog: MessageDialog) -> MessageDialog.StandardButton:
        texts.append(dialog.message_label.text())
        return left.pop(0) if left else _Button.Close

    monkeypatch.setattr(MessageDialog, "run", run)
    return texts


def test_studio_downloads_a_release_and_starts_as_it(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    downloads: _Downloads,
    started: list[Path],
    image: Path,
    window: MainWindow,
) -> None:
    said = _answer(monkeypatch, _Button.Open, _Button.Yes)

    window.status_manager.updates_button.click()
    tooltip = window.status_manager.updates_button.toolTip()
    assert tooltip == "Setuav Studio 0.4.0 is being downloaded; you have 0.3.0."
    qtbot.waitUntil(lambda: started == [image])

    assert said == ["Setuav Studio 0.4.0 is available; you have 0.3.0.", _READY]
    assert image.read_bytes() == _NEW and image.stat().st_mode & 0o777 == 0o755
    assert [path.name for path in image.parent.glob(".*.new")] == []
    assert not window.isVisible()

    monkeypatch.setattr(updates, "studio_version", lambda: "0.4.0")
    window.update_notifier.start()
    assert not (app_data_dir() / "updates").exists()


def test_a_release_kept_for_later_is_not_downloaded_again(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    downloads: _Downloads,
    started: list[Path],
    image: Path,
    window: MainWindow,
) -> None:
    said = _answer(monkeypatch, _Button.Open, _Button.Close, _Button.Open, _Button.Yes)

    window.update_notifier.open()
    qtbot.waitUntil(lambda: said[-1:] == [_READY])
    assert window.isVisible() and image.read_bytes() == b"the old Studio"
    window.update_notifier.open()
    qtbot.waitUntil(lambda: started == [image])

    assert downloads.asked.count(_FILE) == 1


def test_a_project_that_is_not_given_up_keeps_studio_as_it_is(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    downloads: _Downloads,
    started: list[Path],
    image: Path,
    window: MainWindow,
) -> None:
    project = ProjectDocument(Path("plane.suav"), {"name": "Plane", "components": []})
    window._api._host.set_project(project)
    window.project_controller.project = project
    project.modified = True
    said = _answer(monkeypatch, _Button.Open, _Button.Yes, _Button.Cancel)

    window.update_notifier.open()
    qtbot.waitUntil(lambda: len(said) == 3)

    assert "before closing?" in said[2]
    assert window.isVisible() and started == [] and image.read_bytes() == b"the old Studio"
    project.modified = False


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({_FILE: b"cut short"}, "The downloaded file is damaged"),
        ({f"{_FILE}.sha256": None}, "Not Found"),
    ],
)
def test_a_release_that_cannot_be_downloaded_leaves_studio_as_it_is(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    downloads: _Downloads,
    started: list[Path],
    image: Path,
    window: MainWindow,
    change: dict[str, bytes | None],
    reason: str,
) -> None:
    downloads.files = {k: v for k, v in {**downloads.files, **change}.items() if v is not None}
    said = _answer(monkeypatch, _Button.Open)

    window.update_notifier.open()
    qtbot.waitUntil(lambda: len(said) == 2)

    assert said[1].startswith("Studio was not updated:") and reason in said[1]
    assert window.isVisible() and started == [] and image.read_bytes() == b"the old Studio"
    tooltip = window.status_manager.updates_button.toolTip()
    assert tooltip == "Setuav Studio 0.4.0 is available; you have 0.3.0."


def test_an_installer_that_does_not_start_leaves_studio_open(
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    downloads: _Downloads,
    started: list[Path],
    window: MainWindow,
) -> None:
    def refuse(_image: self_update.AppImage, _file: Path) -> None:
        raise OSError("The operation was canceled by the user")

    monkeypatch.setattr(self_update.AppImage, "install", refuse)
    said = _answer(monkeypatch, _Button.Open, _Button.Yes)

    window.update_notifier.open()
    qtbot.waitUntil(lambda: len(said) == 3)

    assert said[2] == "Studio was not updated:\nThe operation was canceled by the user"
    assert window.isVisible() and started == []


@pytest.mark.skipif(sys.platform != "linux", reason="AppImages are for Linux")
def test_only_a_studio_that_runs_from_its_own_appimage_replaces_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mounted = tmp_path / "mounted"
    monkeypatch.setattr(sys, "executable", str(mounted / "usr/lib/setuav-studio/setuav-studio"))
    monkeypatch.setenv("APPIMAGE", str(tmp_path / "Studio.AppImage"))
    monkeypatch.setenv("APPDIR", str(mounted))
    assert self_update.installation() is None, "run from its source"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    found = self_update.installation()
    assert isinstance(found, self_update.AppImage)
    assert found.path == tmp_path / "Studio.AppImage"

    monkeypatch.setenv("APPDIR", str(tmp_path / "terminal"))
    assert self_update.installation() is None, "started from another AppImage"
    monkeypatch.delenv("APPIMAGE")
    assert self_update.installation() is None, "unpacked from the archive"
