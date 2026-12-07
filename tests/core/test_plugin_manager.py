"""Unit tests for core PluginManager lifecycle, sorting, activation, and archive installation."""

from __future__ import annotations

import tarfile
import zipfile
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QSettings

from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.plugin.installer import install_plugin_archive
from tests._common import get_qapp


@pytest.fixture(autouse=True)
def qapp() -> Any:
    return get_qapp()


@pytest.fixture(autouse=True)
def clean_qsettings() -> Any:
    settings = QSettings()
    old_disabled = settings.value("plugins/disabled", [])
    old_folders = settings.value("plugins/custom_folders", [])
    settings.setValue("plugins/disabled", [])
    settings.setValue("plugins/custom_folders", [])
    yield
    settings.setValue("plugins/disabled", old_disabled)
    settings.setValue("plugins/custom_folders", old_folders)


class DummyMockPlugin:
    def __init__(
        self,
        plugin_id: str,
        *,
        provides: dict[str, str] | None = None,
        requires: tuple[str, ...] = (),
        on_activate: list[str] | None = None,
    ) -> None:
        self.id = plugin_id
        self.provides = provides or {}
        self.requires = requires
        self._on_activate = on_activate
        self.activated = False
        self.deactivated = False

    def activate(self, api: StudioAPI) -> None:
        self.activated = True
        if self._on_activate is not None:
            self._on_activate.append(self.id)

    def deactivate(self, api: StudioAPI) -> None:
        self.deactivated = True


class FailingMockPlugin:
    def __init__(self, plugin_id: str = "org.test.failing") -> None:
        self.id = plugin_id

    def activate(self, api: StudioAPI) -> None:
        raise RuntimeError("Crash on activation")

    def deactivate(self, api: StudioAPI) -> None:
        pass


# ==============================================================================
# 1. Plugin Constants & Entry Point Group
# ==============================================================================


def test_plugin_entry_point_group_is_stable() -> None:
    from setuav_studio.plugin import PLUGIN_ENTRY_POINT_GROUP

    assert PLUGIN_ENTRY_POINT_GROUP == "setuav_studio.plugins"


# ==============================================================================
# 2. Plugin Activation & Deactivation Lifecycle
# ==============================================================================


def test_plugin_activation_and_deactivation() -> None:
    api = StudioAPI()
    manager = PluginManager(api)
    plugin = DummyMockPlugin("org.test.dummy")

    # 1. Activate
    manager.activate(plugin)
    assert manager.is_active("org.test.dummy")
    assert plugin.activated

    # 2. Duplicate activation rejects
    with pytest.raises(ValueError, match="already active"):
        manager.activate(plugin)

    # 3. Deactivate
    manager.deactivate("org.test.dummy")
    assert not manager.is_active("org.test.dummy")
    assert plugin.deactivated
    assert manager.is_disabled("org.test.dummy")

    # 4. Deactivating inactive plugin rejects
    with pytest.raises(ValueError, match="not active"):
        manager.deactivate("org.test.dummy")


def test_plugin_activation_failure_rollback() -> None:
    api = StudioAPI()
    manager = PluginManager(api)
    failing = FailingMockPlugin()

    with pytest.raises(RuntimeError, match="Crash on activation"):
        manager.activate(failing)

    assert not manager.is_active(failing.id)


# ==============================================================================
# 2. Capabilities & Project Requirement Checking
# ==============================================================================


def test_plugin_provides_and_requirement_checking() -> None:
    api = StudioAPI()
    manager = PluginManager(api)
    plugin = DummyMockPlugin("org.test.aero", provides={"org.setuav.aero": "2.1.0"})

    manager.activate(plugin)

    # Satisfied requirement
    project_data = {
        "plugins": [
            {"id": "org.setuav.aero", "version": "2.1.0"},
        ]
    }
    issues = manager.check_project_requirements(project_data)
    assert issues == []

    # Unsatisfied missing requirement
    missing_data = {
        "plugins": [
            {"id": "org.setuav.propulsion", "version": "1.0.0"},
        ]
    }
    missing_issues = manager.check_project_requirements(missing_data)
    assert len(missing_issues) == 1
    assert "org.setuav.propulsion" in missing_issues[0]


# ==============================================================================
# 3. Custom Search Folders
# ==============================================================================


def test_custom_plugin_folders(tmp_path: Path) -> None:
    api = StudioAPI()
    manager = PluginManager(api)

    folder1 = tmp_path / "extra_plugins"
    folder1.mkdir()

    # Add folder
    assert manager.add_custom_folder(folder1)
    assert folder1.resolve() in manager.custom_folders

    # Adding again returns False
    assert not manager.add_custom_folder(folder1)

    # Remove folder
    assert manager.remove_custom_folder(folder1)
    assert folder1.resolve() not in manager.custom_folders
    assert not manager.remove_custom_folder(folder1)


