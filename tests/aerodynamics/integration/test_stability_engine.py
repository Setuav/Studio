"""Unit tests for linear stability, control effectiveness, and elevator trim engine."""

from __future__ import annotations

import math
import unittest
from unittest.mock import patch

from plugins.aerodynamics.engine.aerosandbox_engine import AeroSandboxEngine
from plugins.aerodynamics.engine.base import (
    AnalysisMethod,
    FlightCondition,
)
from plugins.aerodynamics.engine.stability_engine import (
    StabilityAnalysisEngine,
)
from plugins.aerodynamics.engine.stability_models import (
    ControlEffectiveness,
    ElevatorTrim,
    StabilityDerivatives,
)


class TestStabilityModels(unittest.TestCase):
    """Test Stability models serialization and calculation logic."""

    def test_control_effectiveness_serialization(self) -> None:
        ctrl = ControlEffectiveness(
            control_tag="elevator",
            c_m_delta=-0.015,
            c_L_delta=0.008,
            c_D_delta=0.001,
        )
        d = ctrl.to_dict()
        self.assertEqual(d["control_tag"], "elevator")
        self.assertAlmostEqual(d["c_m_delta"], -0.015)

        restored = ControlEffectiveness.from_dict(d)
        self.assertEqual(restored.control_tag, "elevator")
        self.assertAlmostEqual(restored.c_m_delta, -0.015)

    def test_elevator_trim_serialization(self) -> None:
        trim = ElevatorTrim(
            alpha_ref=2.0,
            cm_0=0.05,
            cm_alpha=-0.02,
            cm_delta_e=-0.015,
            delta_e_trim=0.667,
            alpha_trim_neutral=2.5,
            cl_trim=0.45,
        )
        d = trim.to_dict()
        self.assertAlmostEqual(d["delta_e_trim"], 0.667)

        restored = ElevatorTrim.from_dict(d)
        self.assertAlmostEqual(restored.alpha_ref, 2.0)
        self.assertAlmostEqual(restored.delta_e_trim, 0.667)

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
            controls={
                "elevator": ControlEffectiveness(control_tag="elevator", c_m_delta=-0.015),
            },
            elevator_trim=ElevatorTrim(alpha_ref=2.0, delta_e_trim=0.5),
            trim_valid=True,
        )
        d = sd.to_dict()
        self.assertAlmostEqual(d["static_margin"], 25.0)
        self.assertTrue(d["is_pitch_stable"])
        self.assertIn("elevator", d["controls"])

        restored = StabilityDerivatives.from_dict(d)
        self.assertAlmostEqual(restored.c_m_alpha_rad, -1.2)
        self.assertAlmostEqual(restored.static_margin, 25.0)
        self.assertIsNotNone(restored.elevator_trim)
        self.assertTrue(restored.trim_valid)

    def test_invalid_trim_diagnostics_serialization(self) -> None:
        sd = StabilityDerivatives(
            trim_valid=False,
            trim_invalid_reasons=(
                "CG is unavailable from the mass-balance model",
                "elevator control authority is unavailable",
            ),
        )
        restored = StabilityDerivatives.from_dict(sd.to_dict())
        self.assertFalse(restored.trim_valid)
        self.assertIsNone(restored.elevator_trim)
        self.assertEqual(restored.trim_invalid_reasons, sd.trim_invalid_reasons)

    def test_trim_validation_rejects_bad_inputs_and_insufficient_authority(self) -> None:
        trim, reasons = StabilityAnalysisEngine._validated_elevator_trim(
            cg_source="aerodynamic_reference",
            cg_xyz=(math.nan, 0.0, 0.0),
            alpha_ref=2.0,
            cl_ref=0.4,
            cm_ref=0.05,
            cm_alpha_per_deg=0.0,
            elevator=ControlEffectiveness(control_tag="elevator", c_m_delta=0.0),
        )
        self.assertIsNone(trim)
        self.assertIn("CG is unavailable from the mass-balance model", reasons)
        self.assertTrue(any("non-finite" in reason for reason in reasons))
        self.assertTrue(any("Cm_alpha" in reason for reason in reasons))
        self.assertTrue(any("Cm_delta_e" in reason for reason in reasons))

    def test_trim_validation_rejects_unreachable_deflection(self) -> None:
        trim, reasons = StabilityAnalysisEngine._validated_elevator_trim(
            cg_source="mass_balance",
            cg_xyz=(0.1, 0.0, 0.0),
            alpha_ref=2.0,
            cl_ref=0.4,
            cm_ref=0.2,
            cm_alpha_per_deg=-0.02,
            elevator=ControlEffectiveness(
                control_tag="elevator",
                c_m_delta=-0.002,
                c_L_delta=0.01,
            ),
        )
        self.assertIsNone(trim)
        self.assertEqual(reasons, ("required elevator deflection exceeds ±45°",))

    def test_trim_accounts_for_baseline_elevator_deflection(self) -> None:
        # Exact linear model:
        #   Cm(alpha, delta_e) = 0.05 - 0.02 * alpha - 0.01 * delta_e
        #   CL(alpha, delta_e) = 0.20 + 0.08 * alpha + 0.01 * delta_e
        # At alpha_ref = 4.0 deg, base_delta_e = 2.0 deg:
        #   Cm_ref = 0.05 - 0.08 - 0.02 = -0.05
        #   CL_ref = 0.20 + 0.32 + 0.02 = 0.54
        # Expected:
        #   cm_0 = 0.05, delta_e_trim = -3.0 deg, alpha_trim_neutral = 2.5 deg, cl_trim = 0.49
        trim, reasons = StabilityAnalysisEngine._validated_elevator_trim(
            cg_source="mass_balance",
            cg_xyz=(0.1, 0.0, 0.0),
            alpha_ref=4.0,
            cl_ref=0.54,
            cm_ref=-0.05,
            cm_alpha_per_deg=-0.02,
            elevator=ControlEffectiveness(
                control_tag="elevator",
                c_m_delta=-0.01,
                c_L_delta=0.01,
            ),
            base_delta_e=2.0,
        )
        self.assertEqual(reasons, ())
        self.assertIsNotNone(trim)
        assert trim is not None
        self.assertAlmostEqual(trim.cm_0, 0.05, places=9)
        self.assertAlmostEqual(trim.delta_e_trim, -3.0, places=9)
        self.assertAlmostEqual(trim.alpha_trim_neutral, 2.5, places=9)
        self.assertAlmostEqual(trim.cl_trim, 0.49, places=9)


