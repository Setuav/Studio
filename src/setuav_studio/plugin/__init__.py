"""Plugin management and lifecycle system for Setuav Studio."""

from __future__ import annotations

from .manager import PluginManager
from .plugin import PLUGIN_ENTRY_POINT_GROUP, StudioPlugin
from .requirements import (
    PluginLoadIssue,
    _plugin_requires,
    _plugin_sort_key,
    _version_satisfies,
)
from .sources import PluginInfo, PluginSource

__all__ = [
    "PLUGIN_ENTRY_POINT_GROUP",
    "PluginInfo",
    "PluginLoadIssue",
    "PluginManager",
    "PluginSource",
    "StudioPlugin",
    "_plugin_requires",
    "_plugin_sort_key",
    "_version_satisfies",
]
