"""Airframe Design Plugin package."""

from . import engine
from .plugin import AirframeDesignPlugin

PLUGIN = AirframeDesignPlugin()


__all__ = [
    "PLUGIN",
    "AirframeDesignPlugin",
    "engine",
]
