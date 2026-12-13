"""Tests for the lifting-surface layout: sections, the profiles built from them, wing formulas."""

from __future__ import annotations

import math
import unittest
from copy import deepcopy
from typing import Any

from plugins.geometry.engine.lifting_surface_layout import (
    append_section,
    apply_wing_formulas,
    build_profiles,
    delete_section,
    derive_profiles,
    layout_planform,
    set_overall_angle,
    set_planform,
    split_section,
)
from setuav_studio.model.expression import set_expression


def _section(
    span: float, sweep: float, dihedral: float, twist: float, tip_chord: float
) -> dict[str, Any]:
    return {
        "span": span,
        "sweep": sweep,
        "dihedral": dihedral,
        "twist": twist,
        "tip": {"chord": tip_chord, "airfoil": "0012"},
    }


def _geometry() -> dict[str, Any]:
    """A cranked wing: an inner section with little sweep, an outer one swept and tapered."""
    return {
        "sweep_location": 0.25,
        "section_align": "xz",
        "planform": {"active_drivers": ["span", "root_chord", "tip_chord"]},
        "root": {"chord": 240.0, "airfoil": "2412"},
        "sections": [
            _section(300.0, 2.0, 1.0, -1.0, 200.0),
            _section(400.0, 15.0, 6.0, -2.0, 120.0),
        ],
    }


