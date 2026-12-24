import unittest
from pathlib import Path

from plugins.geometry.upgrade import (
    upgrade_boom_constructions,
    upgrade_boom_lengths,
    upgrade_root_fairings,
    upgrade_tip_caps,
    upgrade_to_2,
    upgrade_to_3,
)
from setuav_studio.api import StudioAPI
from setuav_studio.api.native import upgrade_to_2 as upgrade_core_to_2
from setuav_studio.project import ProjectDocument
from setuav_studio.testing import activate

_TIP_CAP = "org.setuav.core:tip-cap"


def _wing(wing_id: str, tip_treatment: dict | None) -> dict:
    from plugins.geometry.creators import wing_geometry

    geometry = wing_geometry(500.0, 200.0, 120.0, "2412")
    if tip_treatment is not None:
        geometry["tip_treatment"] = tip_treatment
    return {
        "id": wing_id,
        "name": wing_id,
        "type": "org.setuav.core:lifting-surface",
        "mirror": "XZ",
        "parameters": {"geometry": geometry},
    }


class WingNameUpgradeTests(unittest.TestCase):
    def test_formulas_name_a_wings_values_by_its_fields(self) -> None:
        formulas = {
            "2 * wing_1.planform_area": "2 * wing_1.area",
            "wing_1_planform_area / wing_1_span": "wing_1.area / wing_1.span",
            "body.main_wing.wingspan": "body.main_wing.span",
            "wing_1.section_0.span + wing_1_section_1_tip_chord": (
                "wing_1.sections[0].span + wing_1.sections[1].tip_chord"
            ),
            "wing_1.profile_1.y - wing_1.profiles[0].position.x": (
                "wing_1.profiles[1].y - wing_1.profiles[0].x"
            ),
            "wing_1.profile_1.rotation.y": "wing_1.profiles[1].twist",
            # A constant, another component's value and a wing's field stay as they are.
            "wing_1_mac + body.section_0.width": "wing_1_mac + body.section_0.width",
            "wing_1.taper_ratio * wing_10.planform_area": (
                "wing_1.taper_ratio * wing_10.planform_area"
            ),
        }
        data = {
            "parameters": {"wing_1_mac": 1.0, **{f"k{i}": f"={f}" for i, f in enumerate(formulas)}},
            "components": [
                {**_wing("wing-1", None), "name": "Main Wing", "attach_to": "body"},
                {"id": "body", "type": "org.setuav.core:fuselage", "parameters": {}},
            ],
            "records": [
                {
                    "id": "c",
                    "type": "org.setuav.core:constraint",
                    "parameters": {"expression": "total_mass / wing_1.planform_area < 90"},
                }
            ],
        }

        self.assertTrue(upgrade_core_to_2(data))
        self.assertTrue(upgrade_to_2(data))
        for number, expected in enumerate(formulas.values()):
            self.assertEqual(data["parameters"][f"k{number}"], f"={expected}")
        rule = data["records"][0]["parameters"]["expression"]
        self.assertEqual(rule, "total_mass / wing_1.area < 90")
        self.assertFalse(upgrade_to_2(data), "a second time changes nothing")


