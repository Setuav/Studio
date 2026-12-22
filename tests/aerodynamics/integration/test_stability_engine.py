"""Unit tests for linear stability and the elevator angle that balances the aircraft."""

from __future__ import annotations

import unittest

import numpy as np

from plugins.aerodynamics.engine.aerosandbox_analysis import MAX_ELEVATOR_DEG
from plugins.aerodynamics.engine.aerosandbox_engine import AeroSandboxEngine
from plugins.aerodynamics.engine.base import (
    AnalysisMethod,
    FlightCondition,
)
from plugins.aerodynamics.engine.stability_models import StabilityDerivatives


class TestStabilityModels(unittest.TestCase):
    """Test Stability models serialization and calculation logic."""

    def test_stability_derivatives_serialization(self) -> None:
        sd = StabilityDerivatives(
            c_L_alpha_rad=4.8,
            c_L_alpha_deg=0.0838,
            c_m_alpha_rad=-1.2,
            c_m_alpha_deg=-0.0209,
            c_m_q=-12.5,
            c_n_beta_rad=0.08,
            c_l_beta_rad=-0.015,
            c_l_p=-0.45,
            c_n_r=-0.09,
            x_cg=0.05,
            x_np=0.09,
            static_margin=25.0,
            is_pitch_stable=True,
            is_pitch_damped=True,
            is_roll_stable=True,
            is_roll_damped=True,
            is_yaw_stable=True,
            is_yaw_damped=True,
        )
        d = sd.to_dict()
        self.assertAlmostEqual(d["static_margin"], 25.0)
        self.assertTrue(d["is_pitch_stable"])

        restored = StabilityDerivatives.from_dict(d)
        self.assertAlmostEqual(restored.c_m_alpha_rad, -1.2)
        self.assertAlmostEqual(restored.static_margin, 25.0)


