"""The wings AeroSandbox gets have the sections the 3D model draws."""

from __future__ import annotations

import math
import unittest
from typing import Any

import numpy as np

from plugins.aerodynamics.engine.aerosandbox_engine import AeroSandboxEngine
from plugins.aerodynamics.engine.base import AnalysisMethod, FlightCondition
from plugins.geometry.engine.lifting_surface_root_fairing import new_root_fairing_geometry
from plugins.geometry.engine.lifting_surface_tips import new_tip_cap_geometry


def _surface(
    *,
    mirror: str | None = None,
    position: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
    chord: float = 200.0,
    tip_twist: float = 0.0,
    airfoil: str = "0012",
) -> dict[str, Any]:
    return {
        "id": "surface",
        "type": "org.setuav.core:lifting-surface",
        **({"mirror": mirror} if mirror else {}),
        "transform": {
            "position": dict(zip("xyz", position, strict=True)),
            "rotation": dict(zip(("roll", "pitch", "yaw"), rotation, strict=True)),
        },
        "parameters": {
            "geometry": {
                "twist_location": 0.25,
                "profiles": [
                    {
                        "position": {"x": 0.0, "y": y, "z": 0.0},
                        "chord": chord,
                        "rotation": {"x": 0.0, "y": twist, "z": 0.0},
                        "airfoil": airfoil,
                    }
                    for y, twist in ((0.0, 0.0), (600.0, tip_twist))
                ],
            }
        },
    }


def _wings(*components: dict[str, Any]) -> list[Any]:
    return AeroSandboxEngine()._build_airplane(list(components)).wings


def _edges(wing: Any) -> tuple[np.ndarray, np.ndarray]:
    count = range(len(wing.xsecs))
    return (
        np.array([wing._compute_xyz_le_of_WingXSec(i) for i in count]),
        np.array([wing._compute_xyz_te_of_WingXSec(i) for i in count]),
    )


class WingSectionTests(unittest.TestCase):
    def test_the_pitch_of_an_upright_fin_is_no_incidence_and_its_yaw_is(self) -> None:
        for rotation, twist in (((90.0, 5.0, 0.0), 0.0), ((90.0, 0.0, 5.0), 5.0)):
            with self.subTest(rotation=rotation):
                (fin,) = _wings(_surface(rotation=rotation))
                for section in fin.xsecs:
                    self.assertAlmostEqual(abs(section.twist), twist, places=6)

    def test_a_v_tail_takes_the_part_of_its_pitch_across_its_span(self) -> None:
        (tail,) = _wings(_surface(mirror="XZ", rotation=(45.0, 5.0, 0.0)))
        # Pitching the tail nose up lowers its span's angle in the YZ plane a little.
        pitch = math.radians(5.0)
        lean = math.atan(math.cos(pitch))
        expected = math.degrees(math.asin(math.sin(pitch) * math.cos(lean)))
        self.assertAlmostEqual(tail.xsecs[0].twist, expected, places=6)

    def test_a_twisted_tip_turns_about_its_quarter_chord(self) -> None:
        (wing,) = _wings(_surface(tip_twist=10.0))
        leading, trailing = _edges(wing)
        turn = math.radians(10.0)
        np.testing.assert_allclose(
            leading[-1], (0.05 * (1.0 - math.cos(turn)), 0.6, 0.05 * math.sin(turn)), atol=1e-9
        )
        np.testing.assert_allclose(
            trailing[-1],
            (0.05 + 0.15 * math.cos(turn), 0.6, -0.15 * math.sin(turn)),
            atol=1e-3,
        )

    def test_each_mirror_plane_reflects_the_wing(self) -> None:
        for plane, sign in (("XY", (1, 1, -1)), ("YZ", (-1, 1, 1))):
            with self.subTest(plane=plane):
                right, left = _wings(
                    _surface(
                        mirror=plane,
                        position=(400.0, 100.0, 80.0),
                        rotation=(0.0, 3.0, 0.0),
                        chord=150.0,
                        airfoil="4412",
                    )
                )
                edges = [edge * np.array(sign) for edge in _edges(right)]
                if plane == "XY":
                    # The span runs the other way, which puts the upper side below.
                    edges = [edge[::-1] for edge in edges]
                    camber = right.mesh_body(method="quad")[0] * np.array(sign)
                    drawn = left.mesh_body(method="quad")[0]
                    np.testing.assert_allclose(drawn.min(axis=0), camber.min(axis=0), atol=1e-9)
                    np.testing.assert_allclose(drawn.max(axis=0), camber.max(axis=0), atol=1e-9)
                else:
                    # The air meets the reflected trailing edge first.
                    edges.reverse()
                np.testing.assert_allclose(_edges(left), edges, atol=1e-9)

    def test_a_wing_mirrored_front_to_back_lifts_with_both_halves(self) -> None:
        condition = FlightCondition(velocity=20.0, alpha=3.0, sweep_steps=1)

        def lift(mirror: str | None) -> float:
            surface = _surface(mirror=mirror, position=(400.0, 0.0, 0.0), chord=150.0)
            result = AeroSandboxEngine().analyze([surface], condition, method=AnalysisMethod.VLM)
            return result.polar_points[0].lift

        # One is in the other's downwash.
        self.assertGreater(lift("YZ"), 1.3 * lift(None))

    def test_a_winglet_and_a_blend_are_as_thick_as_drawn(self) -> None:
        def attached(kind: str, geometry: dict[str, Any]) -> dict[str, Any]:
            return {
                "id": kind,
                "type": f"org.setuav.core:{kind}",
                "attach_to": "surface",
                "parameters": {"geometry": geometry},
            }

        winglet = {**new_tip_cap_geometry("winglet"), "tip_thickness_scale": 0.7}
        blend = {**new_root_fairing_geometry("fairing"), "thickness_scale": 2.0}
        (wing,) = _wings(
            _surface(mirror="XZ", position=(0.0, 60.0, 0.0)),
            attached("tip-cap", winglet),
            attached("root-fairing", blend),
        )
        thickness = [section.airfoil.max_thickness() * section.chord for section in wing.xsecs]
        self.assertAlmostEqual(wing.xsecs[-1].airfoil.max_thickness(), 0.12 * 0.7, delta=1e-3)
        # The blend is twice as high at the plane as the 24 mm root, whatever its chord.
        self.assertAlmostEqual(max(thickness), 0.048, delta=1e-3)


if __name__ == "__main__":
    unittest.main()
