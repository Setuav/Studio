"""Studio's own operations, registered on every StudioAPI."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


def register_builtin_operations(api: StudioAPI) -> None:
    """Register Studio's operations on ``api``."""
    from . import (
        analysis,
        catalog,
        component,
        constant,
        field,
        output,
        project,
        record,
        row,
        types,
    )

    modules = (
        project,
        types,
        component,
        field,
        row,
        record,
        constant,
        analysis,
        output,
        catalog,
    )
    for module in modules:
        for operation in module.OPERATIONS:
            api.register_operation(operation)


__all__ = ["register_builtin_operations"]