class TestStabilityAnalysisEngine(unittest.TestCase):
    """Test full 6-DoF stability and trim analysis engine."""

    def setUp(self) -> None:
        self.engine = AeroSandboxEngine()
        self.components = [
            {
                "id": "wing-1",
                "name": "Main Wing",
                "type": "org.setuav.core:lifting-surface",
                "parameters": {
                    "geometry": {
                        "mirror": True,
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
                "parameters": {
                    "geometry": {
                        "mirror": True,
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
                        "mirror": False,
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

        # 4. Control effectiveness
        self.assertIn("elevator", sd.controls)
        elev_eff = sd.controls["elevator"]
        self.assertLess(
            elev_eff.c_m_delta, 0.0
        )  # Downward deflection produces negative pitch moment

        # 5. Elevator trim
        self.assertIsNotNone(sd.elevator_trim)
        assert sd.elevator_trim is not None
        self.assertTrue(sd.trim_valid)
        self.assertEqual(sd.trim_invalid_reasons, ())
        self.assertTrue(math.isfinite(sd.elevator_trim.delta_e_trim))
        self.assertTrue(math.isfinite(sd.elevator_trim.alpha_trim_neutral))

    def test_trim_is_suppressed_without_mass_balance_cg(self) -> None:
        cond = FlightCondition(velocity=20.0, alpha=2.0, beta=0.0)
        with patch.object(
            self.engine,
            "_resolve_mass_cg",
            return_value=(None, "aerodynamic_reference"),
        ):
            result = self.engine.analyze(
                self.components,
                cond,
                method=AnalysisMethod.AERO_BUILDUP,
            )

        sd = result.stability_derivatives
        self.assertIsNotNone(sd)
        assert sd is not None
        self.assertIsNone(sd.elevator_trim)
        self.assertFalse(sd.trim_valid)
        self.assertIn("CG is unavailable from the mass-balance model", sd.trim_invalid_reasons)


if __name__ == "__main__":
    unittest.main()
