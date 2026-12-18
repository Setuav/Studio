"""Electrical Propulsion Plugin package."""

from __future__ import annotations

from . import models
from .plugin import ElectricalPropulsionPlugin

PLUGIN = ElectricalPropulsionPlugin()

__all__ = [
    "PLUGIN",
    "ElectricalPropulsionPlugin",
    "models",
]
