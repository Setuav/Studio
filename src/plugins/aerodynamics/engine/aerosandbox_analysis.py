"""AeroSandbox analysis orchestration and result conversion."""

from __future__ import annotations

import logging
from collections.abc import Callable
from itertools import pairwise
from typing import TYPE_CHECKING, Any

import numpy as onp

from setuav_studio.task.types import TaskCancelledError
from setuav_studio.utilities.mass_balance import resolve_aircraft_mass_properties

from .aerosandbox_module import asb, np
from .aerosandbox_results import AeroSandboxResultMixin
from .base import (
    AeroResult,
    AeroState,
    AnalysisMethod,
    FlightCondition,
    PolarPoint,
    ReferenceValues,
    SweepType,
    control_channels_for_components,
    surface_key,
)
from .stability_engine import StabilityAnalysisEngine
from .wing_body import WingBodySolver

logger = logging.getLogger(__name__)


DEFAULT_SOLVER_SETTINGS: dict[str, Any] = {
    "spanwise_resolution": 12,
    "chordwise_resolution": 8,
    "spanwise_spacing": "cosine",
    "chordwise_spacing": "cosine",
    "include_wave_drag": True,
}
"""Settings used when an analysis is given none."""

_SPACINGS = ("cosine", "uniform")

# The vortex lattice reads a deflection from the airfoils only.
_VLM_CONTROL_ENCODING = "airfoil"

MAX_ELEVATOR_DEG = 25.0
"""The largest elevator angle, either way, that balances the aircraft."""

# Where the pitching moment is computed to find the elevator angle: between these it
# is close to linear.
_TRIM_ELEVATORS_DEG = onp.linspace(-MAX_ELEVATOR_DEG, MAX_ELEVATOR_DEG, 5)
_TRIM_ALPHAS_DEG = (-10.0, 0.0, 10.0, 20.0)


def _state_value(value: Any, index: int, count: int) -> Any:
    """Return the ``index``-th state's part of a vectorized solver output."""
    if isinstance(value, onp.ndarray) and value.shape == (count,):
        return value[index]
    if isinstance(value, tuple):
        return tuple(_state_value(item, index, count) for item in value)
    if isinstance(value, list) and all(isinstance(item, onp.ndarray) for item in value):
        return [_state_value(item, index, count) for item in value]
    return value


