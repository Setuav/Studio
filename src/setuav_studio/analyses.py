"""The analyses of Studio and its plugins, by name, for scripts::

    from setuav_studio.analyses import LevelFlight

    talon.cruise = LevelFlight(alpha_step=Angle.deg(2))
    result = talon.cruise.run()

An analysis is named by the end of its id: ``org.setuav.flight_performance.level_flight``
is ``LevelFlight``. Two that end alike have the word before it too, as
``AerodynamicsOperatingPoint`` and ``PropulsionOperatingPoint``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from setuav_studio.kinds import Analysis, Kinds, class_name, kind

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


def _found(api: StudioAPI) -> Iterator[type[Analysis]]:
    solvers = {
        solver_id: solver
        for solver_id in api.solver_ids()
        if (solver := api.get_solver_class(solver_id)) is not None and solver.KIND == "analysis"
    }
    ends = Counter(solver_id.split(".")[-1] for solver_id in solvers)
    for solver_id, solver in solvers.items():
        words = solver_id.split(".")
        name = class_name(".".join(words[-1 if ends[words[-1]] == 1 else -2 :]))
        about = solver.__doc__ or solver.LABEL
        yield kind(Analysis, name, solver_id, about, solver.PARAMETER_FIELDS)


KINDS = Kinds(__name__, _found)


def __getattr__(name: str) -> Any:  # Its fields are known only as Studio runs.
    return KINDS.get(name)


def __dir__() -> list[str]:
    return KINDS.names()
