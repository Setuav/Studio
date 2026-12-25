"""Tests for the flight performance solver and its level-flight computation."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import PropertyMock, patch

import numpy as np
from pythrust.battery import BatteryNetwork

from plugins.aerodynamics.engine.aerosandbox_analysis import MAX_ELEVATOR_DEG
from plugins.aerodynamics.engine.aerosandbox_engine import AeroSandboxEngine
from plugins.aerodynamics.engine.base import AeroAnalysisError
from plugins.electrical_propulsion.battery import battery_pack
from plugins.electrical_propulsion.chemistry import chemistry_profile
from plugins.electrical_propulsion.powertrain import Powertrain, propulsion_unit
from plugins.flight_performance.engine.aerodynamics import aerobuildup_model
from plugins.flight_performance.engine.performance import (
    AerodynamicModel,
    aerobuildup_cl_max,
    feasible_throttle_range,
    level_flight_envelope,
    max_level_speed,
    stall_speed,
    throttle_for_thrust,
    velocity_sweep,
)
from plugins.flight_performance.plugin import FlightPerformancePlugin
from plugins.flight_performance.solver import (
    SOLVER_ID_FLIGHT_PERFORMANCE,
    FlightPerformanceSolver,
)
from plugins.geometry.engine.airfoil import load_database_airfoil
from setuav_studio.api import StudioAPI, ToolbarContribution
from setuav_studio.plugin import PluginManager
from setuav_studio.project import ProjectDocument, open_project
from setuav_studio.solver import SolverConfig
from tests._common import TEST_PROJECT_PATH, studio_api_with_ui

PROPULSION_TYPES = {"org.setuav.core:battery", "org.setuav.core:propulsor"}


def _powertrain(unit_count: int = 1) -> Powertrain:
    """6S1P 6000 mAh LiPo pack driving 13x6.5 propeller units."""
    unit = propulsion_unit(
        {
            "motor_model": "test motor",
            "motor_kv": 900.0,
            "motor_resistance": 0.035,
            "motor_no_load_current": 1.2,
            "motor_max_current": 45.0,
            "propeller_catalog_id": "APC_13x6.5E",
            "propeller_diameter": 330.2,
            "propeller_pitch": 165.1,
            "propeller_blade_count": 2,
        },
        "test propulsor",
    )
    network = BatteryNetwork.single(
        battery_pack(
            {
                "chemistry": "LiPo",
                "cell_count": 6,
                "parallel_count": 1,
                "cell_capacity": 6000.0,
                "charge_voltage": None,
                "cell_resistance": None,
                "c_rate": None,
                "pack_mass": None,
            }
        ).rate_map()
    )
    return Powertrain(
        network=network, network_state=network.full_state(), units=(unit,) * unit_count
    )


def _throttle_for_thrust(powertrain: Powertrain, airspeed_mps: float, thrust_n: float):
    return throttle_for_thrust(
        powertrain,
        rho=1.225,
        airspeed_mps=airspeed_mps,
        thrust_n=thrust_n,
        throttle_range=feasible_throttle_range(powertrain, rho=1.225, airspeed_mps=airspeed_mps),
    )


def _aero() -> AerodynamicModel:
    cl = np.linspace(0.0, 1.25, 126)
    return AerodynamicModel(
        area_m2=0.6,
        polar_cl=cl,
        polar_cd=0.03 + 0.045 * cl**2,
        polar_elevator=-4.0 * cl,
    )


def _config(**overrides: Any) -> SolverConfig:
    parameters = FlightPerformanceSolver.default_parameters()
    parameters.update({"v_step": 1.0, "alpha_step": 1.0, **overrides})
    return SolverConfig(
        solver_id=SOLVER_ID_FLIGHT_PERFORMANCE, name="Flight Performance", parameters=parameters
    )


def _project_without_propulsion() -> ProjectDocument:
    project = open_project(TEST_PROJECT_PATH)
    project.data["components"] = [
        c for c in project.data["components"] if c.get("type") not in PROPULSION_TYPES
    ]
    return project


class LevelFlightComputationTests(unittest.TestCase):
    def test_stall_speed(self) -> None:
        self.assertAlmostEqual(stall_speed(2.0, 0.5, 1.2, 1.225), 7.305, places=3)
        with self.assertRaisesRegex(ValueError, "positive mass"):
            stall_speed(0.0, 0.5, 1.2, 1.225)

    def test_speeds_below_the_polar_are_rejected_by_name(self) -> None:
        aero = _aero()
        aero = replace(
            aero,
            polar_cl=aero.polar_cl[30:],
            polar_cd=aero.polar_cd[30:],
            polar_elevator=aero.polar_elevator[30:],
        )
        with self.assertRaisesRegex(ValueError, "Polar AoA Min"):
            level_flight_envelope(
                mass_kg=2.0,
                rho=1.225,
                aero=aero,
                velocities=np.arange(9.0, 30.0, 1.0),
                powertrain=None,
                reserve_soc=0.2,
            )

    def test_cl_max_requires_a_post_peak_drop(self) -> None:
        points = [
            SimpleNamespace(alpha=-2.0, cl=0.30, converged=True),
            SimpleNamespace(alpha=8.0, cl=1.20, converged=True),
            SimpleNamespace(alpha=16.0, cl=1.50, converged=True),
            SimpleNamespace(alpha=22.0, cl=1.42, converged=True),
        ]
        self.assertEqual(aerobuildup_cl_max(points), (1.5, 16.0, True))
        self.assertFalse(aerobuildup_cl_max(points[:3])[2])

    def test_lift_that_rises_again_past_the_stall_is_not_the_cl_max(self) -> None:
        lifts = [-0.4, -0.5, 0.2, 0.87, 0.84, 0.9]
        points = [
            SimpleNamespace(alpha=5.0 * index, cl=cl, converged=True)
            for index, cl in enumerate(lifts)
        ]
        self.assertEqual(aerobuildup_cl_max(points), (0.87, 15.0, True))

    def test_max_level_speed_interpolates_thrust_crossing(self) -> None:
        speed, bounded = max_level_speed(
            np.array([10.0, 15.0, 20.0]),
            np.array([10.0, 8.0, 4.0]),
            np.array([5.0, 7.0, 6.0]),
            np.array([True, True, False]),
        )
        self.assertTrue(bounded)
        self.assertAlmostEqual(speed, 16.667, places=3)

    def test_throttle_stays_within_motor_current(self) -> None:
        powertrain = _powertrain()
        throttle_range = feasible_throttle_range(powertrain, rho=1.225, airspeed_mps=10.0)
        assert throttle_range is not None
        low, high = throttle_range
        self.assertLess(high, 1.0)
        top = powertrain.solve(rho=1.225, airspeed_mps=10.0, throttle=high)
        self.assertTrue(top.feasible)
        self.assertLessEqual(top.units[0].motor_current_a, powertrain.units[0].motor.current_max_a)
        self.assertFalse(
            powertrain.solve(rho=1.225, airspeed_mps=10.0, throttle=min(1.0, high + 0.01)).feasible
        )

        throttle, point = _throttle_for_thrust(powertrain, 10.0, 2.0)
        assert point is not None
        self.assertTrue(low <= throttle <= high)
        self.assertAlmostEqual(point.thrust_n, 2.0, places=4)
        self.assertIsNone(_throttle_for_thrust(powertrain, 10.0, 500.0)[1])

    def test_thrust_below_the_modelled_range_is_not_a_flight_point(self) -> None:
        powertrain = _powertrain()
        throttle_range = feasible_throttle_range(powertrain, rho=1.225, airspeed_mps=10.0)
        assert throttle_range is not None
        lowest = powertrain.solve(rho=1.225, airspeed_mps=10.0, throttle=throttle_range[0])
        _, point = _throttle_for_thrust(powertrain, 10.0, 0.5 * lowest.thrust_n)
        self.assertIsNone(point)

    def test_twin_motor_needs_less_throttle_for_the_same_thrust(self) -> None:
        single, _ = _throttle_for_thrust(_powertrain(), 12.0, 6.0)
        twin, point = _throttle_for_thrust(_powertrain(unit_count=2), 12.0, 6.0)
        self.assertIsNotNone(point)
        self.assertLess(twin, single)

    def test_velocity_sweep_starts_at_the_stall_margin(self) -> None:
        sweep = velocity_sweep(v_min=5.0, v_max=12.0, v_step=1.0, minimum_speed=8.5)
        self.assertEqual(sweep[0], 8.5)
        self.assertEqual(sweep[-1], 11.5)
        with self.assertRaisesRegex(ValueError, "Velocity sweep is empty"):
            velocity_sweep(v_min=5.0, v_max=12.0, v_step=1.0, minimum_speed=13.0)
        with self.assertRaisesRegex(ValueError, "Speed step must be positive"):
            velocity_sweep(v_min=5.0, v_max=12.0, v_step=0.0, minimum_speed=8.5)
        with self.assertRaisesRegex(ValueError, "Speed step must be positive"):
            velocity_sweep(v_min=5.0, v_max=12.0, v_step=-1.0, minimum_speed=8.5)

    def test_envelope_with_powertrain(self) -> None:
        velocities = np.arange(9.0, 30.0, 1.0)
        powertrain = _powertrain()
        envelope = level_flight_envelope(
            mass_kg=2.5,
            rho=1.225,
            aero=_aero(),
            velocities=velocities,
            powertrain=powertrain,
            reserve_soc=0.2,
        )
        propulsion = envelope.propulsion
        assert propulsion is not None
        self.assertTrue(np.all(propulsion.feasible))
        self.assertTrue(np.all(envelope.rate_of_climb > 0.0))
        best = int(np.argmin(propulsion.electrical_power))
        self.assertEqual(int(np.argmax(envelope.endurance_min)), best)
        # The open-circuit energy between full charge and the 20 % reserve, less the
        # losses of the voltage sag.
        dods = np.linspace(0.0, 0.8, 801)
        (battery,) = powertrain.network.packs
        ocv = np.array([battery.ocv(float(dod)) for dod in dods])
        reversible_wh = (
            float(np.trapezoid(ocv, dods)) * battery.capacity_ah * battery.series * battery.parallel
        )
        ideal_min = reversible_wh / propulsion.electrical_power[best] * 60.0
        self.assertLess(envelope.endurance_min[best], ideal_min)
        self.assertGreater(envelope.endurance_min[best], 0.9 * ideal_min)
        self.assertAlmostEqual(
            envelope.best_lift_to_drag_speed,
            float(np.sqrt(2.0 * 2.5 * 9.80665 / (1.225 * 0.6 * np.sqrt(0.03 / 0.045)))),
            delta=0.05,
        )
        np.testing.assert_allclose(envelope.elevator_deg, -4.0 * envelope.lift_coefficient)

    def test_envelope_without_powertrain_is_aerodynamic_only(self) -> None:
        envelope = level_flight_envelope(
            mass_kg=2.0,
            rho=1.225,
            aero=_aero(),
            velocities=np.arange(9.0, 20.0, 1.0),
            powertrain=None,
            reserve_soc=0.2,
        )
        self.assertIsNone(envelope.propulsion)
        self.assertEqual(len(envelope.range_km), 0)
        self.assertGreater(envelope.min_power_speed, envelope.stall_speed)


class FlightPerformanceSolverTests(unittest.TestCase):
    def test_fixture_aircraft_envelope(self) -> None:
        result = FlightPerformanceSolver(_config(), open_project(TEST_PROJECT_PATH)).run()

        summary = {key: item.value for key, item in result.summary.items()}
        self.assertTrue(summary["feasible"])
        self.assertTrue(summary["max_speed_bounded"])
        # Open-circuit voltage of the fixture's 3S LiPo pack at full charge.
        full_ocv_v = chemistry_profile("LiPo").usable_curves(4.2).ocv_v[0]
        self.assertAlmostEqual(float(summary["battery_voltage"]), 3 * full_ocv_v, delta=0.005)
        self.assertGreater(float(summary["max_speed"]), float(summary["best_range_speed"]))
        self.assertGreater(float(summary["best_range_speed"]), float(summary["stall_speed"]))
        self.assertGreater(float(summary["max_range"]), 0.0)
        self.assertGreater(float(summary["max_endurance"]), 0.0)

        table = result.tables["level_flight"]
        self.assertAlmostEqual(
            table.data["velocity"][0], 1.15 * float(summary["stall_speed"]), places=1
        )
        self.assertIn("range", table.data)
        self.assertIn("elevator", table.data)
        self.assertEqual(
            set(result.plots),
            {"power_curves", "thrust_curves", "climb", "endurance", "range", "battery_load"},
        )
        # Without a label of its own, an axis is titled with its column and unit.
        for plot_id in ("climb", "endurance", "range"):
            self.assertIsNone(result.plots[plot_id].y_label)

    def test_wing_area_is_the_aerodynamic_reference_area(self) -> None:
        """Lift and drag coefficients are scaled by the area they were normalised with."""
        project = open_project(TEST_PROJECT_PATH)
        result = FlightPerformanceSolver(_config(), project).run()

        components = project.data["components"]
        reference_area_m2 = AeroSandboxEngine()._build_airplane(components).s_ref
        self.assertAlmostEqual(
            float(result.summary["wing_area"].value), reference_area_m2 * 100.0, places=2
        )

    def test_reserve_at_the_start_charge_is_rejected_by_name(self) -> None:
        config = _config()
        config.parameters.update(state_of_charge=20.0, reserve_soc=20.0)
        solver = FlightPerformanceSolver(config, open_project(TEST_PROJECT_PATH))
        with self.assertRaisesRegex(ValueError, "Landing Reserve.*Battery State of Charge"):
            solver.run()

    def test_aircraft_without_propulsion_gets_an_aerodynamic_result(self) -> None:
        result = FlightPerformanceSolver(_config(), _project_without_propulsion()).run()

        self.assertIn("stall_speed", result.summary)
        self.assertNotIn("max_range", result.summary)
        self.assertNotIn("range", result.tables["level_flight"].data)
        self.assertEqual(set(result.plots), {"power_curves", "thrust_curves"})

    def test_an_aircraft_without_elevator_is_warned_of(self) -> None:
        project = _project_without_propulsion()
        project.data["components"] = [
            c for c in project.data["components"] if c["id"] != "ruddervator"
        ]
        result = FlightPerformanceSolver(_config(), project).run()

        self.assertEqual(len(result.warnings), 1)
        self.assertIn("no elevator", result.warnings[0])
        self.assertNotIn("elevator", result.tables["level_flight"].data)

    def test_an_aircraft_no_elevator_angle_balances_is_warned_of(self) -> None:
        """The fixture's CG lies behind its neutral point; a heavy nose brings it ahead."""
        project = _project_without_propulsion()
        tail_heavy = FlightPerformanceSolver(_config(), project).run()
        self.assertEqual(len(tail_heavy.warnings), 1)
        self.assertIn(f"±{MAX_ELEVATOR_DEG:g}°", tail_heavy.warnings[0])

        fuselage = next(c for c in project.data["components"] if c["name"] == "Fuselage")
        fuselage["local_cg_mm"] = {"x": 225.0, "y": 0.0, "z": 0.0}
        balanced = FlightPerformanceSolver(_config(), project).run()
        self.assertEqual(balanced.warnings, [])
        elevator = balanced.tables["level_flight"].data["elevator"]
        self.assertLess(max(map(abs, elevator)), MAX_ELEVATOR_DEG)
        # Slower flight takes more nose-up elevator in a stable aircraft.
        self.assertLess(elevator[0], elevator[-1])

    def test_a_flying_wing_far_from_balance_still_gets_a_stall_speed(self) -> None:
        """The lift of a wing with its elevon far up never drops: the aircraft stalls before."""
        components = [
            {
                "id": "wing-1",
                "type": "org.setuav.core:lifting-surface",
                "mirror": "XZ",
                "mass": 1500.0,
                "local_cg_mm": {"x": 30.0, "y": 0.0, "z": 0.0},
                "parameters": {
                    "geometry": {
                        "profiles": [
                            {
                                "position": {"x": 0, "y": y, "z": 0},
                                "chord": 230,
                                "airfoil": load_database_airfoil("mh45"),
                            }
                            for y in (0, 625)
                        ],
                    }
                },
            },
            {
                "id": "elevon-1",
                "type": "org.setuav.core:control-surface",
                "attach_to": "wing-1",
                "parameters": {
                    "geometry": {
                        "type": "elevon",
                        "sizing_mode": "ratio",
                        "eta_start": 0.4,
                        "eta_end": 0.95,
                        "chord_fraction": 0.3,
                        "symmetry_mode": "auto",
                    }
                },
            },
        ]
        model = aerobuildup_model(
            components,
            velocity=15.0,
            altitude=0.0,
            alpha_min=-8.0,
            alpha_max=20.0,
            alpha_step=2.0,
        )
        self.assertIsNone(model.trim_obstacle)
        self.assertLess(model.polar_elevator[-1], -10.0)
        self.assertGreater(model.polar_cl[-1], 0.4)
        self.assertLess(model.polar_cl[-1], 1.0)

    def test_polar_must_reach_stall(self) -> None:
        solver = FlightPerformanceSolver(_config(alpha_max=4.0), _project_without_propulsion())
        with self.assertRaisesRegex(AeroAnalysisError, "does not reach stall"):
            solver.run()

    def test_reversed_polar_alpha_bounds_are_rejected(self) -> None:
        solver = FlightPerformanceSolver(
            _config(alpha_min=10.0, alpha_max=5.0), _project_without_propulsion()
        )
        with self.assertRaisesRegex(ValueError, "Polar AoA maximum.*must exceed"):
            solver.run()

    def test_aircraft_mass_is_required(self) -> None:
        project = _project_without_propulsion()
        with (
            patch.object(
                ProjectDocument,
                "mass_properties",
                new_callable=PropertyMock,
                return_value=SimpleNamespace(mass_kg=0.0),
            ),
            self.assertRaisesRegex(ValueError, "needs the aircraft mass"),
        ):
            FlightPerformanceSolver(_config(), project).run()