class AeroSandboxAnalysisMixin(AeroSandboxResultMixin):
    """Analysis workflow shared by the AeroSandbox engine."""

    if TYPE_CHECKING:

        @property
        def name(self) -> str: ...

        def _build_airplane(
            self,
            components: list[dict[str, Any]],
            condition: FlightCondition | None = None,
            xyz_ref: tuple[float, float, float] | None = None,
            control_encoding: str = "native",
        ) -> Any: ...

    def analyze(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition,
        method: AnalysisMethod = AnalysisMethod.AERO_BUILDUP,
        settings: dict[str, Any] | None = None,
        progress_callback: Any | None = None,
        *,
        include_stability: bool = True,
        check_cancelled: Callable[[], None] | None = None,
    ) -> AeroResult:
        cancel_check = check_cancelled or (lambda: None)
        cancel_check()
        method = method if isinstance(method, AnalysisMethod) else AnalysisMethod.from_value(method)
        solver_settings = self._solver_settings(
            method, DEFAULT_SOLVER_SETTINGS if settings is None else settings
        )
        setup = self._prepare_analysis(components, condition, solver_settings["control_encoding"])
        cancel_check()
        self._validate_control_sweep(components, condition)
        sweep_vals, eval_states = self._build_evaluation_states(condition)
        polar_points, oswald_values = self._evaluate_states(
            components,
            condition,
            method,
            solver_settings,
            setup,
            eval_states,
            progress_callback,
            cancel_check,
        )
        cancel_check()
        converged_points = self._require_converged_points(polar_points, method)
        summary = self._polar_summary(converged_points, oswald_values)
        sweep_result = self._build_sweep_result(condition, eval_states, sweep_vals, polar_points)
        control_analysis = self._control_analysis(condition, polar_points)
        stability, stability_error = (
            self._compute_stability(
                components,
                condition,
                method,
                solver_settings,
                setup,
                len(eval_states),
                progress_callback,
                cancel_check,
            )
            if include_stability
            else (None, None)
        )
        return self._build_aero_result(
            condition,
            method,
            setup,
            polar_points,
            converged_points,
            summary,
            sweep_result,
            control_analysis,
            stability,
            stability_error,
        )

    @staticmethod
    def _solver_settings(method: AnalysisMethod, settings: dict[str, Any]) -> dict[str, Any]:
        unknown = set(settings) - set(DEFAULT_SOLVER_SETTINGS)
        if unknown:
            raise ValueError(f"Unknown solver settings: {', '.join(sorted(unknown))}.")

        def spacing(key: str) -> Any:
            value = settings[key]
            if value not in _SPACINGS:
                raise ValueError(
                    f"Solver setting '{key}' must be one of {', '.join(_SPACINGS)}, got {value!r}."
                )
            return np.cosspace if value == "cosine" else np.linspace

        return {
            "span_res": int(settings["spanwise_resolution"]),
            "chord_res": int(settings["chordwise_resolution"]),
            "span_spacing": spacing("spanwise_spacing"),
            "chord_spacing": spacing("chordwise_spacing"),
            "include_wave": bool(settings["include_wave_drag"]),
            "control_encoding": (
                _VLM_CONTROL_ENCODING if method == AnalysisMethod.VLM else "native"
            ),
        }

    def _prepare_analysis(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition,
        control_encoding: str,
    ) -> dict[str, Any]:
        mass_cg, mass_cg_source = self._resolve_mass_cg(components)
        airplane = self._build_airplane(
            components,
            condition=condition,
            xyz_ref=mass_cg,
            control_encoding=control_encoding,
        )
        if not airplane.wings:
            raise ValueError("No valid lifting surfaces found in project for aerodynamic analysis.")
        area = float(airplane.s_ref)
        reference_xyz = mass_cg or tuple(float(value) for value in airplane.xyz_ref)
        return {
            "mass_cg": mass_cg,
            "mass_cg_source": mass_cg_source,
            "airplane": airplane,
            "mean_chord": float(airplane.c_ref),
            "ref_area": area if area > 0 else 1.0,
            "reference_xyz": reference_xyz,
            "reference": ReferenceValues(
                s_ref=area,
                b_ref=float(airplane.b_ref),
                c_ref=float(airplane.c_ref),
                x_cg=float(reference_xyz[0]),
                y_cg=float(reference_xyz[1]),
                z_cg=float(reference_xyz[2]),
            ),
        }

    @staticmethod
    def _validate_control_sweep(
        components: list[dict[str, Any]], condition: FlightCondition
    ) -> None:
        if condition.sweep_type != SweepType.CONTROL_DEFLECTION:
            return
        swept = condition.sweep_variable
        if not any(
            c.get("type") == "org.setuav.core:control-surface"
            and surface_key(str(c.get("id"))) == swept
            for c in components
        ):
            raise ValueError(f"'{swept}' is not a control surface of the aircraft")

    def _build_evaluation_states(
        self, condition: FlightCondition
    ) -> tuple[list[float], list[dict[str, Any]]]:
        sweep_vals = condition.sweep_values()
        states = [self._evaluation_state(condition, sweep_val) for sweep_val in sweep_vals]
        return sweep_vals, states

    @staticmethod
    def _base_evaluation_state(condition: FlightCondition) -> dict[str, Any]:
        return {
            "alpha": float(condition.alpha),
            "beta": float(condition.beta),
            "velocity": float(condition.velocity),
            "altitude": float(condition.altitude),
            "controls": dict(condition.control_deflections),
        }

    def _evaluation_state(
        self,
        condition: FlightCondition,
        sweep_val: float,
    ) -> dict[str, Any]:
        state = self._base_evaluation_state(condition)
        state["sweep_val"] = float(sweep_val)
        self._apply_sweep_value(state, condition.sweep_variable, float(sweep_val))
        return state

    @staticmethod
    def _apply_sweep_value(state: dict[str, Any], variable: str, value: float) -> None:
        if variable == "alpha":
            state["alpha"] = value
        elif variable == "beta":
            state["beta"] = value
        else:
            state["controls"][variable] = value

    def _evaluate_states(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition,
        method: AnalysisMethod,
        solver_settings: dict[str, Any],
        setup: dict[str, Any],
        eval_states: list[dict[str, Any]],
        progress_callback: Any | None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> tuple[list[PolarPoint], list[float]]:
        if method == AnalysisMethod.AERO_BUILDUP and all(
            dict(state["controls"]) == condition.control_deflections for state in eval_states
        ):
            return self._evaluate_aero_buildup_sweep(
                components,
                condition,
                solver_settings,
                setup,
                eval_states,
                progress_callback,
                check_cancelled,
            )
        points: list[PolarPoint] = []
        oswald_values: list[float] = []
        total_steps = len(eval_states) + 1
        for index, eval_state in enumerate(eval_states, start=1):
            check_cancelled()
            point, oswald = self._evaluate_state(
                components,
                condition,
                method,
                solver_settings,
                setup,
                eval_state,
                index,
                total_steps,
                progress_callback,
                check_cancelled,
            )
            points.append(point)
            if oswald is not None:
                oswald_values.append(oswald)
        return points, oswald_values

    def _evaluate_aero_buildup_sweep(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition,
        solver_settings: dict[str, Any],
        setup: dict[str, Any],
        eval_states: list[dict[str, Any]],
        progress_callback: Any | None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> tuple[list[PolarPoint], list[float]]:
        """Evaluate states that share one airplane in a single vectorized AeroBuildup run.

        AeroBuildup evaluates every angle in closed form, so one run over arrays of
        alpha and beta gives the same coefficients as one run per state.
        """
        check_cancelled()
        count = len(eval_states)
        total_steps = count + 1
        if progress_callback:
            progress_callback(0, total_steps, f"AeroBuildup over {count} states")
        contexts = [
            self._point_context(components, condition, solver_settings, setup, state)
            for state in eval_states
        ]
        check_cancelled()
        first = contexts[0]
        operating_point = asb.OperatingPoint(
            atmosphere=first["op"].atmosphere,
            velocity=first["velocity"],
            alpha=onp.array([context["alpha"] for context in contexts]),
            beta=onp.array([context["beta"] for context in contexts]),
            p=float(condition.p),
            q=float(condition.q),
            r=float(condition.r),
        )
        try:
            result = self._run_solver(
                AnalysisMethod.AERO_BUILDUP, setup["airplane"], operating_point, solver_settings
            )
        except TaskCancelledError:
            raise
        except Exception as err:
            logger.warning("AeroBuildup failed for the sweep: %s", err)
            return [self._failed_polar_point(context, err) for context in contexts], []

        wings = result.get("wing_aero_components", [])
        points: list[PolarPoint] = []
        oswald_values: list[float] = []
        for index, (state, context) in enumerate(zip(eval_states, contexts, strict=True)):
            check_cancelled()
            state_result = {key: _state_value(value, index, count) for key, value in result.items()}
            points.append(self._polar_point_from_result(state_result, condition, state, context))
            if wings:
                oswald = _state_value(onp.asarray(wings[0].oswalds_efficiency), index, count)
                oswald_values.append(float(onp.ravel(oswald)[0]))
        if progress_callback:
            progress_callback(count, total_steps, "AeroBuildup")
        return points, oswald_values

    def _evaluate_state(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition,
        method: AnalysisMethod,
        solver_settings: dict[str, Any],
        setup: dict[str, Any],
        eval_state: dict[str, Any],
        index: int,
        total_steps: int,
        progress_callback: Any | None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> tuple[PolarPoint, float | None]:
        check_cancelled()
        point_context = self._point_context(
            components, condition, solver_settings, setup, eval_state
        )
        if progress_callback:
            progress_callback(
                index,
                total_steps,
                self._progress_message(condition, eval_state, point_context, index, total_steps),
            )
        check_cancelled()
        try:
            result = self._run_solver(
                method, point_context["airplane"], point_context["op"], solver_settings
            )
            point = self._polar_point_from_result(result, condition, eval_state, point_context)
            wing_components = result.get("wing_aero_components", [])
            oswald = float(wing_components[0].oswalds_efficiency) if wing_components else None
            return point, oswald
        except TaskCancelledError:
            raise
        except Exception as err:
            logger.warning(
                "Solver %s failed for point alpha=%.1f, beta=%.1f: %s",
                method.value,
                point_context["alpha"],
                point_context["beta"],
                err,
            )
            return self._failed_polar_point(point_context, err), None

    def _point_context(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition,
        solver_settings: dict[str, Any],
        setup: dict[str, Any],
        eval_state: dict[str, Any],
    ) -> dict[str, Any]:
        alpha = float(eval_state["alpha"])
        beta = float(eval_state["beta"])
        velocity = max(float(eval_state["velocity"]), 0.1)
        altitude = max(float(eval_state["altitude"]), 0.0)
        controls = dict(eval_state["controls"])
        point_condition = FlightCondition(
            velocity=velocity,
            altitude=altitude,
            alpha=alpha,
            beta=beta,
            p=float(condition.p),
            q=float(condition.q),
            r=float(condition.r),
            control_deflections=controls,
        )
        airplane = setup["airplane"]
        if controls != condition.control_deflections:
            airplane = self._build_airplane(
                components,
                condition=point_condition,
                xyz_ref=setup["mass_cg"],
                control_encoding=solver_settings["control_encoding"],
            )
        atmosphere = asb.Atmosphere(altitude=altitude)
        density = float(atmosphere.density())
        viscosity = float(atmosphere.dynamic_viscosity())
        speed_of_sound = float(atmosphere.speed_of_sound())
        mach = velocity / speed_of_sound if speed_of_sound > 0 else 0.0
        dynamic_pressure = 0.5 * density * velocity**2
        reynolds = density * velocity * setup["mean_chord"] / viscosity if viscosity > 0 else 0.0
        op = asb.OperatingPoint(
            atmosphere=atmosphere,
            velocity=velocity,
            alpha=alpha,
            beta=beta,
            p=float(condition.p),
            q=float(condition.q),
            r=float(condition.r),
        )
        state = AeroState(
            alpha=alpha,
            beta=beta,
            p=float(condition.p),
            q=float(condition.q),
            r=float(condition.r),
            velocity=velocity,
            altitude=altitude,
            mach=mach,
            reynolds=reynolds,
            dynamic_pressure=dynamic_pressure,
            control_deflections=controls,
        )
        return {
            "alpha": alpha,
            "beta": beta,
            "velocity": velocity,
            "altitude": altitude,
            "controls": controls,
            "airplane": airplane,
            "op": op,
            "state": state,
            "mach": mach,
            "reynolds": reynolds,
            "dynamic_pressure": dynamic_pressure,
            "qs": dynamic_pressure * setup["ref_area"],
        }

    @staticmethod
    def _progress_message(
        condition: FlightCondition,
        eval_state: dict[str, Any],
        context: dict[str, Any],
        index: int,
        total_steps: int,
    ) -> str:
        if condition.sweep_type == SweepType.ALPHA:
            return f"α={context['alpha']:.1f}°"
        if condition.sweep_type == SweepType.BETA:
            return f"β={context['beta']:.1f}°"
        if condition.sweep_type == SweepType.CONTROL_DEFLECTION:
            return f"{condition.sweep_variable}={eval_state['sweep_val']:.1f}°"
        return f"Step {index}/{total_steps}"

    @staticmethod
    def _run_solver(
        method: AnalysisMethod,
        airplane: Any,
        operating_point: Any,
        settings: dict[str, Any],
    ) -> dict[str, Any]:
        return AeroSandboxAnalysisMixin._solver(method, airplane, operating_point, settings).run()

    @staticmethod
    def _subdivide_wing_proportionally(
        wing: Any,
        target_panels: int,
        spacing_function: Any,
    ) -> Any:
        """Distribute ``target_panels`` across a wing's sections proportional to segment span.

        AeroSandbox's ``subdivide_sections(ratio=N)`` puts ``N`` panels inside every
        consecutive ``xsec`` interval, which collapses narrow fairing or control-surface
        intervals into extreme-aspect-ratio panels. Pre-subdividing proportionally keeps
        panel sizes balanced while respecting ``target_panels`` as the half-wing budget.
        """
        xsecs = list(wing.xsecs)
        if target_panels <= 1 or len(xsecs) < 2:
            return wing
        lengths = [
            float(onp.linalg.norm(onp.asarray(b.xyz_le) - onp.asarray(a.xyz_le)))
            for a, b in pairwise(xsecs)
        ]
        total_length = sum(lengths)
        if total_length <= 1e-9:
            return wing

        new_xsecs: list[Any] = []
        for idx, (xsec_a, xsec_b) in enumerate(pairwise(xsecs)):
            n_seg = max(1, round(target_panels * lengths[idx] / total_length))
            if n_seg >= 2:
                segment_xsecs = list(
                    asb.Wing(xsecs=[xsec_a, xsec_b], symmetric=False)
                    .subdivide_sections(ratio=n_seg, spacing_function=spacing_function)
                    .xsecs
                )
            else:
                segment_xsecs = [xsec_a, xsec_b]
            new_xsecs.extend(segment_xsecs[1:] if idx > 0 else segment_xsecs)

        return asb.Wing(
            name=wing.name,
            xsecs=new_xsecs,
            symmetric=wing.symmetric,
            analysis_specific_options=wing.analysis_specific_options,
        )

    @staticmethod
    def _cut_at_deflection_edges(wing: Any) -> list[Any]:
        """Cut a wing where two of its cross-sections share a place: a deflection built into
        the airfoils starts or ends there, and no panel can span the step."""
        xsecs = list(wing.xsecs)
        edges = [
            index
            for index in range(1, len(xsecs))
            if onp.allclose(xsecs[index].xyz_le, xsecs[index - 1].xyz_le, rtol=0.0, atol=1e-9)
        ]
        if not edges:
            return [wing]
        return [
            asb.Wing(
                name=wing.name,
                xsecs=xsecs[start:end],
                symmetric=wing.symmetric,
                analysis_specific_options=wing.analysis_specific_options,
            )
            for start, end in pairwise([0, *edges, len(xsecs)])
        ]

    @classmethod
    def _prepare_spanwise_mesh(
        cls,
        airplane: Any,
        span_res: int,
        span_spacing: Any,
    ) -> tuple[Any, int]:
        """Return ``(airplane, solver_span_res)`` with proportional meshing for multi-section wings."""
        if not any(len(wing.xsecs) > 2 for wing in airplane.wings):
            return airplane, span_res
        meshed_wings = [
            piece
            for wing in airplane.wings
            for piece in cls._cut_at_deflection_edges(
                cls._subdivide_wing_proportionally(wing, span_res, span_spacing)
            )
        ]
        meshed_airplane = asb.Airplane(
            name=airplane.name,
            xyz_ref=airplane.xyz_ref,
            wings=meshed_wings,
            fuselages=airplane.fuselages,
            s_ref=airplane.s_ref,
            c_ref=airplane.c_ref,
            b_ref=airplane.b_ref,
            analysis_specific_options=airplane.analysis_specific_options,
        )
        return meshed_airplane, 1

    @classmethod
    def _solver(
        cls,
        method: AnalysisMethod,
        airplane: Any,
        operating_point: Any,
        settings: dict[str, Any],
    ) -> Any:
        """Build the AeroSandbox solver of ``method`` with the analysis' settings."""
        if method == AnalysisMethod.VLM:
            meshed, span_res = cls._prepare_spanwise_mesh(
                airplane, settings["span_res"], settings["span_spacing"]
            )
            return asb.VortexLatticeMethod(
                airplane=meshed,
                op_point=operating_point,
                spanwise_resolution=span_res,
                chordwise_resolution=settings["chord_res"],
                spanwise_spacing_function=settings["span_spacing"],
                chordwise_spacing_function=settings["chord_spacing"],
            )
        if method == AnalysisMethod.LIFTING_LINE:
            meshed, span_res = cls._prepare_spanwise_mesh(
                airplane, settings["span_res"], settings["span_spacing"]
            )
            return asb.LiftingLine(
                airplane=meshed,
                op_point=operating_point,
                spanwise_resolution=span_res,
                spanwise_spacing_function=settings["span_spacing"],
            )
        return asb.AeroBuildup(
            airplane=airplane,
            op_point=operating_point,
            include_wave_drag=settings["include_wave"],
        )

    @classmethod
    def _wing_body_solver(
        cls, airplane: Any, operating_point: Any, settings: dict[str, Any]
    ) -> WingBodySolver:
        """Build the solver of the aircraft's pitch balance and stability, whatever the
        method of its polar. ``airplane`` has its deflections in its airfoils."""
        surfaces = cls._solver(AnalysisMethod.VLM, airplane, operating_point, settings)
        bodies = None
        if airplane.fuselages:
            bodies = cls._solver(
                AnalysisMethod.AERO_BUILDUP,
                asb.Airplane(
                    name=airplane.name,
                    xyz_ref=airplane.xyz_ref,
                    wings=[],
                    fuselages=airplane.fuselages,
                    s_ref=airplane.s_ref,
                    c_ref=airplane.c_ref,
                    b_ref=airplane.b_ref,
                ),
                operating_point,
                settings,
            )
        return WingBodySolver(surfaces, bodies)

    def trim_obstacle(self, components: list[dict[str, Any]]) -> str | None:
        """Why no elevator angle can be found for ``components``, or None."""
        if "elevator" not in control_channels_for_components(components):
            return "The design has no elevator, elevon or ruddervator."
        if self._resolve_mass_cg(components)[0] is None:
            return "The components have no mass, so the center of gravity is unknown."
        return None

    def elevator_to_trim(
        self,
        components: list[dict[str, Any]],
        cl: onp.ndarray,
        *,
        velocity: float,
        altitude: float,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> onp.ndarray:
        """Return the elevator angle (deg) that leaves no pitching moment about the CG at
        each lift coefficient of ``cl``: ``MAX_ELEVATOR_DEG``, up or down, where that is
        not enough. There must be no ``trim_obstacle``.
        """
        mass_cg, _source = self._resolve_mass_cg(components)
        settings = self._solver_settings(AnalysisMethod.VLM, DEFAULT_SOLVER_SETTINGS)
        atmosphere = asb.Atmosphere(altitude=max(altitude, 0.0))
        moments = []
        for elevator in _TRIM_ELEVATORS_DEG:
            airplane = self._build_airplane(
                components,
                condition=FlightCondition(control_deflections={"elevator": float(elevator)}),
                xyz_ref=mass_cg,
                control_encoding=_VLM_CONTROL_ENCODING,
            )
            results = []
            for alpha in _TRIM_ALPHAS_DEG:
                check_cancelled()
                operating_point = asb.OperatingPoint(
                    atmosphere=atmosphere, velocity=velocity, alpha=alpha
                )
                results.append(self._wing_body_solver(airplane, operating_point, settings).run())
            moments.append(onp.interp(cl, [r["CL"] for r in results], [r["Cm"] for r in results]))
        angles = []
        for moment in onp.transpose(moments):
            rising = onp.argsort(moment)
            angles.append(onp.interp(0.0, moment[rising], _TRIM_ELEVATORS_DEG[rising]))
        return onp.array(angles)

    def _compute_stability(
        self,
        components: list[dict[str, Any]],
        condition: FlightCondition,
        method: AnalysisMethod,
        solver_settings: dict[str, Any],
        setup: dict[str, Any],
        point_count: int,
        progress_callback: Any | None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> tuple[Any | None, str | None]:
        check_cancelled()
        total_steps = point_count + 1
        if progress_callback:
            progress_callback(point_count, total_steps, "Stability")
        operating_point = asb.OperatingPoint(
            atmosphere=asb.Atmosphere(altitude=max(float(condition.altitude), 0.0)),
            velocity=max(float(condition.velocity), 0.1),
            alpha=float(condition.alpha),
            beta=float(condition.beta),
        )
        try:
            airplane = self._build_airplane(
                components,
                condition=condition,
                xyz_ref=setup["mass_cg"],
                control_encoding=_VLM_CONTROL_ENCODING,
            )
            stability = StabilityAnalysisEngine().compute_stability(
                setup["reference"],
                pitch=self._wing_body_solver(airplane, operating_point, solver_settings),
                lateral=self._solver(method, setup["airplane"], operating_point, solver_settings),
                check_cancelled=check_cancelled,
            )
            error = None
        except TaskCancelledError:
            raise
        except Exception as err:
            logger.warning("Stability derivatives computation failed: %s", err)
            stability = None
            error = str(err)
        if progress_callback:
            progress_callback(total_steps, total_steps, "Done")
        return stability, error

    @staticmethod
    def _resolve_mass_cg(
        components: list[dict[str, Any]],
    ) -> tuple[tuple[float, float, float] | None, str]:
        """Resolve the aircraft CG from the core mass-balance model.

        A massless aircraft has no CG, so the aerodynamic reference point is used instead.
        """
        mass_props = resolve_aircraft_mass_properties(components)
        if mass_props.mass_kg <= 0.0:
            return None, "aerodynamic_reference"
        cg_x, cg_y, cg_z = mass_props.cg_body_m
        return (float(cg_x), float(cg_y), float(cg_z)), "mass_balance"