class TestStabilityAnalysisEngine(unittest.TestCase):
    """Test the stability derivatives and the elevator trim of one aircraft."""

    def setUp(self) -> None:
        self.engine = AeroSandboxEngine()
        self.components = [
            {
                "id": "wing-1",
                "name": "Main Wing",
                "type": "org.setuav.core:lifting-surface",
                "mirror": "XZ",
                "parameters": {
                    "geometry": {
                        "profiles": [
                            {
                                "position": {"x": 0, "y": 0, "z": 0},
                                "chord": 200,
                                "twist": 0,
                                "airfoil": "2412",
                            },
                            {
                                "position": {"x": 30, "y": 500, "z": 0},
                                "chord": 140,
                                "twist": 0,
                                "airfoil": "2412",
                            },
                        ],
                    }
                },
            },
            {
                "id": "htail-1",
                "name": "Horizontal Tail",
                "type": "org.setuav.core:lifting-surface",
                "mirror": "XZ",
                "parameters": {
                    "geometry": {
                        "profiles": [
                            {
                                "position": {"x": 500, "y": 0, "z": 50},
                                "chord": 100,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                            {
                                "position": {"x": 520, "y": 180, "z": 50},
                                "chord": 80,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                        ],
                    },
                },
            },
            {
                "id": "vfin-1",
                "name": "Vertical Fin",
                "type": "org.setuav.core:lifting-surface",
                "parameters": {
                    "geometry": {
                        "profiles": [
                            {
                                "position": {"x": 480, "y": 0, "z": 0},
                                "chord": 120,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                            {
                                "position": {"x": 510, "y": 0, "z": 150},
                                "chord": 80,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                        ],
                    },
                },
            },
            {
                "id": "aileron-1",
                "name": "Aileron",
                "type": "org.setuav.core:control-surface",
                "attach_to": "wing-1",
                "parameters": {
                    "geometry": {
                        "type": "aileron",
                        "sizing_mode": "ratio",
                        "eta_start": 0.6,
                        "eta_end": 1.0,
                        "chord_fraction": 0.25,
                    }
                },
            },
            {
                "id": "elevator-1",
                "name": "Elevator",
                "type": "org.setuav.core:control-surface",
                "attach_to": "htail-1",
                "parameters": {
                    "geometry": {
                        "type": "elevator",
                        "sizing_mode": "ratio",
                        "eta_start": 0.0,
                        "eta_end": 1.0,
                        "chord_fraction": 0.35,
                    }
                },
            },
            {
                "id": "rudder-1",
                "name": "Rudder",
                "type": "org.setuav.core:control-surface",
                "attach_to": "vfin-1",
                "parameters": {
                    "geometry": {
                        "type": "rudder",
                        "sizing_mode": "ratio",
                        "eta_start": 0.0,
                        "eta_end": 1.0,
                        "chord_fraction": 0.35,
                    }
                },
            },
        ]
        # Give the stability fixture an explicit forward CG so the native
        # static-margin sign is tested independently of geometry-only mass
        # derivation.
        self.components[0]["mass"] = 100000.0
        self.components[1]["mass"] = 100.0
        self.components[2]["mass"] = 100.0
        for component in self.components:
            component["local_cg_mm"] = {"x": 0.0, "y": 0.0, "z": 0.0}

    def test_stability_derivatives_computation(self) -> None:
        """Verify longitudinal and lateral-directional stability derivatives."""
        cond = FlightCondition(velocity=20.0, alpha=2.0, beta=0.0)
        res = self.engine.analyze(self.components, cond, method=AnalysisMethod.AERO_BUILDUP)

        self.assertIsNotNone(res.stability_derivatives)
        sd = res.stability_derivatives
        self.assertIsInstance(sd, StabilityDerivatives)
        assert sd is not None

        # 1. Longitudinal derivatives
        self.assertGreater(sd.c_L_alpha_rad, 3.0)  # Realistic lift slope CLa ~ 4-5 /rad
        self.assertLess(sd.c_m_alpha_rad, 0.0)  # Pitch stable (Cma < 0)
        self.assertLess(sd.c_m_q, 0.0)  # Pitch damped (Cmq < 0)
        self.assertTrue(sd.is_pitch_stable)
        self.assertTrue(sd.is_pitch_damped)

        # 2. Static Margin and Neutral point
        self.assertGreater(sd.x_np, sd.x_cg)  # Neutral point aft of CG
        self.assertGreater(sd.static_margin, 5.0)  # Positive static margin > 5%

        # 3. Lateral-Directional derivatives
        self.assertGreater(sd.c_n_beta_rad, 0.0)  # Directionally stable with vertical fin (Cnb > 0)
        self.assertLess(sd.c_l_p, 0.0)  # Roll damped (Clp < 0)
        self.assertLess(sd.c_n_r, 0.0)  # Yaw damped (Cnr < 0)
        self.assertTrue(sd.is_yaw_stable)
        self.assertTrue(sd.is_roll_damped)
        self.assertTrue(sd.is_yaw_damped)

    def test_the_wing_takes_lift_from_the_tail_whatever_the_method(self) -> None:
        """AeroBuildup alone leaves the wing's downwash out and gives too much margin."""
        condition = FlightCondition(velocity=20.0, alpha=2.0, sweep_steps=1)
        margins = []
        for method in (AnalysisMethod.AERO_BUILDUP, AnalysisMethod.VLM):
            stability = self.engine.analyze(
                self.components, condition, method=method
            ).stability_derivatives
            assert stability is not None
            margins.append(stability.static_margin)
        self.assertAlmostEqual(margins[0], margins[1], places=9)

        reference = self.engine.analyze(
            self.components,
            FlightCondition(velocity=20.0, sweep_min=0.0, sweep_max=4.0, sweep_steps=2),
            method=AnalysisMethod.AERO_BUILDUP,
            include_stability=False,
        )
        low, high = reference.polar_points
        without_downwash = -(high.cm - low.cm) / (high.cl - low.cl) * 100.0
        self.assertLess(margins[0], without_downwash - 2.0)

    def test_the_trim_angle_leaves_no_pitching_moment(self) -> None:
        (elevator,) = self._elevator([0.5])
        self.assertLess(abs(elevator), MAX_ELEVATOR_DEG)
        lifts, moments = [], []
        for alpha in (0.0, 10.0):
            stability_run = self.engine.analyze(
                self.components,
                FlightCondition(
                    velocity=20.0,
                    alpha=alpha,
                    sweep_steps=1,
                    control_deflections={"elevator": float(elevator)},
                ),
                method=AnalysisMethod.VLM,
                include_stability=False,
            )
            lifts.append(stability_run.polar_points[0].cl)
            moments.append(stability_run.polar_points[0].cm)
        self.assertLess(lifts[0], 0.5)
        self.assertGreater(lifts[1], 0.5)
        # A degree of this elevator is worth about 0.03.
        self.assertAlmostEqual(float(np.interp(0.5, lifts, moments)), 0.0, delta=0.01)

    def test_an_elevator_too_weak_stays_at_its_limit(self) -> None:
        """The mass far ahead of the wing asks for more than the tail can give."""
        self.components[0]["local_cg_mm"] = {"x": -400.0, "y": 0.0, "z": 0.0}
        self.assertEqual(self._elevator([0.9]).tolist(), [-MAX_ELEVATOR_DEG])

    def test_what_keeps_the_elevator_from_balancing_is_named(self) -> None:
        self.assertIsNone(self.engine.trim_obstacle(self.components))
        without_elevator = [c for c in self.components if c["id"] != "elevator-1"]
        self.assertIn("no elevator", self.engine.trim_obstacle(without_elevator) or "")
        for component in self.components:
            component["mass"] = 0.0
        self.assertIn("no mass", self.engine.trim_obstacle(self.components) or "")

    def _elevator(self, cl: list[float]) -> np.ndarray:
        return self.engine.elevator_to_trim(
            self.components, np.array(cl), velocity=20.0, altitude=0.0
        )


if __name__ == "__main__":
    unittest.main()