class PartNameUpgradeTests(unittest.TestCase):
    def _section(self, x: float, kind: str, **profile: float) -> dict:
        return {
            "position": {"x": x, "y": 0.0, "z": 0.0},
            "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
            "profile": {"type": kind, **profile},
        }

    def test_formulas_name_the_values_of_every_part_by_its_fields(self) -> None:
        sections = [
            self._section(0.0, "point"),
            self._section(90.0, "circle", diameter=40.0),
            self._section(200.0, "ellipse", width=60.0, height=50.0),
            self._section(300.0, "trapezoid", top_width=20.0, bottom_width=30.0, height=25.0),
        ]
        formulas = {
            "body.max_width + body_max_height": "body.width + body.height",
            "body.section_1.width + body.section_1.x": (
                "body.segments[0].sections[1].diameter + body.segments[0].sections[1].position_x"
            ),
            "body_section_2_height": "body.segments[1].sections[0].height",
            "body.section_3.width * body.section_0.height": (
                "max(body.segments[1].sections[1].top_width, "
                "body.segments[1].sections[1].bottom_width) * 0.0"
            ),
            "body.segments[1].sections[0].position.x": "body.segments[1].sections[0].position_x",
            "body.section_count / 2": "4 / 2",
            "nacelle.sections[2].profile.height": "nacelle.sections[2].height",
            "body.nacelle.max_width": "body.nacelle.width",
            "fairing.z_offset": "((fairing.le_z_offset + fairing.te_z_offset) / 2)",
            "carry.z_offset + 1": "0.0 + 1",
            "2 * flap.eta_length": "2 * (flap.eta_end - flap.eta_start)",
            # Where any of them sits, by the names all of them had.
            "body.x + nacelle.position.y": "body.position_x + nacelle.position_y",
            "body.transform.rotation.pitch - body.yaw": "body.rotation_pitch - body.rotation_yaw",
            "body.local_cg.x + body.inertia.ixx": "body.cg_x + body.inertia_ixx",
            "body.envelope.size_mm.x": "body.envelope_size_x",
            # Text beside the names stays as it was written.
            "max( body.x,3 )  # ölçü": "max( body.position_x,3 )  # ölçü",
        }
        kind = "org.setuav.core:"
        data = {
            "parameters": {f"k{i}": f"= {f}" for i, f in enumerate(formulas)},
            "components": [
                {
                    "id": "body",
                    "type": f"{kind}fuselage",
                    "parameters": {
                        "geometry": {
                            "segments": [{"sections": sections[:2]}, {"sections": sections[2:]}]
                        }
                    },
                },
                {
                    "id": "nacelle",
                    "type": f"{kind}pod",
                    "attach_to": "body",
                    "parameters": {"geometry": {"segments": [{"sections": sections}]}},
                },
                {
                    "id": "fairing",
                    "type": f"{kind}root-fairing",
                    "parameters": {"geometry": {"type": "fairing"}},
                },
                {
                    "id": "carry",
                    "type": f"{kind}root-fairing",
                    "parameters": {"geometry": {"type": "straight"}},
                },
                {"id": "flap", "type": f"{kind}control-surface", "parameters": {}},
            ],
        }

        self.assertTrue(upgrade_core_to_2(data))
        self.assertTrue(upgrade_to_3(data))
        for number, expected in enumerate(formulas.values()):
            self.assertEqual(data["parameters"][f"k{number}"], f"= {expected}")
        self.assertFalse(upgrade_core_to_2(data) or upgrade_to_3(data), "once is enough")


