"""Aerodynamics Analysis Plugin for Setuav Studio."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plugins.aerodynamics.solver import (
    SOLVER_ID_ALPHA_SWEEP,
    SOLVER_ID_BETA_SWEEP,
    SOLVER_ID_CONTROL_DEFLECTION,
    SOLVER_ID_OPERATING_POINT,
    AlphaSweepSolver,
    BetaSweepSolver,
    ControlDeflectionSolver,
    OperatingPointSolver,
)
from setuav_studio.api import StudioAPI, ToolbarContribution, ToolContribution
from setuav_studio.solver import AbstractSolver
from setuav_studio.solver.launch import analysis_available

if TYPE_CHECKING:
    from .ui.airfoil_analysis_tool import AirfoilAnalysisToolWindow


class AerodynamicsPlugin:
    """Plugin providing aerodynamic analysis solvers, polar sweeps, stability, and airfoil tools."""

    id = "org.setuav.studio.aerodynamics"
    icons = "assets/icons"
    translations = "translations"
    requires = ("org.setuav.studio.airframe_design",)

    def __init__(self) -> None:
        self._api: StudioAPI | None = None
        self._tool_windows: set[AirfoilAnalysisToolWindow] = set()

    def activate(self, api: StudioAPI) -> None:
        self._api = api

        # 1. Register Aerodynamics Solvers
        api.register_solver(SOLVER_ID_ALPHA_SWEEP, AlphaSweepSolver, icon="aero_alpha_sweep")
        api.register_solver(SOLVER_ID_BETA_SWEEP, BetaSweepSolver, icon="aero_beta_sweep")
        api.register_solver(
            SOLVER_ID_CONTROL_DEFLECTION, ControlDeflectionSolver, icon="aero_control_deflection"
        )
        api.register_solver(
            SOLVER_ID_OPERATING_POINT, OperatingPointSolver, icon="aero_operating_point"
        )

        if api.has_ui:
            self._activate_ui(api)

    def _activate_ui(self, api: StudioAPI) -> None:
        """Contribute the analysis toolbar items and the airfoil analysis tool."""

        from setuav_studio.ui.launch import add_analysis

        # 2. Register one toolbar button per analysis
        def add_tool(
            title: str, key: str, solver_id: str, solver_cls: type[AbstractSolver], order: int
        ) -> None:
            api.ui.register_toolbar_item(
                ToolbarContribution(
                    id=f"aerodynamics.add-{key.replace('_', '-')}",
                    title=title,
                    callback=lambda: add_analysis(api, solver_id),
                    icon=f"aero_{key}",
                    enabled_when=lambda: analysis_available(api, solver_cls),
                    group="analysis",
                    order=order,
                )
            )

        add_tool(
            "Add Alpha Sweep (Polar) Analysis",
            "alpha_sweep",
            SOLVER_ID_ALPHA_SWEEP,
            AlphaSweepSolver,
            200,
        )
        add_tool(
            "Add Beta Sweep (Sideslip) Analysis",
            "beta_sweep",
            SOLVER_ID_BETA_SWEEP,
            BetaSweepSolver,
            201,
        )
        add_tool(
            "Add Control Deflection Analysis",
            "control_deflection",
            SOLVER_ID_CONTROL_DEFLECTION,
            ControlDeflectionSolver,
            202,
        )
        add_tool(
            "Add Aero Operating Point Analysis",
            "operating_point",
            SOLVER_ID_OPERATING_POINT,
            OperatingPointSolver,
            203,
        )

        # 3. Register the Tools menu item; the analyses are on the toolbar
        api.ui.register_tool(
            ToolContribution(
                group="Aerodynamics",
                title="Airfoil Analysis…",
                callback=self._open_airfoil_analysis_tool,
                icon="aero_airfoil_analysis",
            )
        )

    def deactivate(self, api: StudioAPI) -> None:
        """Close the airfoil analysis windows; Studio undoes the registrations."""
        for window in list(self._tool_windows):
            window.close()
        self._tool_windows.clear()
        self._api = None

    def _open_airfoil_analysis_tool(self) -> None:
        if self._api is None:
            return
        from .ui.airfoil_analysis_tool import AirfoilAnalysisToolWindow

        window = AirfoilAnalysisToolWindow(self._api)
        self._tool_windows.add(window)
        window.destroyed.connect(
            lambda _object=None, tool_window=window: self._tool_windows.discard(tool_window)
        )
        window.show()
        window.raise_()
        window.activateWindow()
