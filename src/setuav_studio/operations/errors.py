"""The errors of operations: a code a caller acts on and a message a person reads."""

from __future__ import annotations

from typing import Any

#: The operation, or what it names, is not there.
NOT_FOUND = "not_found"
#: An input is missing, unknown, or not a value its field takes.
INVALID_VALUE = "invalid_value"
#: The change is not allowed: the project or the field is read-only.
READ_ONLY = "read_only"
#: The change contradicts the project as it is, such as a duplicate.
CONFLICT = "conflict"
#: No project is open for an operation that needs one.
NO_PROJECT = "no_project"
#: The work was cancelled.
CANCELLED = "cancelled"
#: The work failed for another reason; the message says why.
FAILED = "failed"

CODES = (NOT_FOUND, INVALID_VALUE, READ_ONLY, CONFLICT, NO_PROJECT, CANCELLED, FAILED)


class OperationError(Exception):
    """An operation that did not do what it was asked.

    ``code`` is one of :data:`CODES`; ``details`` carries what a caller can act
    on, such as the names closest to one not found.
    """

    def __init__(self, code: str, message: str, **details: Any) -> None:
        if code not in CODES:
            raise ValueError(f"Unknown operation error code: {code!r}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        """The error as JSON-ready data."""
        return {"code": self.code, "message": self.message, **self.details}


__all__ = [
    "CANCELLED",
    "CODES",
    "CONFLICT",
    "FAILED",
    "INVALID_VALUE",
    "NOT_FOUND",
    "NO_PROJECT",
    "READ_ONLY",
    "OperationError",
]