class TipCapUpgradeTests(unittest.TestCase):
    def test_winglets_and_tip_treatments_become_tip_caps(self) -> None:
        winglet = {
            "id": "wing-winglet",
            "name": "Winglet",
            "type": "org.setuav.core:winglet",
            "attach_to": "wing",
            "parameters": {"geometry": {"anchor": "wing_tip", "winglet_height": 90.0}},
        }
        data = {
            "components": [
                _wing("wing", {"type": "round", "length": 20.0, "offset_x": 0.0}),
                winglet,
                _wing("tail", {"type": "raked", "length": 30.0}),
                _wing("fin", {"type": "flat"}),
                _wing("canard", None),
            ]
        }
        self.assertTrue(upgrade_tip_caps(data))
        caps = {c["attach_to"]: c for c in data["components"] if c["type"] == _TIP_CAP}
        # The winglet keeps the wing's tip; its round tip treatment is dropped.
        self.assertEqual(set(caps), {"wing", "tail"})
        self.assertEqual(caps["wing"]["id"], "wing-winglet")
        self.assertEqual(caps["wing"]["parameters"]["geometry"]["type"], "winglet")
        from plugins.geometry.components.tip_cap import check_tip_cap

        geometry = caps["wing"]["parameters"]["geometry"]
        self.assertEqual(geometry["winglet_height"], 90.0, "what it held stays")
        check_tip_cap(caps["wing"], {c["id"]: c for c in data["components"]})
        self.assertEqual(
            caps["tail"]["parameters"]["geometry"],
            {"anchor": "wing_tip", "type": "raked", "length": 30.0},
        )
        for component in data["components"]:
            self.assertNotIn("tip_treatment", component["parameters"]["geometry"])
        self.assertFalse(upgrade_tip_caps(data), "upgraded data stays as it is")

    def test_a_winglet_replaces_a_tip_cap_on_its_wing(self) -> None:
        data = {
            "components": [
                _wing("wing", {"type": "flat"}),
                {
                    "id": "wing-tip-cap",
                    "type": _TIP_CAP,
                    "attach_to": "wing",
                    "parameters": {"geometry": {"anchor": "wing_tip", "type": "round"}},
                },
                {
                    "id": "wing-winglet",
                    "type": "org.setuav.core:winglet",
                    "attach_to": "wing",
                    "parameters": {"geometry": {"anchor": "wing_tip"}},
                },
            ]
        }
        self.assertTrue(upgrade_tip_caps(data))
        caps = [c for c in data["components"] if c["type"] == _TIP_CAP]
        self.assertEqual([c["id"] for c in caps], ["wing-winglet"])
        self.assertEqual(caps[0]["parameters"]["geometry"]["type"], "winglet")

    def test_a_winglet_tip_cap_gets_the_winglet_defaults_it_does_not_hold(self) -> None:
        from dataclasses import asdict

        from plugins.geometry.engine.lifting_surface_tips import WINGLET_DEFAULTS

        cap = {
            "id": "wing-tip-cap",
            "type": _TIP_CAP,
            "attach_to": "wing",
            "parameters": {
                "geometry": {"anchor": "wing_tip", "type": "winglet", "winglet_height": 90.0}
            },
        }
        data = {"components": [_wing("wing", None), cap]}

        self.assertTrue(upgrade_tip_caps(data))

        geometry = cap["parameters"]["geometry"]
        self.assertEqual(geometry["winglet_height"], 90.0)
        self.assertLessEqual(asdict(WINGLET_DEFAULTS).keys(), geometry.keys())
        self.assertFalse(upgrade_tip_caps(data), "upgraded data stays as it is")

    def test_opening_an_old_project_upgrades_it_and_marks_it_modified(self) -> None:
        from plugins.geometry import AirframeDesignPlugin

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        self.addCleanup(lambda: manager.deactivate(plugin.id))
        project = ProjectDocument(
            Path("old.suav"),
            {"components": [_wing("wing", {"type": "sharp", "length": 15.0, "offset_x": 0.0})]},
        )
        api._host.set_project(project)
        self.assertEqual([c["type"] for c in project.data["components"]][-1], _TIP_CAP)
        self.assertTrue(project.modified)


class BoomLengthUpgradeTests(unittest.TestCase):
    def test_an_aft_length_and_a_forward_length_become_the_whole_length(self) -> None:
        def boom(geometry: dict) -> dict:
            return {"id": "b", "type": "org.setuav.core:boom", "parameters": {"geometry": geometry}}

        plain = boom({"length": 400.0, "forward_length": 150.0})
        formulas = boom(
            {
                "length": 400.0,
                "forward_length": 150.0,
                "_expressions": {"forward_length": "=fwd"},
            }
        )
        current = boom({"length": 500.0, "forward_extension": 50.0, "forward_length": 9.0})
        data = {"components": [plain, formulas, current]}

        self.assertTrue(upgrade_boom_lengths(data))

        self.assertEqual(
            plain["parameters"]["geometry"], {"length": 550.0, "forward_extension": 150.0}
        )
        self.assertEqual(
            formulas["parameters"]["geometry"]["_expressions"],
            {"forward_extension": "=fwd", "length": "=(400.0) + (fwd)"},
        )
        self.assertEqual(
            current["parameters"]["geometry"], {"length": 500.0, "forward_extension": 50.0}
        )
        self.assertFalse(upgrade_boom_lengths(data), "upgraded data stays as it is")

    def test_a_forward_length_not_kept_takes_its_formula_or_the_default(self) -> None:
        def boom(geometry: dict) -> dict:
            return {"id": "b", "type": "org.setuav.core:boom", "parameters": {"geometry": geometry}}

        current = boom({"length": 300.0, "forward_extension": 25.0, "forward_length": None})
        formula = boom(
            {"length": 300.0, "forward_length": None, "_expressions": {"forward_length": "=50"}}
        )
        data = {"components": [current, formula]}

        self.assertTrue(upgrade_boom_lengths(data))

        self.assertEqual(
            current["parameters"]["geometry"], {"length": 300.0, "forward_extension": 25.0}
        )
        self.assertEqual(
            formula["parameters"]["geometry"],
            {
                "length": 300.0,
                "forward_extension": 0.0,
                "_expressions": {"forward_extension": "=50", "length": "=(300.0) + (50)"},
            },
        )


