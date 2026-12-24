"""Plugin management and lifecycle system for Setuav Studio."""

from __future__ import annotations

from .environment import InstalledPackage, PackageState, PluginEnvironment, PluginInstallError
from .manager import PluginManager
from .plugin import PLUGIN_ENTRY_POINT_GROUP, StudioPlugin
from .process import module_command
from .requirements import (
    PluginLoadIssue,
    _plugin_requires,
    _plugin_sort_key,
    _version_satisfies,
)
from .sources import PluginInfo, PluginSource

__all__ = [
    "PLUGIN_ENTRY_POINT_GROUP",
    "InstalledPackage",
    "PackageState",
    "PluginEnvironment",
    "PluginInfo",
    "PluginInstallError",
    "PluginLoadIssue",
    "PluginManager",
    "PluginSource",
    "StudioPlugin",
    "_plugin_requires",
    "_plugin_sort_key",
    "_version_satisfies",
    "module_command",
]