class FlightPerformancePluginTests(unittest.TestCase):
    def test_plugin_registers_solver_and_adds_default_configuration(self) -> None:
        api = StudioAPI()
        from plugins.aerodynamics import AerodynamicsPlugin
        from plugins.electrical_propulsion import ElectricalPropulsionPlugin
        from plugins.geometry import AirframeDesignPlugin

        manager = PluginManager(api)
        for required in (AirframeDesignPlugin, AerodynamicsPlugin, ElectricalPropulsionPlugin):
            manager.activate(required())
        plugin = FlightPerformancePlugin()
        manager.activate(plugin)
        self.assertIs(api.get_solver_class(SOLVER_ID_FLIGHT_PERFORMANCE), FlightPerformanceSolver)

        project = open_project(TEST_PROJECT_PATH)
        api._host.set_project(project)
        plugin._add_analysis()
        configs = [
            c
            for c in project.solver_configs.values()
            if c.solver_id == SOLVER_ID_FLIGHT_PERFORMANCE
        ]
        self.assertEqual(len(configs), 1)
        self.assertEqual(configs[0].parameters, FlightPerformanceSolver.default_parameters())

        manager.deactivate(plugin.id)
        self.assertIsNone(api.get_solver_class(SOLVER_ID_FLIGHT_PERFORMANCE))

    def test_analysis_needs_a_lifting_surface(self) -> None:
        api = studio_api_with_ui()
        buttons: list[ToolbarContribution] = []
        api.ui._host.bind_toolbar_handlers(buttons.append)
        plugin = FlightPerformancePlugin()
        plugin.activate(api)
        (button,) = buttons
        assert button.enabled_when is not None

        api._host.set_project(ProjectDocument(Path("empty.suav"), {"components": []}))
        self.assertFalse(button.enabled_when())
        self.assertEqual(
            FlightPerformanceSolver.unmet_requirement(api.project),  # type: ignore[arg-type]
            "Add a lifting surface to the design first.",
        )
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        self.assertTrue(button.enabled_when())


if __name__ == "__main__":
    unittest.main()
