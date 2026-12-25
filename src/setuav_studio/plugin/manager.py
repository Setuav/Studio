from __future__ import annotations

import logging
import os
import re
import sys
from collections.abc import Collection, Iterable, Iterator
from contextlib import contextmanager
from importlib import metadata
from importlib.machinery import ExtensionFileLoader
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, cast

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name

from setuav_studio.settings import app_data_dir, load_settings, save_settings

from .environment import PackageState, PluginEnvironment
from .plugin import StudioPlugin
from .requirements import (
    PluginLoadIssue,
    _order_plugins_by_dependencies,
    _plugin_requires,
    _plugin_sort_key,
    _version_satisfies,
)
from .sources import (
    Candidate,
    PluginInfo,
    PluginSource,
    built_in_candidate,
    built_in_modules,
    development_candidates,
    entry_point_info,
    incompatibility,
    plugin_entry_points,
    studio_version,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

logger = logging.getLogger(__name__)
_DISABLED_PLUGINS_KEY = "plugins/disabled"
_DEVELOPMENT_FOLDERS_KEY = "plugins/development_folders"


class PluginManager:
    #: Whether a plugin that ends this process while loading is disabled at the next start.
    marks_loading: ClassVar[bool] = True

    def __init__(self, api: StudioAPI, environment: PluginEnvironment | None = None) -> None:
        """Manage the plugins of ``api``; installed ones come from ``environment``,
        by default the plugin environment in Studio's data folder."""
        self._api = api
        self._environment = environment or PluginEnvironment.from_settings()
        self._environment.activate()
        self._plugins: dict[str, StudioPlugin] = {}
        self._candidates: dict[str, StudioPlugin] = {}
        self._disabled_plugins = self._load_disabled_plugins()
        self._development_folders: list[Path] = self._load_development_folders()
        self._load_issues: list[PluginLoadIssue] = []
        self._info: dict[str, PluginInfo] = {}
        self._incompatible: dict[str, str] = {}
        self._providers: dict[str, str] = {}
        self._plugin_providers: dict[str, dict[str, str]] = {}
        self._discovering: bool = False
        # Whether discovery only lists the plugins, importing none.
        self._surveying: bool = False
        # The plugins a discovery is limited to, whatever the settings say.
        self._only: frozenset[str] | None = None
        api._host.bind_project_requirement_checker(self.check_project_requirements)
        api._host.bind_project_plugin_recorder(self.project_plugins)

    @property
    def load_issues(self) -> tuple[PluginLoadIssue, ...]:
        """Return issues from the most recent discovery pass."""
        return tuple(self._load_issues)

    @property
    def known_plugins(self) -> tuple[StudioPlugin, ...]:
        """Return discovered plugin candidates ordered by plugin ID."""
        return tuple(sorted(self._candidates.values(), key=_plugin_sort_key))

    @property
    def api(self) -> StudioAPI:
        """The Studio the plugins are activated on."""
        return self._api

    @property
    def environment(self) -> PluginEnvironment:
        """Where installed plugins and their dependencies live."""
        return self._environment

    @property
    def development_folders(self) -> tuple[Path, ...]:
        """The plugin projects loaded from their source folders, for plugin development."""
        return tuple(self._development_folders)

    def add_development_folder(self, folder_path: str | Path) -> bool:
        """Load the plugin project in ``folder_path`` from now on; False if already added."""
        path = Path(folder_path).resolve()
        if path in self._development_folders:
            return False
        self._development_folders.append(path)
        self._save_development_folders()
        return True

    def remove_development_folder(self, folder_path: str | Path) -> bool:
        """Stop loading the plugin project in ``folder_path``; False if it was not added.

        Its plugins are deactivated and forgotten, and its modules unloaded,
        so adding the folder again loads its current source.

        @throws ValueError A plugin from elsewhere requires one of its plugins;
            nothing changed.
        """
        path = Path(folder_path).resolve()
        if path not in self._development_folders:
            return False
        plugin_ids = [
            plugin_id
            for plugin_id, info in self._info.items()
            if info.source is PluginSource.DEVELOPMENT and info.location == path
        ]
        self._release(plugin_ids, str(path))
        self._development_folders.remove(path)
        self._save_development_folders()
        for source_root in (str(path / "src"), str(path)):
            while source_root in sys.path:
                sys.path.remove(source_root)
        for module_name, module in list(sys.modules.items()):
            module_file = getattr(module, "__file__", None)
            if module_file and Path(module_file).resolve().is_relative_to(path):
                del sys.modules[module_name]
        return True

    def info(self, plugin_id: str) -> PluginInfo | None:
        """Where a discovered plugin comes from, its version and the Studio versions it needs."""
        return self._info.get(plugin_id)

    def incompatibility(self, plugin_id: str) -> str | None:
        """Why a discovered plugin cannot run on this Studio, or None when it can."""
        return self._incompatible.get(plugin_id)

    def is_active(self, plugin_id: str) -> bool:
        """Return whether a plugin is currently active."""
        return plugin_id in self._plugins

    def is_disabled(self, plugin_id: str) -> bool:
        """Return whether a plugin was explicitly disabled by the user."""
        return plugin_id in self._disabled_plugins

    def status(self, plugin_id: str) -> str:
        """``"incompatible"``, ``"active"``, ``"disabled"`` by the user, or ``"failed"``:
        enabled but not active, its reason among :attr:`load_issues`."""
        if self.incompatibility(plugin_id):
            return "incompatible"
        if self.is_active(plugin_id):
            return "active"
        return "disabled" if self.is_disabled(plugin_id) else "failed"

    def activate(self, plugin: StudioPlugin) -> None:
        if plugin.id in self._plugins:
            raise ValueError(f"Plugin is already active: {plugin.id}")
        if reason := self._incompatible.get(plugin.id):
            raise ValueError(f"Cannot activate {plugin.id}: {reason}")
        missing = [
            dep
            for dep in _plugin_requires(plugin)
            if dep not in self._plugins and dep not in self._providers
        ]
        if missing:
            raise ValueError(
                f"Cannot activate {plugin.id}: requires active plugin(s): {', '.join(missing)}"
            )
        # A discovery limited to some plugins activates them without enabling them.
        was_disabled = self._only is None and plugin.id in self._disabled_plugins
        self._candidates[plugin.id] = plugin
        if was_disabled:
            self._disabled_plugins.discard(plugin.id)
        logger.info("Activating plugin: %s", plugin.id)
        host = self._api._host
        try:
            with self._loading(plugin.id), host.registering_for(plugin.id):
                self._load_assets(plugin)
                plugin.activate(cast(Any, self._api))
        except Exception:
            # Leave nothing of a plugin that failed halfway.
            host.release_registrations(plugin.id)
            if was_disabled:
                self._disabled_plugins.add(plugin.id)
            raise
        self._plugins[plugin.id] = plugin
        if was_disabled:
            self._save_disabled_plugins()
        provides = getattr(plugin, "provides", {})
        if isinstance(provides, dict):
            provided = {str(plugin_id): str(version) for plugin_id, version in provides.items()}
            self._providers.update(provided)
            self._plugin_providers[plugin.id] = provided
        if not self._discovering and self._api.project is not None:
            self._api._host.refresh_after_plugin_change()

    def deactivate(self, plugin_id: str) -> None:
        """Deactivate an active plugin and undo what it registered.

        The plugin is deactivated even when its own ``deactivate`` raises; the
        error is raised afterwards.

        @throws ValueError It is not active, or another active plugin requires it.
        """
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            raise ValueError(f"Plugin is not active: {plugin_id}")
        dependents = self._dependents(plugin_id, self._plugins.keys() - {plugin_id})
        if dependents:
            raise ValueError(f"Cannot deactivate {plugin_id}: required by {', '.join(dependents)}")
        logger.info("Deactivating plugin: %s", plugin_id)
        deactivate = getattr(plugin, "deactivate", None)
        try:
            if callable(deactivate):
                deactivate(self._api)
        finally:
            try:
                self._api._host.release_registrations(plugin_id)
            finally:
                self._plugins.pop(plugin_id, None)
                self._disabled_plugins.add(plugin_id)
                self._save_disabled_plugins()
                for provided_id in self._plugin_providers.pop(plugin_id, {}):
                    self._providers.pop(provided_id, None)
                if self._api.project is not None:
                    self._api._host.refresh_after_plugin_change()

    def _load_assets(self, plugin: StudioPlugin) -> None:
        """Register the SVG icons and the translations in the folders the plugin's
        ``icons`` and ``translations`` name, relative to its module, so that everything
        it registers can use them; with a user interface only. Deactivation removes them."""
        icons = getattr(plugin, "icons", None)
        translations = getattr(plugin, "translations", None)
        if not (icons or translations) or self._api._ui is None:
            return
        module = sys.modules.get(type(plugin).__module__)
        module_file = getattr(module, "__file__", None)
        if not module_file:
            raise ValueError(f"Cannot find the module of plugin {plugin.id} to load its files")
        parent = Path(module_file).parent
        if icons:
            self._api._ui._load_plugin_icons(plugin.id, parent / str(icons))
        if translations:
            self._api._ui._load_plugin_translations(plugin.id, parent / str(translations))

    def _dependents(self, plugin_id: str, among: Iterable[str]) -> list[str]:
        """The active plugins in ``among`` that require ``plugin_id`` or what it provides."""
        owned_ids = {plugin_id, *self._plugin_providers.get(plugin_id, ())}
        return sorted(
            other_id
            for other_id in among
            if other_id in self._plugins
            and any(dep in owned_ids for dep in _plugin_requires(self._plugins[other_id]))
        )

    def discover(self, only: Collection[str] | None = None) -> list[PluginLoadIssue]:
        """Find the plugins and activate the ones that are enabled and compatible.

        Built-in plugins come first, then the development folders, then the
        installed packages' entry points; when two share an ``id`` the first
        one found is used. With ``only``, the plugins it names are the enabled
        ones for this discovery, whatever the settings say, which it leaves as
        they are: a script loads the plugins it was written for.
        """
        logger.info("Discovering plugins")
        self._only = frozenset(only) if only is not None else None
        try:
            # A limited discovery leaves the marks of crashed loads for Studio.
            crashed = self._disable_plugins_that_crashed() if self._only is None else []
            issues = [
                PluginLoadIssue(
                    plugin_id,
                    "Setuav Studio closed while loading or activating it last time, so it "
                    "is disabled; enable it again to retry",
                )
                for plugin_id in crashed
            ]
            candidates = self._find(issues)
            self._discovering = True
            try:
                self._activate_candidates(candidates, issues)
            finally:
                self._discovering = False
            if self._only is not None:
                found = set(self._candidates) | set(self._plugins)
                issues += [
                    PluginLoadIssue(plugin_id, "No such plugin is installed")
                    for plugin_id in sorted(self._only - found)
                ]
        finally:
            self._only = None
        self._load_issues = issues
        if self._api.project is not None:
            self._api._host.refresh_after_plugin_change()
        return issues

    def survey(self) -> list[PluginLoadIssue]:
        """Find the plugins as :meth:`discover` does, without activating any or
        importing any but the built-in ones; for listing them."""
        issues: list[PluginLoadIssue] = []
        self._surveying = True
        try:
            candidates = self._find(issues)
        finally:
            self._surveying = False
        self._note_candidates(candidates, issues)
        self._load_issues = issues
        return issues

    def _find(self, issues: list[PluginLoadIssue]) -> list[Candidate]:
        self._environment.activate()
        if self._environment.is_stale:
            issues.append(
                PluginLoadIssue(
                    "Installed plugins",
                    f"Installed for Setuav Studio {self._environment.installed_for}; "
                    "update them for this version",
                )
            )
        return [
            *self._built_in_candidates(issues),
            *self._development_candidates(issues),
            *self._entry_point_candidates(issues),
        ]

    def check_project_requirements(self, data: dict[str, Any]) -> list[str]:
        """Why project ``data`` lacks plugins: those its ``plugins`` list names
        and those whose data its ``extensions`` hold, when not active."""
        requirements = data.get("plugins", [])
        if not isinstance(requirements, list):
            requirements = []

        issues: list[str] = []
        listed: set[str] = set()
        for requirement in requirements:
            if not isinstance(requirement, dict):
                continue
            plugin_id = requirement.get("id")
            requested = requirement.get("version")
            if not isinstance(plugin_id, str) or plugin_id == "org.setuav.core":
                continue
            listed.add(plugin_id)
            installed = self._providers.get(plugin_id) or self._active_version(plugin_id)
            if installed is None:
                issues.append(self._absence(plugin_id))
            elif (
                installed
                and isinstance(requested, str)
                and not _version_satisfies(installed, requested)
            ):
                issues.append(
                    f"Incompatible plugin: {plugin_id} {installed} (requires {requested})"
                )
        for plugin_id in sorted(_extension_ids(data) - listed - {"org.setuav.core"}):
            if plugin_id not in self._plugins and plugin_id not in self._providers:
                issues.append(self._absence(plugin_id))
        return issues

    def _absence(self, plugin_id: str) -> str:
        """Why the plugin ``plugin_id`` a project needs is not active."""
        if plugin_id not in self._info:
            return f"Missing plugin: {plugin_id}"
        status = self.status(plugin_id)
        if status == "incompatible":
            return f"Incompatible plugin: {plugin_id} ({self.incompatibility(plugin_id)})"
        if status == "disabled":
            return f"Disabled plugin: {plugin_id}"
        return f"Plugin did not start: {plugin_id}"

    def project_plugins(self, data: dict[str, Any]) -> list[dict[str, str]]:
        """The plugins project ``data`` needs, as its ``plugins`` list records them.

        A plugin is needed when the project has a component of a type it
        registered, an analysis of a solver it registered, or data under its id
        in the project's or a component's ``extensions``. Studio's built-in
        plugins are not listed, and entries of plugins that are not active are
        kept, since Studio cannot tell whether the project still uses them.
        Only installed plugins name their package: one loaded from a
        development folder or Studio's own environment may not be published.
        """
        used = self._plugins_used_by(data)
        entries: list[dict[str, str]] = []
        for plugin_id in sorted(used):
            info = self._info.get(plugin_id)
            if info is None or info.source is PluginSource.BUILT_IN:
                continue
            entries.append(_project_entry(plugin_id, info))
        previous = data.get("plugins")
        kept = [
            entry
            for entry in (previous if isinstance(previous, list) else ())
            if isinstance(entry, dict) and entry.get("id") not in self._plugins
        ]
        # A plugin not active now whose data the project holds, not yet listed.
        listed = {entry.get("id") for entry in kept}
        for plugin_id in sorted(_extension_ids(data) - self._plugins.keys() - listed):
            info = self._info.get(plugin_id)
            if info is not None and info.source is not PluginSource.BUILT_IN:
                kept.append(_project_entry(plugin_id, info))
        return entries + kept

    def missing_project_plugins(self, data: dict[str, Any]) -> list[str]:
        """What to install for the plugins in ``data``'s ``plugins`` list that
        Studio has not found at all, as ``package>=version`` requirements.

        A project file may come from anyone, so an entry is offered only when
        its ``package`` is a plain package name and its ``version`` a version
        specifier: never a URL or a path.
        """
        entries = data.get("plugins")
        requirements: list[str] = []
        for entry in entries if isinstance(entries, list) else ():
            if (
                not isinstance(entry, dict)
                or entry.get("id") in self._providers
                or entry.get("id") in self._info
            ):
                continue
            requirement = _package_requirement(entry.get("package"), entry.get("version"))
            if requirement is not None and requirement not in requirements:
                requirements.append(requirement)
        return requirements

    def _active_version(self, plugin_id: str) -> str | None:
        """An active plugin's version, "" when it is unknown; None when it is not active."""
        if plugin_id not in self._plugins:
            return None
        info = self._info.get(plugin_id)
        return info.version if info is not None and info.version else ""

    def _plugins_used_by(self, data: dict[str, Any]) -> set[str]:
        """The active plugins whose types, solvers or extension data ``data`` holds."""
        used = _extension_ids(data)
        for component in data.get("components") or ():
            if isinstance(component, dict):
                owner = self._api._owner("component_type", str(component.get("type")))
                if owner is not None:
                    used.add(owner)
        for record in data.get("records") or ():
            if isinstance(record, dict):
                owner = self._api._owner("record_type", str(record.get("type")))
                if owner is not None:
                    used.add(owner)
        configs = data.get("solver_configs")
        for config in configs.values() if isinstance(configs, dict) else ():
            if isinstance(config, dict):
                owner = self._api._owner("solver", str(config.get("solver_id")))
                if owner is not None:
                    used.add(owner)
        return used & self._plugins.keys()

    @staticmethod
    def _built_in_candidates(issues: list[PluginLoadIssue]) -> list[Candidate]:
        candidates: list[Candidate] = []
        for module_name in built_in_modules():
            try:
                candidate = built_in_candidate(module_name)
            except Exception as exc:
                logger.warning("Failed to load built-in plugin %s: %s", module_name, exc)
                issues.append(PluginLoadIssue(module_name, str(exc)))
                continue
            if candidate is not None:
                candidates.append(candidate)
        return candidates

    def _development_candidates(self, issues: list[PluginLoadIssue]) -> list[Candidate]:
        candidates: list[Candidate] = []
        for folder in self._development_folders:
            try:
                candidates.extend(development_candidates(folder, self._load))
            except Exception as exc:
                logger.warning("Failed to load the plugin project in %s: %s", folder, exc)
                issues.append(PluginLoadIssue(str(folder), str(exc)))
        return candidates

    def _entry_point_candidates(self, issues: list[PluginLoadIssue]) -> list[Candidate]:
        candidates: list[Candidate] = []
        for entry_point in plugin_entry_points():
            try:
                logger.info("Loading entry-point plugin: %s", entry_point.name)
                info = entry_point_info(entry_point, self._environment.site_packages)
                target = self._load(entry_point.name, entry_point)
                candidates.append(Candidate(entry_point.name, target, info))
            except Exception as exc:
                logger.warning("Failed to load entry-point plugin %s: %s", entry_point.name, exc)
                issues.append(PluginLoadIssue(entry_point.name, str(exc)))
        return candidates

    def _load(self, name: str, entry_point: metadata.EntryPoint) -> object:
        """Import the plugin behind ``entry_point``; a disabled one, or any while
        surveying, is left unimported."""
        if self._surveying or self._is_off(name):
            return _NotLoaded(name, entry_point)
        with self._loading(name):
            return entry_point.load()

    @contextmanager
    def _loading(self, plugin_id: str) -> Iterator[None]:
        """Mark ``plugin_id`` as being loaded by this process until the block ends,
        so a crash inside it disables the plugin at the next start. A plugin that
        exits fails as one that raises."""
        marker = app_data_dir() / f"{_MARKER_PREFIX}{os.getpid()}"
        if self.marks_loading:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(plugin_id, "utf-8")
        try:
            yield
        except SystemExit as exc:
            raise RuntimeError(f"it tried to end Studio ({exc})") from exc
        finally:
            marker.unlink(missing_ok=True)

    def _activate_candidates(
        self,
        candidates: list[Candidate],
        issues: list[PluginLoadIssue],
    ) -> None:
        pending = self._note_candidates(candidates, issues)
        ordered, dep_errors = _order_plugins_by_dependencies(
            pending,
            already_active=set(self._plugins) | set(self._providers),
            disabled_ids={pid for pid in self._candidates if self._is_off(pid)},
        )
        for plugin_id, message in sorted(dep_errors.items()):
            logger.warning("Cannot activate plugin %s: %s", plugin_id, message)
            issues.append(PluginLoadIssue(plugin_id, message))

        for plugin in ordered:
            try:
                self.activate(plugin)
            except Exception as exc:
                logger.warning("Failed to activate plugin %s: %s", plugin.id, exc)
                issues.append(PluginLoadIssue(plugin.id, str(exc)))

    def _note_candidates(
        self, candidates: list[Candidate], issues: list[PluginLoadIssue]
    ) -> list[StudioPlugin]:
        """Record the candidates found; return those enabled and compatible."""
        pending: list[StudioPlugin] = []
        seen_ids: set[str] = set()
        version = studio_version()
        for candidate in candidates:
            try:
                plugin: Any = _instantiate(candidate.target)
                plugin_id = plugin.id
            except Exception as exc:
                logger.warning("Failed to initialize plugin %s: %s", candidate.source_id, exc)
                issues.append(PluginLoadIssue(candidate.source_id, str(exc)))
                continue

            if plugin_id in self._plugins or plugin_id in seen_ids:
                continue
            seen_ids.add(plugin_id)
            self._info[plugin_id] = candidate.info
            if reason := incompatibility(candidate.info, version):
                self._incompatible[plugin_id] = reason
                self._candidates.setdefault(plugin_id, plugin)
                issues.append(PluginLoadIssue(plugin_id, reason))
                continue
            self._incompatible.pop(plugin_id, None)
            if self._is_off(plugin_id):
                self._candidates.setdefault(plugin_id, plugin)
                continue
            self._candidates[plugin_id] = plugin
            pending.append(plugin)
        return pending

    def _is_off(self, plugin_id: str) -> bool:
        """Whether discovery leaves ``plugin_id`` inactive: disabled in the settings,
        or not among the plugins a discovery is limited to."""
        if self._only is not None:
            return plugin_id not in self._only
        return plugin_id in self._disabled_plugins

    def _disable_plugins_that_crashed(self) -> list[str]:
        """Disable the plugins whose loading or activation a process that has
        since ended never finished; return their ids.

        Each process marks the plugin it imports or activates until that
        returns or raises; a mark left by a process that no longer runs means
        it died on the way.
        """
        crashed: list[str] = []
        for marker in app_data_dir().glob(f"{_MARKER_PREFIX}*"):
            pid = marker.name.removeprefix(_MARKER_PREFIX)
            if not pid.isdigit() or int(pid) == os.getpid() or _process_running(int(pid)):
                continue
            plugin_id = marker.read_text("utf-8").strip()
            marker.unlink(missing_ok=True)
            if plugin_id:
                logger.warning("Disabling %s: Studio closed while loading it", plugin_id)
                self._disabled_plugins.add(plugin_id)
                crashed.append(plugin_id)
        if crashed:
            self._save_disabled_plugins()
        return crashed

    @staticmethod
    def _load_disabled_plugins() -> set[str]:
        stored = load_settings().get(_DISABLED_PLUGINS_KEY, [])
        if isinstance(stored, str):
            return {stored}
        if isinstance(stored, (list, tuple, set)):
            return {str(plugin_id) for plugin_id in stored if str(plugin_id)}
        return set()

    def _save_disabled_plugins(self) -> None:
        save_settings({_DISABLED_PLUGINS_KEY: sorted(self._disabled_plugins)})

    @staticmethod
    def _load_development_folders() -> list[Path]:
        stored = load_settings().get(_DEVELOPMENT_FOLDERS_KEY, [])
        items = [stored] if isinstance(stored, str) else stored
        folders: list[Path] = []
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str) and item:
                    path = Path(item).resolve()
                    if path not in folders:
                        folders.append(path)
        return folders

    def _save_development_folders(self) -> None:
        save_settings({_DEVELOPMENT_FOLDERS_KEY: [str(p) for p in self._development_folders]})

    def installed_package(self, plugin_id: str) -> str | None:
        """The package the user installed that holds ``plugin_id``; None when the
        plugin comes from elsewhere or from a package installed as a dependency."""
        info = self._info.get(plugin_id)
        if info is None or info.source is not PluginSource.INSTALLED or not info.distribution:
            return None
        requested = {p.name for p in self._environment.packages() if p.requested}
        name = canonicalize_name(info.distribution)
        return info.distribution if name in requested else None

    def release_package(self, name: str) -> list[str]:
        """Deactivate and forget the plugins of an installed package, before it is removed.

        Plugins that require others of the package go first. Their enabled
        state is kept for when the package is installed again; if removing the
        package fails, :meth:`discover` brings them back. Returns their ids.

        @throws ValueError A plugin outside the package requires one of them;
            nothing was deactivated.
        """
        key = canonicalize_name(name)
        plugin_ids = [
            plugin_id
            for plugin_id, info in self._info.items()
            if info.source is PluginSource.INSTALLED
            and info.distribution is not None
            and canonicalize_name(info.distribution) == key
        ]
        self._release(plugin_ids, name)
        return plugin_ids

    def load_changes(self, before: dict[str, PackageState], names: Collection[str] = ()) -> bool:
        """Load the installed packages that changed since ``before``, the environment's
        state then, and ``names`` in place of what is loaded of them.

        Their plugins, and those of the packages that need them, stop, their
        modules are forgotten, and the plugins start again from the files there
        are now. False when only a restart does that: a compiled module cannot
        be loaded twice, and a plugin from elsewhere may use one of the plugins.
        """
        after = self._environment.state()
        changed = {canonicalize_name(name) for name in names} & before.keys()
        changed |= {name for name in before if after.get(name) != before[name]}
        while users := {
            name
            for name, package in before.items()
            if name not in changed and package.requires & changed
        }:
            changed |= users
        tops = {module for name in changed for module in before[name].modules}
        loaded = [name for name in sys.modules if name.partition(".")[0] in tops]
        reloadable = not any(
            isinstance(getattr(sys.modules[name], "__loader__", None), ExtensionFileLoader)
            for name in loaded
        )
        if reloadable:
            plugin_ids = [
                plugin_id
                for plugin_id, info in self._info.items()
                if info.source is PluginSource.INSTALLED
                and info.distribution is not None
                and canonicalize_name(info.distribution) in changed
            ]
            try:
                self._release(plugin_ids, ", ".join(sorted(changed)))
            except Exception:
                logger.exception("Could not stop the plugins of %s", ", ".join(sorted(changed)))
                reloadable = False
            else:
                for name in loaded:
                    del sys.modules[name]
        self.discover()
        return reloadable

    def _release(self, plugin_ids: list[str], owner: str) -> None:
        """Deactivate ``plugin_ids``, dependents first, and forget them, keeping
        their enabled state.

        @throws ValueError A plugin outside them requires one; nothing changed.
        """
        outside = self._plugins.keys() - set(plugin_ids)
        for plugin_id in plugin_ids:
            dependents = self._dependents(plugin_id, outside)
            if dependents:
                raise ValueError(
                    f"Cannot remove {owner}: {', '.join(dependents)} requires {plugin_id}"
                )
        active = [plugin_id for plugin_id in plugin_ids if plugin_id in self._plugins]
        while active:
            plugin_id = next(p for p in active if not self._dependents(p, set(active) - {p}))
            active.remove(plugin_id)
            try:
                self.deactivate(plugin_id)
            finally:
                self._disabled_plugins.discard(plugin_id)
                self._save_disabled_plugins()
        for plugin_id in plugin_ids:
            self._candidates.pop(plugin_id, None)
            self._info.pop(plugin_id, None)
            self._incompatible.pop(plugin_id, None)

    def set_enabled(self, plugin_id: str, enabled: bool) -> None:
        """Enable or disable a plugin from now on.

        Enabling activates it when it was discovered; disabling deactivates it
        when it is active. Either way the choice is saved for the next start.
        """
        if enabled and plugin_id in self._candidates and not self.is_active(plugin_id):
            self.activate_plugin(plugin_id)
        elif not enabled and self.is_active(plugin_id):
            self.deactivate(plugin_id)
        elif enabled:
            self._disabled_plugins.discard(plugin_id)
            self._save_disabled_plugins()
        else:
            self._disabled_plugins.add(plugin_id)
            self._save_disabled_plugins()

    def activate_plugin(self, plugin_id: str) -> None:
        """Activate a previously discovered plugin by ID."""
        plugin = self._candidates.get(plugin_id)
        if plugin is None:
            raise ValueError(f"Plugin is not discovered: {plugin_id}")
        if isinstance(plugin, _NotLoaded):
            with self._loading(plugin_id):
                plugin = _instantiate(plugin.entry_point.load())
            if plugin.id != plugin_id:
                raise ValueError(f"Entry point {plugin_id} holds plugin {plugin.id}")
            self._candidates[plugin_id] = plugin
        self.activate(plugin)


