"""Operations: what Studio can do, written once for scripts, the command line and MCP.

A script has those of a plugin as functions, under their group's name::

    from setuav_studio.operations import print3d

    print3d.link_masses(talon)
"""

from __future__ import annotations

from typing import Any

from .errors import (
    CANCELLED,
    CODES,
    CONFLICT,
    FAILED,
    INVALID_VALUE,
    NO_PROJECT,
    NOT_FOUND,
    READ_ONLY,
    OperationError,
    api_errors,
)
from .names import FieldRef, Item, Names
from .session import Session


def __getattr__(name: str) -> Any:
    """The operations of the plugins' group ``name``."""
    if name.startswith("_") or not name.islower():  # No group: a name this module has not.
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from setuav_studio.script.commands import Commands

    return Commands.of(name)


__all__ = [
    "CANCELLED",
    "CODES",
    "CONFLICT",
    "FAILED",
    "INVALID_VALUE",
    "NOT_FOUND",
    "NO_PROJECT",
    "READ_ONLY",
    "FieldRef",
    "Item",
    "Names",
    "OperationError",
    "Session",
    "api_errors",
]