class BoomConstructionUpgradeTests(unittest.TestCase):
    def test_a_tapered_or_flattened_boom_without_a_construction_is_lofted(self) -> None:
        def boom(**geometry: object) -> dict:
            return {"id": "b", "type": "org.setuav.core:boom", "parameters": {"geometry": geometry}}

        tapered = boom(root_diameter=24.0, tip_diameter=16.0)
        flattened = boom(root_diameter=24.0, aspect_ratio=1.2)
        kept = [
            boom(root_diameter=24.0, tip_diameter=24.0),
            boom(diameter=20.0, root_diameter=24.0, tip_diameter=16.0),
            boom(construction="tube", root_diameter=24.0, tip_diameter=16.0),
        ]
        data = {"components": [tapered, flattened, *kept]}

        self.assertTrue(upgrade_boom_constructions(data))

        for component in (tapered, flattened):
            self.assertEqual(component["parameters"]["geometry"]["construction"], "lofted")
        self.assertEqual(
            [c["parameters"]["geometry"].get("construction") for c in kept], [None, None, "tube"]
        )
        self.assertFalse(upgrade_boom_constructions(data), "upgraded data stays as it is")


class UnreadableTipCapTests(unittest.TestCase):
    def test_a_tip_cap_its_type_cannot_read_keeps_the_fields_that_set_it_right(self) -> None:
        from plugins.geometry import AirframeDesignPlugin

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        self.addCleanup(lambda: manager.deactivate(plugin.id))
        wing = _wing("wing", None)
        cap = {
            "id": "wing-tip-cap",
            "name": "Tip Cap",
            "type": _TIP_CAP,
            "attach_to": "wing",
            "parameters": {"geometry": {"anchor": "wing_tip", "type": "winglet"}},
        }
        project = ProjectDocument(Path("broken.suav"), {"components": [wing, cap]})

        api._host.set_project(project)

        self.assertIn("shape", [f.key for f in api.component_fields(cap)])
        api.set_field(wing, "mirror", "")
        api.set_field(cap, "shape", "round")
        self.assertEqual(cap["parameters"]["geometry"]["type"], "round")


class PolygonProfileUpgradeTests(unittest.TestCase):
    def test_vertex_polygons_become_regular_polygons_with_their_box(self) -> None:
        from plugins.geometry.upgrade import upgrade_polygon_profiles

        def section(profile: dict) -> dict:
            return {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "profile": profile}

        square = {
            "type": "polygon",
            "vertices": [
                {"y": -60.0, "z": -40.0, "radius": 5.0},
                {"y": 60.0, "z": -40.0, "radius": 5.0},
                {"y": 60.0, "z": 40.0, "radius": 2.0},
                {"y": -60.0, "z": 40.0, "radius": 2.0},
            ],
        }
        triangle = {
            "type": "polygon",
            "vertices": [
                {"y": -50.0, "z": -50.0, "radius": 0.0},
                {"y": 50.0, "z": -50.0, "radius": 0.0},
                {"y": 0.0, "z": 50.0, "radius": 0.0},
            ],
        }
        data = {
            "components": [
                {
                    "id": "fuselage",
                    "type": "org.setuav.core:fuselage",
                    "parameters": {"geometry": {"segments": [{"sections": [section(square)]}]}},
                },
                {
                    "id": "pod",
                    "type": "org.setuav.core:pod",
                    "parameters": {"geometry": {"sections": [section(triangle)]}},
                },
            ]
        }
        self.assertTrue(upgrade_polygon_profiles(data))
        self.assertEqual(
            {key: square[key] for key in ("sides", "orientation", "width", "height")},
            {"sides": 4, "orientation": "flat", "width": 120.0, "height": 80.0},
        )
        self.assertEqual(square["corner_radius"], 5.0)
        self.assertEqual((triangle["sides"], triangle["orientation"]), (3, "vertex"))
        self.assertEqual(max(v["z"] for v in triangle["vertices"]), 50.0)
        self.assertFalse(upgrade_polygon_profiles(data), "upgraded data stays as it is")


