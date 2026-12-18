from __future__ import annotations

import logging
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name

from setuav_studio.settings import app_data_dir, load_settings, save_settings

from .environment import PluginEnvironment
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
        was_disabled = plugin.id in self._disabled_plugins
        self._candidates[plugin.id] = plugin
        self._disabled_plugins.discard(plugin.id)
        logger.info("Activating plugin: %s", plugin.id)
        marker = _activation_marker()
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(plugin.id, "utf-8")
        host = self._api._host
        try:
            with host.registering_for(plugin.id):
                plugin.activate(cast(Any, self._api))
        except Exception:
            # Leave nothing of a plugin that failed halfway.
            host.release_registrations(plugin.id)
            if was_disabled:
                self._disabled_plugins.add(plugin.id)
            raise
        finally:
            marker.unlink(missing_ok=True)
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
            self._api._host.release_registrations(plugin_id)
            self._plugins.pop(plugin_id, None)
            self._disabled_plugins.add(plugin_id)
            self._save_disabled_plugins()
            for provided_id in self._plugin_providers.pop(plugin_id, {}):
                self._providers.pop(provided_id, None)
            if self._api.project is not None:
                self._api._host.refresh_after_plugin_change()

    def _dependents(self, plugin_id: str, among: Iterable[str]) -> list[str]:
        """The active plugins in ``among`` that require ``plugin_id`` or what it provides."""
        owned_ids = {plugin_id, *self._plugin_providers.get(plugin_id, ())}
        return sorted(
            other_id
            for other_id in among
            if other_id in self._plugins
            and any(dep in owned_ids for dep in _plugin_requires(self._plugins[other_id]))
        )

    def discover(self) -> list[PluginLoadIssue]:
        """Find the plugins and activate the ones that are enabled and compatible.

        Built-in plugins come first, then the development folders, then the
        installed packages' entry points; when two share an ``id`` the first
        one found is used.
        """
        logger.info("Discovering plugins")
        issues: list[PluginLoadIssue] = []
        if crashed := self._disable_plugin_that_crashed():
            issues.append(
                PluginLoadIssue(
                    crashed,
                    "Setuav Studio closed while activating it last time, so it is "
                    "disabled; enable it again to retry",
                )
            )
        self._environment.activate()
        if self._environment.is_stale:
            issues.append(
                PluginLoadIssue(
                    "Installed plugins",
                    f"Installed for Setuav Studio {self._environment.installed_for}; "
                    "update them for this version",
                )
            )
        candidates = [
            *self._built_in_candidates(issues),
            *self._development_candidates(issues),
            *self._entry_point_candidates(issues),
        ]
        self._discovering = True
        try:
            self._activate_candidates(candidates, issues)
        finally:
            self._discovering = False
        self._load_issues = issues
        if self._api.project is not None:
            self._api._host.refresh_after_plugin_change()
        return issues

    def check_project_requirements(self, data: dict[str, Any]) -> list[str]:
        requirements = data.get("plugins", [])
        if not isinstance(requirements, list):
            return []

        issues: list[str] = []
        for requirement in requirements:
            if not isinstance(requirement, dict):
                continue
            plugin_id = requirement.get("id")
            requested = requirement.get("version")
            if not isinstance(plugin_id, str) or plugin_id == "org.setuav.core":
                continue
            installed = self._providers.get(plugin_id) or self._active_version(plugin_id)
            if installed is None:
                issues.append(f"Missing plugin: {plugin_id}")
            elif (
                installed
                and isinstance(requested, str)
                and not _version_satisfies(installed, requested)
            ):
                issues.append(
                    f"Incompatible plugin: {plugin_id} {installed} (requires {requested})"
                )
        return issues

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
            entry = {"id": plugin_id}
            if info.version:
                entry["version"] = f">={info.version}"
            if info.distribution and info.source is PluginSource.INSTALLED:
                entry["package"] = info.distribution
            entries.append(entry)
        previous = data.get("plugins")
        for entry in previous if isinstance(previous, list) else ():
            if isinstance(entry, dict) and entry.get("id") not in self._plugins:
                entries.append(entry)
        return entries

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
        used: set[str] = set()

        def add_extensions(holder: Any) -> None:
            extensions = holder.get("extensions") if isinstance(holder, dict) else None
            if isinstance(extensions, dict):
                used.update(
                    key for key, value in extensions.items() if value and key in self._plugins
                )

        add_extensions(data)
        for component in data.get("components") or ():
            if isinstance(component, dict):
                owner = self._api._owner("component_type", str(component.get("type")))
                if owner is not None:
                    used.add(owner)
                add_extensions(component)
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
                candidates.extend(development_candidates(folder))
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
                candidates.append(Candidate(entry_point.name, entry_point.load(), info))
            except Exception as exc:
                logger.warning("Failed to load entry-point plugin %s: %s", entry_point.name, exc)
                issues.append(PluginLoadIssue(entry_point.name, str(exc)))
        return candidates

    def _activate_candidates(
        self,
        candidates: list[Candidate],
        issues: list[PluginLoadIssue],
    ) -> None:
        pending: list[StudioPlugin] = []
        seen_ids: set[str] = set()
        version = studio_version()
        for candidate in candidates:
            target = candidate.target
            try:
                plugin: Any = target() if isinstance(target, type) else target
                plugin_id = getattr(plugin, "id", None)
                if not hasattr(plugin, "activate") or not isinstance(plugin_id, str):
                    raise TypeError("Plugin entry must provide id and activate(api)")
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
            if plugin_id in self._disabled_plugins:
                self._candidates.setdefault(plugin_id, plugin)
                continue
            self._candidates[plugin_id] = plugin
            pending.append(plugin)

        ordered, dep_errors = _order_plugins_by_dependencies(
            pending,
            already_active=set(self._plugins) | set(self._providers),
            disabled_ids=self._disabled_plugins,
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

    def _disable_plugin_that_crashed(self) -> str | None:
        """Disable the plugin whose activation the last run never finished, if any.

        Activation leaves a marker naming the plugin until it returns or
        raises; a marker found here means Studio itself died on the way.
        """
        marker = _activation_marker()
        if not marker.is_file():
            return None
        plugin_id = marker.read_text("utf-8").strip()
        marker.unlink()
        if not plugin_id:
            return None
        logger.warning("Disabling %s: Studio closed while activating it", plugin_id)
        self._disabled_plugins.add(plugin_id)
        self._save_disabled_plugins()
        return plugin_id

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
        folders: list[Path] = []
        if isinstance(stored, list):
            for item in stored:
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
            self.deactivate(plugin_id)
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
        self.activate(plugin)


def _activation_marker() -> Path:
    """The file naming the plugin being activated, while one is."""
    return app_data_dir() / "plugin-activating"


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