def test_a_broken_plugin_entry_point_is_reported(tmp_path: Path) -> None:
    manager = PluginManager(StudioAPI())
    folder = tmp_path / "broken_plugin"
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        '[project.entry-points."setuav_studio.plugins"]\n'
        'broken = "setuav_missing_module_xyz:PLUGIN"\n',
        "utf-8",
    )
    manager.add_custom_folder(folder)

    issues, candidates = manager._collect_custom_directory_candidates()

    assert candidates == []
    assert [issue.source for issue in issues] == [str(folder.resolve())]
    assert "setuav_missing_module_xyz" in issues[0].message


# ==============================================================================
# 4. Plugin Archive Installer
# ==============================================================================


def test_install_zip_archive_with_folder(tmp_path: Path) -> None:
    archive_path = tmp_path / "addon.zip"
    plugin_code = (
        "class AddonPlugin:\n"
        "    id = 'org.test.addon'\n"
        "    def activate(self, api):\n"
        "        pass\n"
    )
    with zipfile.ZipFile(archive_path, "w") as zf:
        zf.writestr("addon_pkg/plugin.py", plugin_code)

    dest_dir = tmp_path / "installed_plugins"
    dest_dir.mkdir()

    installed = install_plugin_archive(archive_path, dest_dir)
    assert installed.is_dir()
    assert (installed / "plugin.py").is_file()
    assert "class AddonPlugin" in (installed / "plugin.py").read_text(encoding="utf-8")


def test_install_tar_gz_archive_root_files(tmp_path: Path) -> None:
    archive_path = tmp_path / "root_addon.tar.gz"
    py_file = tmp_path / "plugin.py"
    py_file.write_text("id = 'org.test.tar_addon'", encoding="utf-8")

    with tarfile.open(archive_path, "w:gz") as tf:
        tf.add(py_file, arcname="plugin.py")

    dest_dir = tmp_path / "installed_plugins"
    dest_dir.mkdir(exist_ok=True)

    installed = install_plugin_archive(archive_path, dest_dir)
    assert installed.is_dir()
    assert (installed / "plugin.py").is_file()


def test_install_archive_rejects_dot_plugin_name(tmp_path: Path) -> None:
    archive_path = tmp_path / "..zip"
    with zipfile.ZipFile(archive_path, "w") as zf:
        zf.writestr("plugin.py", "id = 'org.test.dot'\n")

    dest_dir = tmp_path / "installed_plugins"
    dest_dir.mkdir()
    sentinel = dest_dir / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid plugin name"):
        install_plugin_archive(archive_path, dest_dir)
    assert sentinel.exists()


# ==============================================================================
# 5. Dependency Ordering & Reverse-Dependency Protection
# ==============================================================================


def test_plugin_dependency_order_and_lifecycle_guards() -> None:
    api = StudioAPI()
    manager = PluginManager(api)
    order: list[str] = []

    top = DummyMockPlugin(
        "org.test.a_top",
        requires=("org.test.b_mid", "org.test.c_side"),
        on_activate=order,
    )
    mid = DummyMockPlugin("org.test.b_mid", requires=("org.test.z_base",), on_activate=order)
    side = DummyMockPlugin("org.test.c_side", on_activate=order)
    base = DummyMockPlugin("org.test.z_base", on_activate=order)

    issues: list[Any] = []
    manager._activate_candidates(
        [(top.id, top), (mid.id, mid), (side.id, side), (base.id, base)],
        issues,
    )
    assert issues == []
    # Base & side activate before mid, and mid & side activate before top.
    assert order.index("org.test.z_base") < order.index("org.test.b_mid")
    assert order.index("org.test.b_mid") < order.index("org.test.a_top")
    assert order.index("org.test.c_side") < order.index("org.test.a_top")

    # Cannot deactivate a plugin while an active dependent requires it.
    with pytest.raises(ValueError, match=r"required by org\.test\.b_mid"):
        manager.deactivate("org.test.z_base")
    with pytest.raises(ValueError, match=r"required by org\.test\.a_top"):
        manager.deactivate("org.test.b_mid")

    # Deactivating in reverse dependency order succeeds; re-activating out of order rejects.
    manager.deactivate("org.test.a_top")
    manager.deactivate("org.test.b_mid")
    with pytest.raises(ValueError, match="requires active plugin"):
        manager.activate(top)
    manager.activate(mid)
    manager.activate(top)
    assert manager.is_active("org.test.a_top")


