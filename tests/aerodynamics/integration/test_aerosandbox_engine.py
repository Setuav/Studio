"""Unit tests for AeroSandbox aerodynamic engine implementation."""

from __future__ import annotations

import json
import math
import unittest
from copy import deepcopy
from itertools import pairwise
from typing import Any
from unittest.mock import patch

import numpy as np

from plugins.aerodynamics.engine.aerosandbox_engine import (
    AeroSandboxEngine,
)
from plugins.aerodynamics.engine.base import (
    AeroAnalysisError,
    AeroResult,
    AnalysisMethod,
    AnalysisType,
    FlightCondition,
    surface_key,
)
from plugins.aerodynamics.engine.stability_engine import (
    StabilityAnalysisEngine,
)
from tests._common import TEST_PROJECT_DIR


def _sample_components() -> list[dict]:
    return [
        {
            "id": "fuselage_1",
            "name": "Main Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 80.0},
                                },
                                {
                                    "position": {"x": 800.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 40.0},
                                },
                            ]
                        }
                    ]
                }
            },
        },
        {
            "id": "wing_1",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "transform": {
                "position": {"x": 200.0, "y": 0.0, "z": 50.0},
            },
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "rotation": {"x": 2.0},
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 50.0, "y": 750.0, "z": 20.0},
                            "chord": 120.0,
                            "rotation": {"x": 0.0},
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        },
    ]


def _mirrored_deflections(wing: Any) -> tuple[float, float]:
    """Right and left deflections a mirrored AeroSandbox wing applies to its control.

    AeroSandbox deflects the left half like the right one for a symmetric control
    surface and opposite to it otherwise.
    """
    xsec = next(xsec for xsec in wing.xsecs if xsec.control_surfaces)
    right = sum(float(surface.deflection) for surface in xsec.control_surfaces)
    left = sum(
        float(surface.deflection) * (1.0 if surface.symmetric else -1.0)
        for surface in xsec.control_surfaces
    )
    return right, left


