"""Unit tests for geometry-derived physical envelope computation and synchronization."""

from __future__ import annotations

import math
import unittest
from copy import deepcopy
from typing import Any

from plugins.geometry.engine.airfoil import AIRFOILS_DATA_DIR, parse_airfoil_dat
from plugins.geometry.engine.envelope import (
    GEOMETRY_COMPONENT_TYPES,
    compute_geometry_envelope,
    sync_component_envelope,
)
from plugins.geometry.engine.section_outline import sample_profile
from setuav_studio.ui.editor.envelope import EnvelopeEditor
from setuav_studio.ui.style.theme import table_header_height, table_row_height
from tests._common import get_qapp, studio_api_with_ui, table_item


def _sample_wing(mirror: bool = True) -> dict[str, Any]:
    return {
        "id": "test-wing",
        "name": "Test Wing",
        "type": "org.setuav.core:lifting-surface",
        **({"mirror": "XZ"} if mirror else {}),
        "parameters": {
            "geometry": {
                "sweep_location": 0.0,
                "twist_location": 0.25,
                "section_align": "xz",
                "planform": {"active_drivers": ["span", "root_chord", "tip_chord"]},
                "root": {"chord": 200.0, "airfoil": "2412"},
                "sections": [
                    {
                        "span": 600.0,
                        "sweep": math.degrees(math.atan(50.0 / 600.0)),
                        "dihedral": math.degrees(math.atan(30.0 / 600.0)),
                        "twist": 0.0,
                        "tip": {"chord": 100.0, "airfoil": "2412"},
                    },
                ],
                "profiles": [
                    {
                        "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                        "chord": 200.0,
                        "airfoil": "2412",
                    },
                    {
                        "position": {"x": 50.0, "y": 600.0, "z": 30.0},
                        "chord": 100.0,
                        "airfoil": "2412",
                    },
                ],
            }
        },
    }


def _clark_y_airfoil() -> dict[str, Any]:
    _, points = parse_airfoil_dat((AIRFOILS_DATA_DIR / "clarky.dat").read_text(encoding="utf-8"))
    return {"type": "coordinates", "name": "Clark-Y", "points": [[x, z] for x, z in points]}


def _sample_fuselage() -> dict[str, Any]:
    return {
        "id": "test-fuse",
        "name": "Test Fuselage",
        "type": "org.setuav.core:fuselage",
        "parameters": {
            "geometry": {
                "segments": [
                    {
                        "tag": "main",
                        "sections": [
                            {
                                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "profile": {"type": "circle", "diameter": 40.0},
                            },
                            {
                                "position": {"x": 300.0, "y": 0.0, "z": 0.0},
                                "profile": {"type": "circle", "diameter": 120.0},
                            },
                            {
                                "position": {"x": 800.0, "y": 0.0, "z": 10.0},
                                "profile": {"type": "circle", "diameter": 30.0},
                            },
                        ],
                    }
                ]
            }
        },
    }


def _ruled_body(segments: list[list[tuple[float, float]]]) -> dict[str, Any]:
    """A fuselage of straight segments through circles at ``(x, diameter)``, 0 a point."""
    return {
        "id": "body",
        "type": "org.setuav.core:fuselage",
        "parameters": {
            "geometry": {
                "segments": [
                    {
                        "tag": f"s{index}",
                        "loft": {"method": "ruled"},
                        "sections": [
                            {
                                "position": {"x": x, "y": 0.0, "z": 0.0},
                                "profile": {"type": "circle", "diameter": diameter}
                                if diameter
                                else {"type": "point"},
                            }
                            for x, diameter in segment
                        ],
                    }
                    for index, segment in enumerate(segments)
                ]
            }
        },
    }


def _sample_control_surface(parent_id: str = "test-wing") -> dict[str, Any]:
    return {
        "id": "test-aileron",
        "name": "Test Aileron",
        "type": "org.setuav.core:control-surface",
        "attach_to": parent_id,
        "parameters": {
            "geometry": {
                "type": "aileron",
                "sizing_mode": "area_chord",
                "span_start": 200.0,
                "span_end": 500.0,
                "chord": 45.0,
                "chord_fraction": 0.25,
            }
        },
    }


