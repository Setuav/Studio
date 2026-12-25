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
        bilateral_wing["mirror"] = "XZ"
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
        doc = ProjectDocument(Path("/tmp/test.suav"), proj_data)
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

    def _open(self, components: list[dict], control: dict, parameters: dict | None = None) -> tuple:
        """A Control Surface editor of ``control`` in a project of ``components``, with
        the geometry plugin active; the editor goes before the plugin does."""
        import shiboken6

        from plugins.geometry import AirframeDesignPlugin
        from plugins.geometry.ui.editors.control_surface import ControlSurfaceEditor
        from setuav_studio.api import StudioAPI
        from setuav_studio.testing import activate

        api = StudioAPI()
        plugin = AirframeDesignPlugin()
        manager = activate(plugin, api)
        self.addCleanup(manager.deactivate, plugin.id)
        api._host.set_project(
            ProjectDocument(
                Path("control.suav"),
                {"parameters": parameters or {}, "components": components},
            )
        )
        editor = ControlSurfaceEditor(api, control)
        self.addCleanup(shiboken6.delete, editor)
        return api, editor

    @staticmethod
    def _wing(semi_span: float, root_chord: float, tip_chord: float) -> dict:
        from plugins.geometry.creators import wing_geometry

        return {
            "kind": "component",
            "id": "main-wing",
            "name": "Main Wing",
            "type": "org.setuav.core:lifting-surface",
            "mirror": "XZ",
            "parameters": {"geometry": wing_geometry(semi_span, root_chord, tip_chord, "0012")},
        }

    @staticmethod
    def _control(geometry: dict) -> dict:
        return {
            "kind": "component",
            "id": "aileron",
            "name": "Aileron",
            "type": "org.setuav.core:control-surface",
            "attach_to": "main-wing",
            "parameters": {"geometry": {"type": "aileron", **geometry}},
        }

    @staticmethod
    def _shown(editor, key: str) -> str:
        """A measured value as its cell shows it, with its unit."""
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        cell = editor._property_cell(editor.properties_table, key)
        assert isinstance(cell, ExpressionPropertyCell) and cell.isReadOnly()
        return f"{cell.line_edit.text()} {cell.unit_label.text()}"

    @staticmethod
    def _type_into(editor, key: str, text: str) -> None:
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        cell = editor._property_cell(editor.properties_table, key)
        assert isinstance(cell, ExpressionPropertyCell)
        cell.line_edit.setText(text)
        cell._commit_line_edit(force=True)

    @staticmethod
    def _choose(editor, table, key: str, data: str) -> None:
        rows = {editor._property_key(table, row): row for row in range(table.rowCount())}
        combo = cell_widget(table, rows[key], 1, QComboBox)
        combo.setCurrentIndex(combo.findData(data))

    def test_control_surface_editor_hinge_mode_toggles_hinge_sweep_editability(self) -> None:
        from plugins.geometry.engine.control_surface_geometry import effective_hinge_sweep

        wing = self._wing(500.0, 200.0, 100.0)
        control = self._control(
            {
                "sizing_mode": "ratio",
                "eta_start": 0.5,
                "eta_end": 0.9,
                "chord_fraction": 0.25,
                "hinge_mode": "constant_ratio",
            }
        )
        api, editor = self._open([wing, control], control)

        def geometry() -> dict:
            return control["parameters"]["geometry"]

        # In constant_ratio mode the hinge sweep is measured: shown, not set.
        expected = effective_hinge_sweep(
            dict(geometry()), wing["parameters"]["geometry"]["profiles"]
        )
        self.assertNotAlmostEqual(expected, 0.0)
        self.assertAlmostEqual(api.get_field(control, "hinge_sweep"), expected)
        with self.assertRaisesRegex(ValueError, "Hinge Sweep"):
            api.set_field(control, "hinge_sweep", 3.0)

        # A fixed sweep starts at the sweep the hinge has, and is set from then on.
        self._choose(editor, editor.properties_table, "hinge_mode", "fixed_sweep")
        self.assertEqual(geometry()["hinge_mode"], "fixed_sweep")
        self.assertEqual(geometry()["hinge_sweep"], round(expected, 2))
        self._type_into(editor, "hinge_sweep", "3")
        self.assertEqual(geometry()["hinge_sweep"], 3.0)

    def test_control_surface_editor(self) -> None:
        wing = self._wing(800.0, 200.0, 150.0)
        control = self._control(
            {
                "sizing_mode": "dimension",
                "span_start": 250.0,
                "span_end": 500.0,
                "chord": 70.0,
                "deflection": 20.0,
            }
        )
        api, editor = self._open([wing, control], control)

        def geometry() -> dict:
            return control["parameters"]["geometry"]

        self.assertEqual(editor._property_text(editor.general_table, 0), "Aileron")
        # The surface's function is its main choice, in General.
        self.assertEqual(
            cell_widget(editor.general_table, 3, 1, QComboBox).currentData(), "aileron"
        )

        self._type_into(editor, "deflection", "-15")
        self.assertEqual(geometry()["deflection"], -15.0)

        # Dimension mode sets the span in mm; the deriver keeps the fractions in step.
        self._type_into(editor, "span_start", "200")
        self.assertEqual(geometry()["span_start"], 200.0)
        self.assertAlmostEqual(geometry()["eta_start"], 0.25)
        with self.assertRaisesRegex(ValueError, "Eta Start"):
            api.set_field(control, "eta_start", 0.35)

        self._choose(editor, editor.general_table, "function", "elevon")
        self.assertEqual(geometry()["type"], "elevon")
        self._choose(editor, editor.properties_table, "symmetry_mode", "symmetric")
        self.assertEqual(geometry()["symmetry_mode"], "symmetric")

        # A new sizing mode keeps the formulas of its own drivers only.
        self._type_into(editor, "span_end", "=400 + 100")
        self._choose(editor, editor.properties_table, "sizing_mode", "ratio")
        self.assertIsNone(api.field_formula(control, "span_end"))
        self._type_into(editor, "eta_end", "0.9")
        self.assertAlmostEqual(geometry()["span_end"], 720.0)

    def test_an_area_sizes_the_control_surface(self) -> None:
        wing = self._wing(500.0, 300.0, 150.0)
        control = self._control(
            {"sizing_mode": "ratio", "eta_start": 0.4, "eta_end": 0.8, "chord_fraction": 0.25}
        )
        api, editor = self._open([wing, control], control)

        # The area starts at the one it has: 0.25 of a chord of 240 to 180 mm over 200 mm.
        self._choose(editor, editor.properties_table, "sizing_mode", "area_chord")
        self.assertAlmostEqual(api.get_field(control, "area"), 1.05)
        self.assertEqual(api.get_field(control, "span_end"), 400.0)

        # From 100 mm on, 67.5 d - 0.0375 d² = 5000 mm² gives d = 77.4 mm.
        api.set_field(control, "span_start", 100.0)
        api.set_field(control, "area", 0.5)
        self.assertAlmostEqual(api.get_field(control, "span_end"), 177.4, delta=0.1)
        self.assertAlmostEqual(api.get_field(control, "eta_start"), 0.2)
        self.assertAlmostEqual(api.get_field(control, "eta_end"), 0.3548, delta=2e-4)
        with self.assertRaisesRegex(ValueError, "does not fit here"):
            api.set_field(control, "area", 20.0)

        self._choose(editor, editor.properties_table, "sizing_mode", "area_span")
        api.set_field(control, "span_end", 300.0)
        self.assertAlmostEqual(api.get_field(control, "eta_end"), 0.6)
        # A mean chord of 240 mm over 200 mm.
        self.assertAlmostEqual(api.get_field(control, "chord_fraction"), 0.104, delta=1e-3)
        with self.assertRaisesRegex(ValueError, "does not fit here"):
            api.set_field(control, "area", 20.0)

    def test_control_surface_editor_shows_its_lifting_surface_and_stays_on_it(self) -> None:
        wing = self._wing(500.0, 200.0, 200.0)
        other = {**self._wing(1000.0, 400.0, 400.0), "id": "wing-2", "name": "Wing 2"}
        control = self._control(
            {"sizing_mode": "ratio", "eta_start": 0.4, "eta_end": 0.8, "chord_fraction": 0.25}
        )
        api, editor = self._open([wing, other, control], control)
        self.assertEqual(editor._property_value(editor.general_table, "attach_to"), "Main Wing")
        self.assertEqual(api.get_field(control, "span_start"), 200.0)
        with self.assertRaisesRegex(ValueError, "stays on the component it is part of"):
            api.attach_component(control, "wing-2", preserve_world_transform=False)

    def test_derived_control_surface_values_keep_their_precision_in_the_display_unit(self) -> None:
        from setuav_studio.units import get_unit_manager

        wing = self._wing(800.0, 200.0, 200.0)
        control = self._control(
            {"sizing_mode": "dimension", "span_start": 250.0, "span_end": 505.0, "chord": 50.0}
        )
        units = get_unit_manager()
        units.set_display_unit("length", "m")
        self.addCleanup(units.set_active_preset, "si")
        _api, editor = self._open([wing, control], control)

        # The 255 mm span length is measured; its 0.01 mm precision is five places in m.
        self.assertEqual(self._shown(editor, "span_length"), "0.255 m")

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
            Path("/tmp/test.suav"), {"components": [wing_comp, cs0_comp, cs1_comp]}
        )
        api, _editor = self._open(doc.data["components"], cs0_comp)

        # 1. Setting eta_start on the ratio aileron syncs its span start.
        api.set_field(cs0_comp, "eta_start", 0.6)
        geom0 = cs0_comp["parameters"]["geometry"]
        self.assertAlmostEqual(geom0["eta_start"], 0.6)
        self.assertAlmostEqual(geom0["span_start"], 600.0)  # 0.6 * 1000.0

        # 2. Scale the wing span from 1000 to 2000 mm; the plugin re-derives its control surfaces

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
            Path("/tmp/test-err.suav"),
            {"parameters": {"ref_eta": 0.5}, "components": [wing_comp, cs_comp]},
        )
        statuses: list[tuple[str, str, int]] = []
        api, editor = self._open(doc.data["components"], cs_comp, doc.data["parameters"])
        api._host.bind_status_handler(lambda msg, lvl, ms: statuses.append((msg, lvl, ms)))

        self._type_into(editor, "eta_start", "=missing_symbol * 2")

        eta_cell = editor._property_cell(editor.properties_table, "eta_start")
        assert isinstance(eta_cell, ExpressionPropertyCell)
        self.assertTrue(eta_cell._has_error)
        self.assertTrue(any(lvl == "error" and "missing_symbol" in msg for msg, lvl, _ in statuses))

        cs_geom = cs_comp["parameters"]["geometry"]
        self.assertAlmostEqual(cs_geom["eta_start"], 0.5)
        self.assertIsNone(get_expression(cs_geom, "eta_start"))
        self.assertFalse(api._host.undo_stack.can_undo)

        # Valid expression writes both numeric value and formula inside one undo step.
        self._type_into(editor, "eta_start", "=ref_eta + 0.1")
        self.assertAlmostEqual(cs_geom["eta_start"], 0.6)
        self.assertEqual(get_expression(cs_geom, "eta_start"), "=ref_eta + 0.1")
        self.assertTrue(api._host.undo_stack.can_undo)

        api.undo()
        self.assertAlmostEqual(cs_geom["eta_start"], 0.5)
        self.assertIsNone(get_expression(cs_geom, "eta_start"))

    def test_control_surface_add_delete_no_duplication(self) -> None:
        from plugins.geometry.engine.lifting_surface_geometry import (
            build_lifting_surface_geometry,
        )
        from plugins.geometry.engine.scene import build_project_geometry
        from plugins.geometry.ui.creation import AirframeCreationController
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
                    "mirror": "XZ",
                    "parameters": {
                        "geometry": {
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

        doc = ProjectDocument(Path("/fake/path"), doc_data)
        api = StudioAPI()
        from plugins.geometry.plugin import AirframeDesignPlugin

        plugin = AirframeDesignPlugin()
        plugin.activate(api)
        self.addCleanup(plugin.deactivate, api)
        api._host.set_project(doc)

        creation = AirframeCreationController(api)
        self.assertEqual(len(doc.data["components"]), 3)

        # 1. Add 1st new control surface
        creation.add_control_surface("wing")
        self.assertEqual(len(doc.data["components"]), 4)

        # 2. Add 2nd new control surface
        creation.add_control_surface("wing")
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

        # 5. Delete one control surface
        deleted_id = doc.data["components"][4]["id"]
        api.delete_components([deleted_id], "Delete control surface")
        self.assertEqual(len(doc.data["components"]), 4)
        self.assertIsNone(doc.get_component(deleted_id))

    def test_control_surface_editor_preserves_formulas_and_refreshes_on_undo(self) -> None:
        from setuav_studio.model.expression import set_expression
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        wing = self._wing(1000.0, 200.0, 150.0)
        control = self._control(
            {
                "sizing_mode": "ratio",
                "eta_start": 0.5,
                "eta_end": 0.9,
                "chord_fraction": 0.25,
                "deflection": 10.0,
                "hinge_mode": "fixed_sweep",
                "hinge_sweep": 2.0,
            }
        )
        geom = control["parameters"]["geometry"]
        set_expression(geom, "eta_start", "=0.25 * 2")
        set_expression(geom, "deflection", "=5 + 5")
        set_expression(geom, "hinge_sweep", "=1 + 1")
        api, editor = self._open([wing, control], control)

        def cell(key: str) -> ExpressionPropertyCell:
            found = editor._property_cell(editor.properties_table, key)
            assert isinstance(found, ExpressionPropertyCell)
            return found

        self.assertEqual(cell("eta_start")._raw_expression, "=0.25 * 2")
        self.assertEqual(cell("deflection")._raw_expression, "=5 + 5")
        self.assertEqual(cell("hinge_sweep")._raw_expression, "=1 + 1")

        self._type_into(editor, "deflection", "=15 + 5")
        self.assertAlmostEqual(control["parameters"]["geometry"]["deflection"], 20.0)
        self.assertEqual(api.field_formula(control, "deflection"), "=15 + 5")

        api.undo()
        self.assertAlmostEqual(control["parameters"]["geometry"]["deflection"], 10.0)
        self.assertEqual(api.field_formula(control, "deflection"), "=5 + 5")
        self.assertAlmostEqual(cell("deflection").value(), 10.0)
        self.assertEqual(cell("deflection")._raw_expression, "=5 + 5")

    def test_control_surface_editor_refuses_a_too_short_chord_and_a_blank_name(self) -> None:
        wing = self._wing(800.0, 200.0, 200.0)
        control = self._control(
            {"sizing_mode": "dimension", "span_start": 250.0, "span_end": 500.0, "chord": 50.0}
        )
        api, editor = self._open([wing, control], control)

        # A chord under 1 mm is refused; the cell is marked and the chord kept.
        self._type_into(editor, "chord", "-10")
        self.assertEqual(control["parameters"]["geometry"]["chord"], 50.0)
        self.assertTrue(editor._property_cell(editor.properties_table, "chord")._has_error)
        with self.assertRaisesRegex(ValueError, "Control Chord"):
            api.set_field(control, "chord", 0.5)

        # Blank name is ignored and the displayed table cell restores the stored name.
        name_item = editor.general_table.item(0, 1)
        assert name_item is not None
        name_item.setText("   ")
        self.assertEqual(control["name"], "Aileron")
        self.assertEqual(editor._property_text(editor.general_table, 0), "Aileron")

    def test_a_control_surface_ends_beyond_its_start_within_its_surface(self) -> None:
        wing = self._wing(800.0, 200.0, 200.0)
        control = self._control(
            {"sizing_mode": "dimension", "span_start": 250.0, "span_end": 500.0, "chord": 50.0}
        )
        api, _editor = self._open([wing, control], control)

        with self.assertRaisesRegex(ValueError, "beyond the 800 mm half span"):
            api.set_field(control, "span_end", 900.0)
        with self.assertRaisesRegex(ValueError, "not beyond where it starts"):
            api.set_field(control, "span_start", 600.0)
        api.set_field(control, "sizing_mode", "ratio")
        with self.assertRaisesRegex(ValueError, "not beyond where it starts"):
            api.set_field(control, "eta_start", 0.9)
        self.assertEqual(control["parameters"]["geometry"]["span_end"], 500.0)

    def test_a_control_surface_of_an_unknown_hinge_mode_is_set_right(self) -> None:
        wing = self._wing(800.0, 200.0, 200.0)
        control = self._control(
            {"sizing_mode": "ratio", "eta_start": 0.4, "eta_end": 0.8, "hinge_mode": "curved"}
        )
        api, _editor = self._open([wing, control], control)

        (problem,) = [p for p in api.plugin_problems() if p.target == "aileron"]
        self.assertIn("hinge mode 'curved'", problem.message)
        self.assertNotIn("hinge_sweep", [f.key for f in api.component_fields(control)])
        api.set_field(control, "hinge_mode", "constant_chord")
        self.assertEqual(control["parameters"]["geometry"]["hinge_mode"], "constant_chord")
        self.assertEqual([p for p in api.plugin_problems() if p.target == "aileron"], [])


if __name__ == "__main__":
    unittest.main()