def test_plugin_missing_disabled_and_cyclic_dependencies_are_isolated() -> None:
    api = StudioAPI()
    manager = PluginManager(api)

    cyc_a = DummyMockPlugin("org.test.cyc_a", requires=("org.test.cyc_b",))
    cyc_b = DummyMockPlugin("org.test.cyc_b", requires=("org.test.cyc_a",))
    missing = DummyMockPlugin("org.test.missing", requires=("org.test.nonexistent",))
    ok = DummyMockPlugin("org.test.ok")

    issues: list[Any] = []
    manager._activate_candidates(
        [(cyc_a.id, cyc_a), (cyc_b.id, cyc_b), (missing.id, missing), (ok.id, ok)],
        issues,
    )
    assert manager.is_active("org.test.ok")
    assert not manager.is_active("org.test.cyc_a")
    assert not manager.is_active("org.test.cyc_b")
    assert not manager.is_active("org.test.missing")
    by_src = {issue.source: issue.message for issue in issues}
    assert "Circular" in by_src["org.test.cyc_a"]
    assert "Circular" in by_src["org.test.cyc_b"]
    assert "Missing required plugin" in by_src["org.test.missing"]


def test_bundled_plugins_discover_in_dependency_order_and_protect_deactivate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("setuav_studio.plugin.manager.metadata.entry_points", lambda **_: ())
    monkeypatch.setattr("setuav_studio.plugin.manager.get_user_plugins_dir", lambda: tmp_path)
    api = StudioAPI()
    manager = PluginManager(api)
    issues = manager.discover()
    assert issues == []
    assert manager.is_active("org.setuav.studio.airframe_design")
    assert manager.is_active("org.setuav.studio.aerodynamics")
    assert manager.is_active("org.setuav.studio.electrical_propulsion")
    assert manager.is_active("org.setuav.studio.flight_performance")

    with pytest.raises(ValueError, match=r"org\.setuav\.studio\.aerodynamics"):
        manager.deactivate("org.setuav.studio.airframe_design")
    with pytest.raises(ValueError, match=r"org\.setuav\.studio\.flight_performance"):
        manager.deactivate("org.setuav.studio.electrical_propulsion")


def test_plugin_toggle_refreshes_open_project_derivers_issues_and_editor() -> None:
    from typing import ClassVar

    from PySide6.QtWidgets import QLabel

    from setuav_studio.api import ComponentTypeContribution
    from setuav_studio.project import ProjectDocument
    from setuav_studio.ui.panels.properties import PropertiesPanel

    class _CustomEditor(QLabel):
        pass

    class _GadgetPlugin:
        id = "org.test.gadget"
        provides: ClassVar[dict[str, str]] = {"org.test.gadget": "1.0.0"}

        def activate(self, api: StudioAPI) -> None:
            api.register_component_type(
                ComponentTypeContribution(
                    id="org.test:gadget",
                    name="Gadget",
                    editor=lambda comp: _CustomEditor(str(comp["id"])),
                )
            )
            api.register_component_deriver(
                "org.test:gadget",
                lambda comp, _by_id: comp.__setitem__("mass", 77.0),
            )

        def deactivate(self, api: StudioAPI) -> None:
            api.unregister_component_deriver("org.test:gadget")
            api.unregister_component_type("org.test:gadget")

    api = StudioAPI()
    manager = PluginManager(api)
    comp = {"id": "g1", "name": "Gadget 1", "type": "org.test:gadget", "mass": 0.0}
    project = ProjectDocument(
        Path("live_toggle.json"),
        "json",
        {
            "plugins": [{"id": "org.test.gadget", "version": "^1.0.0"}],
            "components": [comp],
        },
    )
    api._host.set_project(project)
    project.plugin_issues = manager.check_project_requirements(project.data)
    assert project.degraded

    panel = PropertiesPanel(api)
    api.set_selection(comp)
    assert panel._component_tabs is not None
    assert not isinstance(panel._component_tabs.widget(0), _CustomEditor)

    # Activating the plugin clears plugin_issues, runs derivers, and upgrades open editor.
    plugin = _GadgetPlugin()
    manager.activate(plugin)
    assert not project.degraded
    assert comp["mass"] == 77.0
    assert panel._component_tabs is not None
    assert isinstance(panel._component_tabs.widget(0), _CustomEditor)

    # Deactivating updates plugin_issues and replaces the unloaded plugin's editor.
    manager.deactivate("org.test.gadget")
    assert project.degraded
    assert panel._component_tabs is not None
    assert not isinstance(panel._component_tabs.widget(0), _CustomEditor)
    panel.deleteLater()
