"""Where plugins come from, and what each one declares about itself."""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from importlib import import_module, metadata
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from .plugin import PLUGIN_ENTRY_POINT_GROUP

STUDIO_DISTRIBUTION = "setuav-studio"


class PluginSource(StrEnum):
    """How a plugin reached Studio."""

    BUILT_IN = "built-in"
    """Shipped inside Studio, in the ``plugins`` package."""
    INSTALLED = "installed"
    """Installed into Studio's plugin environment, from the Plugin Manager or the CLI."""
    ENVIRONMENT = "environment"
    """A package in the Python environment Studio itself runs in."""
    DEVELOPMENT = "development"
    """A plugin project in a development folder, loaded from its source."""


@dataclass(frozen=True)
class PluginInfo:
    """What Studio knows about a plugin besides the plugin object."""

    source: PluginSource
    distribution: str | None = None
    version: str | None = None
    requires_studio: str | None = None
    """The plugin's ``setuav-studio`` version specifier, if it declares one."""
    location: Path | None = None


@dataclass(frozen=True)
class Candidate:
    """A plugin found by discovery, not yet instantiated."""

    source_id: str
    target: object
    info: PluginInfo


def studio_version() -> str:
    return metadata.version(STUDIO_DISTRIBUTION)


def studio_requirement(requirements: Iterable[str]) -> str | None:
    """The ``setuav-studio`` specifier among ``requirements``, ``""`` for any version."""
    for line in requirements:
        try:
            requirement = Requirement(line)
        except InvalidRequirement:
            continue
        if canonicalize_name(requirement.name) == STUDIO_DISTRIBUTION and (
            requirement.marker is None or requirement.marker.evaluate()
        ):
            return str(requirement.specifier)
    return None


def incompatibility(info: PluginInfo, version: str) -> str | None:
    """Why the plugin cannot run on Studio ``version``, or None when it can."""
    if not info.requires_studio:
        return None
    from packaging.specifiers import SpecifierSet

    if SpecifierSet(info.requires_studio).contains(version, prereleases=True):
        return None
    return f"Needs Setuav Studio {info.requires_studio}; this is {version}"


def built_in_modules() -> list[str]:
    """The modules of Studio's ``plugins`` package, each holding one ``PLUGIN``."""
    import pkgutil

    package = import_module("plugins")
    return [f"plugins.{module.name}" for module in pkgutil.iter_modules(package.__path__)]


def built_in_candidate(module_name: str) -> Candidate | None:
    target = getattr(import_module(module_name), "PLUGIN", None)
    if target is None:
        return None
    info = PluginInfo(PluginSource.BUILT_IN, STUDIO_DISTRIBUTION, studio_version())
    return Candidate(str(getattr(target, "id", module_name)), target, info)


def entry_point_info(entry_point: metadata.EntryPoint, installed_root: Path | None) -> PluginInfo:
    dist = entry_point.dist
    if dist is None:
        return PluginInfo(PluginSource.ENVIRONMENT)
    location = Path(str(dist.locate_file(""))).resolve()
    installed = installed_root is not None and location.is_relative_to(installed_root.resolve())
    return PluginInfo(
        PluginSource.INSTALLED if installed else PluginSource.ENVIRONMENT,
        distribution=dist.metadata["Name"],
        version=dist.version,
        requires_studio=studio_requirement(dist.requires or ()),
        location=location,
    )


def plugin_entry_points() -> list[metadata.EntryPoint]:
    return list(metadata.entry_points(group=PLUGIN_ENTRY_POINT_GROUP))


def development_source_root(project: Path) -> Path:
    """Where a plugin project's packages are imported from: ``src/`` when there
    is one, else the project folder."""
    return project / "src" if (project / "src").is_dir() else project


def development_candidates(
    project: Path,
    load: Callable[[str, metadata.EntryPoint], object] = lambda _name, ep: ep.load(),
) -> list[Candidate]:
    """The plugins a plugin project declares, loaded from its source folder.

    ``project`` holds a ``pyproject.toml`` whose ``[project.entry-points]``
    has a ``setuav_studio.plugins`` group; its packages are imported from
    ``src/`` when there is one, else from the project folder. ``load`` turns
    each named entry point into the candidate's target.

    @throws ValueError The folder is not a plugin project.
    """
    pyproject = project / "pyproject.toml"
    if not pyproject.is_file():
        raise ValueError("Not a plugin project: it has no pyproject.toml")
    data = tomllib.loads(pyproject.read_text("utf-8")).get("project", {})
    group = data.get("entry-points", {}).get(PLUGIN_ENTRY_POINT_GROUP, {})
    if not isinstance(group, dict) or not group:
        raise ValueError(
            f"Not a plugin project: it declares no {PLUGIN_ENTRY_POINT_GROUP} entry point"
        )
    source_root = development_source_root(project)
    if str(source_root) not in sys.path:
        sys.path.insert(0, str(source_root))
    info = PluginInfo(
        PluginSource.DEVELOPMENT,
        distribution=data.get("name"),
        version=data.get("version"),
        requires_studio=studio_requirement(data.get("dependencies", ())),
        location=project,
    )
    candidates: list[Candidate] = []
    for name, value in group.items():
        target = metadata.EntryPoint(
            name=str(name), value=str(value), group=PLUGIN_ENTRY_POINT_GROUP
        )
        candidates.append(Candidate(str(name), load(str(name), target), info))
    return candidates


__all__ = [
    "STUDIO_DISTRIBUTION",
    "Candidate",
    "PluginInfo",
    "PluginSource",
    "built_in_candidate",
    "built_in_modules",
    "development_candidates",
    "development_source_root",
    "entry_point_info",
    "incompatibility",
    "plugin_entry_points",
    "studio_requirement",
    "studio_version",
]
