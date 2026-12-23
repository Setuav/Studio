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

from setuav_studio.kinds import Analysis, Kinds, class_name, kind


def _found() -> Iterator[type[Analysis]]:
    from setuav_studio.operations import Session

    api = Session.headless().api
    solvers = {
        solver_id: solver
        for solver_id in api.solver_ids()
        if (solver := api.get_solver_class(solver_id)) is not None and solver.KIND == "analysis"
    }
    ends = Counter(solver_id.split(".")[-1] for solver_id in solvers)
    for solver_id, solver in solvers.items():
        words = solver_id.split(".")
        name = class_name(".".join(words[-1 if ends[words[-1]] == 1 else -2 :]))
        fields = solver.PARAMETER_FIELDS
        made = kind(Analysis, name, solver_id, solver.__doc__ or solver.LABEL, fields)
        made.field_keys = tuple(field.key for field in fields)
        yield made


_KINDS = Kinds(__name__, _found)


def __getattr__(name: str) -> type[Analysis]:
    return _KINDS.get(name)


def __dir__() -> list[str]:
    return _KINDS.names()
