"""The Plugin Manager dialog installs, lists and removes plugins in the background."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from setuav_studio.plugin import PluginEnvironment, PluginManager
from setuav_studio.ui.dialog.message import MessageDialog
from setuav_studio.ui.dialog.plugin_manager import InstallPluginDialog, PluginManagerDialog
from tests._common import get_qapp, studio_api_with_ui
from tests._plugin_wheels import write_wheel


@pytest.fixture
def manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[PluginManager]:
    get_qapp()
    wheels = tmp_path / "wheels"
    write_wheel(wheels, "acme-dialog", "1.0.0", plugin_id="com.acme.dialog")
    write_wheel(wheels, "acme-base", "1.0.0", plugin_id="com.acme.base")
    write_wheel(wheels, "acme-suite", "1.0.0", requires=("acme-base",), plugin_id="com.acme.suite")
    environment = PluginEnvironment(tmp_path / "plugins", find_links=[wheels], no_index=True)
    monkeypatch.setattr(
        "setuav_studio.plugin.manager.plugin_entry_points", _installed_only(environment)
    )
    saved_path = list(sys.path)
    yield PluginManager(studio_api_with_ui(), environment)
    sys.path[:] = saved_path
    for name in [name for name in sys.modules if name.startswith("acme_")]:
        del sys.modules[name]


def _installed_only(environment: PluginEnvironment) -> Any:
    """Entry points of the test's environment alone, not of Studio's own packages."""
    from importlib import metadata

    def entry_points() -> list[metadata.EntryPoint]:
        dists = metadata.distributions(path=[str(environment.site_packages)])
        return [
            ep for dist in dists for ep in dist.entry_points if ep.group == "setuav_studio.plugins"
        ]

    return entry_points


def _wait(manager: PluginManager) -> None:
    assert manager.api.tasks.wait_for_done(30)
    QApplication.processEvents()


def _row(dialog: PluginManagerDialog, plugin_id: str) -> list[str] | None:
    for index in range(dialog._plugins.topLevelItemCount()):
        item = dialog._plugins.topLevelItem(index)
        assert item is not None
        if item.text(1) == plugin_id:
            return [item.text(column) for column in range(1, 5)]
    return None


def test_install_then_remove_a_plugin(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    messages: list[str] = []
    monkeypatch.setattr(
        MessageDialog, "information", lambda _p, _t, text, **_k: messages.append(text)
    )
    monkeypatch.setattr(
        MessageDialog, "question", lambda *_a, **_k: MessageDialog.StandardButton.Yes
    )
    dialog = PluginManagerDialog(manager)
    assert not dialog._update.isEnabled()
    assert not dialog._remove.isEnabled()

    dialog.install("acme-dialog")
    assert not dialog._install.isEnabled(), "the buttons wait while a task runs"
    assert not dialog._close.isEnabled() and not dialog._plugins.isEnabled()
    assert not dialog._add_folder_btn.isEnabled()
    assert dialog._activity.text() == "Installing acme-dialog…"
    dialog.reject()
    assert dialog.result() == 0 and dialog.busy, "it stays open while the install runs"
    _wait(manager)

    assert messages == ["Installed acme-dialog."]
    assert _row(dialog, "com.acme.dialog") == ["com.acme.dialog", "1.0.0", "Installed", "Active"]
    assert dialog._install.isEnabled() and dialog._update.isEnabled()

    item = dialog._plugins.findItems("com.acme.dialog", Qt.MatchFlag.MatchExactly, 1)[0]
    dialog._plugins.setCurrentItem(item)
    assert dialog._remove.isEnabled()
    dialog._remove.click()
    _wait(manager)

    assert messages[-1] == "Removed acme-dialog."
    assert not manager.is_active("com.acme.dialog")
    assert _row(dialog, "com.acme.dialog") is None
    assert manager.environment.packages() == []
    dialog.deleteLater()


def test_a_plugin_that_does_not_start_after_installing_is_reported(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    from setuav_studio.plugin.requirements import PluginLoadIssue

    warnings: list[str] = []
    monkeypatch.setattr(MessageDialog, "warning", lambda _p, _t, text, **_k: warnings.append(text))
    discover = manager.discover
    issue = PluginLoadIssue("com.acme.dialog", "activate() failed")
    monkeypatch.setattr(manager, "discover", lambda: [*discover(), issue])
    dialog = PluginManagerDialog(manager)

    dialog.install("acme-dialog")
    _wait(manager)

    assert warnings == [
        "Installed acme-dialog. Some did not start:\ncom.acme.dialog: activate() failed"
    ]
    dialog.deleteLater()


def test_a_failed_install_is_reported_and_changes_nothing(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    errors: list[str] = []
    monkeypatch.setattr(MessageDialog, "critical", lambda _p, _t, text, **_k: errors.append(text))
    dialog = PluginManagerDialog(manager)

    dialog.install("acme-missing")
    _wait(manager)

    assert len(errors) == 1 and "acme-missing" in errors[0]
    assert dialog._install.isEnabled()
    assert not dialog._activity.isVisible()
    assert manager.environment.packages() == []
    dialog.deleteLater()


def _select(dialog: PluginManagerDialog, plugin_id: str) -> None:
    item = dialog._plugins.findItems(plugin_id, Qt.MatchFlag.MatchExactly, 1)[0]
    dialog._plugins.setCurrentItem(item)


def test_only_a_package_the_user_installed_can_be_removed(manager: PluginManager) -> None:
    manager.environment.install("acme-suite")
    manager.discover()
    dialog = PluginManagerDialog(manager)

    _select(dialog, "com.acme.base")
    assert not dialog._remove.isEnabled(), "acme-base came as a dependency"
    _select(dialog, "com.acme.suite")
    assert dialog._remove.isEnabled()
    dialog.deleteLater()


def test_a_failed_removal_brings_the_plugin_back(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    from setuav_studio.plugin import PluginInstallError

    errors: list[str] = []
    monkeypatch.setattr(MessageDialog, "critical", lambda _p, _t, text, **_k: errors.append(text))
    monkeypatch.setattr(
        MessageDialog, "question", lambda *_a, **_k: MessageDialog.StandardButton.Yes
    )
    manager.environment.install("acme-dialog")
    manager.discover()
    dialog = PluginManagerDialog(manager)

    def fail(*_names: str) -> None:
        raise PluginInstallError("disk is read-only")

    monkeypatch.setattr(manager.environment, "remove", fail)
    _select(dialog, "com.acme.dialog")
    dialog._remove.click()
    _wait(manager)

    assert errors == ["disk is read-only"]
    assert manager.is_active("com.acme.dialog")
    assert _row(dialog, "com.acme.dialog") == ["com.acme.dialog", "1.0.0", "Installed", "Active"]
    dialog.deleteLater()


def test_update_installs_the_newer_versions_for_the_next_start(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    messages: list[str] = []
    monkeypatch.setattr(
        MessageDialog, "information", lambda _p, _t, text, **_k: messages.append(text)
    )
    manager.environment.install("acme-dialog")
    manager.discover()
    write_wheel(tmp_path / "wheels", "acme-dialog", "1.1.0", plugin_id="com.acme.dialog")
    dialog = PluginManagerDialog(manager)

    dialog._update.click()
    assert dialog.busy
    _wait(manager)

    assert messages == ["Plugins updated. Restart Setuav Studio to load the new versions."]
    assert [p.version for p in manager.environment.packages()] == ["1.1.0"]
    dialog.deleteLater()


def test_the_install_prompt_needs_a_package() -> None:
    get_qapp()
    prompt = InstallPluginDialog()
    assert not prompt._ok.isEnabled()
    prompt._requirement.setText("  acme-tools>=1.2 ")
    assert prompt._ok.isEnabled()
    assert prompt.requirement == "acme-tools>=1.2"
    prompt.deleteLater()
