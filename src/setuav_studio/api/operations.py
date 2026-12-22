"""The operations scripts, the command line and MCP run."""

from __future__ import annotations

import re

from .base import BaseAPI
from .contributions import OperationContribution

# An operation id: a group and a verb, lowercase words joined by underscores.
_OPERATION_ID = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*")
#: The operation groups that are Studio's own.
STUDIO_OPERATION_GROUPS = frozenset(
    {"project", "types", "component", "field", "record", "analysis", "parameter"}
)


class OperationsAPI(BaseAPI):
    """The registered operations."""

    def __init__(self) -> None:
        super().__init__()
        self._operations: dict[str, OperationContribution] = {}

    def register_operation(self, contribution: OperationContribution) -> None:
        """Register an operation; see :class:`OperationContribution`.

        @throws ValueError Its id is not ``<group>.<verb>``, is taken, or a plugin
            uses one of Studio's groups.
        """
        if not _OPERATION_ID.fullmatch(contribution.id):
            raise ValueError(f"Operation id {contribution.id!r} is not <group>.<verb> in lowercase")
        group = contribution.id.split(".", 1)[0]
        if self._registering_for is not None and group in STUDIO_OPERATION_GROUPS:
            raise ValueError(
                f"Operation group {group!r} is Studio's; plugin {self._registering_for} "
                "names its operations in a group of its own"
            )
        if contribution.id in self._operations:
            raise ValueError(f"An operation is already registered for: {contribution.id}")
        keys = [field.key for field in contribution.inputs]
        if "" in keys or len(set(keys)) != len(keys):
            raise ValueError(f"Operation {contribution.id}'s inputs need distinct keys: {keys}")
        self._operations[contribution.id] = contribution
        self._track_entry(self._operations, contribution.id, contribution, self._remove_operation)

    def _remove_operation(self, operation_id: str) -> None:
        self._operations.pop(operation_id, None)

    def operations(self) -> tuple[OperationContribution, ...]:
        """The registered operations, by id."""
        return tuple(self._operations[key] for key in sorted(self._operations))

    def get_operation(self, operation_id: str) -> OperationContribution | None:
        """The registered operation ``operation_id``, or None."""
        return self._operations.get(operation_id)
