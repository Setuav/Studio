"""Battery pack geometry: auto-sizing from cells, 3D shapes, envelope sync and editor."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import Qt

from plugins.electrical_propulsion.battery import (
    PACK_FORMAT_CYLINDRICAL,
    PACK_FORMAT_NONE,
    PACK_FORMAT_POUCH,
    battery_geometry,
)
from plugins.electrical_propulsion.components import Battery
from plugins.electrical_propulsion.creation import new_battery
from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin, _derive_battery_mass
from plugins.electrical_propulsion.scene_objects import _battery_primitives
from plugins.electrical_propulsion.shapes import (
    _LIION_CELL,
    _LIPO_WRAP,
    Shape,
    battery_shapes,
)
from plugins.electrical_propulsion.ui.editors.battery import BatteryEditor
from setuav_studio.api import StudioAPI
from setuav_studio.model.appearance import hex_to_rgb
from setuav_studio.project import open_project
from setuav_studio.scene import LoftPrimitive, TrianglesPrimitive
from setuav_studio.testing import activate
from setuav_studio.ui.editor.envelope import EnvelopeEditor
from setuav_studio.units import get_unit_manager
from tests._common import TEST_PROJECT_PATH, get_qapp

Point = tuple[float, float, float]


def _battery() -> dict[str, Any]:
    return {
        **new_battery(None, None),
        "kind": "component",
        "id": "bat-1",
        "name": "Main Battery",
        "type": "org.setuav.core:battery",
    }


def _points(shapes: list[Any] | tuple[Shape, ...]) -> list[Point]:
    points: list[Point] = []
    for shape in shapes:
        if isinstance(shape, LoftPrimitive):
            points.extend(point for section in shape.sections for point in section)
        elif isinstance(shape, TrianglesPrimitive):
            points.extend(point for triangle in shape.triangles for point in triangle)
    return points


def _params(**changes: Any) -> dict[str, Any]:
    return {**Battery.default_parameters(), **changes}


def test_pouch_and_cylindrical_defaults_scale_from_cells() -> None:
    lipo_3s = battery_geometry(_params(chemistry="LiPo", cell_count=3, cell_capacity=2200.0))
    lipo_6s = battery_geometry(_params(chemistry="LiPo", cell_count=6, cell_capacity=4500.0))
    assert lipo_3s.pack_format == PACK_FORMAT_POUCH
    assert lipo_6s.pack_format == PACK_FORMAT_POUCH
    assert lipo_6s.length_mm > lipo_3s.length_mm
    assert lipo_6s.height_mm > lipo_3s.height_mm
    assert 130.0 < lipo_6s.length_mm < 160.0
    assert 40.0 < lipo_6s.width_mm < 55.0
    assert 40.0 < lipo_6s.height_mm < 55.0

    liion_18650 = battery_geometry(
        _params(chemistry="Li-Ion", cell_count=4, parallel_count=2, cell_capacity=3000.0)
    )
    assert liion_18650.pack_format == PACK_FORMAT_CYLINDRICAL
    assert liion_18650.cell_diameter_mm == pytest.approx(18.2)
    assert liion_18650.cell_height_mm == pytest.approx(65.2)
    assert liion_18650.length_mm == pytest.approx(4 * 19.2 - 1.0)
    assert liion_18650.width_mm == pytest.approx(2 * 19.2 - 1.0)

    liion_21700 = battery_geometry(
        _params(chemistry="Li-Ion", cell_count=6, parallel_count=2, cell_capacity=4500.0)
    )
    assert liion_21700.cell_diameter_mm == pytest.approx(21.2)
    assert liion_21700.cell_height_mm == pytest.approx(70.5)
    assert liion_21700.length_mm == pytest.approx(6 * 22.2 - 1.0)
    assert liion_21700.width_mm == pytest.approx(2 * 22.2 - 1.0)


def test_pouch_battery_shapes_have_rounded_body_without_labels() -> None:
    params = _params(
        chemistry="LiPo",
        pack_length=140.0,
        pack_width=46.0,
        pack_height=50.0,
        pack_corner_radius=4.0,
    )
    shapes = battery_shapes(params)
    # 1 rounded prismatic body, no side labels, wires or connectors.
    assert len(shapes) == 1
    assert shapes[0].color == pytest.approx(_LIPO_WRAP)

    body_pts = _points(shapes)
    assert max(p[0] for p in body_pts) - min(p[0] for p in body_pts) == pytest.approx(140.0)
    assert max(p[1] for p in body_pts) - min(p[1] for p in body_pts) == pytest.approx(46.0)
    assert max(p[2] for p in body_pts) - min(p[2] for p in body_pts) == pytest.approx(50.0)

    # Custom component color tints the wrap.
    custom_hex = "#CC3344"
    custom_shapes = battery_shapes(params, body_color=custom_hex)
    assert custom_shapes[0].color == pytest.approx((*hex_to_rgb(custom_hex), 1.0))


def test_cylindrical_battery_shapes_form_series_by_parallel_cell_matrix() -> None:
    params = _params(
        chemistry="Li-Ion",
        cell_count=4,
        parallel_count=2,
        cell_capacity=4500.0,
        cell_spacing=1.0,
    )
    shapes = battery_shapes(params)
    assert len(shapes) == 8
    assert all(s.color == pytest.approx(_LIION_CELL) for s in shapes)

    pts = _points(shapes)
    expected_x = 4 * (21.2 + 1.0) - 1.0
    expected_y = 2 * (21.2 + 1.0) - 1.0
    assert max(p[0] for p in pts) - min(p[0] for p in pts) == pytest.approx(expected_x, abs=0.2)
    assert max(p[1] for p in pts) - min(p[1] for p in pts) == pytest.approx(expected_y, abs=0.2)
    assert max(p[2] for p in pts) - min(p[2] for p in pts) == pytest.approx(70.5)

    assert battery_shapes(_params(pack_format=PACK_FORMAT_NONE)) == ()


def test_battery_deriver_syncs_envelope_and_scene_primitives() -> None:
    battery = _battery()
    battery["transform"]["position"] = {"x": 200.0, "y": 0.0, "z": -10.0}
    battery["parameters"]["pack_length"] = 135.0
    battery["parameters"]["pack_width"] = 44.0
    battery["parameters"]["pack_height"] = 42.0
    _derive_battery_mass(battery, {"bat-1": battery})

    size = battery["envelope"]["size_mm"]
    assert size["x"] == pytest.approx(135.0)
    assert size["y"] == pytest.approx(44.0)
    assert size["z"] == pytest.approx(42.0)

    prims = _battery_primitives(battery, {"bat-1": battery})
    assert len(prims) == 1
    xs = [p[0] for p in _points(prims)]
    zs = [p[2] for p in _points(prims)]
    assert 0.5 * (min(xs) + max(xs)) == pytest.approx(200.0)
    assert 0.5 * (min(zs) + max(zs)) == pytest.approx(-10.0)


def test_propulsion_scene_objects_reports_battery_value_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from plugins.electrical_propulsion import scene_objects

    battery = _battery()
    doc = SimpleNamespace(data={"components": [battery]})

    def _boom(_comp: dict[str, object], _by_id: dict[str, dict[str, object]]) -> tuple[()]:
        raise ValueError("bad battery shape")

    monkeypatch.setattr(scene_objects, "_battery_primitives", _boom)
    with pytest.raises(ValueError, match="bad battery shape"):
        scene_objects.propulsion_scene_objects(doc)


def test_battery_editor_geometry_follows_chemistry_and_supports_overrides() -> None:
    get_qapp()
    api = StudioAPI()
    plugin = ElectricalPropulsionPlugin()
    manager = activate(plugin, api)
    try:
        project = open_project(TEST_PROJECT_PATH)
        api._host.set_project(project)
        battery = next(
            c for c in project.data["components"] if c["type"] == "org.setuav.core:battery"
        )
        battery = deepcopy(battery)
        project.data["components"] = [
            battery if c["id"] == battery["id"] else c for c in project.data["components"]
        ]
        editor = BatteryEditor(api, battery)
        try:

            def rows() -> list[str]:
                return [
                    editor._property_key(editor.geometry_table, r)
                    for r in range(editor.geometry_table.rowCount())
                ]

            # LiPo defaults to pouch rows.
            assert rows() == [
                "pack_format",
                "pack_length",
                "pack_width",
                "pack_height",
                "pack_corner_radius",
            ]

            # Override pack_length via checkbox, edit it, then uncheck to restore auto.
            len_item = editor._label_item(editor.geometry_table, "pack_length")
            len_item.setCheckState(Qt.CheckState.Checked)
            assert battery["parameters"]["pack_length"] is not None
            cell = editor._property_cell(editor.geometry_table, "pack_length")
            assert cell is not None and not cell.isReadOnly()
            cell.setValue(160.0)
            assert battery["parameters"]["pack_length"] == pytest.approx(160.0)
            assert battery["envelope"]["size_mm"]["x"] == pytest.approx(160.0)

            len_item.setCheckState(Qt.CheckState.Unchecked)
            assert battery["parameters"]["pack_length"] is None

            # Switching chemistry to Li-Ion switches Auto format to cylindrical rows.
            api.set_field(battery, "chemistry", "Li-Ion")
            assert rows() == [
                "pack_format",
                "cell_size",
                "cell_diameter",
                "cell_height",
                "cell_spacing",
                "pack_length",
                "pack_width",
                "pack_height",
            ]
            length = editor._property_cell(editor.geometry_table, "pack_length")
            assert length is not None and length.isReadOnly(), "the cells make it"

            # Picking a standard cell size (18650 / 21700 / 26650) updates dimensions immediately.
            api.set_field(battery, "cell_size", "26650")
            geom_26650 = battery_geometry(battery["parameters"])
            assert geom_26650.cell_diameter_mm == pytest.approx(26.5)
            assert geom_26650.cell_height_mm == pytest.approx(65.5)

            api.set_field(battery, "cell_size", "18650")
            geom_18650 = battery_geometry(battery["parameters"])
            assert geom_18650.cell_diameter_mm == pytest.approx(18.2)
            assert geom_18650.cell_height_mm == pytest.approx(65.2)

            # Explicit None hides dimension rows.
            api.set_field(battery, "pack_format", PACK_FORMAT_NONE)
            assert rows() == ["pack_format"]

            api.undo()
            assert rows() == [
                "pack_format",
                "cell_size",
                "cell_diameter",
                "cell_height",
                "cell_spacing",
                "pack_length",
                "pack_width",
                "pack_height",
            ]
        finally:
            shiboken6.delete(editor)
    finally:
        manager.deactivate(plugin.id)


def test_the_envelope_a_pack_format_gives_is_read_only_but_for_its_offset() -> None:
    get_qapp()
    api = StudioAPI()
    plugin = ElectricalPropulsionPlugin()
    manager = activate(plugin, api)
    try:
        project = open_project(TEST_PROJECT_PATH)
        api._host.set_project(project)
        battery = next(
            c for c in project.data["components"] if c["type"] == "org.setuav.core:battery"
        )
        size = api.get_field(battery, "envelope_size_x")
        for key, value in (("envelope_size_x", size + 20.0), ("envelope_shape", "cylinder")):
            with pytest.raises(ValueError, match="read-only"):
                api.set_field(battery, key, value)
        api.set_field(battery, "envelope_offset_x", 7.0)
        assert api.get_field(battery, "envelope_offset_x") == 7.0
        assert api.get_field(battery, "envelope_size_x") == size

        editor = EnvelopeEditor(api, battery)
        try:

            def enabled() -> tuple[bool, ...]:
                assert editor.shape_combo is not None
                widgets = (
                    editor.shape_combo,
                    editor.dimension_spins["x"],
                    editor.offset_spins["x"],
                )
                return tuple(widget.isEnabled() for widget in widgets)

            assert enabled() == (False, False, True)

            # Without a pack shape the envelope is the user's to give.
            api.set_field(battery, "pack_format", PACK_FORMAT_NONE)
            assert enabled() == (True, True, True)
            api.set_field(battery, "envelope_size_x", 160.0)
            assert api.get_field(battery, "envelope_size_x") == 160.0
        finally:
            shiboken6.delete(editor)
    finally:
        manager.deactivate(plugin.id)


def test_the_series_count_is_no_duration() -> None:
    get_qapp()
    api = StudioAPI()
    plugin = ElectricalPropulsionPlugin()
    manager = activate(plugin, api)
    units = get_unit_manager()
    shown_in = units.get_display_unit("duration")
    try:
        units.set_display_unit("duration", "s")
        api._host.set_project(open_project(TEST_PROJECT_PATH))
        assert api.project is not None
        battery = next(
            c for c in api.project.data["components"] if c["type"] == "org.setuav.core:battery"
        )
        api.set_field(battery, "cell_count", 6)
        editor = BatteryEditor(api, battery)
        try:
            cell = editor._property_cell(editor.config_table, "cell_count")
            assert cell is not None
            assert (cell.line_edit.text(), cell.suffix()) == ("6", " S")
        finally:
            shiboken6.delete(editor)
    finally:
        units.set_display_unit("duration", shown_in)
        manager.deactivate(plugin.id)