def _extension_ids(data: dict[str, Any]) -> set[str]:
    """The plugin ids under which project ``data`` holds data: its and its components'
    extensions, and its records, whose types are named ``<plugin id>:<name>``."""
    ids: set[str] = set()
    holders = [data, *(c for c in data.get("components") or () if isinstance(c, dict))]
    for holder in holders:
        extensions = holder.get("extensions")
        if isinstance(extensions, dict):
            ids.update(str(key) for key, value in extensions.items() if value)
    for record in data.get("records") or ():
        record_type = str(record.get("type", "")) if isinstance(record, dict) else ""
        if ":" in record_type:
            ids.add(record_type.split(":", 1)[0])
    return ids


def _project_entry(plugin_id: str, info: PluginInfo) -> dict[str, str]:
    """The ``plugins`` entry of a project that needs ``plugin_id``."""
    entry = {"id": plugin_id}
    if info.version:
        entry["version"] = f">={info.version}"
    if info.distribution and info.source is PluginSource.INSTALLED:
        entry["package"] = info.distribution
    return entry


class _NotLoaded:
    """A plugin known by its entry point and not imported: disabled, or only surveyed."""

    def __init__(self, plugin_id: str, entry_point: metadata.EntryPoint) -> None:
        self.id = plugin_id
        self.entry_point = entry_point

    def activate(self, api: object) -> None:
        raise RuntimeError(f"Plugin {self.id} is not loaded")


def _instantiate(target: object) -> StudioPlugin:
    """The plugin an entry point names: the object, or an instance of the class.

    @throws TypeError It has no ``id`` and ``activate``.
    """
    plugin: Any = target() if isinstance(target, type) else target
    if not hasattr(plugin, "activate") or not isinstance(getattr(plugin, "id", None), str):
        raise TypeError("Plugin entry must provide id and activate(api)")
    return plugin


_MARKER_PREFIX = "plugin-loading."


def _process_running(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


_PACKAGE_NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")


def _package_requirement(package: object, version: object) -> str | None:
    """``package`` with ``version``, if one is a plain package name and the other,
    when given, a version specifier; None otherwise."""
    if not isinstance(package, str) or not _PACKAGE_NAME.match(package):
        return None
    if version is None or version == "":
        return package
    if not isinstance(version, str):
        return None
    try:
        specifier = SpecifierSet(version)
    except InvalidSpecifier:
        return None
    return f"{package}{specifier}"


__all__ = ["PluginManager"]