class AeroSandboxEngineTests(unittest.TestCase):
    def test_engine_metadata(self) -> None:
        engine = AeroSandboxEngine()
        self.assertEqual(engine.name, "AeroSandbox")
        caps = engine.capabilities()
        self.assertIn(AnalysisMethod.VLM, caps.methods)
        self.assertIn(AnalysisMethod.AERO_BUILDUP, caps.methods)
        self.assertIn(AnalysisType.SINGLE_POINT, caps.analysis_types)
        self.assertIn(AnalysisType.ALPHA_SWEEP, caps.analysis_types)
        self.assertIn(AnalysisType.CONTROL_CHANNEL, caps.analysis_types)
        self.assertTrue(caps.supports_fuselage)

    def test_all_operating_point_failures_raise_analysis_error(self) -> None:
        engine = AeroSandboxEngine()
        condition = FlightCondition(alpha=2.0, sweep_steps=1)

        with (
            patch(
                "plugins.aerodynamics.engine.aerosandbox_engine.asb.AeroBuildup.run",
                side_effect=RuntimeError("solver exploded"),
            ),
            self.assertRaisesRegex(
                AeroAnalysisError,
                "failed at all 1 operating point.*solver exploded",
            ),
        ):
            engine.analyze(
                _sample_components(),
                condition,
                method=AnalysisMethod.AERO_BUILDUP,
            )

    def test_stability_failure_is_explicit_on_usable_result(self) -> None:
        engine = AeroSandboxEngine()
        condition = FlightCondition(alpha=2.0, sweep_steps=1)

        with patch.object(
            StabilityAnalysisEngine,
            "compute_stability",
            side_effect=RuntimeError("stability exploded"),
        ):
            result = engine.analyze(
                _sample_components(),
                condition,
                method=AnalysisMethod.AERO_BUILDUP,
            )

        self.assertEqual([p.converged for p in result.polar_points], [True])
        self.assertIsNone(result.stability_derivatives)
        self.assertEqual(result.raw["stability_status"], "failed")
        self.assertEqual(result.raw["stability_error"], "stability exploded")

    def test_stability_uses_the_analysis_panel_settings(self) -> None:
        captured: dict[str, Any] = {}

        def capture(*_args: Any, **kwargs: Any) -> None:
            captured.update(kwargs)
            raise RuntimeError("captured")

        settings = {
            "spanwise_resolution": 7,
            "chordwise_resolution": 3,
            "spanwise_spacing": "uniform",
            "chordwise_spacing": "cosine",
            "include_wave_drag": True,
        }
        with patch.object(StabilityAnalysisEngine, "compute_stability", side_effect=capture):
            result = AeroSandboxEngine().analyze(
                _sample_components(),
                FlightCondition(alpha=2.0, sweep_steps=1),
                method=AnalysisMethod.VLM,
                settings=settings,
            )
        self.assertEqual(result.raw["stability_error"], "captured")
        for solver in (captured["pitch"]._solvers[0], captured["lateral"]):
            self.assertEqual(solver.spanwise_resolution, 7)
            self.assertEqual(solver.chordwise_resolution, 3)

    def test_geometry_conversion_to_airplane(self) -> None:
        engine = AeroSandboxEngine()
        components = _sample_components()
        airplane = engine._build_airplane(components)

        self.assertEqual(len(airplane.wings), 1)
        self.assertEqual(len(airplane.fuselages), 1)

        wing = airplane.wings[0]
        self.assertEqual(wing.name, "Main Wing")
        self.assertTrue(wing.symmetric)
        self.assertEqual(len(wing.xsecs), 2)

        # Check root cross section conversion (mm -> m)
        root = wing.xsecs[0]
        self.assertAlmostEqual(root.xyz_le[0], 0.2, places=3)  # 200 mm base_x
        self.assertAlmostEqual(root.xyz_le[1], 0.0, places=3)
        self.assertAlmostEqual(root.xyz_le[2], 0.05, places=3)  # 50 mm base_z
        self.assertAlmostEqual(root.chord, 0.2, places=3)  # 200 mm chord
        # rotation.x is the source geometry's dihedral axis, not aerodynamic
        # twist.  AeroSandbox WingXSec currently receives explicit twist only.
        self.assertEqual(root.twist, 0.0)

        tip = wing.xsecs[1]
        self.assertAlmostEqual(tip.xyz_le[0], 0.25, places=3)  # 200 + 50 mm
        self.assertAlmostEqual(tip.xyz_le[1], 0.75, places=3)  # 750 mm
        self.assertAlmostEqual(tip.chord, 0.12, places=3)  # 120 mm chord

        self.assertGreater(airplane.b_ref, 1.4)  # symmetric 750mm half-span -> ~1.5m total
        self.assertGreater(airplane.s_ref, 0.2)

    def test_analyze_aerobuildup_sweep_with_6dof_and_forces(self) -> None:
        engine = AeroSandboxEngine()
        components = _sample_components()
        cond = FlightCondition(
            velocity=20.0,
            altitude=500.0,
            sweep_min=-4.0,
            sweep_max=8.0,
            sweep_steps=7,
        )

        result = engine.analyze(components, cond, method=AnalysisMethod.AERO_BUILDUP)
        self.assertEqual(result.method, AnalysisMethod.AERO_BUILDUP)
        self.assertEqual(len(result.polar_points), 7)
        self.assertGreater(result.cl_max, 0.0)
        self.assertGreater(result.cd_min, 0.0)
        self.assertGreater(result.ld_max, 0.0)
        self.assertGreater(result.reference.s_ref, 0.0)
        self.assertGreater(result.reference.b_ref, 0.0)
        self.assertGreater(result.reynolds, 10000.0)
        self.assertGreater(result.dynamic_pressure, 0.0)

        # Verify 6-DoF coefficients, forces and moments on points
        for pt in result.polar_points:
            self.assertIsNotNone(pt.forces_moments)
            self.assertIsNotNone(pt.state)
            assert pt.forces_moments is not None
            assert pt.state is not None
            self.assertEqual(pt.state.velocity, 20.0)
            self.assertEqual(pt.state.altitude, 500.0)
            # Body coefficients
            self.assertIsInstance(pt.cx, float)
            self.assertIsInstance(pt.cy, float)
            self.assertIsInstance(pt.cz, float)
            self.assertIsInstance(pt.cl_roll, float)
            self.assertIsInstance(pt.cm, float)
            self.assertIsInstance(pt.cn, float)
            # Dimensional forces (Newtons)
            self.assertGreater(pt.drag, 0.0)
            self.assertIsInstance(pt.lift, float)
            self.assertIsInstance(pt.forces_moments.fx_b, float)
            self.assertIsInstance(pt.forces_moments.fz_b, float)

        # Verify Sweep result
        self.assertIsNotNone(result.sweep_result)
        assert result.sweep_result is not None
        self.assertEqual(len(result.sweep_result.points), 7)
        self.assertEqual([v.name for v in result.sweep_result.variables], ["alpha"])

        # Verify serialization
        d = result.to_dict()
        restored = AeroResult.from_dict(d)
        self.assertEqual(len(restored.polar_points), 7)
        self.assertAlmostEqual(restored.polar_points[0].cl, result.polar_points[0].cl, places=5)
        self.assertAlmostEqual(restored.polar_points[0].cx, result.polar_points[0].cx, places=5)
        restored_forces = restored.polar_points[0].forces_moments
        original_forces = result.polar_points[0].forces_moments
        assert restored_forces is not None
        assert original_forces is not None
        self.assertEqual(restored_forces, original_forces)

    def test_analyze_vlm_single_point_with_6dof(self) -> None:
        engine = AeroSandboxEngine()
        components = _sample_components()
        cond = FlightCondition(
            velocity=25.0,
            altitude=0.0,
            alpha=4.0,
            beta=1.0,
            sweep_steps=1,
        )

        result = engine.analyze(components, cond, method=AnalysisMethod.VLM)
        self.assertEqual(result.method, AnalysisMethod.VLM)
        self.assertEqual(len(result.polar_points), 1)
        pt = result.polar_points[0]
        self.assertEqual(pt.alpha, 4.0)
        self.assertEqual(pt.beta, 1.0)
        self.assertGreater(pt.cl, 0.0)
        self.assertGreater(pt.cd, 0.0)
        self.assertIsNotNone(pt.forces_moments)
        assert pt.forces_moments is not None
        self.assertNotEqual(pt.forces_moments.lift, 0.0)
        self.assertNotEqual(pt.cz, 0.0)

    def test_fixed_wing_fixture_matches_regression_snapshot(self) -> None:
        """Detect aerodynamic regressions against the pinned fixed-wing baseline."""
        fixture_dir = TEST_PROJECT_DIR
        proj_data = json.loads((fixture_dir / "project.json").read_text(encoding="utf-8"))
        golden = json.loads(
            (fixture_dir / "aerodynamics-reference.json").read_text(encoding="utf-8")
        )

        components = proj_data.get("components", [])
        engine = AeroSandboxEngine()
        condition = FlightCondition.from_dict(golden["condition"])
        settings = golden["settings"]
        tolerances = golden["tolerances"]

        coefficient_rel = float(tolerances["coefficient_relative"])
        coefficient_abs = float(tolerances["coefficient_absolute"])
        near_zero_abs = float(tolerances["near_zero_absolute"])
        reference_abs = float(tolerances["reference_absolute"])

        methods = (
            AnalysisMethod.AERO_BUILDUP,
            AnalysisMethod.VLM,
        )
        coefficient_fields = ("cl", "cd", "cm", "cy", "cl_roll", "cn")
        summary_fields = (
            "cl_max",
            "cl_max_alpha",
            "cd_min",
            "ld_max",
            "ld_max_alpha",
            "reynolds",
            "mach",
            "dynamic_pressure",
        )

        for method in methods:
            with self.subTest(solver=method.value):
                expected = golden["solvers"][method.value]
                result = engine.analyze(
                    components,
                    condition,
                    method=method,
                    settings=settings,
                )

                self.assertEqual(result.method, method)
                self.assertEqual(len(result.polar_points), len(expected["points"]))
                self.assertTrue(all(point.converged for point in result.polar_points))

                for field, expected_value in expected["reference"].items():
                    self.assertAlmostEqual(
                        float(getattr(result.reference, field)),
                        float(expected_value),
                        delta=reference_abs,
                        msg=f"{method.value} reference {field} changed",
                    )

                for field in summary_fields:
                    actual_value = float(getattr(result, field))
                    expected_value = float(expected["summary"][field])
                    self.assertTrue(
                        math.isclose(
                            actual_value,
                            expected_value,
                            rel_tol=coefficient_rel,
                            abs_tol=coefficient_abs,
                        ),
                        msg=(
                            f"{method.value} summary {field} changed: "
                            f"expected {expected_value:.12g}, got {actual_value:.12g}"
                        ),
                    )

                for point, expected_point in zip(
                    result.polar_points, expected["points"], strict=True
                ):
                    self.assertAlmostEqual(
                        point.alpha,
                        float(expected_point["alpha"]),
                        places=10,
                    )
                    for field in coefficient_fields:
                        actual_value = float(getattr(point, field))
                        expected_value = float(expected_point[field])
                        absolute_tolerance = (
                            near_zero_abs
                            if abs(expected_value) < near_zero_abs
                            else coefficient_abs
                        )
                        self.assertTrue(
                            math.isclose(
                                actual_value,
                                expected_value,
                                rel_tol=coefficient_rel,
                                abs_tol=absolute_tolerance,
                            ),
                            msg=(
                                f"{method.value} {field} at alpha={point.alpha:g} changed: "
                                f"expected {expected_value:.12g}, got {actual_value:.12g}"
                            ),
                        )

    def test_fixed_wing_fixture_matches_independent_native_model(self) -> None:
        """Compare Setuav results with a direct AeroSandbox model of the aircraft."""
        import aerosandbox as asb
        import aerosandbox.numpy as asb_np

        from tests._aerosandbox_reference import build_fixed_wing_reference

        fixture_dir = TEST_PROJECT_DIR
        project = json.loads((fixture_dir / "project.json").read_text(encoding="utf-8"))
        components = project["components"]
        main_wing = next(component for component in components if component["id"] == "main-wing")
        clark_y_coordinates = main_wing["parameters"]["geometry"]["profiles"][0]["airfoil"][
            "points"
        ]

        native_airplane = build_fixed_wing_reference(clark_y_coordinates)
        condition = FlightCondition(
            velocity=25.0,
            altitude=1000.0,
            alpha=4.0,
            beta=0.0,
            sweep_min=-2.0,
            sweep_max=10.0,
            sweep_steps=3,
        )
        settings = {
            "spanwise_resolution": 12,
            "chordwise_resolution": 8,
            "spanwise_spacing": "cosine",
            "chordwise_spacing": "cosine",
            "include_wave_drag": True,
        }
        atmosphere = asb.Atmosphere(altitude=condition.altitude)
        coefficient_map = {
            "cl": "CL",
            "cd": "CD",
            "cm": "Cm",
            "cy": "CY",
            "cl_roll": "Cl",
            "cn": "Cn",
        }
        frame_vector_map = {
            ("fx_b", "fy_b", "fz_b"): "F_b",
            ("fx_w", "fy_w", "fz_w"): "F_w",
            ("fx_g", "fy_g", "fz_g"): "F_g",
            ("mx_b", "my_b", "mz_b"): "M_b",
            ("mx_w", "my_w", "mz_w"): "M_w",
            ("mx_g", "my_g", "mz_g"): "M_g",
        }
        aerodynamic_force_map = {
            "lift": "L",
            "drag": "D",
            "sideforce": "Y",
        }

        for method in (AnalysisMethod.AERO_BUILDUP, AnalysisMethod.VLM):
            studio_result = AeroSandboxEngine().analyze(
                components,
                condition,
                method=method,
                settings=settings,
            )

            for studio_point in studio_result.polar_points:
                op_point = asb.OperatingPoint(
                    atmosphere=atmosphere,
                    velocity=condition.velocity,
                    alpha=studio_point.alpha,
                    beta=condition.beta,
                )
                if method == AnalysisMethod.AERO_BUILDUP:
                    native_result = asb.AeroBuildup(
                        airplane=native_airplane,
                        op_point=op_point,
                        include_wave_drag=True,
                    ).run()
                else:
                    # Distribute spanwise_resolution=12 proportionally across each
                    # native wing's sections (matching the engine's half-wing budget)
                    # so narrow control-surface gaps are not over-subdivided.
                    meshed_wings = []
                    for wing in native_airplane.wings:
                        xsecs = list(wing.xsecs)
                        seg_lens = [
                            float(np.linalg.norm(np.asarray(b.xyz_le) - np.asarray(a.xyz_le)))
                            for a, b in pairwise(xsecs)
                        ]
                        total_len = sum(seg_lens)
                        out_xsecs = []
                        for idx, (xa, xb) in enumerate(pairwise(xsecs)):
                            n_seg = max(1, round(12 * seg_lens[idx] / total_len))
                            seg = (
                                list(
                                    asb.Wing(xsecs=[xa, xb], symmetric=False)
                                    .subdivide_sections(
                                        ratio=n_seg,
                                        spacing_function=asb_np.cosspace,  # pyright: ignore[reportArgumentType]
                                    )
                                    .xsecs
                                )
                                if n_seg >= 2
                                else [xa, xb]
                            )
                            out_xsecs.extend(seg[1:] if idx > 0 else seg)
                        meshed_wings.append(
                            asb.Wing(name=wing.name, xsecs=out_xsecs, symmetric=wing.symmetric)
                        )
                    meshed_native = asb.Airplane(
                        name=native_airplane.name,
                        xyz_ref=[float(v) for v in np.asarray(native_airplane.xyz_ref)],
                        wings=meshed_wings,
                        fuselages=native_airplane.fuselages,
                        s_ref=float(asb_np.ravel(native_airplane.s_ref)[0]),
                        c_ref=float(asb_np.ravel(native_airplane.c_ref)[0]),
                        b_ref=float(asb_np.ravel(native_airplane.b_ref)[0]),
                    )
                    # AeroSandbox annotates the spacing callbacks as returning np.ndarray,
                    # while its own cosspace (also the VortexLatticeMethod default) is
                    # annotated as returning the wider Array union.
                    native_result = asb.VortexLatticeMethod(
                        airplane=meshed_native,
                        op_point=op_point,
                        spanwise_resolution=1,
                        chordwise_resolution=8,
                        spanwise_spacing_function=asb_np.cosspace,  # pyright: ignore[reportArgumentType]
                        chordwise_spacing_function=asb_np.cosspace,  # pyright: ignore[reportArgumentType]
                    ).run()

                for studio_field, native_field in coefficient_map.items():
                    actual_value = float(getattr(studio_point, studio_field))
                    expected_value = float(asb_np.ravel(native_result[native_field])[0])
                    self.assertTrue(
                        math.isclose(
                            actual_value,
                            expected_value,
                            rel_tol=0.005,
                            abs_tol=0.00005,
                        ),
                        msg=(
                            f"{method.value} {studio_field} at alpha={studio_point.alpha:g} "
                            f"differs from native AeroSandbox: expected "
                            f"{expected_value:.12g}, got {actual_value:.12g}"
                        ),
                    )

                forces_moments = studio_point.forces_moments
                self.assertIsNotNone(forces_moments)
                assert forces_moments is not None

                for studio_fields, native_field in frame_vector_map.items():
                    actual_vector = [getattr(forces_moments, name) for name in studio_fields]
                    expected_vector = asb_np.ravel(native_result[native_field])
                    assert isinstance(expected_vector, np.ndarray)
                    self.assertEqual(len(actual_vector), 3)
                    self.assertEqual(len(expected_vector), 3)
                    for axis, (actual_value, expected_value) in enumerate(
                        zip(actual_vector, expected_vector, strict=True)
                    ):
                        # Body-frame force components can be close to zero
                        # after the wind-to-body rotation; a fixed 5e-5 N/m
                        # tolerance is too strict for that numerical case.
                        force_abs_tol = max(
                            0.00005,
                            0.001 * max(abs(float(expected_value)), 1.0),
                        )
                        self.assertTrue(
                            math.isclose(
                                float(actual_value),
                                float(expected_value),
                                rel_tol=0.005,
                                abs_tol=force_abs_tol,
                            ),
                            msg=(
                                f"{method.value} {studio_fields[axis]} at "
                                f"alpha={studio_point.alpha:g} differs from native "
                                f"AeroSandbox: expected {float(expected_value):.12g}, "
                                f"got {float(actual_value):.12g}"
                            ),
                        )

                for studio_field, native_field in aerodynamic_force_map.items():
                    actual_value = float(getattr(forces_moments, studio_field))
                    expected_value = float(asb_np.ravel(native_result[native_field])[0])
                    force_abs_tol = max(
                        0.00005,
                        0.001 * max(abs(expected_value), 1.0),
                    )
                    self.assertTrue(
                        math.isclose(
                            actual_value,
                            expected_value,
                            rel_tol=0.005,
                            abs_tol=force_abs_tol,
                        ),
                        msg=(
                            f"{method.value} {studio_field} at alpha={studio_point.alpha:g} "
                            f"differs from native AeroSandbox: expected "
                            f"{expected_value:.12g}, got {actual_value:.12g}"
                        ),
                    )

    def test_fixed_wing_fixture_geometry_contract(self) -> None:
        """Keep the project-to-AeroSandbox geometry contract explicit."""
        fixture_path = TEST_PROJECT_DIR / "project.json"
        components = json.loads(fixture_path.read_text(encoding="utf-8"))["components"]
        airplane = AeroSandboxEngine()._build_airplane(components)

        self.assertEqual([wing.name for wing in airplane.wings], ["Main Wing", "V-Tail"])
        self.assertTrue(airplane.wings[0].symmetric)
        self.assertTrue(airplane.wings[1].symmetric)
        self.assertEqual(len(airplane.fuselages), 1)
        self.assertGreater(airplane.wings[0].area(), 0.1)
        self.assertGreater(
            airplane.fuselages[0].xsecs[-1].xyz_c[0], airplane.fuselages[0].xsecs[0].xyz_c[0]
        )

        # Attachment offsets are part of the component frame and must survive
        # the mirrored conversion; they are not forced onto the centerline.
        self.assertAlmostEqual(float(airplane.wings[0].xsecs[0].xyz_le[1]), 0.075, places=6)
        # Main wing tip is preserved at xsecs[5] and followed by the 70 mm winglet.
        self.assertAlmostEqual(float(airplane.wings[0].xsecs[5].xyz_le[1]), 0.751190, places=5)
        self.assertGreater(float(airplane.wings[0].xsecs[-1].xyz_le[1]), 0.80)
        self.assertGreater(
            float(airplane.wings[0].xsecs[-1].xyz_le[2]),
            float(airplane.wings[0].xsecs[5].xyz_le[2]) + 0.02,
        )
        self.assertAlmostEqual(float(airplane.wings[1].xsecs[0].xyz_le[1]), 0.038, places=6)

        # Smooth fuselage resampling inserts intermediate stations while preserving
        # the exact user section shape and normal at the nose.
        self.assertGreater(len(airplane.fuselages[0].xsecs), 12)
        self.assertGreater(float(airplane.fuselages[0].xsecs[0].shape), 2.0)
        self.assertAlmostEqual(float(airplane.fuselages[0].xsecs[0].xyz_normal[0]), 1.0, places=6)

    def test_non_superellipse_fuselage_profiles_keep_bounded_envelopes(self) -> None:
        """Document the controlled envelope mapping for non-native section types."""
        engine = AeroSandboxEngine()
        cases = (
            (
                {"type": "trapezoid", "top_width": 40, "bottom_width": 80, "height": 30},
                (0.08, 0.03, 1000.0),
            ),
            ({"type": "triangle", "base_width": 60, "height": 25}, (0.06, 0.025, 1.05)),
            (
                {
                    "type": "polygon",
                    "vertices": [
                        {"y": -20, "z": -10},
                        {"y": 30, "z": -5},
                        {"y": 15, "z": 20},
                    ],
                },
                (0.05, 0.03, 1.05),
            ),
        )
        for profile, expected in cases:
            with self.subTest(profile=profile["type"]):
                width, height, shape = engine._fuselage_profile_parameters(profile)
                self.assertAlmostEqual(width, expected[0])
                self.assertAlmostEqual(height, expected[1])
                self.assertAlmostEqual(shape, expected[2])

    def test_control_surface_aileron_roll_moment(self) -> None:
        """Verify that aileron deflection generates aerodynamic roll moment in VLM."""
        engine = AeroSandboxEngine()
        components = [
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
                                "position": {"x": 50, "y": 800, "z": 0},
                                "chord": 120,
                                "twist": 0,
                                "airfoil": "2412",
                            },
                        ],
                    }
                },
            },
            {
                "id": "aileron-1",
                "name": "aileron",
                "type": "org.setuav.core:control-surface",
                "attach_to": "wing-1",
                "parameters": {
                    "geometry": {
                        "type": "aileron",
                        "sizing_mode": "ratio",
                        "eta_start": 0.5,
                        "eta_end": 0.95,
                        "chord_fraction": 0.25,
                        "deflection": 0.0,
                        "symmetry_mode": "auto",
                    }
                },
            },
        ]

        # 1. Neutral aileron (0 deg) -> zero roll moment
        cond_neutral = FlightCondition(
            velocity=25.0, alpha=2.0, sweep_steps=1, control_deflections={"aileron": 0.0}
        )
        res_neutral = engine.analyze(components, cond_neutral, method=AnalysisMethod.VLM)
        self.assertAlmostEqual(res_neutral.polar_points[0].cl_roll, 0.0, places=3)
        native_controls = [
            surface
            for wing in res_neutral.raw["airplane"].wings
            for xsec in wing.xsecs
            for surface in xsec.control_surfaces
        ]
        self.assertTrue(any(surface.name == "aileron" for surface in native_controls))
        self.assertTrue(
            any(math.isclose(float(surface.hinge_point), 0.75) for surface in native_controls)
        )

        # 2. Deflected aileron (10 deg) -> significant roll moment
        cond_deflected = FlightCondition(
            velocity=25.0, alpha=2.0, sweep_steps=1, control_deflections={"aileron": 10.0}
        )
        res_deflected = engine.analyze(components, cond_deflected, method=AnalysisMethod.VLM)
        cl_roll = res_deflected.polar_points[0].cl_roll
        self.assertNotAlmostEqual(cl_roll, 0.0, places=2)
        self.assertLess(
            cl_roll, -0.01
        )  # Right down (+10) -> left up (-10) -> roll to left (negative Cl)

    def test_control_surface_child_component_and_elevator_pitch(self) -> None:
        """Verify child control-surface components and elevator pitch moment effects."""
        engine = AeroSandboxEngine()
        components = [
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
                                "chord": 250,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                            {
                                "position": {"x": 30, "y": 700, "z": 0},
                                "chord": 150,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                        ],
                    }
                },
            },
            {
                "id": "htail-1",
                "name": "Horizontal Tail",
                "type": "org.setuav.core:lifting-surface",
                "transform": {"position": {"x": 800, "y": 0, "z": 50}},
                "mirror": "XZ",
                "parameters": {
                    "geometry": {
                        "profiles": [
                            {
                                "position": {"x": 0, "y": 0, "z": 0},
                                "chord": 150,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                            {
                                "position": {"x": 0, "y": 300, "z": 0},
                                "chord": 100,
                                "twist": 0,
                                "airfoil": "0012",
                            },
                        ],
                    }
                },
            },
            {
                "id": "elev-1",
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
                        "deflection": 0.0,
                        "symmetry_mode": "symmetric",
                    }
                },
            },
        ]

        # 1. Deflect down (+10 deg) -> increases tail lift, pitching nose down (more negative Cm)
        cond_down = FlightCondition(
            velocity=25.0, alpha=0.0, sweep_steps=1, control_deflections={"elevator": 10.0}
        )
        res_down = engine.analyze(components, cond_down, method=AnalysisMethod.VLM)

        # 2. Deflect up (-10 deg) -> decreases tail lift, pitching nose up (more positive Cm)
        cond_up = FlightCondition(
            velocity=25.0, alpha=0.0, sweep_steps=1, control_deflections={"elevator": -10.0}
        )
        res_up = engine.analyze(components, cond_up, method=AnalysisMethod.VLM)

        cm_down = res_down.polar_points[0].cm
        cm_up = res_up.polar_points[0].cm
        self.assertLess(cm_down, cm_up)

    def test_control_surface_overlap_preserves_exact_span_intervals(self) -> None:
        """Flap/aileron overlap must remain two controls without spanwise bleeding."""

        components = [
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
                                "airfoil": "0012",
                            },
                            {
                                "position": {"x": 30, "y": 1000, "z": 0},
                                "chord": 100,
                                "airfoil": "0012",
                            },
                        ],
                    }
                },
            },
            {
                "id": "flap-1",
                "name": "flap",
                "type": "org.setuav.core:control-surface",
                "attach_to": "wing-1",
                "parameters": {
                    "geometry": {
                        "type": "flap",
                        "sizing_mode": "ratio",
                        "eta_start": 0.10,
                        "eta_end": 0.65,
                        "chord_fraction": 0.30,
                        "symmetry_mode": "auto",
                    }
                },
            },
            {
                "id": "aileron-1",
                "name": "aileron",
                "type": "org.setuav.core:control-surface",
                "attach_to": "wing-1",
                "parameters": {
                    "geometry": {
                        "type": "aileron",
                        "sizing_mode": "ratio",
                        "eta_start": 0.45,
                        "eta_end": 0.90,
                        "chord_fraction": 0.25,
                        "symmetry_mode": "auto",
                    }
                },
            },
        ]
        airplane = AeroSandboxEngine()._build_airplane(
            components,
            condition=FlightCondition(
                control_deflections={surface_key("flap-1"): 8.0, "aileron": 5.0}
            ),
            control_encoding="native",
        )

        # The flap deflects both sides alike and the aileron opposite, which a
        # mirrored AeroSandbox wing reproduces, so the wing stays whole.
        self.assertEqual([wing.name for wing in airplane.wings], ["Main Wing"])
        self.assertTrue(airplane.wings[0].symmetric)

        section_controls = [
            [
                (surface.name, float(surface.deflection), surface.symmetric)
                for surface in xsec.control_surfaces
            ]
            for xsec in airplane.wings[0].xsecs[:-1]
        ]
        self.assertEqual(
            section_controls,
            [
                [],
                [("flap", 8.0, True)],
                [("flap", 8.0, True), ("aileron", 5.0, False)],
                [("aileron", 5.0, False)],
                [],
            ],
        )

    def test_a_deflection_built_into_the_airfoils_keeps_to_its_span(self) -> None:
        """Two halves of a control surface together do what the whole surface does."""

        def coefficients(surface_type: str, eta_start: float, eta_end: float) -> tuple:
            components = [
                {
                    "id": "wing-1",
                    "type": "org.setuav.core:lifting-surface",
                    "mirror": "XZ",
                    "parameters": {
                        "geometry": {
                            "profiles": [
                                {
                                    "position": {"x": 0, "y": y, "z": 0},
                                    "chord": 200,
                                    "airfoil": "0012",
                                }
                                for y in (0, 600)
                            ],
                        }
                    },
                },
                {
                    "id": "control-1",
                    "type": "org.setuav.core:control-surface",
                    "attach_to": "wing-1",
                    "parameters": {
                        "geometry": {
                            "type": surface_type,
                            "sizing_mode": "ratio",
                            "eta_start": eta_start,
                            "eta_end": eta_end,
                            "chord_fraction": 0.3,
                            "symmetry_mode": "auto",
                        }
                    },
                },
            ]
            result = AeroSandboxEngine().analyze(
                components,
                FlightCondition(
                    velocity=20.0,
                    alpha=0.0,
                    sweep_steps=1,
                    control_deflections={surface_key("control-1"): 5.0},
                ),
                method=AnalysisMethod.VLM,
                include_stability=False,
            )
            point = result.polar_points[0]
            return point.cl, point.cm, point.cl_roll

        for surface_type in ("flap", "aileron"):
            with self.subTest(surface_type=surface_type):
                inner = np.array(coefficients(surface_type, 0.0, 0.5))
                outer = np.array(coefficients(surface_type, 0.5, 1.0))
                whole = np.array(coefficients(surface_type, 0.0, 1.0))
                tolerance = 0.03 * float(np.abs(whole).max())
                np.testing.assert_allclose(inner + outer, whole, rtol=0.0, atol=tolerance)

    def test_control_surface_right_left_symmetry_modes(self) -> None:
        """Auto, explicit symmetric/antisymmetric and one-sided modes are deterministic."""

        def converted_deflections(surface_type: str, symmetry_mode: str) -> tuple[float, float]:
            components = [
                {
                    "id": "wing-1",
                    "name": "Wing",
                    "type": "org.setuav.core:lifting-surface",
                    "mirror": "XZ",
                    "parameters": {
                        "geometry": {
                            "profiles": [
                                {
                                    "position": {"x": 0, "y": 0, "z": 0},
                                    "chord": 200,
                                    "airfoil": "0012",
                                },
                                {
                                    "position": {"x": 0, "y": 500, "z": 0},
                                    "chord": 120,
                                    "airfoil": "0012",
                                },
                            ],
                        }
                    },
                },
                {
                    "id": f"cs-{surface_type}",
                    "name": surface_type,
                    "type": "org.setuav.core:control-surface",
                    "attach_to": "wing-1",
                    "parameters": {
                        "geometry": {
                            "type": surface_type,
                            "sizing_mode": "ratio",
                            "eta_start": 0.2,
                            "eta_end": 0.9,
                            "chord_fraction": 0.3,
                            "symmetry_mode": symmetry_mode,
                        }
                    },
                },
            ]
            airplane = AeroSandboxEngine()._build_airplane(
                components,
                condition=FlightCondition(
                    control_deflections={surface_key(f"cs-{surface_type}"): 6.0}
                ),
                control_encoding="native",
            )
            self.assertEqual(len(airplane.wings), 1)
            return _mirrored_deflections(airplane.wings[0])

        cases = [
            ("elevator", "auto", (6.0, 6.0)),
            ("aileron", "auto", (6.0, -6.0)),
            ("aileron", "symmetric", (6.0, 6.0)),
            ("elevator", "antisymmetric", (6.0, -6.0)),
            # A surface on the right half only leaves the left half undeflected.
            ("flap", "none", (6.0, 0.0)),
        ]
        for surface_type, symmetry_mode, expected in cases:
            with self.subTest(surface_type=surface_type, symmetry_mode=symmetry_mode):
                self.assertEqual(converted_deflections(surface_type, symmetry_mode), expected)

    def test_composite_elevon_and_ruddervator_channel_mixing(self) -> None:
        """Composite controls mix symmetric pitch with differential lateral channels."""

        def lifting_surface(
            component_id: str, name: str, surface_type: str, roll: float
        ) -> list[dict]:
            return [
                {
                    "id": component_id,
                    "name": name,
                    "type": "org.setuav.core:lifting-surface",
                    "transform": {"rotation": {"roll": roll}},
                    "mirror": "XZ",
                    "parameters": {
                        "geometry": {
                            "profiles": [
                                {
                                    "position": {"x": 0, "y": 0, "z": 0},
                                    "chord": 200,
                                    "airfoil": "0012",
                                },
                                {
                                    "position": {"x": 0, "y": 500, "z": 0},
                                    "chord": 120,
                                    "airfoil": "0012",
                                },
                            ],
                        }
                    },
                },
                {
                    "id": f"{component_id}-cs",
                    "name": surface_type,
                    "type": "org.setuav.core:control-surface",
                    "attach_to": component_id,
                    "parameters": {
                        "geometry": {
                            "type": surface_type,
                            "sizing_mode": "ratio",
                            "eta_start": 0.2,
                            "eta_end": 0.9,
                            "chord_fraction": 0.3,
                            "symmetry_mode": "auto",
                        }
                    },
                },
            ]

        airplane = AeroSandboxEngine()._build_airplane(
            [
                *lifting_surface("elevon-1", "Elevon Wing", "elevon", 0.0),
                *lifting_surface("vtail-1", "V-Tail", "ruddervator", 35.0),
            ],
            condition=FlightCondition(
                control_deflections={"elevator": 4.0, "aileron": 3.0, "rudder": 2.0}
            ),
            control_encoding="native",
        )

        # Both surfaces reflect in the center plane (the V-tail's own roll does not
        # change that), so each stays one mirrored wing.
        self.assertEqual([wing.name for wing in airplane.wings], ["Elevon Wing", "V-Tail"])
        self.assertTrue(all(wing.symmetric for wing in airplane.wings))
        self.assertEqual(_mirrored_deflections(airplane.wings[0]), (7.0, 1.0))
        self.assertEqual(_mirrored_deflections(airplane.wings[1]), (6.0, 2.0))
        self.assertGreater(float(airplane.wings[1].xsecs[-1].xyz_le[2]), 0.0)

    def test_aero_buildup_primary_solver(self) -> None:
        """Verify native AeroBuildup primary solver executes cleanly and computes 3D aerodynamics."""
        engine = AeroSandboxEngine()
        components = _sample_components()
        cond = FlightCondition(
            velocity=25.0,
            altitude=500.0,
            sweep_min=-2.0,
            sweep_max=8.0,
            sweep_steps=3,
        )

        settings = {
            "spanwise_resolution": 10,
            "chordwise_resolution": 6,
            "spanwise_spacing": "cosine",
            "chordwise_spacing": "cosine",
            "include_wave_drag": True,
        }
        for invalid, message in (
            ({**settings, "compressibility_correction": True}, "Unknown solver settings"),
            ({**settings, "spanwise_spacing": "cos"}, "must be one of cosine, uniform"),
        ):
            with self.assertRaisesRegex(ValueError, message):
                engine.analyze(
                    components, cond, method=AnalysisMethod.AERO_BUILDUP, settings=invalid
                )

        result = engine.analyze(
            components,
            cond,
            method=AnalysisMethod.AERO_BUILDUP,
            settings=settings,
        )

        self.assertEqual(result.method, AnalysisMethod.AERO_BUILDUP)
        self.assertEqual(len(result.polar_points), 3)

        # Check native polar points and coefficients
        for pt in result.polar_points:
            self.assertGreater(pt.cd, 0.0)
            self.assertIsNotNone(pt.forces_moments)
            self.assertTrue(pt.converged)

        # Check serialization round-trip
        d = result.to_dict()
        json.dumps(d, allow_nan=False)
        restored = AeroResult.from_dict(d)
        self.assertEqual(restored.method, AnalysisMethod.AERO_BUILDUP)
        self.assertEqual(len(restored.polar_points), 3)

    def test_mass_balance_cg_is_used_as_reference(self) -> None:
        components = _sample_components()
        components[0]["mass"] = 1000.0
        components[0]["local_cg_mm"] = {"x": 0.0, "y": 0.0, "z": 0.0}
        components[1]["mass"] = 3000.0
        components[1]["local_cg_mm"] = {"x": 0.0, "y": 0.0, "z": 0.0}
        cg, source = AeroSandboxEngine._resolve_mass_cg(components)
        self.assertEqual(source, "mass_balance")
        self.assertIsNotNone(cg)
        assert cg is not None
        self.assertAlmostEqual(cg[0], 0.15, places=6)

    def test_massless_aircraft_uses_aerodynamic_reference(self) -> None:
        cg, source = AeroSandboxEngine._resolve_mass_cg(_sample_components())
        self.assertIsNone(cg)
        self.assertEqual(source, "aerodynamic_reference")

    def test_lifting_line_direct_method(self) -> None:
        """Verify direct LiftingLine analysis execution."""
        engine = AeroSandboxEngine()
        components = _sample_components()
        cond = FlightCondition(velocity=25.0, alpha=4.0, sweep_steps=1)

        result = engine.analyze(components, cond, method=AnalysisMethod.LIFTING_LINE)
        self.assertEqual(result.method, AnalysisMethod.LIFTING_LINE)
        self.assertEqual(len(result.polar_points), 1)
        pt = result.polar_points[0]
        self.assertGreater(pt.cl, 0.0)
        self.assertGreater(pt.cd, 0.0)


