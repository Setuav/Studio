"""Helpers for testing a Setuav Studio plugin.

The module imports without Qt, so headless tests can use it::

    from setuav_studio.testing import activate, check_imports_without_qt, check_lifecycle, studio

Give each test its own Studio data folder, so settings and installed plugins
stay out of the user's, by setting ``SETUAV_STUDIO_DATA_DIR``; the template
``setuav-studio plugin new`` writes does this in ``tests/conftest.py``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from setuav_studio.api import StudioAPI
from setuav_studio.plugin import PluginManager
from setuav_studio.plugin.sources import built_in_candidate, built_in_modules

if TYPE_CHECKING:
    from setuav_studio.plugin import StudioPlugin
    from setuav_studio.project import ProjectDocument


def studio(*, ui: bool = False) -> StudioAPI:
    """A new Studio with no plugins; ``ui=True`` attaches a user interface.

    A user interface needs a ``QApplication``; create one first.
    """
    api = StudioAPI()
    if ui:
        from setuav_studio.ui.api import StudioUI

        StudioUI(api)
    return api


def activate(plugin: StudioPlugin, api: StudioAPI) -> PluginManager:
    """Activate ``plugin`` on ``api`` as Studio does, built-in plugins it requires first.

    Deactivate it with the returned manager's ``deactivate(plugin.id)``, which
    also undoes what the plugin registered.
    """
    manager = PluginManager(api)
    for required in _required_built_ins(plugin):
        manager.activate(required)
    manager.activate(plugin)
    return manager


def check_lifecycle(
    make_plugin: Callable[[], StudioPlugin],
    api: StudioAPI,
    *,
    project: ProjectDocument | None = None,
) -> None:
    """Activate, deactivate and activate again a plugin made by ``make_plugin``.

    ``project``, if given, is opened while the plugin is active, so what the
    plugin registers when a project opens is checked too. Raises
    ``AssertionError`` when deactivation leaves a registration behind, one
    made after ``activate`` returned and not released in ``deactivate``, and
    when the plugin cannot be activated a second time.
    """
    plugin = make_plugin()
    manager = PluginManager(api)
    for required in _required_built_ins(plugin):
        manager.activate(required)
    before = _registrations(api)
    manager.activate(plugin)
    if project is not None:
        api._host.set_project(project)
    manager.deactivate(plugin.id)
    left = {
        area: sorted(map(str, now - before.get(area, frozenset())))
        for area, now in _registrations(api).items()
    }
    left = {area: keys for area, keys in left.items() if keys}
    if left:
        raise AssertionError(f"{plugin.id} left registrations after deactivation: {left}")
    again = make_plugin()
    manager.activate(again)
    manager.deactivate(again.id)
    # Deactivating saved the plugin as disabled; leave it enabled as it was.
    manager._disabled_plugins.discard(again.id)
    manager._save_disabled_plugins()


_BLOCK_QT = textwrap.dedent(
    """
    import importlib, sys, traceback

    class _NoQt:
        def find_spec(self, name, path=None, target=None):
            if name.partition(".")[0] in ("PySide6", "shiboken6", "OpenGL"):
                raise ImportError(f"{name} is not available without Qt")

    sys.meta_path.insert(0, _NoQt())
    failed = False
    for name in sys.argv[1:]:
        try:
            importlib.import_module(name)
        except Exception:
            failed = True
            print(f"--- {name}")
            traceback.print_exc(file=sys.stdout)
    sys.exit(1 if failed else 0)
    """
)


def check_imports_without_qt(modules: Iterable[str]) -> None:
    """Import ``modules`` in a new Python process where Qt cannot be imported.

    The process imports from the same paths as this one. Raises
    ``AssertionError`` with the tracebacks of the modules that need Qt, so a
    plugin's core stays usable from scripts. Leave its user interface modules
    out.
    """
    names = list(modules)
    result = subprocess.run(
        [sys.executable, "-c", _BLOCK_QT, *names],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )
    if result.returncode != 0:
        raise AssertionError(f"Modules need Qt:\n{result.stdout}{result.stderr}")


def _required_built_ins(plugin: object) -> list[StudioPlugin]:
    """The built-in plugins ``plugin`` requires, directly or not, in activation order."""
    built_ins: dict[str, Any] = {}
    for module_name in built_in_modules():
        candidate = built_in_candidate(module_name)
        if candidate is not None:
            built_ins[candidate.source_id] = candidate.target
            for provided_id in getattr(candidate.target, "provides", {}) or {}:
                built_ins.setdefault(str(provided_id), candidate.target)
    ordered: list[StudioPlugin] = []

    def visit(requires: Iterable[str]) -> None:
        for plugin_id in requires:
            target = built_ins.get(plugin_id)
            if target is None or any(type(p) is _class(target) for p in ordered):
                continue
            # A fresh object, as the built-in modules hold one shared instance.
            required = target() if isinstance(target, type) else type(target)()
            visit(getattr(required, "requires", ()))
            ordered.append(required)

    visit(getattr(plugin, "requires", ()))
    return ordered


def _class(target: object) -> type:
    return target if isinstance(target, type) else type(target)


def _registrations(api: StudioAPI) -> dict[str, frozenset[Any]]:
    """What is registered on ``api`` and its user interface, by area."""

    def ids(callbacks: Iterable[Any]) -> frozenset[Any]:
        return frozenset(f"{getattr(c, '__qualname__', c)} at {id(c):#x}" for c in callbacks)

    found: dict[str, frozenset[Any]] = {
        "component types": frozenset(api._component_types),
        "component models": frozenset(api._component_models),
        "component derivers": frozenset(api._component_derivers),
        "project derivers": frozenset(api._project_derivers),
        "project upgraders": frozenset(api._project_upgraders),
        "attachment anchors": frozenset(api._attachment_anchors),
        "component tree providers": frozenset(api._component_tree_providers),
        "component menu providers": frozenset(api._component_menu_providers),
        "project tree providers": frozenset(api._project_tree_providers),
        "solvers": frozenset(api._solver_runner._registry),
        "record types": frozenset(api._record_types),
        "operations": frozenset(api._operations),
        "scene providers": frozenset(api._scene_providers),
        "result providers": frozenset(api._result_providers),
        "project listeners": ids(api._project_listeners),
        "project content listeners": ids(api._project_content_listeners),
        "modified listeners": ids(api._modified_listeners),
        "selection listeners": ids(api._selection_listeners),
        "section selection listeners": ids(api._section_selection_listeners),
        "analysis selection listeners": ids(api._solver_config_selection_listeners),
        "solver icons": frozenset(api._solver_icons),
        "problems": frozenset(api._plugin_problems),
        "event subscribers": frozenset(
            f"{event}: {name}"
            for event, handlers in api._event_subscribers.items()
            for name in ids(handlers)
        ),
    }
    if api.has_ui:
        ui = api.ui
        found |= {
            "panels": frozenset(p.id for p in ui._pending_panels),
            "toolbar items": frozenset(i.id for i in ui._pending_toolbar_items),
            "actions": frozenset(f"{a.menu}/{a.title}" for a in ui._pending_actions),
            "settings pages": frozenset(ui._settings_pages),
            "component editors": frozenset(ui._component_editors),
            "kind editors": frozenset(ui._kind_editors),
            "kind icons": frozenset(ui._kind_icons),
        }
    icons = sys.modules.get("setuav_studio.ui.style.icons")
    if icons is not None:
        found["plugin icons"] = frozenset(icons._PLUGIN_ICON_NAMES)
    return found


__all__ = ["activate", "check_imports_without_qt", "check_lifecycle", "studio"]
