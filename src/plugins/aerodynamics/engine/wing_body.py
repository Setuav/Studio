"""Lift and pitching moment of the whole aircraft, for its balance and pitch stability."""

from __future__ import annotations

from typing import Any

import numpy as np

_COEFFICIENTS = ("CL", "Cm")
_DERIVATIVES = ("CLa", "Cma", "CLq", "Cmq")


class WingBodySolver:
    """The lifting surfaces by vortex lattice plus the bodies by AeroBuildup.

    The vortex lattice turns the flow at the tail by the wing's wake, which AeroBuildup
    leaves out, and leaves out the bodies, which AeroBuildup has. The results hold no
    drag, as the vortex lattice has none of the friction, and nothing of sideslip, where
    it is erratic for a fin that touches a wing.
    """

    def __init__(self, surfaces: Any, bodies: Any | None) -> None:
        self._solvers = [surfaces] if bodies is None else [surfaces, bodies]

    def run(self) -> dict[str, float]:
        """The coefficients at the operating point."""
        return self._sum([solver.run() for solver in self._solvers], _COEFFICIENTS)

    def run_with_stability_derivatives(self) -> dict[str, float]:
        """The coefficients and their derivatives by angle of attack, per radian, and by
        pitch rate."""
        results = [
            solver.run_with_stability_derivatives(beta=False, p=False, r=False)
            for solver in self._solvers
        ]
        return self._sum(results, _COEFFICIENTS + _DERIVATIVES)

    @staticmethod
    def _sum(results: list[dict[str, Any]], keys: tuple[str, ...]) -> dict[str, float]:
        return {key: sum(float(np.ravel(result[key])[0]) for result in results) for key in keys}


__all__ = ["WingBodySolver"]
