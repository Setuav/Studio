"""A problem Studio reports to the user."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Problem:
    """Represents a single problem, constraint violation, or system/plugin warning."""

    id: str
    title: str
    message: str
    severity: str = "warning"  # "error" | "warning" | "info"
    source: str = "System"  # "Constraint" | "Plugin" | "System" | "Geometry" etc.
    target: str | None = None  # Component or record id this problem concerns.


__all__ = ["Problem"]