class GeometryEnvelopeTests(unittest.TestCase):
    def test_geometry_component_types_set(self) -> None:
        self.assertIn("org.setuav.core:lifting-surface", GEOMETRY_COMPONENT_TYPES)
        self.assertIn("org.setuav.core:fuselage", GEOMETRY_COMPONENT_TYPES)
        self.assertIn("org.setuav.core:control-surface", GEOMETRY_COMPONENT_TYPES)

    def test_mirrored_lifting_surface_envelope(self) -> None:
        wing = _sample_wing(mirror=True)
        env = compute_geometry_envelope(wing, symmetric=True)
        self.assertIsNotNone(env)
        assert env is not None

        self.assertEqual(env["shape"], "box")
        size = env["size_mm"]
        offset = env["offset_mm"]

        # The size covers both halves; the centroid is of the modelled one, as the
        # mass balance reflects it.
        self.assertAlmostEqual(size["y"], 1200.0, delta=5.0)
        one_half = compute_geometry_envelope(_sample_wing(mirror=False))
        assert one_half is not None
        self.assertEqual(offset, one_half["offset_mm"])
        self.assertEqual(env["unit_inertia"], one_half["unit_inertia"])
        self.assertAlmostEqual(env["volume_mm3"], 2.0 * one_half["volume_mm3"], delta=0.2)

        # X size covers root chord (200) plus sweep (50 + 100)
        self.assertGreaterEqual(size["x"], 200.0)
        self.assertGreater(offset["x"], 0.0)

        # Z size covers dihedral (30) plus airfoil thickness (~24)
        self.assertGreaterEqual(size["z"], 30.0)

    def test_non_mirrored_lifting_surface_envelope(self) -> None:
        fin = _sample_wing(mirror=False)
        env = compute_geometry_envelope(fin)
        self.assertIsNotNone(env)
        assert env is not None

        self.assertEqual(env["shape"], "box")
        size = env["size_mm"]
        offset = env["offset_mm"]

        # Non-mirrored: Y spans from 0 to 600 mm
        self.assertAlmostEqual(size["y"], 600.0, delta=5.0)
        # Trapezoidal panel volumetric centroid shifts towards the root chord (200 vs 100 mm)
        self.assertAlmostEqual(offset["y"], 235.7, delta=2.0)
        self.assertGreater(env["volume_mm3"], 0.0)
        self.assertIn("unit_inertia", env)
        self.assertEqual(len(env["slices"]), 1)
        self.assertIn("sections", env)
        self.assertEqual(len(env["sections"]), 2)
        sec0 = env["sections"][0]
        self.assertIn("corners_3d", sec0)
        self.assertEqual(len(sec0["corners_3d"]), 4)
        # Root chord 200 mm with NACA 2412: actual bounds should enclose camber
        z_b = sec0["z_bounds_mm"]
        self.assertLess(z_b[0], 0.0)
        self.assertGreater(z_b[1], 0.0)
        self.assertGreater(sec0["thickness_mm"], 20.0)

    def test_lifting_surface_clark_y_bounds(self) -> None:
        clark_y = _clark_y_airfoil()
        wing = {
            "id": "clark-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 300.0,
                            "airfoil": clark_y,
                        },
                        {
                            "position": {"x": 0.0, "y": 500.0, "z": 0.0},
                            "chord": 300.0,
                            "airfoil": clark_y,
                        },
                    ],
                }
            },
        }
        env = compute_geometry_envelope(wing)
        self.assertIsNotNone(env)
        assert env is not None
        sec = env["sections"][0]
        self.assertIn("corners_3d", sec)
        # Clark-Y has asymmetric camber: top rises much higher than bottom
        z_b = sec["z_bounds_mm"]
        self.assertAlmostEqual(z_b[0], -9.08, delta=1.0)
        self.assertAlmostEqual(z_b[1], 27.48, delta=1.0)
        self.assertAlmostEqual(sec["thickness_mm"], 36.56, delta=1.0)

    def test_fuselage_envelope(self) -> None:
        fuse = _sample_fuselage()
        env = compute_geometry_envelope(fuse)
        self.assertIsNotNone(env)
        assert env is not None

        self.assertEqual(env["shape"], "trapezoid")
        size = env["size_mm"]
        offset = env["offset_mm"]

        # Length from 0 to 800 mm
        self.assertAlmostEqual(size["x"], 800.0, delta=2.0)
        # The skin's centroid, not halfway: the thin tail has less skin than the front.
        self.assertLess(offset["x"], 395.0)
        self.assertGreater(offset["x"], 340.0)

        # The skin swells past the 120 mm section, as in the solid setuav-cad builds.
        self.assertAlmostEqual(size["y"], 124.31, delta=0.1)
        self.assertAlmostEqual(size["z"], 124.57, delta=0.1)
        self.assertAlmostEqual(offset["y"], 0.0, delta=1.0)
        self.assertGreater(env["volume_mm3"], 0.0)
        self.assertIn("unit_inertia", env)
        self.assertIn("sections", env)
        self.assertEqual(len(env["sections"]), 3)
        self.assertEqual(env["sections"][0]["station_x_mm"], 0.0)
        self.assertEqual(env["sections"][1]["station_x_mm"], 300.0)
        self.assertEqual(env["sections"][2]["station_x_mm"], 800.0)

    def test_a_body_is_a_shell_of_its_drawn_skin(self) -> None:
        """A closed cylinder and cone against the formulas of their thin shells."""
        radius, length = 50.0, 400.0
        side, end = 2.0 * math.pi * radius * length, math.pi * radius**2
        area = side + 2.0 * end
        ixx = (side * radius**2 + 2.0 * end * radius**2 / 2.0) / area / 1e6
        iyy = (
            (
                side * (radius**2 / 2.0 + length**2 / 12.0)
                + 2.0 * end * (radius**2 / 4.0 + length**2 / 4.0)
            )
            / area
            / 1e6
        )
        whole = _ruled_body([[(0.0, 100.0), (400.0, 100.0)]])
        # Where two segments meet there is no wall.
        joined = _ruled_body([[(0.0, 100.0), (100.0, 100.0)], [(100.0, 100.0), (400.0, 100.0)]])
        for body in (whole, joined):
            env = compute_geometry_envelope(body)
            assert env is not None
            self.assertAlmostEqual(env["volume_mm3"], end * length, delta=0.001 * end * length)
            self.assertEqual(env["offset_mm"], {"x": 200.0, "y": 0.0, "z": 0.0})
            self.assertAlmostEqual(env["unit_inertia"]["ixx"], ixx, delta=0.001 * ixx)
            self.assertAlmostEqual(env["unit_inertia"]["iyy"], iyy, delta=0.001 * iyy)
            self.assertAlmostEqual(env["unit_inertia"]["izz"], iyy, delta=0.001 * iyy)

        cone = compute_geometry_envelope(_ruled_body([[(0.0, 0.0), (300.0, 100.0)]]))
        assert cone is not None
        slant = math.pi * radius * math.hypot(300.0, radius)
        centroid = (slant * 200.0 + end * 300.0) / (slant + end)
        self.assertAlmostEqual(cone["offset_mm"]["x"], centroid, delta=0.1)

    def test_a_body_without_a_surface_has_no_volume(self) -> None:
        for sections in ([(0.0, 100.0), (0.0, 100.0)], [(0.0, 0.0), (300.0, 0.0)]):
            env = compute_geometry_envelope(_ruled_body([sections]))
            assert env is not None
            self.assertEqual(env["volume_mm3"], 0.0)
            self.assertEqual(env["offset_mm"]["x"], sections[1][0] / 2.0)
            self.assertEqual(set(env["unit_inertia"].values()), {0.0})

    def test_a_smooth_body_is_measured_as_drawn(self) -> None:
        """Straight lines between these sections would hold two thirds of the volume."""
        body = _ruled_body([[(0.0, 0.0), (300.0, 100.0), (600.0, 0.0)]])
        straight = compute_geometry_envelope(body)
        body["parameters"]["geometry"]["segments"][0]["loft"] = {"method": "smooth"}
        smooth = compute_geometry_envelope(body)
        assert straight is not None and smooth is not None
        self.assertGreater(smooth["volume_mm3"], 1.3 * straight["volume_mm3"])

    def test_control_surface_envelope(self) -> None:
        parent = _sample_wing()
        cs = _sample_control_surface()
        env = compute_geometry_envelope(cs, parent)
        self.assertIsNotNone(env)
        assert env is not None

        self.assertEqual(env["shape"], "box")
        size = env["size_mm"]
        offset = env["offset_mm"]

        # Span from 200 to 500 mm -> width 300 mm. The wing tapers, so the section
        # area at 500 mm is 0.49 of that at 200 mm and the volume centroid of the
        # prismatoid sits 0.442 of the span out: y = 200 + 0.442 * 300.
        self.assertAlmostEqual(size["y"], 300.0, delta=1.0)
        self.assertAlmostEqual(offset["y"], 332.5, delta=0.5)

        # Size covers control surface chord plus sweep (from 125.7 to 183.3 mm -> ~57.7 mm)
        self.assertAlmostEqual(size["x"], 57.7, delta=1.0)
        # Offset X placed towards trailing edge of parent root chord
        self.assertGreater(offset["x"], 100.0)
        self.assertIn("sections", env)
        self.assertEqual(len(env["sections"]), 2)
        self.assertIn("corners_3d", env["sections"][0])

    def test_mirrored_control_surface_inertia_covers_both_halves(self) -> None:
        from setuav_studio.utilities.mass_balance import (
            resolve_component_intrinsic_mass_properties,
        )

        wing = _sample_wing(mirror=True)
        single = _sample_control_surface()
        single["parameters"]["geometry"]["symmetry_mode"] = "none"
        one_side = compute_geometry_envelope(single, wing)
        mirrored_cs = _sample_control_surface()
        pair = compute_geometry_envelope(mirrored_cs, wing)
        assert one_side is not None and pair is not None

        # Envelope stores single-side unit inertia; mass_balance resolves the
        # mirrored pair so there is no double-counting of the Steiner shift.
        self.assertEqual(pair["unit_inertia"], one_side["unit_inertia"])

        single["mass"] = 1000.0
        single["envelope"] = one_side
        mirrored_cs["mass"] = 1000.0
        mirrored_cs["envelope"] = pair

        single_props = resolve_component_intrinsic_mass_properties(single["id"], [wing, single])
        pair_props = resolve_component_intrinsic_mass_properties(
            mirrored_cs["id"], [wing, mirrored_cs]
        )

        # The halves mirror in y = 0: their y offset adds m * cg_y^2 to ixx and
        # izz by the parallel axis theorem, and the ixy and iyz products cancel.
        cg_y_m = single_props.cg_body_m[1]
        cg_y_sq = cg_y_m**2
        half = single_props.inertia_local_kg_m2
        both = pair_props.inertia_local_kg_m2
        self.assertAlmostEqual(pair_props.cg_body_m[1], 0.0, places=9)
        self.assertAlmostEqual(both.ixx, half.ixx + cg_y_sq, places=7)
        self.assertAlmostEqual(both.izz, half.izz + cg_y_sq, places=7)
        self.assertAlmostEqual(both.iyy, half.iyy, places=7)
        self.assertAlmostEqual(both.ixz, half.ixz, places=7)
        self.assertAlmostEqual(both.ixy, 0.0, places=9)
        self.assertAlmostEqual(both.iyz, 0.0, places=9)

    def test_control_surface_mass_properties_follow_its_section(self) -> None:
        wing = {
            "id": "rect-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0, "y": y, "z": 0}, "chord": 200.0, "airfoil": "0012"}
                        for y in (0.0, 600.0)
                    ],
                }
            },
        }
        control = _sample_control_surface("rect-wing")
        env = compute_geometry_envelope(control, wing)
        assert env is not None
        hinge = env["sections"][0]["x_bounds_mm"][0] / 200.0

        # Aft NACA 0012 section from the hinge, integrated from the thickness formula.
        def half_thickness(x: float) -> float:
            return 0.6 * (
                0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4
            )

        steps = 4000
        stations = [hinge + (1.0 - hinge) * (k + 0.5) / steps for k in range(steps)]
        width = (1.0 - hinge) / steps
        area = sum(2.0 * half_thickness(x) for x in stations) * width * 200.0**2
        centroid = sum(x * 2.0 * half_thickness(x) for x in stations) * width * 200.0**3 / area

        self.assertAlmostEqual(env["volume_mm3"], area * 300.0, delta=0.03 * area * 300.0)
        self.assertAlmostEqual(env["offset_mm"]["x"], centroid, delta=2.0)
        self.assertAlmostEqual(env["offset_mm"]["y"], 350.0, delta=0.1)

    def test_polygon_section_bbox_is_measured_from_profile(self) -> None:
        fuse = _sample_fuselage()
        sections = fuse["parameters"]["geometry"]["segments"][0]["sections"]
        profile = {
            "type": "polygon",
            "vertices": [
                {"y": -30.0, "z": -20.0, "radius": 0.0},
                {"y": 50.0, "z": -20.0, "radius": 0.0},
                {"y": 10.0, "z": 80.0, "radius": 0.0},
            ],
        }
        sections[1]["profile"] = profile
        env = compute_geometry_envelope(fuse)
        assert env is not None
        bbox = env["sections"][1]

        # Bounds are those of the lofted outline, which is off-centre in both axes
        outline = sample_profile(profile)
        ys = [p[0] for p in outline]
        zs = [p[1] for p in outline]
        self.assertAlmostEqual(min(ys), -30.0, delta=2.0)
        self.assertAlmostEqual(max(zs), 80.0, delta=5.0)
        self.assertEqual(bbox["y_bounds_mm"], [round(min(ys), 2), round(max(ys), 2)])
        self.assertEqual(bbox["z_bounds_mm"], [round(min(zs), 2), round(max(zs), 2)])

    def test_invalid_fuselage_profile_raises(self) -> None:
        fuse = _sample_fuselage()
        sections = fuse["parameters"]["geometry"]["segments"][0]["sections"]
        sections[1]["profile"] = {"type": "hexagon", "width": 120.0}
        with self.assertRaises(ValueError):
            compute_geometry_envelope(fuse)

    def test_non_positive_chord_raises(self) -> None:
        wing = _sample_wing()
        wing["parameters"]["geometry"]["profiles"][1]["chord"] = 0.0
        with self.assertRaisesRegex(ValueError, "chord must be positive"):
            compute_geometry_envelope(wing)

    def test_lifting_surface_without_two_profiles_has_no_envelope(self) -> None:
        wing = _sample_wing()
        wing["parameters"]["geometry"]["profiles"] = wing["parameters"]["geometry"]["profiles"][:1]
        self.assertIsNone(compute_geometry_envelope(wing))

    def test_control_surface_without_parent_surface_has_no_envelope(self) -> None:
        cs = _sample_control_surface()
        self.assertIsNone(compute_geometry_envelope(cs))
        self.assertIsNone(compute_geometry_envelope(cs, _sample_fuselage()))
        self.assertFalse(sync_component_envelope(cs))
        self.assertNotIn("envelope", cs)

    def test_unsupported_component_returns_none(self) -> None:
        motor = {"id": "motor-1", "type": "org.setuav.core:motor"}
        self.assertIsNone(compute_geometry_envelope(motor))

    def test_sync_component_envelope(self) -> None:
        wing = _sample_wing()
        self.assertNotIn("envelope", wing)

        # First sync adds envelope
        changed = sync_component_envelope(wing)
        self.assertTrue(changed)
        self.assertIn("envelope", wing)
        self.assertEqual(wing["envelope"]["shape"], "box")

        # Second sync without changes returns False
        changed_again = sync_component_envelope(wing)
        self.assertFalse(changed_again)

    def test_geometry_envelopes_follow_every_change(self) -> None:
        from pathlib import Path

        from plugins.geometry.plugin import AirframeDesignPlugin
        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument

        api = StudioAPI()
        wing = _sample_wing()
        cs = _sample_control_surface()
        api._host.set_project(ProjectDocument(Path("t.suav"), {"components": [wing, cs]}))
        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(plugin.deactivate, api)
        self.assertIn("envelope", wing)
        self.assertIn("envelope", cs)
        wing_size = dict(wing["envelope"]["size_mm"])
        cs_size = dict(cs["envelope"]["size_mm"])

        def scale_chords() -> None:
            geometry = wing["parameters"]["geometry"]
            for profile in (geometry["root"], *(s["tip"] for s in geometry["sections"])):
                profile["chord"] = 2.0 * float(profile["chord"])

        # Editing the wing re-derives the wing and the control surface cut from it.
        api.edit_component(wing, "Scale chords", scale_chords)
        self.assertGreater(wing["envelope"]["size_mm"]["x"], wing_size["x"])
        self.assertGreater(cs["envelope"]["size_mm"]["x"], cs_size["x"])

        api.undo()
        self.assertEqual(wing["envelope"]["size_mm"], wing_size)
        self.assertEqual(cs["envelope"]["size_mm"], cs_size)

    def test_products_of_inertia_follow_positive_integral_convention(self) -> None:
        # InertiaTensor stores Ixy = +int(x*y dm), Ixz = +int(x*z dm), Iyz = +int(y*z dm)
        # (with minus signs applied in InertiaTensor.as_matrix()).
        # 1. A fuselage that slopes upward along +X/+Z.
        sloped_fuse = {
            "id": "sloped-fuse",
            "type": "org.setuav.core:fuselage",
            "parameters": {
                "geometry": {
                    "segments": [
                        {
                            "tag": "main",
                            "sections": [
                                {
                                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                                {
                                    "position": {"x": 100.0, "y": 0.0, "z": 0.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                                {
                                    "position": {"x": 200.0, "y": 0.0, "z": 100.0},
                                    "profile": {"type": "circle", "diameter": 100.0},
                                },
                            ],
                        }
                    ]
                }
            },
        }
        fuse_env = compute_geometry_envelope(sloped_fuse)
        assert fuse_env is not None
        self.assertGreater(fuse_env["unit_inertia"]["ixz"], 0.001)

        # 2. Two equal-volume wing panels swept aft (+X) with positive dihedral (+Z):
        #    a prism 200 mm aft and 100 mm up over 1000 mm of span.
        def swept_wing(mirror: bool) -> dict[str, Any]:
            return {
                "id": "swept-wing",
                "type": "org.setuav.core:lifting-surface",
                **({"mirror": "XZ"} if mirror else {}),
                "parameters": {
                    "geometry": {
                        "profiles": [
                            {
                                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                                "chord": 100.0,
                                "airfoil": "0012",
                            },
                            {
                                "position": {"x": 100.0, "y": 500.0, "z": 50.0},
                                "chord": 100.0,
                                "airfoil": "0012",
                            },
                            {
                                "position": {"x": 200.0, "y": 1000.0, "z": 100.0},
                                "chord": 100.0,
                                "airfoil": "0012",
                            },
                        ],
                    }
                },
            }

        single_env = compute_geometry_envelope(swept_wing(mirror=False))
        assert single_env is not None
        self.assertAlmostEqual(single_env["unit_inertia"]["ixy"], 0.2 * 1.0 / 12.0, places=6)
        self.assertAlmostEqual(single_env["unit_inertia"]["ixz"], 0.2 * 0.1 / 12.0, places=6)
        self.assertAlmostEqual(single_env["unit_inertia"]["iyz"], 1.0 * 0.1 / 12.0, places=6)

        # Without the profile in the middle the wing is the same.
        whole = swept_wing(mirror=False)
        del whole["parameters"]["geometry"]["profiles"][1]
        whole_env = compute_geometry_envelope(whole)
        assert whole_env is not None
        self.assertEqual(whole_env["unit_inertia"], single_env["unit_inertia"])

    def test_a_mirrored_fin_balances_at_half_its_height(self) -> None:
        from setuav_studio.utilities.mass_balance import (
            resolve_component_intrinsic_mass_properties,
        )

        fin: dict[str, Any] = {
            "id": "fin",
            "type": "org.setuav.core:lifting-surface",
            "mirror": "XZ",
            "mass": 100.0,
            "transform": {
                "position": {"x": 0.0, "y": 300.0, "z": 0.0},
                "rotation": {"roll": 90.0},
            },
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": y, "z": 0.0},
                            "chord": 120.0,
                            "airfoil": "0012",
                        }
                        for y in (0.0, 200.0)
                    ]
                }
            },
        }
        sync_component_envelope(fin, symmetric=True)
        properties = resolve_component_intrinsic_mass_properties("fin", [fin])
        self.assertAlmostEqual(properties.cg_body_m[1], 0.0, places=6)
        self.assertAlmostEqual(properties.cg_body_m[2], 0.1, places=4)
        # In the fin's own axes: about its chord the height and the 300 mm to the plane
        # count, about its span only the 300 mm, and across it only the height.
        inertia = properties.inertia_local_kg_m2
        height = 0.1 * 0.2**2 / 12.0
        self.assertAlmostEqual(inertia.ixx, height + 0.1 * 0.3**2, delta=1e-5)
        self.assertAlmostEqual(inertia.iyy, 0.1 * 0.3**2, delta=1e-4)
        self.assertAlmostEqual(inertia.izz, height, delta=1e-4)


class EnvelopeEditorUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()

    def test_geometry_envelope_is_read_only_with_integrated_volume(self) -> None:
        from pathlib import Path

        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument

        api = StudioAPI()
        fuse = _sample_fuselage()
        sync_component_envelope(fuse)
        doc = ProjectDocument(Path("test.suav"), {"components": [fuse]})
        api._host.set_project(doc)

        editor = EnvelopeEditor(api, fuse)
        assert editor.shape_combo is not None
        self.assertEqual(editor.shape_combo.currentData(), "trapezoid")
        self.assertFalse(editor.shape_combo.isEnabled())
        self.assertFalse(editor.dimension_spins["x"].isEnabled())
        self.assertAlmostEqual(editor.volume_value(), fuse["envelope"]["volume_mm3"], places=1)

    def test_defined_envelope_volume_follows_its_shape(self) -> None:
        import math
        from pathlib import Path

        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument

        api = StudioAPI()
        battery = {
            "id": "battery",
            "type": "org.setuav.core:battery",
            "envelope": {
                "shape": "box",
                "size_mm": {"x": 140.0, "y": 45.0, "z": 30.0},
                "offset_mm": {"x": 70.0, "y": 0.0, "z": 0.0},
            },
        }
        doc = ProjectDocument(Path("test.suav"), {"components": [battery]})
        api._host.set_project(doc)

        editor = EnvelopeEditor(api, battery)
        assert editor.shape_combo is not None
        self.assertTrue(editor.shape_combo.isEnabled())
        self.assertEqual(editor.shape_combo.findData("trapezoid"), -1)
        box_volume = 140.0 * 45.0 * 30.0
        self.assertAlmostEqual(editor.volume_value(), box_volume, places=1)

        editor.shape_combo.setCurrentIndex(editor.shape_combo.findData("cylinder"))
        self.assertEqual(battery["envelope"]["shape"], "cylinder")
        self.assertAlmostEqual(editor.volume_value(), box_volume * math.pi / 4.0, delta=1.0)

        editor.shape_combo.setCurrentIndex(editor.shape_combo.findData("sphere"))
        self.assertAlmostEqual(editor.volume_value(), box_volume * math.pi / 6.0, delta=1.0)

    def test_envelope_volume_is_shown_in_the_active_volume_unit(self) -> None:
        from pathlib import Path

        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument
        from setuav_studio.units import get_unit_manager

        api = StudioAPI()
        battery = {
            "id": "battery",
            "type": "org.setuav.core:battery",
            "envelope": {
                "shape": "box",
                "size_mm": {"x": 140.0, "y": 45.0, "z": 30.0},
                "offset_mm": {"x": 70.0, "y": 0.0, "z": 0.0},
            },
        }
        doc = ProjectDocument(Path("test.suav"), {"components": [battery]})
        api._host.set_project(doc)
        editor = EnvelopeEditor(api, battery)
        self.addCleanup(editor.deleteLater)

        # 140 x 45 x 30 mm = 189000 mm³ = 0.189 dm³ = 189 cm³; 0.001 dm³ is 1 cm³.
        cell = editor._property_cell(editor.definition_table, "volume")
        assert cell is not None
        self.assertTrue(cell.isReadOnly())
        self.assertEqual(cell.line_edit.text(), "0.189")
        self.assertEqual(cell.unit_label.text(), "dm³")

        units = get_unit_manager()
        units.set_display_unit("volume", "cm3")
        units.units_changed.emit()
        self.assertEqual(cell.line_edit.text(), "189")
        self.assertEqual(cell.unit_label.text(), "cm³")

    def test_envelope_editor_rejects_invalid_and_negative_dimensions(self) -> None:
        from pathlib import Path

        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument

        api = StudioAPI()
        battery = {
            "id": "battery",
            "type": "org.setuav.core:battery",
            "envelope": {
                "shape": "box",
                "size_mm": {"x": 140.0, "y": 45.0, "z": 30.0},
                "offset_mm": {"x": 0.0, "y": 0.0, "z": 0.0},
            },
        }
        doc = ProjectDocument(Path("test.suav"), {"components": [battery]})
        api._host.set_project(doc)

        editor = EnvelopeEditor(api, battery)
        self.addCleanup(editor.deleteLater)
        cell = editor.dimension_spins["x"]

        cell._on_focus_in()
        cell.line_edit.setText("abc")
        cell._on_return_pressed()
        self.assertTrue(cell._has_error)
        self.assertEqual(battery["envelope"]["size_mm"]["x"], 140.0)
        self.assertFalse(api.can_undo)

        cell._on_focus_in()
        cell.line_edit.setText(" = 10 + 5")
        cell._on_return_pressed()
        self.assertTrue(cell._has_error)
        self.assertEqual(battery["envelope"]["size_mm"]["x"], 140.0)
        self.assertFalse(api.can_undo)

        cell._on_focus_in()
        cell.line_edit.setText("-50")
        cell._on_return_pressed()
        self.assertTrue(cell._has_error)
        self.assertEqual(battery["envelope"]["size_mm"]["x"], 140.0)
        self.assertFalse(api.can_undo)

    def test_envelope_editor_populates_sections_table(self) -> None:
        from pathlib import Path

        from PySide6.QtCore import Qt

        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument

        api = StudioAPI()
        fuse = _sample_fuselage()
        sync_component_envelope(fuse)
        doc = ProjectDocument(Path("test.suav"), {"components": [fuse]})
        api._host.set_project(doc)

        editor = EnvelopeEditor(api, fuse)
        self.assertFalse(editor._sections_container.isHidden())
        self.assertEqual(editor.sections_table.rowCount(), 3)
        self.assertEqual(
            editor.sections_table.verticalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        self.assertEqual(
            editor.sections_table.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        self.assertEqual(
            editor.sections_table.height(), table_header_height() + 3 * table_row_height() + 2
        )
        self.assertIn("0.0", table_item(editor.sections_table, 0, 0).text())
        self.assertIn("300.0", table_item(editor.sections_table, 1, 0).text())
        self.assertIn("800.0", table_item(editor.sections_table, 2, 0).text())

    def test_envelope_editor_shows_only_the_component_envelope(self) -> None:
        from pathlib import Path

        from setuav_studio.api import ComponentTypeContribution, StudioAPI
        from setuav_studio.project import ProjectDocument

        api = StudioAPI()
        api.register_component_type(
            ComponentTypeContribution(id="test:pod", name="Pod", subpart=True)
        )
        fuse = _sample_fuselage()
        sync_component_envelope(fuse)

        def box_at(component_id: str, component_type: str, x: float) -> dict[str, Any]:
            return {
                "id": component_id,
                "type": component_type,
                "attach_to": "test-fuse",
                "transform": {
                    "position": {"x": x, "y": 0.0, "z": 0.0},
                    "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
                },
                "envelope": {
                    "shape": "box",
                    "size_mm": {"x": 100.0, "y": 50.0, "z": 30.0},
                    "offset_mm": {"x": 0.0, "y": 0.0, "z": 0.0},
                },
            }

        pod = box_at("pod-1", "test:pod", 1000.0)
        doc = ProjectDocument(Path("test.suav"), {"components": [fuse, pod]})
        api._host.set_project(doc)

        editor = EnvelopeEditor(api, fuse)
        # The pod subpart does not widen the fuselage's own envelope.
        self.assertFalse(editor._sections_container.isHidden())
        self.assertAlmostEqual(
            editor.dimension_spins["x"].value(), fuse["envelope"]["size_mm"]["x"], places=3
        )

    def test_envelope_editor_displays_and_edits_active_length_unit(self) -> None:
        from pathlib import Path

        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument
        from setuav_studio.units import get_unit_manager

        units = get_unit_manager()
        units.set_active_preset("si")
        try:
            api = StudioAPI()
            battery = {
                "id": "battery",
                "type": "org.setuav.core:battery",
                "envelope": {
                    "shape": "box",
                    "size_mm": {"x": 254.0, "y": 50.8, "z": 25.4},
                    "offset_mm": {"x": 0.0, "y": 0.0, "z": 0.0},
                },
            }
            doc = ProjectDocument(Path("test.suav"), {"components": [battery]})
            api._host.set_project(doc)

            editor = EnvelopeEditor(api, battery)
            self.addCleanup(editor.deleteLater)
            units.set_display_unit("length", "in")
            units.units_changed.emit()
            self.assertEqual(editor.dimension_spins["x"].suffix().strip(), "in")
            self.assertAlmostEqual(
                float(editor.dimension_spins["x"].line_edit.text()), 10.0, places=3
            )

            cell = editor.dimension_spins["x"]
            cell._on_focus_in()
            cell.line_edit.setText("2")
            cell._on_return_pressed()
            self.assertAlmostEqual(battery["envelope"]["size_mm"]["x"], 50.8, places=6)

            fuse = _sample_fuselage()
            sync_component_envelope(fuse)
            doc_fuse = ProjectDocument(Path("fuse.suav"), {"components": [fuse]})
            api._host.set_project(doc_fuse)
            fuse_editor = EnvelopeEditor(api, fuse)
            self.addCleanup(fuse_editor.deleteLater)
            self.assertEqual(fuse_editor._sections_title.label.text(), "BBox Sections [in]")
        finally:
            units.set_active_preset("si")

    def test_build_project_geometry_includes_envelopes(self) -> None:
        from pathlib import Path

        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from plugins.geometry.engine.lifting_surface_geometry import build_lifting_surface_geometry
        from plugins.geometry.engine.scene import build_project_geometry
        from setuav_studio.project import ProjectDocument

        fuse = _sample_fuselage()
        wing = _sample_wing()
        sync_component_envelope(fuse)
        sync_component_envelope(wing)

        doc = ProjectDocument(Path("test.suav"), {"components": [fuse, wing]})
        providers = {
            "org.setuav.core:fuselage": build_fuselage_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        }
        geom_data = build_project_geometry(doc, providers)
        self.assertGreater(len(geom_data.envelopes), 0)

        env_ids = [e.component_id for e in geom_data.envelopes]
        self.assertIn("test-fuse", env_ids)
        self.assertIn("test-wing", env_ids)

        fuse_env = next(e for e in geom_data.envelopes if e.component_id == "test-fuse")
        self.assertGreater(len(fuse_env.lines), 0)

    def test_build_envelope_wire_vertices_and_colors(self) -> None:
        from plugins.geometry.engine.data import EnvelopeWireGeometry
        from setuav_studio.scene import SceneObject
        from setuav_studio.ui.viewport.mesh import (
            ENVELOPE_HIGHLIGHT,
            build_envelope_wire_vertices,
        )

        env = EnvelopeWireGeometry(
            component_id="fuse-1",
            lines=(
                ((0.0, 0.0, 0.0), (100.0, 0.0, 0.0)),
                ((100.0, 0.0, 0.0), (100.0, 50.0, 0.0)),
            ),
        )
        scene_objects = {
            "fuse-1": SceneObject(object_id="fuse-1", component_id="fuse-1", envelope=env)
        }

        # Not selected -> empty
        self.assertEqual(build_envelope_wire_vertices(scene_objects, None), [])
        self.assertEqual(build_envelope_wire_vertices(scene_objects, "other"), [])

        # Selected -> returns line vertices with bright green color
        verts = build_envelope_wire_vertices(scene_objects, "fuse-1")
        # 2 lines * 2 vertices * 6 floats (x, y, z, r, g, b) = 24 floats
        self.assertEqual(len(verts), 24)
        # Check green channel
        self.assertAlmostEqual(verts[4], ENVELOPE_HIGHLIGHT[1], places=2)

    def test_envelope_wire_skips_boxes_for_the_other_objects_of_a_component(self) -> None:
        from plugins.geometry.engine.data import EnvelopeWireGeometry
        from setuav_studio.scene import BoxPrimitive, SceneObject
        from setuav_studio.ui.viewport.envelope_mesh import build_envelope_wire_vertices

        env = EnvelopeWireGeometry(
            component_id="cs-1", lines=(((0.0, 0.0, 0.0), (100.0, 0.0, 0.0)),)
        )
        scene_objects = {
            "cs-1": SceneObject(object_id="cs-1", component_id="cs-1", envelope=env),
            # The mirrored half is drawn as its own object of the same component.
            "wing:mirror:cs-1": SceneObject(
                object_id="wing:mirror:cs-1",
                component_id="cs-1",
                primitives=[BoxPrimitive(center=(0.0, 0.0, 0.0), size=(10.0, 10.0, 10.0))],
            ),
        }

        verts = build_envelope_wire_vertices(scene_objects, "cs-1")

        # Only the declared envelope line: 2 vertices * 6 floats
        self.assertEqual(len(verts), 12)

    def test_workspace_selection_sets_envelope_in_viewer(self) -> None:
        from pathlib import Path

        from setuav_studio.project import ProjectDocument
        from setuav_studio.ui.viewport import StudioViewport

        api = studio_api_with_ui()
        fuse = _sample_fuselage()
        sync_component_envelope(fuse)
        doc = ProjectDocument(Path("test.suav"), {"components": [fuse]})
        api._host.set_project(doc)

        viewport = StudioViewport(api=api)
        self.addCleanup(viewport.deleteLater)
        renderer = viewport.viewer
        assert renderer is not None
        from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
        from plugins.geometry.engine.scene import build_project_geometry
        from setuav_studio.scene import LoftPrimitive, SceneObject

        geom = build_project_geometry(doc, {"org.setuav.core:fuselage": build_fuselage_geometry})
        loft = geom.lofts[0]
        env = geom.envelopes[0]
        sections_pts = tuple(tuple(pt for pt in sec.points) for sec in loft.sections)
        viewport.add_layer("airframe")
        obj = SceneObject(
            object_id="test-fuse",
            component_id="test-fuse",
            layer="airframe",
            name="Fuselage",
            primitives=[LoftPrimitive(sections=sections_pts)],
            envelope=env,
        )
        viewport.add_object(obj)

        # 0. Nothing selected -> no envelope lines drawn
        api.set_selection(None)
        renderer._upload_meshes()
        self.assertEqual(renderer._envelope_count, 0)

        # 1. Select the component and open its Envelope tab -> envelope shown
        api.set_selection(fuse)
        viewport.set_selected_envelope("test-fuse")
        self.assertEqual(renderer._selected_envelope_component_id, "test-fuse")
        self.assertEqual(renderer._selected_component_id, "test-fuse")
        renderer._upload_meshes()
        self.assertGreater(renderer._envelope_count, 0)

        # 2. Select component while envelope display is active -> envelope follows the component
        api.set_selection(fuse)
        self.assertEqual(renderer._selected_envelope_component_id, "test-fuse")
        self.assertEqual(renderer._selected_component_id, "test-fuse")
        renderer._upload_meshes()
        self.assertGreater(renderer._envelope_count, 0)

        # 3. Envelope display turned off (e.g. leaving the Envelope tab) -> component stays selected
        viewport.set_selected_envelope(None)
        self.assertIsNone(renderer._selected_envelope_component_id)
        self.assertEqual(renderer._selected_component_id, "test-fuse")
        renderer._upload_meshes()
        self.assertEqual(renderer._envelope_count, 0)

        # 4. Plain component selection does not turn envelope display on
        api.set_selection(fuse)
        self.assertIsNone(renderer._selected_envelope_component_id)
        self.assertEqual(renderer._selected_component_id, "test-fuse")
        renderer._upload_meshes()
        self.assertEqual(renderer._envelope_count, 0)

        # 5. Clear selection -> envelope and component selections are cleared
        api.set_selection(None)
        self.assertIsNone(renderer._selected_envelope_component_id)
        self.assertIsNone(renderer._selected_component_id)
        renderer._upload_meshes()
        self.assertEqual(renderer._envelope_count, 0)

    def test_envelope_view_leaves_out_subparts(self) -> None:
        from pathlib import Path

        from setuav_studio.api import ComponentTypeContribution
        from setuav_studio.project import ProjectDocument
        from setuav_studio.ui.viewport import StudioViewport

        api = studio_api_with_ui()
        api.register_component_type(
            ComponentTypeContribution(id="test:pod", name="Pod", subpart=True)
        )
        fuse = _sample_fuselage()
        pod = {"id": "pod-1", "type": "test:pod", "attach_to": fuse["id"]}
        api._host.set_project(ProjectDocument(Path("test.suav"), {"components": [fuse, pod]}))
        viewport = StudioViewport(api=api)
        self.addCleanup(viewport.deleteLater)
        renderer = viewport.viewer
        assert renderer is not None

        viewport.set_selected_envelope(fuse["id"])

        self.assertEqual(renderer._selected_envelope_component_id, fuse["id"])

    def test_lifting_surface_tip_cap_envelope_lines(self) -> None:
        from plugins.geometry.engine.scene import _append_lifting_surface_tip_envelope_lines
        from plugins.geometry.engine.transforms import identity_matrix

        def tip_cap(geometry: dict[str, Any]) -> dict[str, Any]:
            return {
                "id": "tip-cap",
                "type": "org.setuav.core:tip-cap",
                "attach_to": wing_round["id"],
                "parameters": {"geometry": {"anchor": "wing_tip", **geometry}},
            }

        wing_round = _sample_wing(mirror=False)
        cap_round = tip_cap({"type": "round", "length": 25.0, "offset_x": 0.0})

        lines_round: list[tuple[Any, Any]] = []
        _append_lifting_surface_tip_envelope_lines(
            lines_round, wing_round, identity_matrix(), tip_cap=cap_round
        )
        self.assertGreater(len(lines_round), 0)

        # Root rib is at Y=0, tip rib is at Y=600. Tip cap must extend to ~625 mm
        ys_round = [p[1] for line in lines_round for p in line]
        self.assertAlmostEqual(min(ys_round), 600.0, delta=1.0)
        self.assertAlmostEqual(max(ys_round), 625.0, delta=1.0)

        # Sharp tip cap
        wing_sharp = _sample_wing(mirror=False)
        cap_sharp = tip_cap({"type": "sharp", "length": 20.0, "offset_x": 0.0})
        lines_sharp: list[tuple[Any, Any]] = []
        _append_lifting_surface_tip_envelope_lines(
            lines_sharp, wing_sharp, identity_matrix(), tip_cap=cap_sharp
        )
        self.assertGreater(len(lines_sharp), 0)
        ys_sharp = [p[1] for line in lines_sharp for p in line]
        self.assertAlmostEqual(min(ys_sharp), 600.0, delta=1.0)
        self.assertAlmostEqual(max(ys_sharp), 620.0, delta=1.0)

    def test_lifting_surface_winglet_and_root_fairing_envelopes(self) -> None:
        from pathlib import Path

        from plugins.geometry.engine.lifting_surface_geometry import build_lifting_surface_geometry
        from plugins.geometry.engine.lifting_surface_root_fairing import new_root_fairing_geometry
        from plugins.geometry.engine.lifting_surface_tips import new_tip_cap_geometry
        from plugins.geometry.engine.scene import build_project_geometry
        from setuav_studio.project import ProjectDocument

        wing = _sample_wing(mirror=True)
        wing["transform"] = {"position": {"x": 0.0, "y": 100.0, "z": 0.0}}
        winglet: dict[str, Any] = {
            "id": "wing-wl",
            "name": "Winglet",
            "type": "org.setuav.core:tip-cap",
            "attach_to": wing["id"],
            "parameters": {
                "geometry": {
                    **new_tip_cap_geometry("winglet"),
                    "winglet_height": 80.0,
                    "cant_tip": 60.0,
                }
            },
        }
        fairing: dict[str, Any] = {
            "id": "wing-rf",
            "name": "Root Fairing",
            "type": "org.setuav.core:root-fairing",
            "attach_to": wing["id"],
            "parameters": {"geometry": new_root_fairing_geometry("fairing")},
        }

        # Pure geometry subparts hold no independent envelope; their geometry rolls into the wing.
        self.assertIsNone(compute_geometry_envelope(winglet, wing))
        self.assertIsNone(compute_geometry_envelope(fairing, wing))

        bare_env = compute_geometry_envelope(wing, symmetric=True)
        full_env = compute_geometry_envelope(
            wing, root_fairing=fairing, tip_cap=winglet, symmetric=True
        )
        self.assertIsNotNone(bare_env)
        self.assertIsNotNone(full_env)
        assert bare_env is not None and full_env is not None
        self.assertGreater(full_env["size_mm"]["x"], bare_env["size_mm"]["x"])
        self.assertGreater(full_env["size_mm"]["z"], bare_env["size_mm"]["z"])

        wing["envelope"] = full_env
        doc = ProjectDocument(Path("mock.suav"), {"components": [wing, winglet, fairing]})
        scene = build_project_geometry(
            doc, {"org.setuav.core:lifting-surface": build_lifting_surface_geometry}
        )
        env_by_id = {env.component_id: env for env in scene.envelopes}
        self.assertIn(wing["id"], env_by_id)
        self.assertNotIn("wing-wl", env_by_id)
        self.assertNotIn("wing-rf", env_by_id)
        # Tip rib is at Y=600, Z=30. Winglet wireframe extends upwards in Z and mirrors to -Y.
        wing_zs = [p[2] for line in env_by_id[wing["id"]].lines for p in line]
        wing_ys = [p[1] for line in env_by_id[wing["id"]].lines for p in line]
        self.assertGreater(max(wing_zs), 65.0)
        self.assertLess(min(wing_ys), -600.0)

    def test_control_surface_envelope_invariant_to_deflection(self) -> None:
        wing = _sample_wing(mirror=False)
        cs_0 = _sample_control_surface(parent_id="test-wing")
        cs_0["parameters"]["geometry"]["deflection"] = 0.0

        cs_20 = deepcopy(cs_0)
        cs_20["parameters"]["geometry"]["deflection"] = 20.0

        env_0 = compute_geometry_envelope(cs_0, wing)
        env_20 = compute_geometry_envelope(cs_20, wing)
        self.assertIsNotNone(env_0)
        self.assertIsNotNone(env_20)
        assert env_0 is not None and env_20 is not None

        # Envelope metadata must remain identical regardless of deflection!
        self.assertEqual(env_0["size_mm"], env_20["size_mm"])
        self.assertEqual(env_0["offset_mm"], env_20["offset_mm"])
        self.assertEqual(env_0["volume_mm3"], env_20["volume_mm3"])
        self.assertIn("hinge_axis", env_0)

        # Viewer rotation rotates the envelope wireframe
        from plugins.geometry.engine.scene import _rotate_control_surface_envelope

        rotated_env = _rotate_control_surface_envelope(env_0, 20.0)
        sec0_corners = env_0["sections"][0]["corners_3d"]
        rot0_corners = rotated_env["sections"][0]["corners_3d"]
        # Corner Z coordinates should shift under rotation
        self.assertNotEqual(sec0_corners[1]["z"], rot0_corners[1]["z"])

    def test_a_box_is_weighed_as_a_solid(self) -> None:
        import numpy as np

        from plugins.geometry.engine.envelope import _mass_distribution, _slice_moments

        # 40 mm along X, 20 mm along Z and 100 mm along Y, either way around.
        ring = ((0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0))
        for corners in (ring, ring[::-1]):
            volume, first, second = _slice_moments(
                *(np.array([(x, y, z) for x, z in corners]) for y in (0.0, 100.0))
            )
            center, inertia = _mass_distribution(volume, first, second)
            self.assertAlmostEqual(volume, 80000.0, places=5)
            np.testing.assert_allclose(center, (20.0, 50.0, 10.0))
            self.assertAlmostEqual(inertia["ixx"], (0.1**2 + 0.02**2) / 12.0, places=8)
            self.assertAlmostEqual(inertia["iyy"], (0.04**2 + 0.02**2) / 12.0, places=8)
            self.assertAlmostEqual(inertia["izz"], (0.04**2 + 0.1**2) / 12.0, places=8)
            self.assertEqual(inertia["ixz"], 0.0)

    def test_airfoil_inertia_thickness_scaling(self) -> None:
        def wing(thickness_scale: float) -> dict[str, Any]:
            surface = _sample_wing()
            geometry = surface["parameters"]["geometry"]
            geometry["airfoil_shaping"] = {"thickness_scale": thickness_scale}
            envelope = compute_geometry_envelope(surface)
            assert envelope is not None
            return envelope

        base, half = wing(1.0), wing(0.5)
        self.assertAlmostEqual(half["volume_mm3"] / base["volume_mm3"], 0.5, delta=0.01)
        self.assertAlmostEqual(
            half["sections"][0]["area_mm2"] / base["sections"][0]["area_mm2"], 0.5, delta=0.01
        )


if __name__ == "__main__":
    unittest.main()
