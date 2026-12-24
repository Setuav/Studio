"""PluginManager: discovery, lifecycle, dependency order and compatibility."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QWidget

from setuav_studio.api import Problem, StudioAPI, ToolbarContribution
from setuav_studio.plugin import PluginManager
from tests._common import get_qapp


@pytest.fixture(autouse=True)
def qapp() -> Any:
    return get_qapp()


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


def _candidates(*plugins: Any) -> list[Any]:
    from setuav_studio.plugin import PluginInfo, PluginSource
    from setuav_studio.plugin.sources import Candidate

    return [Candidate(p.id, p, PluginInfo(PluginSource.ENVIRONMENT)) for p in plugins]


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
# 3. Development Folders & Compatibility
# ==============================================================================


def _plugin_project(
    folder: Path, *, dependencies: str = "[]", plugin_id: str = "org.test.dev"
) -> Path:
    """A plugin project with a src layout, as ``setuav-studio plugin new`` makes."""
    package = folder / "src" / folder.name.replace("-", "_")
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        "class Plugin:\n"
        f"    id = {plugin_id!r}\n"
        "    def activate(self, api):\n"
        "        self.active = True\n"
        "    def deactivate(self, api):\n"
        "        self.active = False\n",
        "utf-8",
    )
    (folder / "pyproject.toml").write_text(
        "[project]\n"
        f'name = "{folder.name}"\n'
        'version = "1.2.0"\n'
        f"dependencies = {dependencies}\n"
        '[project.entry-points."setuav_studio.plugins"]\n'
        f'"{plugin_id}" = "{package.name}:Plugin"\n',
        "utf-8",
    )
    return folder


def test_development_folders_are_remembered(tmp_path: Path) -> None:
    manager = PluginManager(StudioAPI())
    folder = tmp_path / "extra_plugins"
    folder.mkdir()

    assert manager.add_development_folder(folder)
    assert not manager.add_development_folder(folder)
    assert PluginManager(StudioAPI()).development_folders == (folder.resolve(),)
    assert manager.remove_development_folder(folder)
    assert not manager.remove_development_folder(folder)
    assert manager.development_folders == ()


def test_a_development_folder_loads_its_plugin_from_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from setuav_studio.plugin import PluginSource

    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
    manager = PluginManager(StudioAPI())
    project = _plugin_project(tmp_path / "acme-dev-tools")
    manager.add_development_folder(project)

    manager.discover()

    assert manager.is_active("org.test.dev")
    info = manager.info("org.test.dev")
    assert info is not None
    assert (info.source, info.distribution, info.version) == (
        PluginSource.DEVELOPMENT,
        "acme-dev-tools",
        "1.2.0",
    )
    assert info.location == project

    plugin: Any = manager._plugins["org.test.dev"]
    assert manager.remove_development_folder(project)
    assert plugin.active is False
    assert manager.info("org.test.dev") is None
    assert "org.test.dev" not in [p.id for p in manager.known_plugins]
    assert "acme_dev_tools" not in sys.modules
    assert str(project / "src") not in sys.path
    assert not manager.is_disabled("org.test.dev"), "it starts when the folder is added again"


def test_a_plugin_for_another_studio_version_is_listed_but_not_activated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
    monkeypatch.setattr("setuav_studio.plugin.manager.studio_version", lambda: "0.4.0")
    manager = PluginManager(StudioAPI())
    project = _plugin_project(
        tmp_path / "old-tools", dependencies='["setuav-studio>=0.2,<0.3"]', plugin_id="org.test.old"
    )
    manager.add_development_folder(project)

    issues = manager.discover()

    reason = "Needs Setuav Studio <0.3,>=0.2; this is 0.4.0"
    assert [(issue.source, issue.message) for issue in issues] == [("org.test.old", reason)]
    assert not manager.is_active("org.test.old")
    assert [plugin.id for plugin in manager.known_plugins if plugin.id == "org.test.old"]
    assert manager.incompatibility("org.test.old") == reason
    with pytest.raises(ValueError, match="Needs Setuav Studio"):
        manager.activate_plugin("org.test.old")


def test_a_folder_that_is_not_a_plugin_project_is_reported(tmp_path: Path) -> None:
    manager = PluginManager(StudioAPI())
    manager.add_development_folder(tmp_path)

    issues: list[Any] = []
    assert manager._development_candidates(issues) == []
    assert [issue.source for issue in issues] == [str(tmp_path.resolve())]
    assert "no pyproject.toml" in issues[0].message


def test_a_broken_plugin_entry_point_is_reported(tmp_path: Path) -> None:
    manager = PluginManager(StudioAPI())
    folder = tmp_path / "broken_plugin"
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        '[project.entry-points."setuav_studio.plugins"]\n'
        'broken = "setuav_missing_module_xyz:PLUGIN"\n',
        "utf-8",
    )
    manager.add_development_folder(folder)

    issues: list[Any] = []
    candidates = manager._development_candidates(issues)

    assert candidates == []
    assert [issue.source for issue in issues] == [str(folder.resolve())]
    assert "setuav_missing_module_xyz" in issues[0].message


# ==============================================================================
# 4. Dependency Ordering & Reverse-Dependency Protection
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
        _candidates(top, mid, side, base),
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
        _candidates(cyc_a, cyc_b, missing, ok),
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
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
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
    from setuav_studio.ui.api import StudioUI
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
                    derive=lambda comp, _by_id: comp.__setitem__("mass", 77.0),
                )
            )
            api.ui.register_component_editor(
                "org.test:gadget", lambda comp: _CustomEditor(str(comp["id"]))
            )

    api = StudioAPI()
    StudioUI(api)
    manager = PluginManager(api)
    comp = {"id": "g1", "name": "Gadget 1", "type": "org.test:gadget", "mass": 0.0}
    project = ProjectDocument(
        Path("live_toggle.suav"),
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


def _dead_pid() -> int:
    """The id of a process that has ended."""
    import subprocess

    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def test_a_plugin_that_crashed_studio_while_loading_is_disabled_next_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    from setuav_studio.settings import app_data_dir

    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
    project = _plugin_project(tmp_path / "crashy", plugin_id="org.test.crashy")
    manager = PluginManager(StudioAPI())
    manager.add_development_folder(project)
    # A Studio that died importing it, and one still running that is loading it.
    dead = app_data_dir() / f"plugin-loading.{_dead_pid()}"
    dead.write_text("org.test.crashy", "utf-8")
    running = app_data_dir() / f"plugin-loading.{os.getppid()}"
    running.write_text("org.test.other", "utf-8")

    issues = manager.discover()

    assert not dead.exists() and running.exists()
    running.unlink()
    assert not manager.is_active("org.test.crashy")
    assert "crashy" not in sys.modules, "a disabled plugin is not imported"
    assert PluginManager(StudioAPI()).is_disabled("org.test.crashy")
    assert not manager.is_disabled("org.test.other")
    assert [issue.source for issue in issues] == ["org.test.crashy"]
    assert "closed while loading or activating it" in issues[0].message

    manager.set_enabled("org.test.crashy", True)
    assert manager.is_active("org.test.crashy")
    assert list(app_data_dir().glob("plugin-loading.*")) == []
    with pytest.raises(RuntimeError):
        manager.activate(FailingMockPlugin())
    assert list(app_data_dir().glob("plugin-loading.*")) == [], "raising is not crashing"


def test_studio_dying_while_importing_a_plugin_leaves_it_marked(tmp_path: Path) -> None:
    import os
    import subprocess

    from setuav_studio.settings import app_data_dir

    project = _plugin_project(tmp_path / "crashy", plugin_id="org.test.crashy")
    init = project / "src" / "crashy" / "__init__.py"
    init.write_text("import os\nos._exit(3)\n", "utf-8")
    script = (
        "from setuav_studio.api import StudioAPI\n"
        "from setuav_studio.plugin import PluginManager\n"
        "manager = PluginManager(StudioAPI())\n"
        f"manager.add_development_folder({str(project)!r})\n"
        "manager.discover()\n"
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}

    process = subprocess.run([sys.executable, "-c", script], env=env, check=False)

    assert process.returncode == 3
    markers = list(app_data_dir().glob("plugin-loading.*"))
    assert [m.read_text("utf-8") for m in markers] == ["org.test.crashy"]
    for marker in markers:
        marker.unlink()


def test_a_plugin_that_exits_fails_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
    project = _plugin_project(tmp_path / "leaver", plugin_id="org.test.leaver")
    init = project / "src" / "leaver" / "__init__.py"
    init.write_text("raise SystemExit('no licence')\n", "utf-8")
    manager = PluginManager(StudioAPI())
    manager.add_development_folder(project)

    issues = manager.discover()

    assert [issue.message for issue in issues] == ["it tried to end Studio (no licence)"]
    assert manager.is_active("org.setuav.studio.airframe_design")


def test_a_job_that_may_be_stopped_marks_no_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    from setuav_studio.settings import app_data_dir

    monkeypatch.setattr(PluginManager, "marks_loading", False)
    manager = PluginManager(StudioAPI())
    with manager._loading("org.test.slow"):
        assert list(app_data_dir().glob("plugin-loading.*")) == []


def _no_editor(selection: dict[str, Any]) -> QWidget:
    return QWidget()


class _RegisteringPlugin:
    """Registers one of most things and has no deactivate: Studio undoes them."""

    id = "org.test.registering"

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.heard: list[Any] = []

    def activate(self, api: StudioAPI) -> None:
        from setuav_studio.api import ComponentTypeContribution

        api.register_component_type(
            ComponentTypeContribution(
                id="org.test:part", name="Part", derive=lambda component, project: None
            )
        )
        api.register_solver("org.test.solver", object)
        api.subscribe("org.test.event", self.heard.append)
        api.on_project_content_changed(self.heard.append)
        api.set_problems(self.id, [Problem("p", "Problem", "From the plugin")])
        if api.has_ui:
            api.ui.register_kind_editor("org.test.kind", _no_editor)
            api.ui.register_toolbar_item(
                ToolbarContribution(id="org.test.tool", title="Tool", callback=lambda: None)
            )
        if self.fail:
            raise RuntimeError("halfway")


def _registered(api: StudioAPI) -> dict[str, bool]:
    return {
        "type": api.get_component_type("org.test:part") is not None,
        "deriver": "org.test:part" in api._component_derivers,
        "solver": api.get_solver_class("org.test.solver") is not None,
        "event": bool(api._event_subscribers.get("org.test.event")),
        "content": bool(api._project_content_listeners),
        "problems": bool(api.plugin_problems()),
        "kind editor": api.ui.has_kind_editor("org.test.kind"),
        "toolbar": any(i.id == "org.test.tool" for i in api.ui._pending_toolbar_items),
    }


def test_deactivating_undoes_what_the_plugin_registered() -> None:
    from tests._common import studio_api_with_ui

    api = studio_api_with_ui()
    manager = PluginManager(api)
    manager.activate(_RegisteringPlugin())
    assert all(_registered(api).values()), _registered(api)

    manager.deactivate("org.test.registering")

    assert not any(_registered(api).values()), _registered(api)


def test_a_plugin_that_fails_to_activate_leaves_nothing_behind() -> None:
    from tests._common import studio_api_with_ui

    api = studio_api_with_ui()
    manager = PluginManager(api)

    with pytest.raises(RuntimeError, match="halfway"):
        manager.activate(_RegisteringPlugin(fail=True))

    assert not any(_registered(api).values()), _registered(api)
    assert not manager.is_active("org.test.registering")


def test_a_registration_another_plugin_replaced_is_left_alone() -> None:
    from tests._common import studio_api_with_ui

    api = studio_api_with_ui()
    manager = PluginManager(api)
    manager.activate(_RegisteringPlugin())

    def replacement(selection: dict[str, Any]) -> QWidget:
        return QWidget()

    api.ui.register_kind_editor("org.test.kind", replacement)
    tool = ToolbarContribution(id="org.test.tool", title="Other", callback=lambda: None)
    api.ui.register_toolbar_item(tool)
    manager.deactivate("org.test.registering")

    assert api.ui._kind_editors["org.test.kind"] is replacement
    assert tool in api.ui._pending_toolbar_items


def test_overriding_a_native_component_type_ends_with_the_plugin() -> None:
    from setuav_studio.api import ComponentTypeContribution
    from setuav_studio.api.native import POINT_MASS_TYPE

    api = StudioAPI()
    native = api.get_component_type(POINT_MASS_TYPE)
    native_model = api._component_models.get(POINT_MASS_TYPE)
    assert native is not None

    class _Overriding:
        id = "org.test.overriding"

        def activate(self, api: StudioAPI) -> None:
            api.register_component_type(
                ComponentTypeContribution(id=POINT_MASS_TYPE, name="Better", model=dict)
            )

    manager = PluginManager(api)
    manager.activate(_Overriding())
    assert api.get_component_type_label(POINT_MASS_TYPE) == "Better"

    manager.deactivate("org.test.overriding")

    assert api.get_component_type(POINT_MASS_TYPE) is native
    assert api._component_models.get(POINT_MASS_TYPE) is native_model


def test_what_others_register_while_a_plugin_activates_stays_theirs() -> None:
    api = StudioAPI()
    heard: list[Any] = []

    # Studio's own listener subscribes in response to the plugin's event.
    def on_ready(_payload: object) -> None:
        api.subscribe("org.test.later", heard.append)

    api.subscribe("org.test.ready", on_ready)

    class _Announcing:
        id = "org.test.announcing"

        def activate(self, api: StudioAPI) -> None:
            api.publish("org.test.ready")

    manager = PluginManager(api)
    manager.activate(_Announcing())
    manager.deactivate("org.test.announcing")

    api.publish("org.test.later", 1)
    assert heard == [1]


def test_a_listener_that_raises_when_first_called_is_removed() -> None:
    api = StudioAPI()

    def fails(_selection: object) -> None:
        raise RuntimeError("first call")

    class _Listening:
        id = "org.test.listening"

        def activate(self, api: StudioAPI) -> None:
            api.on_selection_changed(fails)

    with pytest.raises(RuntimeError, match="first call"):
        PluginManager(api).activate(_Listening())

    assert fails not in api._selection_listeners


class _ContributingPlugin:
    """Registers a component type and a solver, as an installed plugin would."""

    def __init__(self, plugin_id: str) -> None:
        self.id = plugin_id

    def activate(self, api: StudioAPI) -> None:
        from setuav_studio.api import ComponentTypeContribution

        api.register_component_type(ComponentTypeContribution(id=f"{self.id}:part", name="Part"))
        api.register_solver(f"{self.id}.solver", object)


def _installed(*plugins: Any) -> list[Any]:
    from setuav_studio.plugin import PluginInfo, PluginSource
    from setuav_studio.plugin.sources import Candidate

    return [
        Candidate(p.id, p, PluginInfo(PluginSource.INSTALLED, f"{p.id}-pkg", "1.4.0"))
        for p in plugins
    ]


def test_a_project_records_the_installed_plugins_it_uses() -> None:
    from setuav_studio.plugin import PluginInfo, PluginSource
    from setuav_studio.plugin.sources import Candidate

    manager = PluginManager(StudioAPI())
    built_in = _ContributingPlugin("org.test.built-in")
    manager._activate_candidates(
        [
            *_installed(
                _ContributingPlugin("org.test.typed"),
                _ContributingPlugin("org.test.solving"),
                DummyMockPlugin("org.test.storing"),
                DummyMockPlugin("org.test.unused"),
            ),
            Candidate(built_in.id, built_in, PluginInfo(PluginSource.BUILT_IN, "setuav-studio")),
        ],
        [],
    )
    data: dict[str, Any] = {
        "plugins": [
            {"id": "org.test.unused", "version": ">=1.0"},
            {"id": "org.test.elsewhere", "version": ">=2.0", "package": "elsewhere"},
        ],
        "components": [
            {"id": "p", "type": "org.test.typed:part"},
            {"id": "b", "type": "org.test.built-in:part"},
        ],
        "solver_configs": {"c": {"solver_id": "org.test.solving.solver"}},
        "extensions": {"org.test.storing": {"settings": 1}, "org.test.unused": {}},
    }

    plugins = manager.project_plugins(data)

    assert plugins == [
        {"id": f"org.test.{name}", "version": ">=1.4.0", "package": f"org.test.{name}-pkg"}
        for name in ("solving", "storing", "typed")
    ] + [{"id": "org.test.elsewhere", "version": ">=2.0", "package": "elsewhere"}]
    data["plugins"] = plugins
    assert manager.check_project_requirements(data) == ["Missing plugin: org.test.elsewhere"]
    assert manager.missing_project_plugins(data) == ["elsewhere>=2.0"]


def test_saving_a_project_writes_the_plugins_it_needs(tmp_path: Path) -> None:
    from setuav_studio.project import create_project, open_project, save_project

    api = StudioAPI()
    manager = PluginManager(api)
    manager._activate_candidates(_installed(_ContributingPlugin("org.test.typed")), [])
    project = create_project(tmp_path / "plane.suav")
    project.data["components"].append({"id": "p", "type": "org.test.typed:part", "name": "P"})

    save_project(project, api=api)

    assert open_project(project.path).data["plugins"] == [
        {"id": "org.test.typed", "version": ">=1.4.0", "package": "org.test.typed-pkg"}
    ]


def test_a_project_needing_a_newer_plugin_reports_it() -> None:
    manager = PluginManager(StudioAPI())
    manager._activate_candidates(_installed(DummyMockPlugin("org.test.old")), [])

    issues = manager.check_project_requirements(
        {"plugins": [{"id": "org.test.old", "version": ">=2.0", "package": "old"}]}
    )

    assert issues == ["Incompatible plugin: org.test.old 1.4.0 (requires >=2.0)"]


def test_a_project_holding_data_of_a_plugin_not_running_reports_it() -> None:
    manager = PluginManager(StudioAPI())
    manager._activate_candidates(
        _installed(
            DummyMockPlugin("org.test.off"),
            FailingMockPlugin(),
            DummyMockPlugin("org.test.on"),
        ),
        [],
    )
    manager.set_enabled("org.test.off", False)
    # Saved before projects listed their plugins: only the data tells.
    data: dict[str, Any] = {
        "plugins": [],
        "extensions": {"org.test.on": {"a": 1}, "org.test.gone": {"b": 2}},
        "components": [
            {"id": "w", "extensions": {"org.test.off": {"c": 3}, "org.test.failing": {"d": 4}}}
        ],
    }

    assert manager.check_project_requirements(data) == [
        "Plugin did not start: org.test.failing",
        "Missing plugin: org.test.gone",
        "Disabled plugin: org.test.off",
    ]
    assert manager.missing_project_plugins(data) == []
    assert [entry["id"] for entry in manager.project_plugins(data)] == [
        "org.test.on",
        "org.test.failing",
        "org.test.off",
    ], "saving lists the plugins whose data it keeps"


def test_only_a_plain_package_name_is_offered_for_installation() -> None:
    manager = PluginManager(StudioAPI())
    entries = [
        {"id": "a", "package": "evil @ https://attacker.example/evil.whl"},
        {"id": "b", "package": "/home/someone/plugin"},
        {"id": "c", "package": ""},
        {"id": "d", "package": "acme", "version": "; rm -rf"},
        {"id": "e", "package": ["acme"]},
        {"id": "f", "package": "acme-tools", "version": ">=1.2"},
        {"id": "g", "package": "acme.other"},
        {"id": "h", "version": ">=1.0"},
    ]

    assert manager.missing_project_plugins({"plugins": entries}) == [
        "acme-tools>=1.2",
        "acme.other",
    ]


def test_a_plugin_from_a_development_folder_records_no_package() -> None:
    from setuav_studio.plugin import PluginInfo, PluginSource
    from setuav_studio.plugin.sources import Candidate

    manager = PluginManager(StudioAPI())
    plugin = DummyMockPlugin("org.test.dev")
    manager._activate_candidates(
        [Candidate(plugin.id, plugin, PluginInfo(PluginSource.DEVELOPMENT, "dev-tools", "0.2.0"))],
        [],
    )

    assert manager.project_plugins({"extensions": {"org.test.dev": {"x": 1}}}) == [
        {"id": "org.test.dev", "version": ">=0.2.0"}
    ]


def test_a_plugin_is_deactivated_even_when_its_deactivate_raises() -> None:
    class _Broken(_ContributingPlugin):
        def deactivate(self, api: StudioAPI) -> None:
            raise RuntimeError("broken deactivate")

    api = StudioAPI()
    manager = PluginManager(api)
    manager.activate(_Broken("org.test.broken"))

    with pytest.raises(RuntimeError, match="broken deactivate"):
        manager.deactivate("org.test.broken")

    assert not manager.is_active("org.test.broken")
    assert api.get_component_type("org.test.broken:part") is None


def test_releasing_a_package_deactivates_its_plugins_dependents_first() -> None:
    from setuav_studio.plugin import PluginInfo, PluginSource
    from setuav_studio.plugin.sources import Candidate

    def installed(plugin: Any, package: str) -> Any:
        return Candidate(plugin.id, plugin, PluginInfo(PluginSource.INSTALLED, package, "1.0"))

    manager = PluginManager(StudioAPI())
    base = DummyMockPlugin("org.test.base")
    top = DummyMockPlugin("org.test.top", requires=("org.test.base",))
    user = DummyMockPlugin("org.test.user", requires=("org.test.lone",))
    lone = DummyMockPlugin("org.test.lone")
    manager._activate_candidates(
        [
            installed(base, "acme-suite"),
            installed(top, "acme-suite"),
            installed(lone, "acme-lone"),
            installed(user, "acme-user"),
        ],
        [],
    )

    assert sorted(manager.release_package("acme-suite")) == ["org.test.base", "org.test.top"]
    assert base.deactivated and top.deactivated
    assert manager.info("org.test.base") is None

    with pytest.raises(ValueError, match=r"org\.test\.user requires org\.test\.lone"):
        manager.release_package("acme-lone")
    assert manager.is_active("org.test.lone")


def test_a_plugin_that_failed_to_start_is_not_shown_as_disabled() -> None:
    manager = PluginManager(StudioAPI())
    issues: list[Any] = []
    manager._activate_candidates(
        _candidates(FailingMockPlugin(), DummyMockPlugin("org.test.ok")), issues
    )
    manager.set_enabled("org.test.ok", False)

    assert manager.status("org.test.failing") == "failed"
    assert manager.status("org.test.ok") == "disabled"
    assert [issue.source for issue in issues] == ["org.test.failing"]


def test_a_plugins_icons_load_before_it_activates_and_go_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests._common import get_qapp, studio_api_with_ui

    get_qapp()
    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
    project = _plugin_project(tmp_path / "iconic", plugin_id="org.test.iconic")
    package = project / "src" / "iconic"
    (package / "icons").mkdir()
    (package / "icons" / "test_iconic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24"/></svg>',
        "utf-8",
    )
    (package / "__init__.py").write_text(
        "from setuav_studio.ui.style.icons import get_icon\n"
        "class Plugin:\n"
        "    id = 'org.test.iconic'\n"
        "    icons = 'icons'\n"
        "    def activate(self, api):\n"
        "        self.drawn = not get_icon('test_iconic').isNull()\n",
        "utf-8",
    )
    manager = PluginManager(studio_api_with_ui())
    manager.add_development_folder(project)

    assert manager.discover() == []
    plugin: Any = manager._plugins["org.test.iconic"]
    assert plugin.drawn, "usable while it activates"
    manager.deactivate("org.test.iconic")
    from setuav_studio.ui.style.icons import get_icon

    with pytest.raises(ValueError, match="test_iconic"):
        get_icon("test_iconic")


def test_deactivating_plugin_with_tree_provider_does_not_notify_mid_teardown() -> None:
    """Ö2-1: removing a project_tree_provider during release must not call still-registered derivers."""
    from setuav_studio.project import ProjectDocument

    api = StudioAPI()
    api._host.set_project(ProjectDocument(Path("p.suav"), {"components": []}))
    called_after_deactivate: list[bool] = []

    class _Plugin:
        id = "org.test.tree"
        deactivated = False

        def activate(self, api: StudioAPI) -> None:
            api.register_project_deriver("org.test.tree.d", self._derive)
            api.register_project_tree_provider("org.test.tree.t", lambda _p: ())

        def _derive(self, _project: Any) -> None:
            if self.deactivated:
                called_after_deactivate.append(True)

        def deactivate(self, _api: StudioAPI) -> None:
            self.deactivated = True

    manager = PluginManager(api)
    manager.activate(_Plugin())
    manager.deactivate("org.test.tree")

    assert called_after_deactivate == []


def test_release_registrations_completes_cleanup_when_one_release_raises() -> None:
    """Ö2-2: an exception in one release callback must not abort remaining cleanup or leave plugin active."""
    api = StudioAPI()
    ran: list[str] = []

    class _Plugin:
        id = "org.test.failing-release"

        def activate(self, api: StudioAPI) -> None:
            api._tracked(lambda: ran.append("first"))
            api._tracked(lambda: (_ for _ in ()).throw(RuntimeError("release boom")))
            api._tracked(lambda: ran.append("third"))

    manager = PluginManager(api)
    manager.activate(_Plugin())

    with pytest.raises(RuntimeError, match="release boom"):
        manager.deactivate("org.test.failing-release")

    assert ran == ["third", "first"]
    assert not manager.is_active("org.test.failing-release")


def test_a_discovery_limited_to_some_plugins_leaves_the_settings_as_they_are(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from setuav_studio.settings import load_settings, save_settings

    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
    save_settings({"plugins/disabled": ["org.setuav.studio.airframe_design"]})
    api = StudioAPI()
    manager = PluginManager(api)

    issues = manager.discover(only=["org.setuav.studio.airframe_design", "org.test.absent"])

    assert set(manager._plugins) == {"org.setuav.studio.airframe_design"}, (
        "the listed one, though disabled in the settings, and no other"
    )
    assert [(i.source, i.message) for i in issues] == [
        ("org.test.absent", "No such plugin is installed")
    ]
    assert load_settings()["plugins/disabled"] == ["org.setuav.studio.airframe_design"]


def test_a_limited_discovery_leaves_the_marks_of_crashed_loads_for_studio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from setuav_studio.plugin.manager import _MARKER_PREFIX
    from setuav_studio.settings import app_data_dir, load_settings

    monkeypatch.setattr("setuav_studio.plugin.manager.plugin_entry_points", lambda: [])
    app_data_dir().mkdir(parents=True, exist_ok=True)
    marker = app_data_dir() / f"{_MARKER_PREFIX}999999"
    marker.write_text("org.test.crashed", "utf-8")

    PluginManager(StudioAPI()).discover(only=["org.setuav.studio.airframe_design"])

    assert marker.is_file(), "Studio's next start handles it"
    assert "plugins/disabled" not in load_settings()
