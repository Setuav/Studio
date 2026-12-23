"""The analyses of Studio and its plugins, by name, for scripts::

    from setuav_studio.analyses import LevelFlight

    result = talon.run(LevelFlight(alpha_step=2.0))

An analysis is named by the end of its id: ``org.setuav.flight_performance.level_flight``
is ``LevelFlight``. Two that end alike have the word before it too, as
``AerodynamicsOperatingPoint`` and ``PropulsionOperatingPoint``.
"""

from __future__ import annotations

import difflib
import functools
from collections import Counter
from typing import Any, ClassVar

from setuav_studio.components import class_name


class Analysis:
    """An analysis to run on a project, with its fields set to ``fields`` and the others
    at their defaults for the project it runs on.

    @throws AttributeError It has no field of a name given.
    """

    solver_id: ClassVar[str]
    field_keys: ClassVar[tuple[str, ...]]

    def __init__(self, **fields: Any) -> None:
        for key in fields:
            if key not in self.field_keys:
                closest = difflib.get_close_matches(key, self.field_keys)
                hint = f"did you mean {' or '.join(closest)}?" if closest else ""
                hint = hint or f"it has {', '.join(self.field_keys)}"
                raise AttributeError(f"{type(self).__name__} has no field {key!r}; {hint}")
        self.fields = fields

    def __repr__(self) -> str:
        fields = ", ".join(f"{key}={value!r}" for key, value in self.fields.items())
        return f"{type(self).__name__}({fields})"


@functools.cache
def _types() -> dict[str, type[Analysis]]:
    """The analyses that can be run, by name."""
    from setuav_studio.operations import Session

    api = Session.headless().api
    solvers = {
        solver_id: solver
        for solver_id in api.solver_ids()
        if (solver := api.get_solver_class(solver_id)) is not None and solver.KIND == "analysis"
    }
    ends = Counter(solver_id.split(".")[-1] for solver_id in solvers)
    types: dict[str, type[Analysis]] = {}
    for solver_id, solver in solvers.items():
        words = solver_id.split(".")
        name = class_name(".".join(words[-1 if ends[words[-1]] == 1 else -2 :]))
        about = {
            "solver_id": solver_id,
            "field_keys": tuple(field.key for field in solver.PARAMETER_FIELDS),
            "__module__": __name__,
            "__doc__": solver.__doc__,
        }
        types[name] = type(name, (Analysis,), about)
    return types


def __getattr__(name: str) -> type[Analysis]:
    if name.startswith("_"):
        raise AttributeError(name)
    if name not in _types():
        raise AttributeError(f"{name!r} is not one of {', '.join(__dir__())}")
    return _types()[name]


def __dir__() -> list[str]:
    return sorted(_types())
