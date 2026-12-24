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
    activate = manager.activate

    def fail(plugin: Any) -> None:
        if plugin.id == "com.acme.dialog":
            raise RuntimeError("activate() failed")
        activate(plugin)

    warnings: list[str] = []
    monkeypatch.setattr(MessageDialog, "warning", lambda _p, _t, text, **_k: warnings.append(text))
    monkeypatch.setattr(manager, "activate", fail)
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


def _running_version(module: str) -> str:
    return sys.modules[module].VERSION


def _answers(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the dialogs tell; the questions are answered with Yes."""
    messages: list[str] = []
    monkeypatch.setattr(
        MessageDialog, "information", lambda _p, _t, text, **_k: messages.append(text)
    )
    monkeypatch.setattr(
        MessageDialog, "question", lambda *_a, **_k: MessageDialog.StandardButton.Yes
    )
    return messages


def test_an_update_runs_the_new_versions_without_a_restart(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    messages = _answers(monkeypatch)
    manager.environment.install("acme-dialog", "acme-suite")
    manager.discover()
    suite = sys.modules["acme_suite"]
    write_wheel(tmp_path / "wheels", "acme-dialog", "1.1.0", plugin_id="com.acme.dialog")
    assert manager.environment.updates() == {"acme-dialog": "1.1.0"}
    dialog = PluginManagerDialog(manager)
    dialog.refresh({"acme-dialog": "1.1.0"})
    row = _row(dialog, "com.acme.dialog")
    assert row is not None and row[1] == "1.0.0 (1.1.0 available)"

    dialog._update.click()
    assert dialog.busy
    _wait(manager)

    assert messages == ["Updated to acme-dialog 1.1.0."]
    assert _running_version("acme_dialog") == "1.1.0"
    assert _row(dialog, "com.acme.dialog") == ["com.acme.dialog", "1.1.0", "Installed", "Active"]
    assert sys.modules["acme_suite"] is suite, "what did not change keeps running"

    dialog._update.click()
    _wait(manager)
    assert messages[-1] == "The plugins are up to date."
    dialog.deleteLater()


def test_a_newer_dependency_restarts_the_plugins_that_need_it(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _answers(monkeypatch)
    manager.environment.install("acme-suite")
    manager.discover()
    suite = sys.modules["acme_suite"]
    write_wheel(tmp_path / "wheels", "acme-base", "1.1.0", plugin_id="com.acme.base")
    dialog = PluginManagerDialog(manager)

    dialog._update.click()
    _wait(manager)

    assert _running_version("acme_base") == "1.1.0"
    assert sys.modules["acme_suite"] is not suite
    assert manager.is_active("com.acme.suite") and manager.is_active("com.acme.base")
    dialog.deleteLater()


def test_a_plugin_installed_again_after_its_removal_runs_its_new_version(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _answers(monkeypatch)
    manager.environment.install("acme-dialog")
    manager.discover()
    dialog = PluginManagerDialog(manager)
    _select(dialog, "com.acme.dialog")
    dialog._remove.click()
    _wait(manager)
    assert "acme_dialog" not in sys.modules
    write_wheel(tmp_path / "wheels", "acme-dialog", "1.1.0", plugin_id="com.acme.dialog")

    dialog.install("acme-dialog")
    _wait(manager)
    assert _running_version("acme_dialog") == "1.1.0"

    dialog.install("acme-dialog==1.0.0")
    _wait(manager)
    assert _running_version("acme_dialog") == "1.0.0"
    assert _row(dialog, "com.acme.dialog") == ["com.acme.dialog", "1.0.0", "Installed", "Active"]
    dialog.deleteLater()


def test_an_update_of_a_compiled_module_asks_for_a_restart(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from importlib.machinery import ExtensionFileLoader

    messages = _answers(monkeypatch)
    manager.environment.install("acme-dialog")
    manager.discover()
    loader = ExtensionFileLoader("acme_dialog", "acme_dialog.so")
    monkeypatch.setattr(sys.modules["acme_dialog"], "__loader__", loader)
    write_wheel(tmp_path / "wheels", "acme-dialog", "1.1.0", plugin_id="com.acme.dialog")
    dialog = PluginManagerDialog(manager)

    dialog._update.click()
    _wait(manager)

    assert messages == [
        "Updated to acme-dialog 1.1.0. Restart Setuav Studio to load the new versions."
    ]
    assert manager.is_active("com.acme.dialog")
    assert _running_version("acme_dialog") == "1.0.0"
    dialog.deleteLater()


def test_plugins_are_not_changed_while_a_task_may_use_them(
    manager: PluginManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    messages = _answers(monkeypatch)
    manager.environment.install("acme-dialog")
    manager.discover()
    dialog = PluginManagerDialog(manager)
    _select(dialog, "com.acme.dialog")
    end = threading.Event()
    manager.api.tasks.submit("Vortex lattice", lambda _token: end.wait(30))

    dialog._update.click()
    dialog._remove.click()
    assert messages == ["Change the plugins when this has ended: Vortex lattice."] * 2
    assert not dialog.busy
    end.set()
    _wait(manager)
    dialog.deleteLater()


def test_the_install_prompt_needs_a_package() -> None:
    get_qapp()
    prompt = InstallPluginDialog()
    assert not prompt._ok.isEnabled()
    prompt._requirement.setText("  acme-tools>=1.2 ")
    assert prompt._ok.isEnabled()
    assert prompt.requirement == "acme-tools>=1.2"
    prompt.deleteLater()