class LiftingSurfaceLayoutTests(unittest.TestCase):
    def test_profiles_chain_from_the_root_along_the_sections(self) -> None:
        geometry = _geometry()

        profiles = build_profiles(geometry["root"], geometry["sections"], 0.25, "xz")

        def tan(degrees: float) -> float:
            return math.tan(math.radians(degrees))

        # Each tip moves out by the span, aft by the sweep of the quarter-chord line
        # (corrected to the leading edge for the chord change) and up by the dihedral.
        x1 = 300.0 * tan(2.0) + 0.25 * (240.0 - 200.0)
        x2 = x1 + 400.0 * tan(15.0) + 0.25 * (200.0 - 120.0)
        z1 = 300.0 * tan(1.0)
        z2 = z1 + 400.0 * tan(6.0)
        expected = [(0.0, 0.0, 0.0, 240.0), (x1, 300.0, z1, 200.0), (x2, 700.0, z2, 120.0)]
        self.assertEqual(len(profiles), 3)
        for profile, (x, y, z, chord) in zip(profiles, expected, strict=True):
            self.assertAlmostEqual(profile["position"]["x"], x)
            self.assertAlmostEqual(profile["position"]["y"], y)
            self.assertAlmostEqual(profile["position"]["z"], z)
            self.assertAlmostEqual(profile["chord"], chord)
        self.assertEqual(profiles[0]["airfoil"], "2412")
        self.assertEqual(profiles[2]["rotation"], {"x": 0.0, "y": -3.0, "z": 0.0})

    def test_normal_sections_roll_with_the_local_dihedral(self) -> None:
        from plugins.geometry.engine.lifting_surface_geometry import (
            build_lifting_surface_geometry,
        )

        geometry = _geometry()
        geometry["section_align"] = "normal"
        derive_profiles(geometry, symmetric=False, y_offset=0.0)

        # The root and tip take their section's dihedral, the crank the mean of both.
        rolls = [profile["rotation"]["x"] for profile in geometry["profiles"]]
        self.assertEqual(rolls, [1.0, 3.5, 6.0])

        # The tip airfoil stands normal to the outer section: its thickness leans inboard.
        loft = build_lifting_surface_geometry({"id": "wing", "parameters": {"geometry": geometry}})[
            0
        ]
        tip = loft.sections[-1].points
        upper = max(tip, key=lambda point: point[2])
        lower = min(tip, key=lambda point: point[2])
        lean = math.degrees(math.atan2(lower[1] - upper[1], upper[2] - lower[2]))
        self.assertGreater(lean, 0.0)
        with self.assertRaisesRegex(ValueError, "Unknown lifting surface section alignment"):
            build_profiles(geometry["root"], geometry["sections"], 0.25, "chord")

    def test_a_non_positive_span_or_chord_is_an_error(self) -> None:
        geometry = _geometry()
        geometry["sections"][1]["span"] = 0.0
        with self.assertRaisesRegex(ValueError, "Section 2 span must be positive"):
            build_profiles(geometry["root"], geometry["sections"], 0.25, "xz")
        geometry = _geometry()
        geometry["root"]["chord"] = -5.0
        with self.assertRaisesRegex(ValueError, "Root chord must be positive"):
            build_profiles(geometry["root"], geometry["sections"], 0.25, "xz")

    def test_span_spreads_over_the_sections_and_keeps_the_crank(self) -> None:
        geometry = _geometry()

        set_planform(geometry, {"span": 1400.0}, symmetric=False, y_offset=0.0)

        spans = [s["span"] for s in geometry["sections"]]
        self.assertAlmostEqual(spans[0], 600.0)
        self.assertAlmostEqual(spans[1], 800.0)
        self.assertEqual([s["sweep"] for s in geometry["sections"]], [2.0, 15.0])
        self.assertAlmostEqual(
            layout_planform(geometry, symmetric=False, y_offset=0.0)["span"], 1400.0
        )

    def test_a_mirrored_wing_spans_both_halves_and_the_root_offset(self) -> None:
        geometry = _geometry()

        set_planform(geometry, {"span": 1600.0}, symmetric=True, y_offset=100.0)

        self.assertAlmostEqual(sum(s["span"] for s in geometry["sections"]), 700.0)

    def test_a_multi_panel_wing_reports_the_area_of_all_its_panels(self) -> None:
        # A Hershey-bar inner panel and a tapered tip.
        geometry = _geometry()
        geometry["root"]["chord"] = 200.0
        geometry["sections"] = [
            _section(300.0, 0.0, 0.0, 0.0, 200.0),
            _section(200.0, 0.0, 0.0, 0.0, 120.0),
        ]

        values = layout_planform(geometry, symmetric=False, y_offset=0.0)

        inner_area = 200.0 * 300.0
        tip_area = 0.5 * (200.0 + 120.0) * 200.0
        tip_mac = (2.0 / 3.0) * (200.0 + 120.0 - 200.0 * 120.0 / 320.0)
        area = inner_area + tip_area
        self.assertAlmostEqual(values["area"], area / 10000.0)
        self.assertAlmostEqual(values["aspect_ratio"], 500.0**2 / area)
        self.assertAlmostEqual(values["ave_chord"], area / 500.0)
        self.assertAlmostEqual(values["mac"], (inner_area * 200.0 + tip_area * tip_mac) / area)

    def test_a_multi_panel_wing_reaches_its_area_and_aspect_ratio_drivers(self) -> None:
        geometry = _geometry()
        geometry["planform"]["active_drivers"] = ["span", "taper_ratio", "area"]

        set_planform(geometry, {"area": 12.0}, symmetric=True, y_offset=50.0)
        values = layout_planform(geometry, symmetric=True, y_offset=50.0)
        self.assertAlmostEqual(values["area"], 12.0, places=6)
        self.assertAlmostEqual(values["taper_ratio"], 0.5)

        # Editing the span holds the wing's own area, not a single-trapezoid one.
        set_planform(geometry, {"span": 2000.0}, symmetric=True, y_offset=50.0)
        values = layout_planform(geometry, symmetric=True, y_offset=50.0)
        self.assertAlmostEqual(values["span"], 2000.0)
        self.assertAlmostEqual(values["area"], 12.0, places=6)

        geometry["planform"]["active_drivers"] = ["span", "root_chord", "aspect_ratio"]
        set_planform(geometry, {"aspect_ratio": 9.0}, symmetric=True, y_offset=50.0)
        values = layout_planform(geometry, symmetric=True, y_offset=50.0)
        self.assertAlmostEqual(values["aspect_ratio"], 9.0, places=6)

    def test_inner_chords_keep_their_place_between_root_and_tip(self) -> None:
        geometry = _geometry()

        set_planform(
            geometry, {"root_chord": 280.0, "tip_chord": 80.0}, symmetric=False, y_offset=0.0
        )

        # The inner tip chord was 40/120 of the way from root to tip.
        self.assertAlmostEqual(geometry["root"]["chord"], 280.0)
        self.assertAlmostEqual(geometry["sections"][0]["tip"]["chord"], 280.0 - 200.0 / 3.0)
        self.assertAlmostEqual(geometry["sections"][1]["tip"]["chord"], 80.0)

    def test_overall_angles_move_every_section_and_keep_kinks(self) -> None:
        geometry = _geometry()
        tan = [math.tan(math.radians(s["sweep"])) for s in geometry["sections"]]

        set_overall_angle(geometry, "sweep", 20.0)
        set_overall_angle(geometry, "dihedral", 0.0)
        set_overall_angle(geometry, "twist", -6.0)

        planform = layout_planform(geometry, symmetric=False, y_offset=0.0)
        self.assertAlmostEqual(planform["sweep"], 20.0)
        self.assertAlmostEqual(planform["dihedral"], 0.0)
        self.assertAlmostEqual(planform["twist"], -6.0)
        new_tan = [math.tan(math.radians(s["sweep"])) for s in geometry["sections"]]
        self.assertAlmostEqual(new_tan[1] - new_tan[0], tan[1] - tan[0])
        # The extra washout follows the span: 3/7 inboard, 4/7 outboard.
        self.assertAlmostEqual(geometry["sections"][0]["twist"], -1.0 - 3.0 * 3.0 / 7.0)

    def test_wing_formulas_reach_the_profiles(self) -> None:
        geometry = _geometry()
        planform = geometry["planform"]
        planform["span"] = 1000.0
        set_expression(planform, "span", "SPAN")
        planform["dihedral"] = 4.0
        set_expression(planform, "dihedral", "DIH")

        derive_profiles(geometry, symmetric=False, y_offset=0.0)

        tip = geometry["profiles"][-1]["position"]
        self.assertAlmostEqual(tip["y"], 1000.0)
        self.assertAlmostEqual(tip["z"], 1000.0 * math.tan(math.radians(4.0)))

        # Deriving again changes nothing.
        before = [dict(s) for s in geometry["sections"]]
        derive_profiles(geometry, symmetric=False, y_offset=0.0)
        for got, want in zip(geometry["sections"], before, strict=True):
            self.assertAlmostEqual(got["span"], want["span"])
            self.assertAlmostEqual(got["dihedral"], want["dihedral"])

    def test_a_wing_formula_may_not_override_a_section_formula(self) -> None:
        geometry = _geometry()
        set_expression(geometry["sections"][0], "span", "INNER")
        geometry["planform"]["span"] = 1400.0
        set_expression(geometry["planform"], "span", "SPAN")

        with self.assertRaisesRegex(
            ValueError, "wing span formula would change the section 1 span formula"
        ):
            apply_wing_formulas(geometry, symmetric=False, y_offset=0.0)

    def test_a_layout_that_cannot_be_derived_is_left_unchanged(self) -> None:
        geometry = _geometry()
        geometry["profiles"] = []
        set_expression(geometry["sections"][1], "sweep", "OUTER")
        geometry["planform"]["sweep"] = 30.0
        set_expression(geometry["planform"], "sweep", "SWEEP")
        geometry["planform"]["span"] = 2000.0
        set_expression(geometry["planform"], "span", "SPAN")
        before = deepcopy(geometry)

        with self.assertRaisesRegex(ValueError, "section 2 sweep formula"):
            derive_profiles(geometry, symmetric=False, y_offset=0.0)

        self.assertEqual(geometry, before)

    def test_a_saved_wing_keeps_its_fields_in_a_fixed_order(self) -> None:
        import json
        import tempfile
        from pathlib import Path

        from plugins.geometry.plugin import AirframeDesignPlugin
        from setuav_studio.api import StudioAPI
        from setuav_studio.project import open_project, save_project
        from tests._common import TEST_PROJECT_PATH, get_qapp

        get_qapp()
        api = StudioAPI()
        doc = open_project(TEST_PROJECT_PATH)
        api._host.set_project(doc)
        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(plugin.deactivate, api)
        wing = next(c for c in doc.data["components"] if c["id"] == "main-wing")
        geometry = wing["parameters"]["geometry"]

        # An edit through a formula adds keys in whatever order the editor writes them.
        def edit() -> None:
            set_expression(geometry["sections"][0], "twist", "1.5 * 2")
            geometry["planform"]["dihedral"] = 2.0
            set_expression(geometry["planform"], "dihedral", "2")

        api.edit_component(wing, "Edit wing", edit)
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "project.json"
            save_project(doc, target)
            saved = json.loads(target.read_text(encoding="utf-8"))

        stored = next(c for c in saved["components"] if c["id"] == "main-wing")
        stored_geometry = stored["parameters"]["geometry"]
        self.assertEqual(
            list(stored_geometry),
            [
                "mirror",
                "sweep_location",
                "twist_location",
                "section_align",
                "planform",
                "root",
                "sections",
                "profiles",
            ],
        )
        self.assertEqual(
            list(stored_geometry["planform"]), ["active_drivers", "dihedral", "_expressions"]
        )
        self.assertEqual(list(stored_geometry["root"]), ["chord", "airfoil"])
        self.assertEqual(
            list(stored_geometry["sections"][0]),
            ["span", "sweep", "dihedral", "twist", "tip", "_expressions"],
        )
        self.assertEqual(list(stored_geometry["sections"][0]["tip"]), ["chord", "airfoil"])
        self.assertEqual(
            list(stored_geometry["profiles"][0]), ["position", "chord", "rotation", "airfoil"]
        )

    def test_formulas_reach_profiles_and_sections_by_index(self) -> None:
        from plugins.geometry.models import LiftingSurfaceModel

        geometry = _geometry()
        geometry["profiles"] = build_profiles(geometry["root"], geometry["sections"], 0.25, "xz")
        wing = LiftingSurfaceModel({"id": "wing", "parameters": {"geometry": geometry}})

        # A profile is a station; a section runs between two of them.
        self.assertAlmostEqual(wing.profile_1.y, 300.0)
        self.assertEqual(wing.profile_2.chord, 120.0)
        self.assertEqual(wing.section_1.span, 400.0)
        self.assertEqual(wing.section_1.root_chord, 200.0)
        self.assertEqual(wing.section_1.tip_chord, 120.0)
        self.assertEqual(wing.section_0.root_airfoil, "NACA 2412")

        exposed = wing.get_exposed_properties()
        self.assertEqual(exposed["profile_2_chord"], 120.0)
        self.assertEqual(exposed["section_1_sweep"], 15.0)
        self.assertNotIn("profile_3_chord", exposed)
        self.assertNotIn("section_2_span", exposed)

    def test_split_append_and_delete_sections(self) -> None:
        geometry = _geometry()
        root, sections = geometry["root"], geometry["sections"]

        split_section(root, sections, 1)
        self.assertEqual([s["span"] for s in sections], [300.0, 200.0, 200.0])
        self.assertEqual(sections[1]["tip"], {"chord": 160.0, "airfoil": "0012"})
        self.assertEqual([s["twist"] for s in sections], [-1.0, -1.0, -1.0])

        append_section(sections)
        self.assertAlmostEqual(sections[-1]["span"], 160.0)
        self.assertAlmostEqual(sections[-1]["tip"]["chord"], 84.0)

        delete_section(sections, 0)
        self.assertEqual(len(sections), 3)
        for _ in range(2):
            delete_section(sections, 0)
        with self.assertRaisesRegex(ValueError, "at least one section"):
            delete_section(sections, 0)

    def test_splitting_a_section_with_a_span_formula_is_refused(self) -> None:
        geometry = _geometry()
        set_expression(geometry["sections"][0], "span", "INNER")

        with self.assertRaisesRegex(ValueError, "Section 1 span is a formula"):
            split_section(geometry["root"], geometry["sections"], 0)