class MirrorPlaneUpgradeTests(unittest.TestCase):
    def test_a_mirror_of_its_own_becomes_the_xz_plane_and_a_followed_one_none(self) -> None:
        from plugins.geometry.upgrade import upgrade_mirror_planes

        def component(type_id: str, geometry: dict) -> dict:
            return {
                "id": type_id,
                "type": f"org.setuav.core:{type_id}",
                "parameters": {"geometry": geometry},
            }

        wing = component("lifting-surface", {"mirror": True, "sweep_location": 0.25})
        fin = component("lifting-surface", {"mirror": False})
        boom = component("boom", {"symmetry": "auto", "mirror": True, "length": 500.0})
        pod = component("pod", {"symmetry": "bilateral", "mirror": True})
        single = component("pod", {"symmetry": "single", "mirror": False})
        old_pod = component("pod", {"mirror": True})
        data = {"components": [wing, fin, boom, pod, single, old_pod]}

        self.assertTrue(upgrade_mirror_planes(data))

        self.assertEqual(
            [c.get("mirror") for c in data["components"]], ["XZ", None, None, "XZ", None, "XZ"]
        )
        for item in data["components"]:
            self.assertFalse({"mirror", "symmetry"} & item["parameters"]["geometry"].keys())
        self.assertEqual(boom["parameters"]["geometry"], {"length": 500.0})
        self.assertFalse(upgrade_mirror_planes(data))


if __name__ == "__main__":
    unittest.main()


class RootFairingUpgradeTests(unittest.TestCase):
    def test_old_type_names_and_a_shared_z_offset_take_their_current_places(self) -> None:
        from plugins.geometry.engine.lifting_surface_root_fairing import root_blend_parameters

        edge = {"extension": 0.1, "angle_deg": 90.0, "fullness": 0.7}
        blend = {
            "type": "org.setuav.core:root-fairing",
            "parameters": {
                "geometry": {
                    "anchor": "wing_root",
                    "type": "blend",
                    "blend_span": 45.0,
                    "le": dict(edge),
                    "te": {**edge, "z_offset": -2.0},
                    "thickness_scale": 1.0,
                    "z_offset": -5.0,
                    "_expressions": {"z_offset": "=k"},
                }
            },
        }
        straight = {
            "type": "org.setuav.core:root-fairing",
            "parameters": {"geometry": {"type": "carry_through", "direction": "horizontal"}},
        }
        data = {"components": [blend, straight]}
        self.assertTrue(upgrade_root_fairings(data))
        geometry = blend["parameters"]["geometry"]
        self.assertEqual(geometry["type"], "fairing")
        self.assertNotIn("z_offset", geometry)
        self.assertNotIn("_expressions", geometry)
        self.assertEqual(
            geometry["le"], {**edge, "z_offset": -5.0, "_expressions": {"z_offset": "=k"}}
        )
        self.assertEqual(geometry["te"], {**edge, "z_offset": -2.0})
        self.assertEqual(root_blend_parameters(geometry).le.z_offset, -5.0)
        self.assertEqual(straight["parameters"]["geometry"]["type"], "straight")
        self.assertFalse(upgrade_root_fairings(data))
