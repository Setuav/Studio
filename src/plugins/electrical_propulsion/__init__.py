"""Electrical Propulsion Plugin package."""

from __future__ import annotations

from .plugin import ElectricalPropulsionPlugin

PLUGIN = ElectricalPropulsionPlugin()

__all__ = [
    "PLUGIN",
    "ElectricalPropulsionPlugin",
]