def _fixture_components() -> list[dict]:
    project = json.loads((TEST_PROJECT_DIR / "project.json").read_text(encoding="utf-8"))
    return project["components"]


def _aileron_sweep(
    method: AnalysisMethod, components: list[dict[str, Any]] | None = None
) -> AeroResult:
    return AeroSandboxEngine().analyze(
        components or _fixture_components(),
        FlightCondition(
            velocity=25.0,
            altitude=1000.0,
            alpha=4.0,
            sweep_variable=surface_key("aileron"),
            sweep_min=-10.0,
            sweep_max=10.0,
            sweep_steps=3,
        ),
        method=method,
    )


class AeroReferenceTests(unittest.TestCase):
    """Coefficients, drag breakdown and stability share one reference surface."""

    def test_reference_is_the_main_wing(self) -> None:
        components = _fixture_components()
        airplane = AeroSandboxEngine()._build_airplane(components)
        without_winglet = [
            comp for comp in components if comp.get("type") != "org.setuav.core:tip-cap"
        ]
        base_airplane = AeroSandboxEngine()._build_airplane(without_winglet)
        base_main_wing = max(base_airplane.wings, key=lambda wing: wing.area())
        aero_main_wing = max(airplane.wings, key=lambda wing: wing.area())

        # Reference geometry stays anchored to the base main wing (excluding winglets),
        # while the aerodynamic wing itself includes the winglet area.
        self.assertAlmostEqual(airplane.s_ref, base_airplane.s_ref, places=9)
        self.assertAlmostEqual(airplane.b_ref, base_airplane.b_ref, places=9)
        self.assertAlmostEqual(airplane.c_ref, base_airplane.c_ref, places=9)
        self.assertAlmostEqual(airplane.s_ref, base_main_wing.area(), places=6)
        self.assertAlmostEqual(
            airplane.b_ref, base_main_wing.span(include_centerline_distance=True), places=6
        )
        self.assertAlmostEqual(airplane.c_ref, base_main_wing.mean_aerodynamic_chord(), places=6)
        self.assertGreater(aero_main_wing.area(), airplane.s_ref)

    def test_aileron_deflection_keeps_the_reference(self) -> None:
        main_area = AeroSandboxEngine()._build_airplane(_fixture_components()).s_ref
        for method in (AnalysisMethod.AERO_BUILDUP, AnalysisMethod.VLM):
            with self.subTest(method=method.value):
                result = _aileron_sweep(method)
                self.assertAlmostEqual(result.reference.s_ref, main_area, places=9)

    def test_aileron_deflection_keeps_the_wing_whole(self) -> None:
        """Antisymmetric ailerons must not turn the wing into two low-aspect-ratio halves."""
        # Sweep points at -10, 0 and +10 degrees of aileron.
        deflected, neutral, _ = _aileron_sweep(AnalysisMethod.AERO_BUILDUP).polar_points
        self.assertNotAlmostEqual(deflected.cl_roll, 0.0, places=3)
        self.assertLess(abs(deflected.cl - neutral.cl) / neutral.cl, 0.06)
        assert neutral.cd_induced is not None and deflected.cd_induced is not None
        self.assertLess(deflected.cd_induced, 1.2 * neutral.cd_induced)

    def test_a_swept_surface_moves_alone_whatever_its_id(self) -> None:
        """``aileron`` is also a control of the pilot, which moves every aileron."""
        components = _fixture_components()
        aileron = next(c for c in components if c["id"] == "aileron")
        inner = deepcopy(aileron)
        inner["id"] = inner["name"] = "inner"
        geometry = inner["parameters"]["geometry"]
        geometry.update(sizing_mode="ratio", eta_start=0.1, eta_end=0.3)
        for kind in ("aileron", "flap"):
            with self.subTest(kind=kind):
                aileron["parameters"]["geometry"]["type"] = kind
                method = AnalysisMethod.AERO_BUILDUP
                alone = _aileron_sweep(method, components).control_analysis
                beside = _aileron_sweep(method, [*components, inner]).control_analysis
                assert alone is not None and beside is not None
                for name in ("CL", "Cl"):
                    self.assertAlmostEqual(
                        beside.derivatives_per_deg[name],
                        alone.derivatives_per_deg[name],
                        delta=0.02 * abs(alone.derivatives_per_deg["Cl"]) + 1e-4,
                    )
                self.assertGreater(
                    max(abs(alone.derivatives_per_deg[name]) for name in ("CL", "Cl")), 1e-3
                )

    def test_oswald_efficiency_belongs_to_the_main_wing_in_any_order(self) -> None:
        components = _fixture_components()
        condition = FlightCondition(velocity=25.0, alpha=2.0, sweep_steps=1)
        listed_first = AeroSandboxEngine().analyze(
            components, condition, method=AnalysisMethod.AERO_BUILDUP, include_stability=False
        )
        tail_first = sorted(components, key=lambda component: component["id"] != "v-tail")
        listed_last = AeroSandboxEngine().analyze(
            tail_first, condition, method=AnalysisMethod.AERO_BUILDUP, include_stability=False
        )
        assert listed_first.oswald_efficiency is not None
        assert listed_last.oswald_efficiency is not None
        self.assertAlmostEqual(
            listed_last.oswald_efficiency, listed_first.oswald_efficiency, places=9
        )

    def test_drag_breakdown_adds_up_to_total_drag(self) -> None:
        result = AeroSandboxEngine().analyze(
            _fixture_components(),
            FlightCondition(
                velocity=25.0, altitude=1000.0, sweep_min=-2.0, sweep_max=8.0, sweep_steps=3
            ),
            method=AnalysisMethod.AERO_BUILDUP,
        )
        for point in result.polar_points:
            parts = (point.cd_induced, point.cd_profile, point.cd_wave)
            self.assertAlmostEqual(sum(part or 0.0 for part in parts), point.cd, places=9)

    def test_static_margin_uses_the_neutral_point_chord(self) -> None:
        result = AeroSandboxEngine().analyze(
            _fixture_components(),
            FlightCondition(velocity=25.0, altitude=1000.0, alpha=2.0, sweep_steps=1),
            method=AnalysisMethod.AERO_BUILDUP,
        )
        stability = result.stability_derivatives
        assert stability is not None
        reference = result.reference
        self.assertAlmostEqual(
            stability.static_margin,
            (stability.x_np - reference.x_cg) / reference.c_ref * 100.0,
            places=9,
        )
        self.assertAlmostEqual(
            reference.c_ref,
            AeroSandboxEngine()._build_airplane(_fixture_components()).c_ref,
            places=9,
        )

    def test_vlm_zero_lift_symmetric_wing_handles_zero_drag(self) -> None:
        sym_wing = {
            "id": "sym-wing",
            "name": "Symmetric Wing",
            "type": "org.setuav.core:lifting-surface",
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 0.0, "y": 500.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        result = AeroSandboxEngine().analyze(
            [sym_wing],
            FlightCondition(velocity=20.0, alpha=0.0, sweep_steps=1),
            method=AnalysisMethod.VLM,
            include_stability=False,
        )
        self.assertEqual(len(result.polar_points), 1)
        point = result.polar_points[0]
        self.assertTrue(point.converged)
        self.assertAlmostEqual(point.cl_over_cd, 0.0, places=6)


class MirroredSurfaceTests(unittest.TestCase):
    """A mirrored surface stays one AeroSandbox wing whenever AeroSandbox can mirror it."""

    def test_mixed_tail_deflections_keep_the_tail_whole(self) -> None:
        airplane = AeroSandboxEngine()._build_airplane(
            _fixture_components(),
            condition=FlightCondition(control_deflections={"elevator": 5.0, "rudder": 3.0}),
            control_encoding="native",
        )
        tail = next(wing for wing in airplane.wings if wing.name == "V-Tail")
        self.assertTrue(tail.symmetric)
        # Elevator on both halves, rudder opposite on the left half.
        self.assertEqual(_mirrored_deflections(tail), (8.0, 2.0))

    def test_a_mirror_aerosandbox_cannot_make_is_noted_for_aero_buildup(self) -> None:
        components = _fixture_components()
        wing = next(c for c in components if c["id"] == "main-wing")
        wing["mirror"] = "XY"
        condition = FlightCondition(velocity=25.0, alpha=2.0, sweep_steps=1)

        buildup = AeroSandboxEngine().analyze(
            components, condition, method=AnalysisMethod.AERO_BUILDUP, include_stability=False
        )
        self.assertTrue(any(note.startswith("Main Wing:") for note in buildup.notes))
        self.assertEqual(AeroResult.from_dict(buildup.to_dict()).notes, buildup.notes)

        lifting_line = AeroSandboxEngine().analyze(
            components, condition, method=AnalysisMethod.LIFTING_LINE, include_stability=False
        )
        self.assertEqual(lifting_line.notes, [])


class AirfoilResolutionTests(unittest.TestCase):
    def test_naca_5_digit_sections_use_studio_coordinates_in_selig_order(self) -> None:
        engine = AeroSandboxEngine()
        for code in ("23012", "43012", "23112"):
            with self.subTest(code=code):
                airfoil = engine._resolve_airfoil(code)
                self.assertAlmostEqual(float(airfoil.max_thickness()), 0.12, places=2)
                self.assertGreater(float(airfoil.coordinates[0][0]), 0.99)
                self.assertGreater(float(airfoil.coordinates[-1][0]), 0.99)

    def test_shaped_naca_4_digit_section_keeps_its_thickness(self) -> None:
        airfoil = AeroSandboxEngine()._resolve_airfoil("2412", {"thickness_scale": 1.1})
        self.assertAlmostEqual(float(airfoil.max_thickness()), 0.132, places=2)

    def test_point_and_super_ellipse_fuselage_profiles_convert_and_solve(self) -> None:
        engine = AeroSandboxEngine()
        self.assertEqual(
            engine._fuselage_profile_parameters({"type": "point"}),
            (1e-4, 1e-4, 2.0),
        )
        w, h, shape = engine._fuselage_profile_parameters(
            {"type": "super_ellipse", "width": 120.0, "height": 80.0, "n": 3.5}
        )
        self.assertAlmostEqual(w, 0.12, places=6)
        self.assertAlmostEqual(h, 0.08, places=6)
        self.assertAlmostEqual(shape, 3.5, places=6)

        _, _, asym_shape = engine._fuselage_profile_parameters(
            {
                "type": "super_ellipse",
                "width": 120.0,
                "height": 80.0,
                "n": 2.0,
                "top_n": 4.0,
                "bottom_n": 1.0,
            }
        )
        self.assertAlmostEqual(asym_shape, 2.5, places=6)

        components = _sample_components()
        components[0]["parameters"]["geometry"]["segments"][0]["sections"] = [
            {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "profile": {"type": "point"}},
            {
                "position": {"x": 350.0, "y": 0.0, "z": 0.0},
                "profile": {"type": "super_ellipse", "width": 100.0, "height": 80.0, "n": 3.0},
            },
            {"position": {"x": 800.0, "y": 0.0, "z": 0.0}, "profile": {"type": "point"}},
        ]
        result = engine.analyze(
            components,
            FlightCondition(velocity=20.0, alpha=2.0, sweep_steps=1),
            method=AnalysisMethod.AERO_BUILDUP,
            include_stability=False,
        )
        self.assertTrue(result.polar_points[0].converged)
        self.assertGreater(result.polar_points[0].cd, 0.0)


class BoomAndPodAerodynamicsTests(unittest.TestCase):
    """Boom and Pod bodies contribute wetted-area drag to AeroSandbox analyses."""

    def _boom(self, *, mirror: bool = True, y_mm: float = 350.0) -> dict[str, Any]:
        return {
            "id": "tail-boom",
            "name": "Tail Boom",
            "type": "org.setuav.core:boom",
            "transform": {"position": {"x": 250.0, "y": y_mm, "z": 30.0}},
            **({"mirror": "XZ"} if mirror else {}),
            "parameters": {
                "geometry": {
                    "length": 700.0,
                    "outer_diameter": 24.0,
                }
            },
        }

    def _pod(self, *, mirror: bool = True, y_mm: float = 350.0) -> dict[str, Any]:
        return {
            "id": "wing-pod",
            "name": "Wing Pod",
            "type": "org.setuav.core:pod",
            "transform": {"position": {"x": 180.0, "y": y_mm, "z": 20.0}},
            **({"mirror": "XZ"} if mirror else {}),
            "parameters": {
                "geometry": {
                    "sections": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "profile": {"type": "circle", "diameter": 20.0},
                        },
                        {
                            "position": {"x": 150.0, "y": 0.0, "z": 0.0},
                            "profile": {"type": "circle", "diameter": 70.0},
                        },
                        {
                            "position": {"x": 350.0, "y": 0.0, "z": 0.0},
                            "profile": {"type": "circle", "diameter": 20.0},
                        },
                    ],
                }
            },
        }

    def test_mirrored_boom_and_pod_build_right_and_left_fuselages(self) -> None:
        engine = AeroSandboxEngine()
        components = [*_sample_components(), self._boom(mirror=True), self._pod(mirror=True)]
        airplane = engine._build_airplane(components)

        names = [f.name for f in airplane.fuselages]
        self.assertEqual(
            names,
            [
                "Main Fuselage",
                "Tail Boom (Right)",
                "Tail Boom (Left)",
                "Wing Pod (Right)",
                "Wing Pod (Left)",
            ],
        )

        right_boom = next(f for f in airplane.fuselages if f.name == "Tail Boom (Right)")
        left_boom = next(f for f in airplane.fuselages if f.name == "Tail Boom (Left)")
        self.assertAlmostEqual(float(right_boom.xsecs[0].xyz_c[1]), 0.35, places=6)
        self.assertAlmostEqual(float(left_boom.xsecs[0].xyz_c[1]), -0.35, places=6)
        self.assertAlmostEqual(
            float(right_boom.xsecs[-1].xyz_c[0]),
            float(left_boom.xsecs[-1].xyz_c[0]),
            places=6,
        )

    def test_unmirrored_and_centerline_bodies_do_not_duplicate(self) -> None:
        engine = AeroSandboxEngine()
        components = [
            *_sample_components(),
            self._boom(mirror=False, y_mm=350.0),
            self._pod(mirror=True, y_mm=0.0),
        ]
        airplane = engine._build_airplane(components)
        names = [f.name for f in airplane.fuselages]
        self.assertEqual(names, ["Main Fuselage", "Tail Boom", "Wing Pod"])

    def test_boom_and_pod_increase_aerobuildup_drag(self) -> None:
        engine = AeroSandboxEngine()
        cond = FlightCondition(velocity=20.0, alpha=2.0, sweep_steps=1)

        base = engine.analyze(
            _sample_components(),
            cond,
            method=AnalysisMethod.AERO_BUILDUP,
            include_stability=False,
        )
        with_boom = engine.analyze(
            [*_sample_components(), self._boom(mirror=True)],
            cond,
            method=AnalysisMethod.AERO_BUILDUP,
            include_stability=False,
        )
        with_both = engine.analyze(
            [*_sample_components(), self._boom(mirror=True), self._pod(mirror=True)],
            cond,
            method=AnalysisMethod.AERO_BUILDUP,
            include_stability=False,
        )

        self.assertGreater(with_boom.polar_points[0].cd, base.polar_points[0].cd)
        self.assertGreater(with_both.polar_points[0].cd, with_boom.polar_points[0].cd)

    def test_bilateral_fin_attached_to_bilateral_boom_mirrors_across_vehicle_plane(self) -> None:
        engine = AeroSandboxEngine()
        boom = self._boom(mirror=True, y_mm=300.0)
        fin = {
            "id": "twin-fin",
            "name": "Twin Fin",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": boom["id"],
            "transform": {
                "position": {"x": 400.0, "y": 0.0, "z": 0.0},
                "rotation": {"roll": 90.0, "pitch": 0.0, "yaw": 0.0},
            },
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 150.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 20.0, "y": 200.0, "z": 0.0},
                            "chord": 100.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        airplane = engine._build_airplane([*_sample_components(), boom, fin])
        fin_wings = [w for w in airplane.wings if w.name.startswith("Twin Fin")]
        self.assertEqual(len(fin_wings), 1)
        self.assertTrue(fin_wings[0].symmetric)
        self.assertAlmostEqual(float(fin_wings[0].xsecs[0].xyz_le[1]), 0.3, places=6)

    def test_control_surface_span_and_hinge_anchor_to_wing_root_with_root_fairing(self) -> None:
        """An inboard root fairing must not shift control surface span or hinge inboard."""
        fuselage = {
            "id": "fuse-1",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": -200.0, "y": 0.0, "z": 0.0},
                            "width": 200.0,
                            "height": 200.0,
                        },
                        {
                            "position": {"x": 500.0, "y": 0.0, "z": 0.0},
                            "width": 200.0,
                            "height": 200.0,
                        },
                    ]
                }
            },
        }
        wing = {
            "id": "wing-1",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuse-1",
            "transform": {
                "position": {"x": 0.0, "y": 100.0, "z": 0.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 300.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 0.0, "y": 900.0, "z": 0.0},
                            "chord": 150.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        root_fairing = {
            "id": "fairing-1",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "wing-1",
            "parameters": {"geometry": {"type": "straight", "direction": "horizontal"}},
        }
        flap = {
            "id": "flap-1",
            "name": "flap",
            "type": "org.setuav.core:control-surface",
            "attach_to": "wing-1",
            "parameters": {
                "geometry": {
                    "type": "flap",
                    "sizing_mode": "ratio",
                    "eta_start": 0.0,
                    "eta_end": 0.5,
                    "chord_fraction": 0.25,
                    "hinge_mode": "constant_chord",
                    "symmetry_mode": "auto",
                }
            },
        }
        aileron = {
            "id": "aileron-1",
            "name": "aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "wing-1",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "dimension",
                    "span_start": 500.0,
                    "span_end": 800.0,
                    "chord": 60.0,
                    "hinge_mode": "constant_chord",
                    "symmetry_mode": "auto",
                }
            },
        }
        airplane = AeroSandboxEngine()._build_airplane(
            [fuselage, wing, root_fairing, flap, aileron],
            condition=FlightCondition(
                control_deflections={surface_key("flap-1"): 10.0, "aileron": 5.0}
            ),
            control_encoding="native",
        )
        asb_wing = airplane.wings[0]
        # Inboard carry-through runs from Y=0.0 m to Y=0.1 m (wing root) with NO control surfaces.
        # Flap (eta 0.0..0.5 of 0.9 m wing) runs from Y=0.1 m to Y=0.55 m.
        # Aileron (span 500..800 mm of wing) runs from Y=0.6 m to Y=0.9 m.
        flap_spans: list[tuple[float, float, float]] = []
        aileron_spans: list[tuple[float, float, float]] = []
        for x0, x1 in zip(asb_wing.xsecs[:-1], asb_wing.xsecs[1:], strict=True):
            y0 = float(x0.xyz_le[1])
            y1 = float(x1.xyz_le[1])
            for cs in x0.control_surfaces:
                if cs.name == "flap":
                    flap_spans.append((y0, y1, float(cs.hinge_point)))
                elif cs.name == "aileron":
                    aileron_spans.append((y0, y1, float(cs.hinge_point)))

        self.assertEqual(len(flap_spans), 1)
        self.assertAlmostEqual(flap_spans[0][0], 0.1, places=4)
        self.assertAlmostEqual(flap_spans[0][1], 0.55, places=4)
        # Constant-chord flap depth = 0.25 * 300 mm = 75 mm; at mid-flap (wing span 225 mm),
        # chord = 300 - (225/900)*150 = 262.5 mm -> hinge_point = 1 - 75/262.5.
        self.assertAlmostEqual(flap_spans[0][2], 1.0 - 75.0 / 262.5, places=4)

        self.assertEqual(len(aileron_spans), 1)
        self.assertAlmostEqual(aileron_spans[0][0], 0.6, places=4)
        self.assertAlmostEqual(aileron_spans[0][1], 0.9, places=4)
        # Constant-chord aileron depth = 60 mm; at mid-aileron (wing span 650 mm),
        # chord = 300 - (650/900)*150 = 191.6667 mm -> hinge_point = 1 - 60/191.6667.
        self.assertAlmostEqual(aileron_spans[0][2], 1.0 - 60.0 / (300.0 - 650.0 / 6.0), places=4)

    def test_vlm_root_fairing_resamples_evenly_and_converges_cleanly(self) -> None:
        """Dense CAD root-fairing stations are downsampled evenly so VLM stays well-conditioned."""
        fuselage = {
            "id": "fuse-1",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "width": 150.0,
                            "height": 120.0,
                        },
                        {
                            "position": {"x": 850.0, "y": 0.0, "z": 0.0},
                            "width": 150.0,
                            "height": 120.0,
                        },
                    ]
                }
            },
        }
        wing = {
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuse-1",
            "transform": {
                "position": {"x": 290.0, "y": 75.0, "z": 40.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 230.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 27.5, "y": 600.0, "z": 0.0},
                            "chord": 175.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        fairing = {
            "id": "main-wing-root-fairing",
            "name": "Root Extension",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "anchor": "wing_root",
                    "type": "fairing",
                    "blend_span": 43.0,
                    "thickness_scale": 1.1,
                    "le": {"extension": 0.1, "angle_deg": 90.0, "fullness": 0.7, "z_offset": 0.0},
                    "te": {"extension": 0.4, "angle_deg": 90.0, "fullness": 0.7, "z_offset": -5.0},
                }
            },
        }
        aileron = {
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.6,
                    "eta_end": 0.95,
                    "chord_fraction": 0.3,
                    "hinge_mode": "constant_ratio",
                }
            },
        }
        comps = [fuselage, wing, fairing, aileron]
        engine = AeroSandboxEngine()
        airplane = engine._build_airplane(comps, control_encoding="airfoil")
        asb_wing = airplane.wings[0]
        # Resampled inboard fairing has <= 4 stations before wing root (not 15 CAD stations).
        inboard_ys = [float(xs.xyz_le[1]) for xs in asb_wing.xsecs if float(xs.xyz_le[1]) <= 0.0751]
        self.assertLessEqual(len(inboard_ys), 5)
        for y0, y1 in pairwise(inboard_ys):
            self.assertGreater(y1 - y0, 0.01)

        # Proportional spanwise meshing keeps total half-wing panels close to spanwise_resolution.
        meshed, solver_span_res = engine._prepare_spanwise_mesh(airplane, 12, np.linspace)
        self.assertEqual(solver_span_res, 1)
        self.assertLessEqual(len(meshed.wings[0].xsecs) - 1, 18)

        result = engine.analyze(
            comps,
            FlightCondition(
                velocity=25.0,
                altitude=0.0,
                alpha=0.0,
                sweep_variable="alpha",
                sweep_min=-5.0,
                sweep_max=15.0,
                sweep_steps=5,
            ),
            method=AnalysisMethod.VLM,
            include_stability=False,
        )
        self.assertEqual(len(result.polar_points), 5)
        for point in result.polar_points:
            self.assertTrue(point.converged)
            self.assertTrue(math.isfinite(point.cl))
            self.assertTrue(math.isfinite(point.cd))
            self.assertGreater(point.cl, -1.0)
            self.assertLess(point.cl, 2.5)
            self.assertGreaterEqual(point.cd, 0.0)
            self.assertLess(point.cd, 0.5)
        # Lift increases monotonically with AoA.
        cls = [p.cl for p in result.polar_points]
        self.assertEqual(cls, sorted(cls))

    def test_smooth_fuselage_resamples_point_tangent_nose_and_interior_intervals(self) -> None:
        """Smooth fuselages with point_tangent noses resample rounded nose and body stations."""
        smooth_fuse = {
            "id": "fuse-smooth",
            "name": "Smooth Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "loft": {
                                "method": "smooth",
                                "start_condition": {"type": "point_tangent", "weight": 1.0},
                            },
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "point"},
                                },
                                {
                                    "position": {"x": 50.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "super_ellipse",
                                        "width": 70.0,
                                        "height": 65.0,
                                        "n": 3.0,
                                    },
                                },
                                {
                                    "position": {"x": 250.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "super_ellipse",
                                        "width": 100.0,
                                        "height": 100.0,
                                        "n": 3.0,
                                    },
                                },
                                {
                                    "position": {"x": 500.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 50.0},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        ruled_fuse = {
            "id": "fuse-ruled",
            "name": "Ruled Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "loft": {"method": "ruled"},
                            "sections": smooth_fuse["parameters"]["geometry"]["segments"][0][
                                "sections"
                            ],
                        }
                    ]
                }
            },
        }
        engine = AeroSandboxEngine()
        smooth_ap = engine._build_airplane([smooth_fuse])
        ruled_ap = engine._build_airplane([ruled_fuse])

        smooth_xsecs = smooth_ap.fuselages[0].xsecs
        ruled_xsecs = ruled_ap.fuselages[0].xsecs
        self.assertEqual(len(ruled_xsecs), 4)
        self.assertGreater(len(smooth_xsecs), 10)

        # Rounded point_tangent nose is substantially fuller than a linear cone near the apex.
        nose_mid = [xs for xs in smooth_xsecs if 0.003 < float(xs.xyz_c[0]) < 0.035]
        self.assertTrue(nose_mid)
        for xs in nose_mid:
            linear_cone_width = (float(xs.xyz_c[0]) / 0.050) * 0.070
            self.assertGreater(float(xs.width), linear_cone_width * 1.25)

        # Interior intervals (50..250 and 250..500 mm) also receive smooth intermediate stations.
        interior_mid = [xs for xs in smooth_xsecs if 0.060 < float(xs.xyz_c[0]) < 0.240]
        self.assertGreaterEqual(len(interior_mid), 2)

    def test_winglet_tip_cap_appends_aero_stations_without_shifting_controls(self) -> None:
        """Attached winglets (including 90-deg vertical) appear in aero without shifting controls."""
        wing = {
            "id": "wing-1",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "transform": {"position": {"x": 300.0, "y": 0.0, "z": 0.0}},
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 220.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 20.0, "y": 700.0, "z": 0.0},
                            "chord": 160.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        aileron = {
            "id": "ail-1",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "wing-1",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.55,
                    "eta_end": 0.95,
                    "chord_fraction": 0.28,
                    "hinge_mode": "constant_ratio",
                }
            },
        }
        vertical_winglet = {
            "id": "wl-1",
            "name": "Winglet",
            "type": "org.setuav.core:tip-cap",
            "attach_to": "wing-1",
            "parameters": {
                "geometry": {
                    "anchor": "wing_tip",
                    "type": "winglet",
                    "winglet_height": 80.0,
                    "match_wing_tangent": False,
                    "cant_root": 0.0,
                    "cant_tip": 90.0,
                    "blend_radius": 20.0,
                    "le_sweep_root": 20.0,
                    "le_sweep_tip": 45.0,
                    "le_curvature": 0.0,
                    "te_sweep_root": 10.0,
                    "te_sweep_tip": 20.0,
                    "te_curvature": 0.0,
                    "toe_root": 0.0,
                    "toe_tip": -2.0,
                    "root_chord_scale": 1.0,
                    "tip_chord_scale": 0.35,
                    "tip_thickness_scale": 0.7,
                }
            },
        }
        engine = AeroSandboxEngine()
        base_ap = engine._build_airplane([wing, aileron])
        wl_ap = engine._build_airplane([wing, aileron, vertical_winglet])

        # Reference dimensions stay anchored to the base wing (excluding the winglet).
        self.assertAlmostEqual(wl_ap.s_ref, base_ap.s_ref, places=6)
        self.assertAlmostEqual(wl_ap.b_ref, base_ap.b_ref, places=6)
        self.assertAlmostEqual(wl_ap.c_ref, base_ap.c_ref, places=6)

        asb_wing = wl_ap.wings[0]
        # Vertical winglet stations must not collapse onto a single eta and must rise in +Z.
        self.assertGreater(len(asb_wing.xsecs), len(base_ap.wings[0].xsecs) + 1)
        self.assertGreater(float(asb_wing.xsecs[-1].xyz_le[2]), 0.06)

        # Aileron span stays strictly on the main wing (0.55..0.95 of 0.70 m -> 0.385..0.665 m).
        ail_spans = [
            (float(x0.xyz_le[1]), float(x1.xyz_le[1]))
            for x0, x1 in zip(asb_wing.xsecs[:-1], asb_wing.xsecs[1:], strict=True)
            if any(cs.name == "Aileron" for cs in x0.control_surfaces)
        ]
        self.assertEqual(len(ail_spans), 1)
        self.assertAlmostEqual(ail_spans[0][0], 0.385, places=4)
        self.assertAlmostEqual(ail_spans[0][1], 0.665, places=4)

        result = engine.analyze(
            [wing, aileron, vertical_winglet],
            FlightCondition(velocity=20.0, alpha=2.0, sweep_steps=1),
            method=AnalysisMethod.VLM,
            include_stability=False,
        )
        self.assertTrue(result.polar_points[0].converged)

    def test_root_fairing_option_a_keeps_root_chord_inside_fuselage_and_clean_reference(
        self,
    ) -> None:
        """Option-A root fairing keeps main-wing chord inside the body wall and clean s_ref."""
        fuselage = {
            "id": "fuse-1",
            "name": "Fuselage",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "loft": {"method": "ruled"},
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "ellipse",
                                        "width": 100.0,
                                        "height": 100.0,
                                    },
                                },
                                {
                                    "position": {"x": 800.0, "y": 0.0, "z": 0.0},
                                    "profile": {
                                        "type": "ellipse",
                                        "width": 100.0,
                                        "height": 100.0,
                                    },
                                },
                            ],
                        }
                    ]
                }
            },
        }
        wing = {
            "id": "wing-1",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "attach_to": "fuse-1",
            "transform": {"position": {"x": 300.0, "y": 70.0, "z": 0.0}},
            "mirror": "XZ",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 230.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 28.0, "y": 630.0, "z": 0.0},
                            "chord": 170.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        fairing = {
            "id": "rf-1",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "wing-1",
            "parameters": {
                "geometry": {
                    "anchor": "wing_root",
                    "type": "fairing",
                    "blend_span": 45.0,
                    "thickness_scale": 1.0,
                    "le": {"extension": 0.1, "angle_deg": 90.0, "fullness": 0.7, "z_offset": 0.0},
                    "te": {"extension": 0.5, "angle_deg": 90.0, "fullness": 0.7, "z_offset": -5.0},
                }
            },
        }
        straight_fairing = {
            "id": "rf-1",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": "wing-1",
            "parameters": {"geometry": {"type": "straight", "direction": "horizontal"}},
        }
        engine = AeroSandboxEngine()
        ap_fairing = engine._build_airplane([fuselage, wing, fairing])
        ap_straight = engine._build_airplane([fuselage, wing, straight_fairing])

        asb_wing = ap_fairing.wings[0]
        # Inside fuselage at centerline Y=0: constant main-wing root chord (230 mm) and 0 twist,
        # NOT the buried 368 mm CAD fairing chord.
        self.assertAlmostEqual(float(asb_wing.xsecs[0].xyz_le[1]), 0.0, places=5)
        self.assertAlmostEqual(float(asb_wing.xsecs[0].chord), 0.230, places=4)
        self.assertAlmostEqual(float(asb_wing.xsecs[0].twist), 0.0, places=4)

        # At fuselage wall (Y = 0.050 m), exposed fairing blend chord is present (> 230 mm, < 300 mm).
        wall_xsec = asb_wing.xsecs[1]
        self.assertAlmostEqual(float(wall_xsec.xyz_le[1]), 0.050, places=3)
        self.assertGreater(float(wall_xsec.chord), 0.235)
        self.assertLess(float(wall_xsec.chord), 0.300)

        # Reference s_ref / b_ref / c_ref match the straight carry-through base wing (no inflation).
        self.assertAlmostEqual(ap_fairing.s_ref, ap_straight.s_ref, places=6)
        self.assertAlmostEqual(ap_fairing.b_ref, ap_straight.b_ref, places=6)
        self.assertAlmostEqual(ap_fairing.c_ref, ap_straight.c_ref, places=6)


if __name__ == "__main__":
    unittest.main()
