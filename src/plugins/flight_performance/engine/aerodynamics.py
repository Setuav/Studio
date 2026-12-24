"""Aircraft aerodynamic model for flight performance, from AeroBuildup polars."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from plugins.aerodynamics.engine.aerosandbox_engine import (
    AeroSandboxEngine,
    AnalysisMethod,
    FlightCondition,
)
from plugins.aerodynamics.engine.base import AeroAnalysisError

from .performance import AerodynamicModel, aerobuildup_cl_max

# The largest step between the elevator angles the polars are computed at.
_ELEVATOR_STEP_DEG = 4.0

# How far past the stall at elevator 0 the polars of the other elevator angles go: an
# elevator turned up on the wing itself delays the stall.
_STALL_DELAY_DEG = 10.0


@dataclass(frozen=True)
class _Polar:
    """The converged polar up to stall at one elevator angle, sorted by CL."""

    stall_alpha: float
    cl: np.ndarray
    cd: np.ndarray
    area_m2: float
    notes: tuple[str, ...]


def aerobuildup_model(
    components: list[dict[str, Any]],
    *,
    velocity: float,
    altitude: float,
    alpha_min: float,
    alpha_max: float,
    alpha_step: float,
    progress: Callable[[float], None] = lambda _fraction: None,
    check_cancelled: Callable[[], None] = lambda: None,
) -> AerodynamicModel:
    """Return the aerodynamic model of the aircraft its elevator holds in balance.

    AeroBuildup sweeps give the lift and drag at elevator angles that span those the
    balance needs, and the model takes each lift coefficient at its own angle. The sweep at
    elevator 0 must reach stall. An aircraft that cannot be balanced keeps its elevator at 0.
    """
    if alpha_step <= 0.0:
        raise ValueError(f"Polar AoA step must be positive (got {alpha_step:g}°).")
    if alpha_max <= alpha_min:
        raise ValueError(
            f"Polar AoA maximum ({alpha_max:g}°) must exceed its minimum ({alpha_min:g}°)."
        )
    engine = AeroSandboxEngine()

    def polar(elevator: float, highest_alpha: float, stall_alpha: float | None = None) -> _Polar:
        """``stall_alpha`` is the stall angle where the lift never drops, as at large angles
        of an elevator on the wing itself; without one that is an error."""
        result = engine.analyze(
            components=components,
            condition=FlightCondition(
                velocity=velocity,
                altitude=altitude,
                control_deflections={"elevator": elevator},
                sweep_variable="alpha",
                sweep_min=alpha_min,
                sweep_max=highest_alpha,
                sweep_steps=max(2, round((highest_alpha - alpha_min) / alpha_step) + 1),
            ),
            method=AnalysisMethod.AERO_BUILDUP,
            include_stability=False,
            check_cancelled=check_cancelled,
        )
        _cl_max, alpha_at_cl_max, confirmed = aerobuildup_cl_max(result.polar_points)
        if not confirmed and stall_alpha is not None:
            alpha_at_cl_max = stall_alpha
        elif not confirmed:
            raise AeroAnalysisError(
                f"The AeroBuildup polar does not reach stall up to α = {alpha_max:g}°; "
                "increase the polar AoA maximum."
            )
        points = sorted(
            (p for p in result.polar_points if p.converged and p.alpha <= alpha_at_cl_max),
            key=lambda point: point.cl,
        )
        return _Polar(
            stall_alpha=alpha_at_cl_max,
            cl=np.array([point.cl for point in points], dtype=float),
            cd=np.array([point.cd for point in points], dtype=float),
            area_m2=result.reference.s_ref,
            notes=tuple(result.notes),
        )

    neutral = polar(0.0, alpha_max)
    if neutral.area_m2 <= 0.0:
        raise AeroAnalysisError("Aircraft has no reference wing area.")
    progress(0.1)

    # Level flight needs no negative lift.
    cl = np.unique(np.maximum(neutral.cl, 0.0))
    obstacle = engine.trim_obstacle(components)
    elevator = (
        engine.elevator_to_trim(
            components,
            cl,
            velocity=velocity,
            altitude=altitude,
            check_cancelled=check_cancelled,
        )
        if obstacle is None
        else np.zeros_like(cl)
    )
    progress(0.6)

    low, high = float(elevator.min()), float(elevator.max())
    angles = np.linspace(low, high, math.ceil((high - low) / _ELEVATOR_STEP_DEG) + 1)
    highest_alpha = max(alpha_max, neutral.stall_alpha + _STALL_DELAY_DEG)
    polars = []
    for index, angle in enumerate(angles, start=1):
        polars.append(
            neutral if angle == 0.0 else polar(float(angle), highest_alpha, neutral.stall_alpha)
        )
        progress(0.6 + 0.4 * index / len(angles))

    drag_by_angle = np.array([np.interp(cl, p.cl, p.cd) for p in polars])
    cd = np.array(
        [
            np.interp(angle, angles, drag)
            for angle, drag in zip(elevator, drag_by_angle.T, strict=True)
        ]
    )
    # The aircraft stalls where the lift reaches the most its own elevator angle allows.
    reserve = np.interp(elevator, angles, [p.cl[-1] for p in polars]) - cl
    cl_max = float(cl[-1])
    beyond = np.flatnonzero(reserve < 0.0)
    if len(beyond):
        last = int(beyond[0])
        if last == 0:
            raise AeroAnalysisError("The aircraft stalls at every lift coefficient.")
        cl_max = float(np.interp(0.0, -reserve[last - 1 : last + 1], cl[last - 1 : last + 1]))
    polar_cl = np.append(cl[cl < cl_max], cl_max)
    return AerodynamicModel(
        area_m2=neutral.area_m2,
        polar_cl=polar_cl,
        polar_cd=np.interp(polar_cl, cl, cd),
        polar_elevator=np.interp(polar_cl, cl, elevator),
        trim_obstacle=obstacle,
        notes=neutral.notes,
    )


__all__ = ["aerobuildup_model"]
