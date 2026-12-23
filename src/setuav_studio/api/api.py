"""The service surface plugins get, put together from its parts.

Each part is one topic in a file of its own, with the state it keeps, and inherits the
parts it uses: ``fields`` stands on ``placement``, that on ``editing``, all on ``base``.
What a part does not inherit it cannot use, which the type check holds it to.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .analyses import AnalysesAPI
from .components import ComponentsAPI
from .derivation import DerivationAPI
from .host import _StudioHost
from .operations import OperationsAPI
from .parameters import ParametersAPI
from .plots import PlotsAPI
from .records import RecordsAPI
from .results import ResultsAPI
from .scripts import ScriptsAPI
from .tables import TablesAPI
from .upgrades import UpgradesAPI
from .views import ViewsAPI


class StudioAPI(
    TablesAPI,
    RecordsAPI,
    DerivationAPI,
    ComponentsAPI,
    ParametersAPI,
    AnalysesAPI,
    ResultsAPI,
    PlotsAPI,
    ScriptsAPI,
    ViewsAPI,
    UpgradesAPI,
    OperationsAPI,
):
    """Public service surface passed to a plugin during activation.

    Plugins use this object to observe application state, edit project data
    with undo/redo support, publish events, and register component types,
    derivers, solvers and other domain providers. It needs no Qt: the user
    interface, when Studio runs with one, is :attr:`ui`, where plugins
    contribute editors, panels, toolbar items and menu commands when
    :attr:`has_ui`.

    Registration identifiers must be globally unique and should use the
    plugin's reverse-domain namespace. Studio automatically removes what a
    plugin registered while ``activate`` ran when it is deactivated.
    """

    def __init__(self) -> None:
        super().__init__()
        self._project_requirement_checker: Callable[[dict[str, Any]], list[str]] | None = None
        self._project_plugin_recorder: Callable[[dict[str, Any]], list[dict[str, str]]] | None = (
            None
        )
        from setuav_studio.solver import SolverRunner

        self._solver_runner = SolverRunner(self)
        self._host = _StudioHost(self)
        from setuav_studio.operations.builtin import register_builtin_operations

        from .native import register_native

        register_native(self)
        register_builtin_operations(self)


__all__ = ["StudioAPI"]
