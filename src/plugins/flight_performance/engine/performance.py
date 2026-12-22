"""Steady level-flight performance of a fixed-wing aircraft."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from plugins.electrical_propulsion.powertrain import Powertrain, PowertrainPoint
from setuav_studio.model.atmosphere import G0


@dataclass(frozen=True)
class AerodynamicModel:
    """Aerodynamics of the balanced aircraft used for level-flight performance.

    ``polar_cl`` rises to the stall; ``polar_cd`` and ``polar_elevator`` (deg) hold the
    drag coefficient and the elevator angle that balances the aircraft at each of its
    values. With a ``trim_obstacle``, the reason no such angle can be found, the elevator
    is at 0.
    """

    area_m2: float
    polar_cl: np.ndarray
    polar_cd: np.ndarray
    polar_elevator: np.ndarray
    trim_obstacle: str | None = None
    # Limits of the polar the user should know about, as sentences.
    notes: tuple[str, ...] = ()

    def drag_coefficient(self, cl: np.ndarray) -> np.ndarray:
        return np.interp(cl, self.polar_cl, self.polar_cd)

    def elevator(self, cl: np.ndarray) -> np.ndarray:
        return np.interp(cl, self.polar_cl, self.polar_elevator)

    @property
    def cl_max(self) -> float:
        return float(self.polar_cl[-1])

    @property
    def max_lift_to_drag(self) -> float:
        return float(np.max(self.polar_cl / self.polar_cd))

    @property
    def cl_at_max_lift_to_drag(self) -> float:
        return float(self.polar_cl[int(np.argmax(self.polar_cl / self.polar_cd))])


@dataclass(frozen=True)
class PropulsionSweep:
    """Powertrain response across the velocity sweep."""

    thrust_available: np.ndarray
    power_available: np.ndarray
    throttle_pct: np.ndarray
    electrical_power: np.ndarray
    current: np.ndarray
    feasible: np.ndarray


@dataclass(frozen=True)
class PerformanceEnvelope:
    """Level-flight performance across a velocity sweep."""

    velocities: np.ndarray
    lift_coefficient: np.ndarray
    elevator_deg: np.ndarray
    drag: np.ndarray
    power_required: np.ndarray
    stall_speed: float
    min_power_speed: float
    best_lift_to_drag_speed: float
    propulsion: PropulsionSweep | None
    rate_of_climb: np.ndarray
    climb_angle_deg: np.ndarray
    endurance_min: np.ndarray
    range_km: np.ndarray


def aerobuildup_cl_max(polar_points: Sequence[Any]) -> tuple[float, float, bool]:
    """Return (CLmax, alpha at CLmax, stall confirmed) of a converged polar.

    A peak is confirmed only when the polar after it contains a meaningful CL
    decrease; otherwise the sweep has not reached stall.
    """
    points = [
        point
        for point in polar_points
        if point.converged and math.isfinite(point.cl) and math.isfinite(point.alpha)
    ]
    if not points:
        return 0.0, 0.0, False
    peak_index = max(range(len(points)), key=lambda index: points[index].cl)
    peak = points[peak_index]
    post_peak = [point.cl for point in points[peak_index + 1 :]]
    drop_threshold = max(abs(peak.cl) * 0.02, 0.01)
    confirmed = bool(post_peak and min(post_peak) <= peak.cl - drop_threshold)
    return float(peak.cl), float(peak.alpha), confirmed


def stall_speed(mass_kg: float, area_m2: float, cl_max: float, rho: float) -> float:
    """Return V_stall = sqrt(2 W / (rho S CLmax)) in m/s."""
    if mass_kg <= 0.0 or area_m2 <= 0.0 or cl_max <= 0.0 or rho <= 0.0:
        raise ValueError(
            "Stall speed needs positive mass, wing area, CLmax and air density "
            f"(got m={mass_kg}, S={area_m2}, CLmax={cl_max}, rho={rho})."
        )
    return math.sqrt(2.0 * mass_kg * G0 / (rho * area_m2 * cl_max))


def max_level_speed(
    velocities: np.ndarray,
    thrust_available: np.ndarray,
    thrust_required: np.ndarray,
    feasible: np.ndarray,
) -> tuple[float, bool]:
    """Return the thrust-balance speed and whether the sweep bounds it.

    The speed is interpolated at the first available-to-required thrust crossing
    after the last feasible point. It is ``(0.0, False)`` when no point is feasible
    and the last feasible velocity, unbounded, when the sweep ends first.
    """
    margin = thrust_available - thrust_required
    valid_indices = np.flatnonzero(np.asarray(feasible, dtype=bool) & (margin >= 0.0))
    if not len(valid_indices):
        return 0.0, False
    last = int(valid_indices[-1])
    if last >= len(velocities) - 1 or margin[last + 1] >= 0.0:
        return float(velocities[last]), False
    m0, m1 = float(margin[last]), float(margin[last + 1])
    fraction = m0 / (m0 - m1)
    return float(velocities[last] + fraction * (velocities[last + 1] - velocities[last])), True


_THROTTLE_SAMPLES = tuple(float(value) for value in np.linspace(0.05, 1.0, 20))


def feasible_throttle_range(
    powertrain: Powertrain,
    *,
    rho: float,
    airspeed_mps: float,
    check_cancelled: Callable[[], None] = lambda: None,
) -> tuple[float, float] | None:
    """Return the throttle interval with valid operating points, or ``None``.

    Below the interval the propeller runs outside its data at this airspeed; above
    it a motor or the battery exceeds its current limit.
    """

    def feasible(throttle: float) -> bool:
        check_cancelled()
        return powertrain.solve(rho=rho, airspeed_mps=airspeed_mps, throttle=throttle).feasible

    flags = [feasible(throttle) for throttle in _THROTTLE_SAMPLES]
    indices = [index for index, flag in enumerate(flags) if flag]
    if not indices:
        return None
    first, last = indices[0], indices[-1]
    low = _THROTTLE_SAMPLES[first]
    if first > 0:
        low = _feasibility_edge(feasible, _THROTTLE_SAMPLES[first - 1], low)
    high = _THROTTLE_SAMPLES[last]
    if last < len(_THROTTLE_SAMPLES) - 1:
        high = _feasibility_edge(feasible, high, _THROTTLE_SAMPLES[last + 1])
    return low, high


def _feasibility_edge(feasible: Callable[[float], bool], a: float, b: float) -> float:
    """Return the feasible side of the feasibility boundary between ``a`` and ``b``."""
    feasible_end, infeasible_end = (a, b) if feasible(a) else (b, a)
    for _ in range(24):
        mid = 0.5 * (feasible_end + infeasible_end)
        if feasible(mid):
            feasible_end = mid
        else:
            infeasible_end = mid
    return feasible_end


def throttle_for_thrust(
    powertrain: Powertrain,
    *,
    rho: float,
    airspeed_mps: float,
    thrust_n: float,
    throttle_range: tuple[float, float] | None,
    check_cancelled: Callable[[], None] = lambda: None,
) -> tuple[float, PowertrainPoint | None]:
    """Return (throttle, operating point) delivering ``thrust_n`` inside ``throttle_range``.

    The operating point is ``None`` when no valid operating point delivers the thrust:
    the powertrain is too weak, or the thrust lies below what it can model at this
    airspeed.
    """
    if throttle_range is None:
        return 0.0, None
    low, high = throttle_range

    def point(throttle: float) -> PowertrainPoint:
        check_cancelled()
        return powertrain.solve(rho=rho, airspeed_mps=airspeed_mps, throttle=throttle)

    if point(high).thrust_n < thrust_n:
        return high, None
    if point(low).thrust_n > thrust_n:
        return low, None
    # scipy.optimize takes most of a second to import; load it when solving.
    from scipy.optimize import root_scalar

    root = root_scalar(
        lambda throttle: point(throttle).thrust_n - thrust_n,
        bracket=[low, high],
        method="brentq",
    )
    throttle = float(root.root)
    solved = point(throttle)
    return throttle, solved if solved.feasible else None


def velocity_sweep(
    *, v_min: float, v_max: float, v_step: float, minimum_speed: float
) -> np.ndarray:
    """Return the swept velocities from ``max(v_min, minimum_speed)`` to ``v_max``."""
    if v_step <= 0.0:
        raise ValueError(f"Speed step must be positive (got {v_step:g} m/s).")
    start = max(v_min, minimum_speed)
    if start >= v_max:
        raise ValueError(
            f"Velocity sweep is empty: it starts at {start:.2f} m/s "
            f"(stall-limited) but V_max is {v_max:.2f} m/s."
        )
    velocities = np.arange(start, v_max + 1e-9, v_step)
    if len(velocities) < 2:
        raise ValueError("Velocity sweep needs at least two points; reduce the speed step.")
    return velocities


def level_flight_envelope(
    *,
    mass_kg: float,
    rho: float,
    aero: AerodynamicModel,
    velocities: np.ndarray,
    powertrain: Powertrain | None,
    reserve_soc: float,
    progress: Callable[[float], None] = lambda _fraction: None,
    check_cancelled: Callable[[], None] = lambda: None,
) -> PerformanceEnvelope:
    """Solve steady level flight across ``velocities``.

    Endurance and range are the time and distance flown at constant battery power
    from the powertrain's state of charge down to ``reserve_soc``.
    """
    check_cancelled()
    weight_n = mass_kg * G0
    dynamic_force = 0.5 * rho * velocities**2 * aero.area_m2
    cl = weight_n / dynamic_force
    if cl.min() < aero.polar_cl[0]:
        raise ValueError(
            f"The polar starts at CL = {aero.polar_cl[0]:.3f}, above the {cl.min():.3f} of level "
            "flight at the highest speed; decrease Polar AoA Min or Max Speed."
        )
    drag = dynamic_force * aero.drag_coefficient(cl)
    power_required = drag * velocities
    v_stall = stall_speed(mass_kg, aero.area_m2, aero.cl_max, rho)
    best_ld_speed = math.sqrt(2.0 * weight_n / (rho * aero.area_m2 * aero.cl_at_max_lift_to_drag))

    propulsion = None
    rate_of_climb = climb_angle = endurance = range_km = np.array([])
    if powertrain is not None:
        propulsion = _propulsion_sweep(
            powertrain,
            rho,
            velocities,
            drag,
            lambda fraction: progress(0.8 * fraction),
            check_cancelled,
        )
        excess = np.maximum(0.0, propulsion.power_available - power_required)
        rate_of_climb = np.where(propulsion.feasible, excess / weight_n, 0.0)
        climb_angle = np.degrees(np.arcsin(np.clip(rate_of_climb / velocities, 0.0, 1.0)))
        hours = np.zeros_like(velocities)
        feasible_indices = np.flatnonzero(propulsion.feasible & (propulsion.electrical_power > 0.0))
        discharge_count = len(feasible_indices)
        for done, index in enumerate(feasible_indices):
            check_cancelled()
            progress(0.8 + 0.2 * (done / max(discharge_count, 1)))
            hours[index] = (
                powertrain.discharge_time_s(
                    power_w=float(propulsion.electrical_power[index]), final_soc=reserve_soc
                )
                / 3600.0
            )
        endurance = hours * 60.0
        range_km = velocities * 3.6 * hours

    return PerformanceEnvelope(
        velocities=velocities,
        lift_coefficient=cl,
        elevator_deg=aero.elevator(cl),
        drag=drag,
        power_required=power_required,
        stall_speed=v_stall,
        min_power_speed=float(velocities[int(np.argmin(power_required))]),
        best_lift_to_drag_speed=best_ld_speed,
        propulsion=propulsion,
        rate_of_climb=rate_of_climb,
        climb_angle_deg=climb_angle,
        endurance_min=endurance,
        range_km=range_km,
    )


def _propulsion_sweep(
    powertrain: Powertrain,
    rho: float,
    velocities: np.ndarray,
    drag: np.ndarray,
    progress: Callable[[float], None],
    check_cancelled: Callable[[], None] = lambda: None,
) -> PropulsionSweep:
    count = len(velocities)
    thrust_available = np.zeros(count)
    throttle_pct = np.zeros(count)
    electrical_power = np.zeros(count)
    current = np.zeros(count)
    feasible = np.zeros(count, dtype=bool)
    for index, velocity in enumerate(velocities):
        check_cancelled()
        progress(index / count)
        v = float(velocity)
        throttle_range = feasible_throttle_range(
            powertrain, rho=rho, airspeed_mps=v, check_cancelled=check_cancelled
        )
        if throttle_range is not None:
            check_cancelled()
            thrust_available[index] = powertrain.solve(
                rho=rho, airspeed_mps=v, throttle=throttle_range[1]
            ).thrust_n
        throttle, point = throttle_for_thrust(
            powertrain,
            rho=rho,
            airspeed_mps=v,
            thrust_n=float(drag[index]),
            throttle_range=throttle_range,
            check_cancelled=check_cancelled,
        )
        throttle_pct[index] = throttle * 100.0
        if point is not None:
            electrical_power[index] = point.battery_power_w
            current[index] = point.battery_current_a
            feasible[index] = True
    return PropulsionSweep(
        thrust_available=thrust_available,
        power_available=thrust_available * velocities,
        throttle_pct=throttle_pct,
        electrical_power=electrical_power,
        current=current,
        feasible=feasible,
    )


__all__ = [
    "AerodynamicModel",
    "PerformanceEnvelope",
    "PropulsionSweep",
    "aerobuildup_cl_max",
    "feasible_throttle_range",
    "level_flight_envelope",
    "max_level_speed",
    "stall_speed",
    "throttle_for_thrust",
    "velocity_sweep",
]