if __name__ == "__main__":
    unittest.main()


class SectionDriverTests(unittest.TestCase):
    ROOT_CHORD = 200.0

    def _geometry(self) -> dict:
        return {
            "root": {"chord": self.ROOT_CHORD, "airfoil": "2412"},
            "sections": [
                {
                    "span": 500.0,
                    "sweep": 0.0,
                    "dihedral": 0.0,
                    "twist": 0.0,
                    "tip": {"chord": 100.0, "airfoil": "2412"},
                }
            ],
        }

    def test_any_three_independent_drivers_give_back_the_section(self) -> None:
        from itertools import combinations

        from plugins.geometry.engine.lifting_surface_layout import (
            SECTION_DEPENDENT_GROUPS,
            SECTION_PARAM_KEYS,
            section_parameters,
            solve_section,
        )

        values = section_parameters(self.ROOT_CHORD, self._geometry()["sections"][0])
        self.assertAlmostEqual(values["root_chord"], self.ROOT_CHORD)
        self.assertAlmostEqual(values["area"], 7.5)
        self.assertAlmostEqual(values["taper_ratio"], 0.5)
        self.assertAlmostEqual(values["aspect_ratio"], 500.0**2 / 75_000.0)
        for triplet in combinations(SECTION_PARAM_KEYS, 3):
            with self.subTest(triplet=triplet):
                drivers = {key: values[key] for key in triplet}
                if set(triplet) in SECTION_DEPENDENT_GROUPS:
                    with self.assertRaises(ValueError):
                        solve_section(drivers, "Section 1")
                    continue
                span, root, tip = solve_section(drivers, "Section 1")
                self.assertAlmostEqual(span, 500.0)
                self.assertAlmostEqual(root, self.ROOT_CHORD)
                self.assertAlmostEqual(tip, 100.0)

    def test_a_driver_edit_keeps_the_other_two_drivers(self) -> None:
        from plugins.geometry.engine.lifting_surface_layout import (
            section_parameters,
            set_section_drivers,
            set_section_value,
        )

        geometry = self._geometry()
        section = geometry["sections"][0]
        set_section_drivers(geometry, 0, ["root_chord", "area", "tip_chord"])
        set_section_value(geometry, 0, "area", 15.0, None)
        self.assertAlmostEqual(geometry["root"]["chord"], self.ROOT_CHORD)
        self.assertAlmostEqual(section["tip"]["chord"], 100.0)
        self.assertAlmostEqual(section["span"], 1000.0)
        self.assertNotIn("area", section)

        # Unchecking root_chord lets taper_ratio + tip_chord + span derive root_chord.
        set_section_drivers(geometry, 0, ["span", "tip_chord", "taper_ratio"])
        set_section_value(geometry, 0, "taper_ratio", 0.4, None)
        self.assertAlmostEqual(section["span"], 1000.0)
        self.assertAlmostEqual(section["tip"]["chord"], 100.0)
        self.assertAlmostEqual(geometry["root"]["chord"], 250.0)

        # An area this small would need a negative tip chord.
        with self.assertRaises(ValueError):
            set_section_drivers(geometry, 0, ["root_chord", "area", "span"])
            set_section_value(geometry, 0, "area", 0.5, None)
        # Only drivers are edited, and dependent triplets are rejected.
        with self.assertRaises(ValueError):
            set_section_value(geometry, 0, "aspect_ratio", 9.0, None)
        with self.assertRaises(ValueError):
            set_section_drivers(geometry, 0, ["root_chord", "tip_chord", "taper_ratio"])
        with self.assertRaises(ValueError):
            set_section_drivers(geometry, 0, ["span", "area", "aspect_ratio"])
        self.assertAlmostEqual(section_parameters(250.0, section)["area"], 17.5)

    def test_section_formulas_drive_the_section_and_drop_with_their_driver(self) -> None:
        from plugins.geometry.engine.lifting_surface_layout import (
            apply_wing_formulas,
            section_drivers,
            set_section_drivers,
            set_section_value,
        )
        from setuav_studio.model.expression import get_expression, set_expression

        geometry = self._geometry()
        geometry["planform"] = {"active_drivers": ["span", "root_chord", "tip_chord"]}
        section = geometry["sections"][0]
        # Legacy 2-driver sections automatically upgrade by including root_chord.
        section["active_drivers"] = ["span", "area"]
        self.assertEqual(section_drivers(section), ["root_chord", "span", "area"])

        set_expression(section, "span", "=500")
        set_section_drivers(geometry, 0, ["span", "root_chord", "taper_ratio"])
        set_section_value(geometry, 0, "taper_ratio", 0.25, "=0.25")
        self.assertAlmostEqual(section["tip"]["chord"], 50.0)
        # The evaluated formula carries into the tip chord.
        section["taper_ratio"] = 0.75
        apply_wing_formulas(geometry, symmetric=True, y_offset=0.0)
        self.assertAlmostEqual(section["tip"]["chord"], 150.0)
        self.assertEqual(get_expression(section, "span"), "=500")
        # Neither the taper formula nor the span formula outlives its driver.
        set_section_drivers(geometry, 0, ["root_chord", "area", "tip_chord"])
        self.assertNotIn("taper_ratio", section)
        self.assertIsNone(get_expression(section, "taper_ratio"))
        self.assertIsNone(get_expression(section, "span"))

    def test_section_root_chord_driver_updates_root_and_shared_kink(self) -> None:
        from plugins.geometry.engine.lifting_surface_layout import (
            append_section,
            set_section_drivers,
            set_section_value,
        )
        from setuav_studio.model.expression import get_expression

        geometry = self._geometry()
        append_section(geometry["sections"])

        # Section 1 root_chord driver edits geometry["root"]["chord"].
        set_section_value(geometry, 0, "root_chord", 240.0, "=base_c")
        self.assertAlmostEqual(geometry["root"]["chord"], 240.0)
        self.assertEqual(get_expression(geometry["root"], "chord"), "=base_c")

        # Section 2 root_chord driver edits the shared Section 1 tip chord.
        set_section_value(geometry, 1, "root_chord", 130.0, "=kink_c")
        self.assertAlmostEqual(geometry["sections"][0]["tip"]["chord"], 130.0)
        self.assertEqual(get_expression(geometry["sections"][0]["tip"], "chord"), "=kink_c")

        # Non-positive chord is rejected.
        with self.assertRaisesRegex(ValueError, "must be positive"):
            set_section_value(geometry, 0, "root_chord", 0.0, None)

        # If Section 1 has a formula driving its tip chord, editing Section 2 root chord is refused.
        set_section_drivers(geometry, 0, ["span", "root_chord", "taper_ratio"])
        set_section_value(geometry, 0, "taper_ratio", 0.5, "=0.5")
        with self.assertRaisesRegex(ValueError, "Section 1 taper ratio formula drives"):
            set_section_value(geometry, 1, "root_chord", 140.0, None)
