"""What an analysis gave, as a script reads it."""

from __future__ import annotations

import warnings
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from setuav_studio.units.measures import MEASURES, read_in

from .tables import Failed, Tables

if TYPE_CHECKING:
    from setuav_studio.operations import OperationError
    from setuav_studio.solver.results import SolverResult


class Result:
    """What an analysis gave: its summary's values are its attributes, those of a
    quantity as measures (``result.stall_speed.km_h``), and :attr:`tables` has its
    tables. ``print(result)`` shows them all.

    A run of :func:`run_all` that failed has why in :attr:`error`. Its values are
    ``Failed``, which a table can have; reading its tables raises the error.
    """

    def __init__(self, result: SolverResult | None, error: OperationError | None = None) -> None:
        self._result = result
        self.error = error

    def _get(self) -> SolverResult:
        if self._result is None:
            assert self.error is not None
            raise self.error
        return self._result

    @property
    def tables(self) -> Tables:
        """The tables by name, such as ``result.tables.level_flight``."""
        return Tables(self._get().tables)

    @property
    def warnings(self) -> list[str]:
        """What keeps the result from being what it is taken for."""
        return self._get().warnings

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        if self.error is not None:
            return Failed(self.error)
        summary = self._get().summary
        item = summary.get(key)
        if item is None:
            raise AttributeError(f"The result has no {key!r}; it has {', '.join(summary)}")
        return read_in(item.value, item.quantity_id, item.unit)

    def __dir__(self) -> list[str]:
        summary = () if self._result is None else self._result.summary
        return ["error", "tables", "warnings", *summary]

    def __repr__(self) -> str:
        if self.error is not None:
            return f"Failed: {self.error}"
        lines = []
        for key, item in self._get().summary.items():
            unit = "" if item.quantity_id in MEASURES else item.unit
            lines.append(f"{key} = {getattr(self, key)!s} {unit}".rstrip())
        return "\n".join(lines)


def warn_of(ran: Sequence[tuple[str, Result]]) -> None:
    """Warn, at the line of the script that ran the analyses ``ran``, of what keeps their
    results from being what they are taken for; once of what several of a name share."""
    found: dict[tuple[str, str], list[str]] = {}
    for number, (name, result) in enumerate(ran, 1):
        for text in result.warnings if result.error is None else ():
            found.setdefault((name, text), []).append(str(number))
    for (name, text), numbers in found.items():
        which = f" ({', '.join(numbers)} of {len(ran)})" if len(ran) > 1 else ""
        warnings.warn(f"{name}{which}: {text}", stacklevel=3)


__all__ = ["Result", "warn_of"]
