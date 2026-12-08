"""Unit and integration tests for control surfaces, cutouts, deflection, and editor."""

from __future__ import annotations

import math
import unittest
from copy import deepcopy
from pathlib import Path

from PySide6.QtWidgets import QComboBox

from plugins.geometry.engine.fuselage_geometry import build_fuselage_geometry
from plugins.geometry.engine.lifting_surface_geometry import (
    build_lifting_surface_geometry,
)
from plugins.geometry.engine.scene import GeometryProvider, build_project_geometry
from setuav_studio.project import ProjectDocument
from tests._common import cell_widget, get_qapp


class ControlSurfaceGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_control_surface_cutouts_and_deflection(self) -> None:
        from plugins.geometry.engine.lifting_surface_geometry import (
            build_lifting_surface_geometry,
        )

        wing_component = {
            "id": "test-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "2412",
                        },
                        {
                            "position": {"x": 20.0, "y": 500.0, "z": 0.0},
                            "chord": 150.0,
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        cs_geom = {
            "id": "aileron_1",
            "type": "aileron",
            "sizing_mode": "dimension",
            "span_start": 200.0,
            "span_end": 450.0,
            "chord": 40.0,
            "deflection": 20.0,
        }

        lofts = build_lifting_surface_geometry(wing_component, control_surfaces=[cs_geom])
        # Should produce:
        # 1. Inboard wing segment (0 - 200 mm)
        # 2. Main wing body at CS segment (200 - 450 mm)
        # 3. Deflected control surface flap (200 - 450 mm)
        # 4. Outboard wing segment (450 - 500 mm)
        self.assertEqual(len(lofts), 4)

        main_lofts = [loft for loft in lofts if loft.component_id == "test-wing"]
        cs_loft = next(loft for loft in lofts if "aileron_1" in loft.component_id)
        self.assertEqual(len(main_lofts), 3)
        self.assertIsNotNone(cs_loft)

        # All sections in all lofts must have exact 64 points
        for loft in lofts:
            for sec in loft.sections:
                self.assertEqual(len(sec.points), 64)

        # Compare neutral (deflection=0) vs deflected (deflection=20)
        cs_neutral_geom = deepcopy(cs_geom)
        cs_neutral_geom["deflection"] = 0.0
        lofts_neutral = build_lifting_surface_geometry(
            wing_component, control_surfaces=[cs_neutral_geom]
        )
        cs_neutral = next(loft for loft in lofts_neutral if "aileron_1" in loft.component_id)

        # Find trailing edge index (maximum X)
        te_idx = max(
            range(len(cs_neutral.sections[0].points)),
            key=lambda i: cs_neutral.sections[0].points[i][0],
        )
        te_neutral_z = cs_neutral.sections[0].points[te_idx][2]
        te_deflected_z = cs_loft.sections[0].points[te_idx][2]
        self.assertLess(te_deflected_z, te_neutral_z - 5.0)

        # Test Mirrored Bilateral Wing (anti-symmetric roll deflection for aileron)
        bilateral_wing = deepcopy(wing_component)
        bilateral_wing["parameters"]["geometry"]["mirror"] = True
        proj_data = {
            "components": [
                bilateral_wing,
                {
                    "kind": "component",
                    "id": "aileron_1",
                    "type": "org.setuav.core:control-surface",
                    "attach_to": "test-wing",
                    "parameters": {"geometry": cs_geom},
                },
            ]
        }
        doc = ProjectDocument(Path("/tmp/test.json"), "json", proj_data)
        providers: dict[str, GeometryProvider] = {
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry
        }
        scene_geom = build_project_geometry(doc, providers)

        cs_source = next(
            loft for loft in scene_geom.lofts if loft.component_id == "test-wing:aileron_1"
        )
        cs_mirror = next(
            loft for loft in scene_geom.lofts if loft.component_id == "test-wing:mirror:aileron_1"
        )

        te_src_z = max(cs_source.sections[0].points, key=lambda p: p[0])[2]
        te_mir_z = max(cs_mirror.sections[0].points, key=lambda p: p[0])[2]

        # Right deflects down, Left deflects up (anti-symmetric)
        self.assertLess(te_src_z, 0.0)
        self.assertGreater(te_mir_z, 0.0)

    def test_vtail_left_control_surfaces(self) -> None:
        v_tail_left = {
            "kind": "component",
            "type": "org.setuav.core:lifting-surface",
            "id": "v-tail-left",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 165.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 50.0, "y": -180.0, "z": 0.0},
                            "chord": 100.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        cs_list = [
            {
                "id": "elevator",
                "type": "elevator",
                "sizing_mode": "dimension",
                "span_start": 50.0,
                "span_end": 100.0,
                "chord": 30.0,
                "deflection": 10.0,
            }
        ]

        lofts = build_lifting_surface_geometry(v_tail_left, control_surfaces=cs_list)
        self.assertEqual(len(lofts), 4)
        cs_loft = next((loft for loft in lofts if "elevator" in loft.component_id), None)
        self.assertIsNotNone(cs_loft)
        assert cs_loft is not None
        self.assertEqual(len(cs_loft.sections), 2)
        for loft in lofts:
            for sec in loft.sections:
                self.assertEqual(len(sec.points), 64)

    def test_control_surface_hinge_sweep(self) -> None:
        wing_with_sweep = {
            "kind": "component",
            "type": "org.setuav.core:lifting-surface",
            "id": "swept-wing",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 50.0, "y": 500.0, "z": 0.0},
                            "chord": 100.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        cs_list = [
            {
                "id": "aileron",
                "type": "aileron",
                "sizing_mode": "dimension",
                "span_start": 100.0,
                "span_end": 400.0,
                "chord": 50.0,
                "hinge_sweep": 0.0,  # Parallel to Y axis (zero sweep)
                "deflection": 0.0,
            }
        ]

        lofts = build_lifting_surface_geometry(wing_with_sweep, control_surfaces=cs_list)
        cs_loft = next(loft for loft in lofts if "aileron" in loft.component_id)
        self.assertEqual(len(cs_loft.sections), 2)
        # Root-anchored fixed_sweep hinge X is TE(0) - 50.0 = 150.0 mm at both sections
        hinge_sec0_x = cs_loft.sections[0].points[27][0]
        hinge_sec1_x = cs_loft.sections[1].points[27][0]
        self.assertAlmostEqual(hinge_sec0_x, 150.0, delta=0.1)
        self.assertAlmostEqual(hinge_sec1_x, 150.0, delta=0.1)

    def test_adjacent_control_surfaces_align_across_all_hinge_modes(self) -> None:
        from plugins.geometry.engine.control_surface_geometry import (
            effective_hinge_sweep,
            hinge_x_at,
        )

        # Cranked/tapered wing with a section break right at eta = 0.5.
        cranked_wing = {
            "kind": "component",
            "type": "org.setuav.core:lifting-surface",
            "id": "cranked-wing",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "chord": 230.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 10.0, "y": 298.0, "z": 0.0},
                            "chord": 200.0,
                            "airfoil": "0012",
                        },
                        {
                            "position": {"x": 40.0, "y": 596.0, "z": 0.0},
                            "chord": 130.0,
                            "airfoil": "0012",
                        },
                    ],
                }
            },
        }
        profiles = cranked_wing["parameters"]["geometry"]["profiles"]

        # 1. Fixed Sweep: Flap (0.1..0.5) and Aileron (0.5..0.9) with identical %c and sweep
        #    lie on ONE collinear straight line with zero step at eta = 0.5.
        flap_fixed = {
            "id": "flap",
            "type": "flap",
            "sizing_mode": "ratio",
            "eta_start": 0.1,
            "eta_end": 0.5,
            "chord_fraction": 0.26,
            "hinge_mode": "fixed_sweep",
            "hinge_sweep": -0.5,
            "deflection": 0.0,
        }
        aileron_fixed = {
            "id": "aileron",
            "type": "aileron",
            "sizing_mode": "ratio",
            "eta_start": 0.5,
            "eta_end": 0.9,
            "chord_fraction": 0.26,
            "hinge_mode": "fixed_sweep",
            "hinge_sweep": -0.5,
            "deflection": 0.0,
        }
        lofts_fixed = build_lifting_surface_geometry(
            cranked_wing, control_surfaces=[flap_fixed, aileron_fixed]
        )
        flap_loft = next(loft for loft in lofts_fixed if loft.component_id.endswith(":flap"))
        aileron_loft = next(loft for loft in lofts_fixed if loft.component_id.endswith(":aileron"))
        assert flap_loft.hinge_points and aileron_loft.hinge_points
        self.assertAlmostEqual(
            flap_loft.hinge_points[-1][0], aileron_loft.hinge_points[0][0], delta=1e-4
        )
        expected_slope = math.tan(math.radians(-0.5))
        total_dx = aileron_loft.hinge_points[-1][0] - flap_loft.hinge_points[0][0]
        total_dy = aileron_loft.hinge_points[-1][1] - flap_loft.hinge_points[0][1]
        self.assertAlmostEqual(total_dx / total_dy, expected_slope, delta=1e-4)

        # 2. Constant %c: zero step at eta = 0.5, follows local 0.26*c at every station.
        flap_ratio = {**flap_fixed, "hinge_mode": "constant_ratio"}
        aileron_ratio = {**aileron_fixed, "hinge_mode": "constant_ratio"}
        self.assertAlmostEqual(
            hinge_x_at(flap_ratio, profiles, 298.0),
            hinge_x_at(aileron_ratio, profiles, 298.0),
            delta=1e-6,
        )
        self.assertAlmostEqual(
            hinge_x_at(aileron_ratio, profiles, 298.0),
            10.0 + (1.0 - 0.26) * 200.0,
            delta=1e-6,
        )
        # Single-panel tapered wing: constant_ratio produces identical effective sweep on both.
        single_panel = [profiles[0], profiles[-1]]
        self.assertAlmostEqual(
            effective_hinge_sweep(flap_ratio, single_panel),
            effective_hinge_sweep(aileron_ratio, single_panel),
            delta=1e-4,
        )

        # 3. Constant Chord: parallel to TE with zero step at eta = 0.5.
        flap_const = {
            "id": "flap",
            "type": "flap",
            "sizing_mode": "dimension",
            "span_start": 60.0,
            "span_end": 298.0,
            "chord": 50.0,
            "hinge_mode": "constant_chord",
            "deflection": 0.0,
        }
        aileron_const = {
            "id": "aileron",
            "type": "aileron",
            "sizing_mode": "dimension",
            "span_start": 298.0,
            "span_end": 536.0,
            "chord": 50.0,
            "hinge_mode": "constant_chord",
            "deflection": 0.0,
        }
        self.assertAlmostEqual(
            hinge_x_at(flap_const, profiles, 298.0),
            hinge_x_at(aileron_const, profiles, 298.0),
            delta=1e-6,
        )
        self.assertAlmostEqual(
            hinge_x_at(aileron_const, profiles, 298.0),
            10.0 + 200.0 - 50.0,
            delta=1e-6,
        )

    def test_control_surface_editor_hinge_mode_toggles_hinge_sweep_editability(self) -> None:
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor
        from plugins.geometry.engine.control_surface_geometry import effective_hinge_sweep
        from setuav_studio.api import StudioAPI
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        wing_comp = {
            "kind": "component",
            "id": "main-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 200.0},
                        {"position": {"x": 20.0, "y": 500.0, "z": 0.0}, "chord": 100.0},
                    ]
                }
            },
        }
        cs_comp = {
            "kind": "component",
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.5,
                    "eta_end": 0.9,
                    "chord_fraction": 0.25,
                    "hinge_mode": "constant_ratio",
                    "hinge_sweep": 0.0,
                }
            },
        }
        api = StudioAPI()
        api._host.set_project(
            ProjectDocument(Path("hinge-mode.json"), "json", {"components": [wing_comp, cs_comp]})
        )
        editor = ControlSurfaceEditor(api, cs_comp)
        self.addCleanup(editor.deleteLater)

        # In constant_ratio mode, hinge_sweep is derived (read-only), not an ExpressionPropertyCell.
        self.assertIsNone(editor._property_cell(editor.properties_table, "hinge_sweep"))
        expected_sweep = round(
            effective_hinge_sweep(
                cs_comp["parameters"]["geometry"], wing_comp["parameters"]["geometry"]["profiles"]
            ),
            2,
        )
        self.assertNotAlmostEqual(expected_sweep, 0.0)

        # Switching to fixed_sweep seeds hinge_sweep from the current effective sweep and enables editing.
        editor._on_prop_combo_changed("hinge_mode", "fixed_sweep")
        self.assertEqual(cs_comp["parameters"]["geometry"]["hinge_mode"], "fixed_sweep")
        self.assertAlmostEqual(cs_comp["parameters"]["geometry"]["hinge_sweep"], expected_sweep)
        hs_cell = editor._property_cell(editor.properties_table, "hinge_sweep")
        self.assertIsInstance(hs_cell, ExpressionPropertyCell)

    def test_control_surface_editor(self) -> None:
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        cs_comp = {
            "kind": "component",
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "mass": 25.0,
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "dimension",
                    "span_start": 250.0,
                    "span_end": 500.0,
                    "chord": 70.0,
                    "deflection": 20.0,
                    "hinge_sweep": -1.0,
                },
            },
        }

        wing_comp = {
            "id": "main-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 200.0},
                        {"position": {"x": 0.0, "y": 800.0, "z": 0.0}, "chord": 150.0},
                    ]
                }
            },
        }
        api._host.set_project(
            ProjectDocument(Path("test.json"), "json", {"components": [wing_comp, cs_comp]})
        )
        editor = ControlSurfaceEditor(api, cs_comp)
        self.assertEqual(editor._property_text(editor.general_table, 0), "Aileron")
        type_widget = cell_widget(editor.properties_table, 0, 1, QComboBox)
        self.assertEqual(type_widget.currentData(), "aileron")

        # Edit deflection
        editor._on_prop_spinbox_changed("deflection", -15.0)
        self.assertEqual(cs_comp["parameters"]["geometry"]["deflection"], -15.0)

        # Edit eta_start and chord_fraction
        editor._on_prop_spinbox_changed("eta_start", 0.35)
        self.assertAlmostEqual(cs_comp["parameters"]["geometry"]["eta_start"], 0.35)
        editor._on_prop_spinbox_changed("chord_fraction", 0.28)
        self.assertAlmostEqual(cs_comp["parameters"]["geometry"]["chord_fraction"], 0.28)

        # Edit type to elevon and symmetry_mode
        editor._on_prop_combo_changed("type", "elevon")
        self.assertEqual(cs_comp["parameters"]["geometry"]["type"], "elevon")
        editor._on_prop_combo_changed("symmetry_mode", "symmetric")
        self.assertEqual(cs_comp["parameters"]["geometry"]["symmetry_mode"], "symmetric")

    def test_control_surface_editor_refreshes_on_surface_switch_and_handles_detach(self) -> None:
        from plugins.geometry.creation import AirframeCreationController
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor
        from plugins.geometry.plugin import AirframeDesignPlugin
        from setuav_studio.api import StudioAPI

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(plugin.deactivate, api)
        wing1 = {
            "id": "wing-1",
            "name": "Wing 1",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": AirframeCreationController._wing_geometry(
                    True, 500.0, 200.0, 200.0, "0012"
                )
            },
        }
        wing2 = {
            "id": "wing-2",
            "name": "Wing 2",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": AirframeCreationController._wing_geometry(
                    True, 1000.0, 400.0, 400.0, "0012"
                )
            },
        }
        cs_comp = {
            "kind": "component",
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "wing-1",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.4,
                    "eta_end": 0.8,
                    "chord_fraction": 0.25,
                }
            },
        }
        api._host.set_project(
            ProjectDocument(Path("switch.json"), "json", {"components": [wing1, wing2, cs_comp]})
        )
        editor = ControlSurfaceEditor(api, cs_comp)
        self.addCleanup(editor.deleteLater)
        self.assertEqual(editor._property_value(editor.properties_table, "span_start"), "200.0 mm")

        # Switching to wing-2 (semi-span 1000 mm) immediately refreshes derived span_start to 400 mm.
        editor._update_surface("wing-2")
        self.assertEqual(cs_comp["attach_to"], "wing-2")
        self.assertEqual(editor._property_value(editor.properties_table, "span_start"), "400.0 mm")

        # Detaching disables the properties table cleanly instead of raising KeyError.
        editor._update_surface("")
        self.assertNotIn("attach_to", cs_comp)
        self.assertFalse(editor.properties_table.isEnabled())
        # Re-attaching re-enables it.
        editor._update_surface("wing-1")
        self.assertTrue(editor.properties_table.isEnabled())
        self.assertEqual(editor._property_value(editor.properties_table, "span_start"), "200.0 mm")

    def test_derived_control_surface_values_keep_their_precision_in_the_display_unit(self) -> None:
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor
        from setuav_studio.api import StudioAPI
        from setuav_studio.units import get_unit_manager

        api = StudioAPI()
        cs_comp = {
            "id": "aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "sizing_mode": "dimension",
                    "span_start": 250.0,
                    "span_end": 505.0,
                    "chord": 50.0,
                }
            },
        }
        wing_comp = {
            "id": "main-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 200.0},
                        {"position": {"x": 0.0, "y": 800.0, "z": 0.0}, "chord": 200.0},
                    ]
                }
            },
        }
        api._host.set_project(
            ProjectDocument(Path("test.json"), "json", {"components": [wing_comp, cs_comp]})
        )
        get_unit_manager().set_display_unit("length", "m")
        editor = ControlSurfaceEditor(api, cs_comp)
        self.addCleanup(editor.deleteLater)

        # The 255 mm span length is derived; its 0.01 mm precision is five places in m.
        self.assertEqual(editor._property_value(editor.properties_table, "span_length"), "0.255 m")

    def test_sizing_mode_decides_whether_span_and_chord_keep_ratio_or_mm(self) -> None:
        from plugins.geometry.engine.control_surface_geometry import sync_sizing_values
        from plugins.geometry.engine.lifting_surface_cuts import control_chord_fraction

        def control(mode: str) -> dict[str, float | str]:
            return {
                "sizing_mode": mode,
                "span_start": 200.0,
                "span_end": 400.0,
                "eta_start": 0.4,
                "eta_end": 0.8,
                "chord": 50.0,
                "chord_fraction": 0.25,
            }

        # The wing grows from a 500 mm semi-span and 200 mm root chord.
        dimension = control("dimension")
        sync_sizing_values(dimension, semi_span=1000.0, root_chord=400.0)
        self.assertEqual((dimension["span_start"], dimension["chord"]), (200.0, 50.0))
        self.assertEqual((dimension["eta_start"], dimension["chord_fraction"]), (0.2, 0.125))
        self.assertIsNone(control_chord_fraction(dimension))

        ratio = control("ratio")
        sync_sizing_values(ratio, semi_span=1000.0, root_chord=400.0)
        self.assertEqual((ratio["eta_start"], ratio["chord_fraction"]), (0.4, 0.25))
        self.assertEqual((ratio["span_start"], ratio["chord"]), (400.0, 100.0))
        self.assertEqual(control_chord_fraction(ratio), 0.25)

        with self.assertRaisesRegex(ValueError, "Unknown control surface sizing mode"):
            sync_sizing_values(control("chord"), semi_span=1000.0, root_chord=400.0)

    def test_control_surface_sizing_modes_and_live_sync(self) -> None:
        from setuav_studio.api import StudioAPI

        wing_comp = {
            "kind": "component",
            "id": "main-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "sweep_location": 0.0,
                    "twist_location": 0.25,
                    "section_align": "xz",
                    "planform": {"active_drivers": ["span", "root_chord", "tip_chord"]},
                    "root": {"chord": 200.0, "airfoil": "2412"},
                    "sections": [
                        {
                            "span": 1000.0,
                            "sweep": math.degrees(math.atan(50.0 / 1000.0)),
                            "dihedral": 0.0,
                            "twist": 0.0,
                            "tip": {"chord": 100.0, "airfoil": "2412"},
                        },
                    ],
                    "profiles": [
                        {
                            "chord": 200.0,
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "airfoil": "2412",
                        },
                        {
                            "chord": 100.0,
                            "position": {"x": 50.0, "y": 1000.0, "z": 0.0},
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        cs0_comp = {
            "kind": "component",
            "id": "aileron_ratio",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.5,
                    "eta_end": 0.9,
                    "span_start": 500.0,
                    "span_end": 900.0,
                    "chord_fraction": 0.25,
                    "chord": 50.0,
                }
            },
        }
        cs1_comp = {
            "kind": "component",
            "id": "flap_dim",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "flap",
                    "sizing_mode": "dimension",
                    "span_start": 100.0,
                    "span_end": 400.0,
                    "eta_start": 0.1,
                    "eta_end": 0.4,
                    "chord": 45.0,
                    "chord_fraction": 0.225,
                }
            },
        }
        doc = ProjectDocument(
            Path("/tmp/test.json"), "json", {"components": [wing_comp, cs0_comp, cs1_comp]}
        )
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor

        api = StudioAPI()
        api._host.set_project(doc)
        cs_editor = ControlSurfaceEditor(api, cs0_comp)
        self.addCleanup(cs_editor.deleteLater)

        # 1. Test live spinbox sync when user edits eta_start on aileron
        cs_editor._on_prop_spinbox_changed("eta_start", 0.6)
        geom0 = cs0_comp["parameters"]["geometry"]
        self.assertAlmostEqual(geom0["eta_start"], 0.6)
        self.assertAlmostEqual(geom0["span_start"], 600.0)  # 0.6 * 1000.0

        # 2. Scale the wing span from 1000 to 2000 mm; the plugin re-derives its control surfaces
        from plugins.geometry.plugin import AirframeDesignPlugin

        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(plugin.deactivate, api)

        def stretch() -> None:
            wing_comp["parameters"]["geometry"]["sections"][0]["span"] = 2000.0

        api.edit_component(wing_comp, "Stretch wing", stretch)

        # Ratio aileron should scale its span_start from 600mm to 1200mm (0.6 * 2000)
        self.assertAlmostEqual(geom0["span_start"], 1200.0)
        self.assertAlmostEqual(geom0["span_end"], 1800.0)  # 0.9 * 2000

        # Dimension flap should keep its fixed 100-400mm span, but eta updates to 0.05 - 0.20
        geom1 = cs1_comp["parameters"]["geometry"]
        self.assertAlmostEqual(geom1["span_start"], 100.0)
        self.assertAlmostEqual(geom1["span_end"], 400.0)
        self.assertAlmostEqual(geom1["eta_start"], 0.05)
        self.assertAlmostEqual(geom1["eta_end"], 0.20)

    def test_control_surface_expression_error_and_atomic_undo(self) -> None:
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor
        from setuav_studio.api import StudioAPI
        from setuav_studio.model.expression import get_expression
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        wing_comp = {
            "kind": "component",
            "id": "main-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "sweep_location": 0.0,
                    "twist_location": 0.25,
                    "section_align": "xz",
                    "planform": {"active_drivers": ["span", "root_chord", "tip_chord"]},
                    "root": {"chord": 200.0, "airfoil": "2412"},
                    "sections": [
                        {
                            "span": 1000.0,
                            "sweep": math.degrees(math.atan(50.0 / 1000.0)),
                            "dihedral": 0.0,
                            "twist": 0.0,
                            "tip": {"chord": 100.0, "airfoil": "2412"},
                        },
                    ],
                    "profiles": [
                        {
                            "chord": 200.0,
                            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                            "airfoil": "2412",
                        },
                        {
                            "chord": 100.0,
                            "position": {"x": 50.0, "y": 1000.0, "z": 0.0},
                            "airfoil": "2412",
                        },
                    ],
                }
            },
        }
        cs_comp = {
            "kind": "component",
            "id": "aileron-1",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.5,
                    "eta_end": 0.9,
                    "chord_fraction": 0.25,
                }
            },
        }
        doc = ProjectDocument(
            Path("/tmp/test-err.json"),
            "json",
            {"parameters": {"ref_eta": 0.5}, "components": [wing_comp, cs_comp]},
        )
        statuses: list[tuple[str, str, int]] = []
        api = StudioAPI()
        api._host.bind_status_handler(lambda msg, lvl, ms: statuses.append((msg, lvl, ms)))
        api._host.set_project(doc)
        editor = ControlSurfaceEditor(api, cs_comp)
        self.addCleanup(editor.deleteLater)

        editor._on_prop_spinbox_changed("eta_start", "=missing_symbol * 2")

        eta_cell = editor._property_cell(editor.properties_table, "eta_start")
        assert isinstance(eta_cell, ExpressionPropertyCell)
        self.assertTrue(eta_cell._has_error)
        self.assertTrue(any(lvl == "error" and "missing_symbol" in msg for msg, lvl, _ in statuses))

        cs_geom = cs_comp["parameters"]["geometry"]
        self.assertAlmostEqual(cs_geom["eta_start"], 0.5)
        self.assertIsNone(get_expression(cs_geom, "eta_start"))
        self.assertFalse(api._host.undo_stack.canUndo())

        # Valid expression writes both numeric value and formula inside one undo step.
        editor._on_prop_spinbox_changed("eta_start", "=ref_eta + 0.1")
        self.assertAlmostEqual(cs_geom["eta_start"], 0.6)
        self.assertEqual(get_expression(cs_geom, "eta_start"), "=ref_eta + 0.1")
        self.assertTrue(api._host.undo_stack.canUndo())

        api.undo()
        self.assertAlmostEqual(cs_geom["eta_start"], 0.5)
        self.assertIsNone(get_expression(cs_geom, "eta_start"))

    def test_control_surface_add_delete_no_duplication(self) -> None:
        from plugins.geometry.editors.lifting_surface import LiftingSurfaceEditor
        from plugins.geometry.engine.lifting_surface_geometry import (
            build_lifting_surface_geometry,
        )
        from plugins.geometry.engine.scene import build_project_geometry
        from setuav_studio.api import StudioAPI
        from setuav_studio.project import ProjectDocument

        doc_data = {
            "components": [
                {
                    "kind": "component",
                    "id": "fuselage",
                    "type": "org.setuav.core:fuselage",
                },
                {
                    "kind": "component",
                    "id": "wing",
                    "type": "org.setuav.core:lifting-surface",
                    "attach_to": "fuselage",
                    "parameters": {
                        "geometry": {
                            "mirror": True,
                            "sweep_location": 0.0,
                            "twist_location": 0.25,
                            "section_align": "xz",
                            "planform": {"active_drivers": ["span", "root_chord", "tip_chord"]},
                            "root": {"chord": 200.0, "airfoil": "2412"},
                            "sections": [
                                {
                                    "span": 500.0,
                                    "sweep": math.degrees(math.atan(50.0 / 500.0)),
                                    "dihedral": 0.0,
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
                                    "position": {"x": 50.0, "y": 500.0, "z": 0.0},
                                    "chord": 100.0,
                                    "airfoil": "2412",
                                },
                            ],
                        }
                    },
                },
                {
                    "kind": "component",
                    "id": "aileron-1",
                    "name": "Aileron 1",
                    "type": "org.setuav.core:control-surface",
                    "attach_to": "wing",
                    "parameters": {
                        "geometry": {
                            "type": "aileron",
                            "sizing_mode": "dimension",
                            "span_start": 200.0,
                            "span_end": 450.0,
                            "chord": 40.0,
                            "hinge_sweep": 0.0,
                            "deflection": 0.0,
                        }
                    },
                },
            ]
        }

        doc = ProjectDocument(Path("/fake/path"), "json", doc_data)
        api = StudioAPI()
        api._host.set_project(doc)

        wing_comp = doc.data["components"][1]
        editor = LiftingSurfaceEditor(api, wing_comp)

        self.assertEqual(editor.control_surfaces_table.rowCount(), 1)
        self.assertEqual(len(doc.data["components"]), 3)

        # 1. Add 1st new control surface
        editor.add_cs_button.click()
        self.assertEqual(editor.control_surfaces_table.rowCount(), 2)
        self.assertEqual(len(doc.data["components"]), 4)

        # 2. Add 2nd new control surface
        editor.add_cs_button.click()
        self.assertEqual(editor.control_surfaces_table.rowCount(), 3)
        self.assertEqual(len(doc.data["components"]), 5)

        # 3. Verify scene generation produces exact lofts without duplicating in memory
        providers = {
            "org.setuav.core:fuselage": build_fuselage_geometry,
            "org.setuav.core:lifting-surface": build_lifting_surface_geometry,
        }
        for _ in range(5):
            scene_geom = build_project_geometry(doc, providers)
            wing_lofts = [loft for loft in scene_geom.lofts if "wing" in loft.component_id]
            self.assertEqual(len(wing_lofts), 12)

        # 4. Verify components in project remained exactly 5 (no exponential growth)
        self.assertEqual(len(doc.data["components"]), 5)
        self.assertEqual(editor.control_surfaces_table.rowCount(), 3)

        # 5. Delete one control surface
        deleted_id = doc.data["components"][4]["id"]
        editor._control_surface_index = 2
        editor.delete_cs_button.click()
        self.assertEqual(editor.control_surfaces_table.rowCount(), 2)
        self.assertEqual(len(doc.data["components"]), 4)
        self.assertIsNone(doc.get_component(deleted_id))

    def test_control_surface_editor_preserves_formulas_and_refreshes_on_undo(self) -> None:
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor
        from setuav_studio.api import StudioAPI
        from setuav_studio.model.expression import get_expression, set_expression
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        wing_comp = {
            "kind": "component",
            "id": "main-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 200.0},
                        {"position": {"x": 0.0, "y": 1000.0, "z": 0.0}, "chord": 150.0},
                    ]
                }
            },
        }
        cs_comp = {
            "kind": "component",
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "mass": 25.0,
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "ratio",
                    "eta_start": 0.5,
                    "eta_end": 0.9,
                    "chord_fraction": 0.25,
                    "deflection": 10.0,
                    "hinge_sweep": 2.0,
                }
            },
        }
        geom = cs_comp["parameters"]["geometry"]
        set_expression(geom, "eta_start", "=0.25 * 2")
        set_expression(geom, "deflection", "=5 + 5")
        set_expression(geom, "hinge_sweep", "=1 + 1")

        api = StudioAPI()
        doc = ProjectDocument(
            Path("cs-formula-undo.json"),
            "json",
            {"components": [wing_comp, cs_comp]},
        )
        api._host.set_project(doc)

        editor = ControlSurfaceEditor(api, cs_comp)
        self.addCleanup(editor.deleteLater)

        eta_cell = editor._property_cell(editor.properties_table, "eta_start")
        def_cell = editor._property_cell(editor.properties_table, "deflection")
        hs_cell = editor._property_cell(editor.properties_table, "hinge_sweep")
        assert (
            isinstance(eta_cell, ExpressionPropertyCell)
            and isinstance(def_cell, ExpressionPropertyCell)
            and isinstance(hs_cell, ExpressionPropertyCell)
        )
        self.assertEqual(eta_cell._raw_expression, "=0.25 * 2")
        self.assertEqual(def_cell._raw_expression, "=5 + 5")
        self.assertEqual(hs_cell._raw_expression, "=1 + 1")

        editor._on_prop_spinbox_changed("deflection", "=15 + 5")
        self.assertAlmostEqual(geom["deflection"], 20.0)
        self.assertEqual(get_expression(geom, "deflection"), "=15 + 5")

        api.undo()
        self.assertAlmostEqual(geom["deflection"], 10.0)
        self.assertEqual(get_expression(geom, "deflection"), "=5 + 5")
        def_cell_after_undo = editor._property_cell(editor.properties_table, "deflection")
        assert isinstance(def_cell_after_undo, ExpressionPropertyCell)
        self.assertAlmostEqual(def_cell_after_undo.value(), 10.0)
        self.assertEqual(def_cell_after_undo._raw_expression, "=5 + 5")

    def test_control_surface_editor_clamps_chord_fraction_and_rejects_blank_name(self) -> None:
        from plugins.geometry.editors.control_surface import ControlSurfaceEditor
        from setuav_studio.api import StudioAPI

        wing_comp = {
            "id": "main-wing",
            "type": "org.setuav.core:lifting-surface",
            "parameters": {
                "geometry": {
                    "profiles": [
                        {"position": {"x": 0.0, "y": 0.0, "z": 0.0}, "chord": 200.0},
                        {"position": {"x": 0.0, "y": 800.0, "z": 0.0}, "chord": 200.0},
                    ]
                }
            },
        }
        cs_comp = {
            "kind": "component",
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {
                "geometry": {
                    "type": "aileron",
                    "sizing_mode": "dimension",
                    "span_start": 250.0,
                    "span_end": 500.0,
                    "chord": 50.0,
                }
            },
        }
        api = StudioAPI()
        api._host.set_project(
            ProjectDocument(Path("cs-clamp.json"), "json", {"components": [wing_comp, cs_comp]})
        )
        editor = ControlSurfaceEditor(api, cs_comp)
        self.addCleanup(editor.deleteLater)

        # Negative chord clamps to 1.0 mm, and derived chord_fraction must match the clamped value.
        editor._on_prop_spinbox_changed("chord", -10.0)
        geom = cs_comp["parameters"]["geometry"]
        self.assertEqual(geom["chord"], 1.0)
        self.assertAlmostEqual(geom["chord_fraction"], round(1.0 / 200.0, 3))

        # Blank name is ignored and the displayed table cell restores the stored name.
        name_item = editor.general_table.item(0, 1)
        assert name_item is not None
        name_item.setText("   ")
        self.assertEqual(cs_comp["name"], "Aileron")
        self.assertEqual(editor._property_text(editor.general_table, 0), "Aileron")


if __name__ == "__main__":
    unittest.main()
