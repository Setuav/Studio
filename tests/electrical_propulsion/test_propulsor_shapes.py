"""The propulsor's motor geometry: its parameters, its editor and its 3D shapes."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from plugins.electrical_propulsion.components import Propulsor
from plugins.electrical_propulsion.plugin import ElectricalPropulsionPlugin
from plugins.electrical_propulsion.propulsor import (
    MIRROR_ROTATION_COUNTER,
    MIRROR_ROTATION_SAME,
    PROPULSION_MODE_PULLER,
    PROPULSION_MODE_PUSHER,
    PROPULSOR_TYPE,
    ROTATION_CCW,
    ROTATION_CW,
    THRUST_DIRECTIONS,
    motor_type_parameters,
    orientation_for_thrust,
)
from plugins.electrical_propulsion.scene_objects import (
    _THRUST_ARROW_COLOR,
    _propulsor_primitives,
)
from plugins.electrical_propulsion.shapes import (
    _STEEL,
    DEFAULT_PROPELLER_COLOR,
    Shape,
    default_motor_colors,
    propulsor_mounting_offset,
    propulsor_shapes,
)
from plugins.electrical_propulsion.ui.editors.propulsor import (
    PropulsorEditor,
    PropulsorMotorEditor,
    PropulsorPropellerEditor,
)
from plugins.geometry import AirframeDesignPlugin
from plugins.geometry.engine.boom_geometry import new_boom_geometry
from plugins.geometry.ui.creation import AirframeCreationController
from setuav_studio.api import StudioAPI
from setuav_studio.model.appearance import hex_to_rgb
from setuav_studio.plugin import PluginManager
from setuav_studio.project import open_project
from setuav_studio.scene import LoftPrimitive, RingPrimitive, TrianglesPrimitive
from setuav_studio.ui.editor.transform import TransformEditor
from setuav_studio.utilities.transform import euler_to_matrix, rotate_vector
from tests._common import TEST_PROJECT_PATH, get_qapp

Point = tuple[float, float, float]


def _points(shapes: list[Any] | tuple[Shape, ...]) -> list[Point]:
    points: list[Point] = []
    for shape in shapes:
        if isinstance(shape, LoftPrimitive):
            points.extend(point for section in shape.sections for point in section)
        elif isinstance(shape, TrianglesPrimitive):
            points.extend(point for triangle in shape.triangles for point in triangle)
    return points


def _motor(motor_type: str, **changes: Any) -> dict[str, Any]:
    return {
        **Propulsor.default_parameters(),
        **motor_type_parameters(motor_type),
        **changes,
    }


def _with_propeller(parameters: dict[str, Any]) -> dict[str, Any]:
    return {
        **parameters,
        "propeller_catalog_id": "APC_8x6E",
        "propeller_diameter": 203.2,
        "propeller_pitch": 152.4,
        "propeller_blade_count": 2,
    }


def _propulsor() -> tuple[StudioAPI, dict[str, Any]]:
    get_qapp()
    from plugins.electrical_propulsion.components.propulsor import check_propulsor
    from setuav_studio.api import ComponentTypeContribution

    api = StudioAPI()
    api.register_component_type(
        ComponentTypeContribution(
            PROPULSOR_TYPE, PROPULSOR_TYPE, model=Propulsor, check=check_propulsor
        )
    )
    project = open_project(TEST_PROJECT_PATH)
    api._host.set_project(project)
    return api, next(c for c in project.data["components"] if c["type"] == PROPULSOR_TYPE)


def test_the_avenger_is_as_long_and_wide_as_its_drawing() -> None:
    points = _points(propulsor_shapes(_motor("open_bell"), pusher=False))
    xs = [p[0] for p in points]
    # 16 mm shaft + 26 mm body and base; the bolt holes stand 0.2 mm out of the base.
    assert min(xs) == pytest.approx(-16.0)
    assert max(xs) == pytest.approx(26.2)
    assert 2.0 * max(abs(p[1]) for p in points) == pytest.approx(33.9)


def test_the_x_mount_is_drawn_only_when_fitted() -> None:
    fitted = _points(propulsor_shapes(_motor("closed_can"), pusher=False))
    bare = _points(propulsor_shapes(_motor("closed_can", motor_x_mount=False), pusher=False))

    def reach(points: list[Point]) -> float:
        return 2.0 * max((p[1] ** 2 + p[2] ** 2) ** 0.5 for p in points)

    assert reach(bare) == pytest.approx(35.0)
    assert reach(fitted) == pytest.approx(44.0 + 7.5)
    assert max(p[0] for p in fitted) == pytest.approx(43.2)


@pytest.mark.parametrize("diameter", [5.0, 12.5, 100.0])
@pytest.mark.parametrize("motor_type", ["closed_can", "open_bell"])
def test_unusual_sizes_still_have_a_shape(motor_type: str, diameter: float) -> None:
    changes: dict[str, Any] = {"motor_body_diameter": diameter}
    if motor_type == "closed_can":
        changes["motor_boss_height"] = 0.0
    assert propulsor_shapes(_motor(motor_type, **changes), pusher=False)


@pytest.mark.parametrize(("pusher", "thrust_x"), [(False, -1.0), (True, 1.0)])
def test_the_blades_lead_into_the_thrust(pusher: bool, thrust_x: float) -> None:
    parameters = _with_propeller(_motor("none"))
    hub, *blades = propulsor_shapes(parameters, pusher=pusher)
    assert isinstance(hub, LoftPrimitive)
    assert len(blades) == 2
    reach = max((p[1] ** 2 + p[2] ** 2) ** 0.5 for p in _points(tuple(blades)))
    assert reach == pytest.approx(101.6, abs=0.1)
    for blade in blades:
        assert isinstance(blade, LoftPrimitive)
        section = blade.sections[len(blade.sections) // 2]
        trailing, leading = section[0], section[10]
        assert (leading[0] - trailing[0]) * thrust_x > 0.0


def test_the_motor_stands_behind_the_propeller_of_a_pusher() -> None:
    _api, propulsor = _propulsor()
    propulsor = deepcopy(propulsor)
    propulsor.pop("attach_to", None)
    propulsor.pop("anchor", None)
    propulsor["transform"] = {
        "position": {"x": 820.0, "y": 0.0, "z": 15.0},
        "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 180.0},
    }
    propulsor["parameters"] = _with_propeller(_motor("open_bell"))
    primitives = _propulsor_primitives(propulsor, {propulsor["id"]: propulsor})
    assert isinstance(primitives[0], RingPrimitive)
    xs = [p[0] for p in _points(primitives)]
    # Half the 10.2 mm hub, then the 26 mm motor, toward the nose.
    assert min(xs) == pytest.approx(820.0 - 5.08 - 26.2)


def test_a_mirrored_propulsor_has_two_symmetric_motors() -> None:
    _api, propulsor = _propulsor()
    propulsor = deepcopy(propulsor)
    propulsor.pop("attach_to", None)
    propulsor.pop("anchor", None)
    propulsor["transform"] = {
        "position": {"x": 0.0, "y": 300.0, "z": 0.0},
        "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 5.0},
    }
    propulsor["parameters"] = _motor("open_bell")
    propulsor["mirror"] = "XZ"
    points = _points(_propulsor_primitives(propulsor, {propulsor["id"]: propulsor}))
    right, left = points[: len(points) // 2], points[len(points) // 2 :]
    assert min(p[1] for p in right) > 270.0
    for a, b in zip(right, left, strict=True):
        assert b == pytest.approx((a[0], -a[1], a[2]))


def test_a_project_saved_without_motor_geometry_draws_only_the_propeller() -> None:
    _api, propulsor = _propulsor()
    assert "motor_type" not in propulsor["parameters"]
    shapes = propulsor_shapes(propulsor["parameters"], pusher=False)
    assert len(shapes) == 1 + propulsor["parameters"]["propeller_blade_count"]


def test_the_geometry_section_follows_the_motor_type() -> None:
    api, propulsor = _propulsor()
    editor = PropulsorMotorEditor(api, propulsor)
    table = editor.geometry_table

    def rows() -> list[str]:
        return [editor._property_key(table, row) for row in range(table.rowCount())]

    parameters = propulsor["parameters"]
    assert rows() == ["motor_type"]

    api.set_field(propulsor, "motor_type", "open_bell")
    assert parameters["motor_bolt_circle"] == 19.0
    assert "motor_bolt_circle" in rows()
    assert "motor_bolt_spacing_a" not in rows()
    assert "motor_x_mount_span" not in rows()

    api.set_field(propulsor, "motor_x_mount", True)
    assert "motor_x_mount_span" in rows()

    api.set_field(propulsor, "motor_bolt_circle", formula="=8*2")
    assert parameters["_expressions"]["motor_bolt_circle"] == "=8*2"
    api.set_field(propulsor, "motor_type", "closed_can")
    assert parameters["motor_bolt_circle"] is None
    assert "motor_bolt_circle" not in parameters.get("_expressions", {})
    assert parameters["motor_bolt_spacing_b"] == 25.0

    api.undo()
    assert parameters["motor_bolt_circle"] == 16.0
    editor.deleteLater()


def test_propulsor_mounting_offset_matches_motor_and_propeller_geometry() -> None:
    assert propulsor_mounting_offset(_motor("none")) == pytest.approx(0.0)
    assert propulsor_mounting_offset(_with_propeller(_motor("none"))) == pytest.approx(5.08)
    assert propulsor_mounting_offset(_motor("open_bell")) == pytest.approx(26.0)
    assert propulsor_mounting_offset(_with_propeller(_motor("open_bell"))) == pytest.approx(
        5.08 + 26.0
    )
    assert propulsor_mounting_offset(
        _motor("open_bell", motor_x_mount=True, motor_x_mount_thickness=2.5)
    ) == pytest.approx(28.5)
    assert propulsor_mounting_offset(_motor("closed_can")) == pytest.approx(43.0)
    assert propulsor_mounting_offset(_motor("closed_can", motor_x_mount=False)) == pytest.approx(
        40.0
    )


def test_fuselage_nose_and_tail_anchors_align_mounting_face_flush() -> None:
    get_qapp()
    api = StudioAPI()
    airframe = AirframeDesignPlugin()
    propulsion = ElectricalPropulsionPlugin()
    manager = PluginManager(api)
    manager.activate(airframe)
    manager.activate(propulsion)
    try:
        project = open_project(TEST_PROJECT_PATH)
        api._host.set_project(project)
        fuselage = next(
            c for c in project.data["components"] if c["type"] == "org.setuav.core:fuselage"
        )
        propulsor = next(c for c in project.data["components"] if c["type"] == PROPULSOR_TYPE)
        propulsor["parameters"].update(_with_propeller(_motor("open_bell")))
        propulsor["attach_to"] = fuselage["id"]

        nose_anchor = api.attachment_anchor("fuselage_nose")
        tail_anchor = api.attachment_anchor("fuselage_tail")
        assert nose_anchor is not None and tail_anchor is not None
        nose_base = nose_anchor.resolve(propulsor, fuselage, {}, {})
        tail_base = tail_anchor.resolve(propulsor, fuselage, {}, {})
        assert nose_base is not None and tail_base is not None

        tf_editor = TransformEditor(api, propulsor)
        try:
            # 1. Fuselage Tail defaults yaw to 180° (pusher) and places mounting face flush on tail.
            tf_editor._on_anchor_mode_changed("fuselage_tail")
            assert propulsor["transform"]["rotation"]["yaw"] == pytest.approx(180.0)
            mount_offset = propulsor_mounting_offset(propulsor["parameters"])
            pos = propulsor["transform"]["position"]
            assert pos["x"] == pytest.approx(tail_base[0] + mount_offset, abs=1e-3)
            assert pos["y"] == pytest.approx(tail_base[1], abs=1e-3)
            assert pos["z"] == pytest.approx(tail_base[2], abs=1e-3)

            # Re-deriving is idempotent (does not drift).
            api.derive_components()
            assert propulsor["transform"]["position"]["x"] == pytest.approx(
                tail_base[0] + mount_offset, abs=1e-3
            )

            # 2. Updating motor dimensions keeps the mounting face flush on the tail.
            propulsor["parameters"]["motor_body_length"] += 10.0
            api.derive_components()
            mount_offset_long = propulsor_mounting_offset(propulsor["parameters"])
            assert mount_offset_long == pytest.approx(mount_offset + 10.0)
            assert propulsor["transform"]["position"]["x"] == pytest.approx(
                tail_base[0] + mount_offset_long, abs=1e-3
            )

            # 3. With thrust pitch + offset, mounting face still lands at tail_base + offset.
            propulsor["transform"]["rotation"]["pitch"] = 5.0
            propulsor["anchor"]["offset"] = {"x": 2.0, "y": -1.5, "z": 3.0}
            api.derive_components()
            pos = propulsor["transform"]["position"]
            rot = propulsor["transform"]["rotation"]
            dx, dy, dz = rotate_vector(
                (mount_offset_long, 0.0, 0.0),
                euler_to_matrix(rot["roll"], rot["pitch"], rot["yaw"]),
            )
            assert pos["x"] + dx == pytest.approx(tail_base[0] + 2.0, abs=2e-3)
            assert pos["y"] + dy == pytest.approx(tail_base[1] - 1.5, abs=2e-3)
            assert pos["z"] + dz == pytest.approx(tail_base[2] + 3.0, abs=2e-3)

            # 4. Switching to Fuselage Nose defaults yaw to 0° (tractor) and aligns flush on nose.
            propulsor["transform"]["rotation"]["pitch"] = 0.0
            tf_editor._on_anchor_mode_changed("fuselage_nose")
            assert propulsor["transform"]["rotation"]["yaw"] == pytest.approx(0.0)
            pos = propulsor["transform"]["position"]
            assert pos["x"] == pytest.approx(nose_base[0] - mount_offset_long, abs=1e-3)
            assert pos["y"] == pytest.approx(nose_base[1], abs=1e-3)
            assert pos["z"] == pytest.approx(nose_base[2], abs=1e-3)
        finally:
            tf_editor.deleteLater()
    finally:
        manager.deactivate(propulsion.id)
        manager.deactivate(airframe.id)


def test_pod_nose_and_tail_anchors_seat_the_motor_as_on_a_fuselage() -> None:
    get_qapp()
    api = StudioAPI()
    airframe = AirframeDesignPlugin()
    propulsion = ElectricalPropulsionPlugin()
    manager = PluginManager(api)
    manager.activate(airframe)
    manager.activate(propulsion)
    try:
        project = open_project(TEST_PROJECT_PATH)
        api._host.set_project(project)
        creation = AirframeCreationController(api)
        creation.add_pod()
        pod = next(c for c in project.data["components"] if c["type"] == "org.setuav.core:pod")
        propulsor = next(c for c in project.data["components"] if c["type"] == PROPULSOR_TYPE)
        propulsor["parameters"].update(_with_propeller(_motor("open_bell")))
        propulsor["attach_to"] = pod["id"]
        mount_offset = propulsor_mounting_offset(propulsor["parameters"])

        tf_editor = TransformEditor(api, propulsor)
        try:
            for anchor_id, yaw, sign in (("pod_tail", 180.0, 1.0), ("pod_nose", 0.0, -1.0)):
                anchor = api.attachment_anchor(anchor_id)
                assert anchor is not None
                base = anchor.resolve(propulsor, pod, {}, {})
                assert base is not None
                tf_editor._on_anchor_mode_changed(anchor_id)
                assert propulsor["transform"]["rotation"]["yaw"] == pytest.approx(yaw)
                pos = propulsor["transform"]["position"]
                assert pos["x"] == pytest.approx(base[0] + sign * mount_offset, abs=1e-3)
                assert (pos["y"], pos["z"]) == pytest.approx(base[1:], abs=1e-3)
            sections = pod["parameters"]["geometry"]["segments"][0]["sections"]
            assert base[0] == pytest.approx(min(s["position"]["x"] for s in sections))
        finally:
            tf_editor.deleteLater()
    finally:
        manager.deactivate(propulsion.id)
        manager.deactivate(airframe.id)


def test_boom_station_seats_the_motor_on_the_boom() -> None:
    from PySide6.QtWidgets import QComboBox

    get_qapp()
    api = StudioAPI()
    airframe = AirframeDesignPlugin()
    propulsion = ElectricalPropulsionPlugin()
    manager = PluginManager(api)
    manager.activate(airframe)
    manager.activate(propulsion)
    try:
        project = open_project(TEST_PROJECT_PATH)
        boom = {
            "kind": "component",
            "id": "boom_test",
            "name": "Boom",
            "type": "org.setuav.core:boom",
            "mass": 10.0,
            "transform": {
                "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                "rotation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            },
            "mirror": "XZ",
            "parameters": {
                "geometry": new_boom_geometry(length=400.0, forward_extension=100.0, diameter=16.0)
            },
        }
        project.data["components"].append(boom)
        api._host.set_project(project)
        propulsor = next(c for c in project.data["components"] if c["type"] == PROPULSOR_TYPE)
        propulsor["parameters"].update(_with_propeller(_motor("open_bell")))
        propulsor["attach_to"] = boom["id"]
        radius = 0.5 * propulsor["parameters"]["motor_body_diameter"]
        reach = propulsor_mounting_offset(propulsor["parameters"])

        tf_editor = TransformEditor(api, propulsor)
        try:
            # A propulsor attached to a bilateral boom cannot bridge between booms.
            anchor_combo = tf_editor.reference_table.cellWidget(2, 1)
            assert isinstance(anchor_combo, QComboBox)
            anchor_ids = {str(anchor_combo.itemData(i)) for i in range(anchor_combo.count())}
            assert "boom_station" in anchor_ids
            assert "between_booms" not in anchor_ids

            # On a boom the thrust points up: a puller stands over the boom with
            # standard 5 mm clearance, pulled inward by radius + 10 mm at boom ends.
            tf_editor._on_anchor_mode_changed("boom_station")
            assert propulsor["parameters"]["thrust_direction"] == "+z"
            propulsor["anchor"]["fraction"] = 1.0
            api.notify_project_content_changed()
            assert "anchor:end_placement" in tf_editor._reference_row_keys
            assert "anchor:end_offset" not in tf_editor._reference_row_keys
            pos = propulsor["transform"]["position"]
            assert pos["x"] == pytest.approx(300.0 - radius - 10.0, abs=1e-3)
            assert pos["y"] == pytest.approx(0.0, abs=1e-3)
            assert pos["z"] == pytest.approx(8.0 + 5.0 + reach, abs=1e-3)

            # Mid boom hides end_placement and stays at its station; offset shifts it.
            propulsor["anchor"]["fraction"] = 0.5
            propulsor["anchor"]["offset"] = {"x": 0.0, "y": 0.0, "z": 2.0}
            api.notify_project_content_changed()
            assert "anchor:end_placement" not in tf_editor._reference_row_keys
            pos = propulsor["transform"]["position"]
            assert pos["x"] == pytest.approx(100.0, abs=1e-3)
            assert pos["z"] == pytest.approx(8.0 + 5.0 + 2.0 + reach, abs=1e-3)

            # A pusher hangs beneath the boom with the same 5 mm clearance.
            propulsor["anchor"]["offset"] = {"x": 0.0, "y": 0.0, "z": 0.0}
            propulsor["parameters"]["propulsion_mode"] = "pusher"
            roll, pitch, yaw = orientation_for_thrust("+z", "pusher")
            propulsor["transform"]["rotation"] = {"roll": roll, "pitch": pitch, "yaw": yaw}
            api.derive_components()
            pos = propulsor["transform"]["position"]
            assert pos["z"] == pytest.approx(-(8.0 + 5.0) - reach, abs=1e-3)

            # Boom End (Inline) at fraction=1 extends past the rear tip by end_offset
            # and aligns the motor inline with the boom rather than over/under it.
            propulsor["parameters"]["propulsion_mode"] = "puller"
            roll, pitch, yaw = orientation_for_thrust("+z", "puller")
            propulsor["transform"]["rotation"] = {"roll": roll, "pitch": pitch, "yaw": yaw}
            propulsor["anchor"]["fraction"] = 1.0
            propulsor["anchor"]["end_placement"] = "boom_end"
            propulsor["anchor"]["end_offset"] = 6.0
            api.notify_project_content_changed()
            assert "anchor:end_placement" in tf_editor._reference_row_keys
            assert "anchor:end_offset" in tf_editor._reference_row_keys
            pos = propulsor["transform"]["position"]
            assert pos["x"] == pytest.approx(300.0 + radius + 6.0, abs=1e-3)
            assert pos["z"] == pytest.approx(-8.0 + reach, abs=1e-3)

            # Front boom end (fraction=0) extends forward of x_front = -100 mm.
            propulsor["anchor"]["fraction"] = 0.0
            propulsor["anchor"]["end_offset"] = 5.0
            api.derive_components()
            pos = propulsor["transform"]["position"]
            assert pos["x"] == pytest.approx(-100.0 - radius - 5.0, abs=1e-3)
            assert pos["z"] == pytest.approx(-8.0 + reach, abs=1e-3)
        finally:
            tf_editor.deleteLater()
    finally:
        manager.deactivate(propulsion.id)
        manager.deactivate(airframe.id)


def test_dual_motor_colors_and_independent_propeller_color() -> None:
    body_hex, top_hex, prop_hex = "#112233", "#CC2222", "#E6B800"
    body_rgba = (*hex_to_rgb(body_hex), 1.0)
    top_rgba = (*hex_to_rgb(top_hex), 1.0)
    prop_rgba = (*hex_to_rgb(prop_hex), 1.0)

    for kind in ("open_bell", "closed_can"):
        params = _with_propeller(
            _motor(
                kind,
                motor_color=body_hex,
                motor_accent_color=top_hex,
                propeller_color=prop_hex,
            )
        )
        shapes = propulsor_shapes(params, pusher=False)
        prop_shapes = shapes[: 1 + params["propeller_blade_count"]]
        motor_shapes = shapes[1 + params["propeller_blade_count"] :]

        assert all(s.color == pytest.approx(prop_rgba) for s in prop_shapes)
        motor_colors = [s.color for s in motor_shapes]
        assert any(c == pytest.approx(body_rgba) for c in motor_colors)
        assert any(c == pytest.approx(top_rgba) for c in motor_colors)
        # Mounting base stays metallic gray regardless of chosen motor colors.
        assert any(c == pytest.approx(_STEEL) for c in motor_colors)

    # Editors expose body/top motor color pickers and propeller color picker with reset + undo.
    api, propulsor = _propulsor()
    propulsor["parameters"].update(_with_propeller(_motor("open_bell")))
    motor_editor = PropulsorMotorEditor(api, propulsor)
    prop_editor = PropulsorPropellerEditor(api, propulsor)
    try:
        default_body, default_top = default_motor_colors("open_bell")
        assert motor_editor.body_color_button.text() == default_body
        assert motor_editor.top_color_button.text() == default_top
        assert not motor_editor.default_body_color_button.isEnabled()
        assert prop_editor.color_button.text() == DEFAULT_PROPELLER_COLOR
        assert not prop_editor.default_color_button.isEnabled()

        motor_editor._set_color_param("motor_color", body_hex, "Motor Body Color")
        motor_editor._set_color_param("motor_accent_color", top_hex, "Motor Top Color")
        prop_editor._set_color_param("propeller_color", prop_hex, "Propeller Color")
        assert propulsor["parameters"]["motor_color"] == body_hex
        assert propulsor["parameters"]["motor_accent_color"] == top_hex
        assert propulsor["parameters"]["propeller_color"] == prop_hex
        assert motor_editor.body_color_button.text() == body_hex
        assert motor_editor.top_color_button.text() == top_hex
        assert motor_editor.default_body_color_button.isEnabled()
        assert prop_editor.color_button.text() == prop_hex
        assert prop_editor.default_color_button.isEnabled()

        motor_editor._set_color_param("motor_accent_color", None, "Motor Top Color")
        assert propulsor["parameters"]["motor_accent_color"] is None
        assert motor_editor.top_color_button.text() == default_top
        api.undo()
        assert propulsor["parameters"]["motor_accent_color"] == top_hex
    finally:
        motor_editor.deleteLater()
        prop_editor.deleteLater()


def test_propulsor_component_color_only_colors_the_propeller_disk_ring() -> None:
    _api, propulsor = _propulsor()
    propulsor = deepcopy(propulsor)
    propulsor.pop("attach_to", None)
    propulsor.pop("anchor", None)
    propulsor["parameters"] = _with_propeller(_motor("open_bell"))
    ring_hex = "#FF66AA"
    ring_rgba = (*hex_to_rgb(ring_hex), 1.0)
    propulsor["color"] = ring_hex

    primitives = _propulsor_primitives(propulsor, {propulsor["id"]: propulsor})
    rings = [p for p in primitives if isinstance(p, RingPrimitive)]
    # Exclude the propeller disk ring, its 2 spin cones (same ring color), and the 2 thrust arrow primitives.
    body_shapes = [
        p
        for p in primitives
        if not isinstance(p, RingPrimitive)
        and p.color != pytest.approx(_THRUST_ARROW_COLOR)
        and p.color != pytest.approx(ring_rgba)
    ]
    assert len(rings) == 1
    assert rings[0].color == pytest.approx(ring_rgba)
    assert len(body_shapes) == len(
        propulsor_shapes(propulsor["parameters"], pusher=False, clockwise=False)
    )


@pytest.mark.parametrize("direction", THRUST_DIRECTIONS)
@pytest.mark.parametrize("mode", [PROPULSION_MODE_PULLER, PROPULSION_MODE_PUSHER])
def test_orientation_for_thrust_matches_all_six_axes(direction: str, mode: str) -> None:
    expected = {
        "-x": (-1.0, 0.0, 0.0),
        "+x": (1.0, 0.0, 0.0),
        "+y": (0.0, 1.0, 0.0),
        "-y": (0.0, -1.0, 0.0),
        "+z": (0.0, 0.0, 1.0),
        "-z": (0.0, 0.0, -1.0),
    }[direction]
    roll, pitch, yaw = orientation_for_thrust(direction, mode)
    local_thrust = (1.0, 0.0, 0.0) if mode == PROPULSION_MODE_PUSHER else (-1.0, 0.0, 0.0)
    world_thrust = rotate_vector(local_thrust, euler_to_matrix(roll, pitch, yaw))
    assert world_thrust == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize(("clockwise", "expected_sign"), [(False, -1.0), (True, 1.0)])
def test_blade_leading_edge_follows_cw_ccw_spin(clockwise: bool, expected_sign: float) -> None:
    parameters = _with_propeller(_motor("none"))
    _hub, first_blade, *_ = propulsor_shapes(parameters, pusher=False, clockwise=clockwise)
    assert isinstance(first_blade, LoftPrimitive)
    section = first_blade.sections[len(first_blade.sections) // 2]
    trailing, leading = section[0], section[10]
    # At azimuth=0 (+Y), CW moves toward +Z and CCW moves toward -Z.
    assert (leading[2] - trailing[2]) * expected_sign > 0.0


def test_thrust_and_spin_arrows_and_editor_auto_orientation() -> None:
    api, propulsor = _propulsor()
    propulsor = deepcopy(propulsor)
    propulsor.pop("attach_to", None)
    propulsor.pop("anchor", None)
    propulsor["parameters"].update(_with_propeller(_motor("open_bell")))
    assert api.project is not None
    api.project.data["components"] = [
        propulsor if c["id"] == propulsor["id"] else c for c in api.project.data["components"]
    ]

    editor = PropulsorEditor(api, propulsor)
    try:
        # Vertical VTOL puller (+Z Up) auto-orients pitch to +90°, thrust arrow points +Z.
        api.set_field(propulsor, "thrust_direction", "+z")
        api.set_field(propulsor, "propulsion_mode", PROPULSION_MODE_PULLER)
        assert propulsor["transform"]["rotation"]["pitch"] == pytest.approx(90.0)
        assert propulsor["transform"]["rotation"]["yaw"] == pytest.approx(0.0)

        prims = _propulsor_primitives(propulsor, {propulsor["id"]: propulsor})
        thrust_cones = [
            p
            for p in prims
            if isinstance(p, TrianglesPrimitive) and p.color == pytest.approx(_THRUST_ARROW_COLOR)
        ]
        assert len(thrust_cones) == 1
        # Side triangle 0 has (base_a, base_b, tip); base cap triangle 1 has (base_center, ...).
        base_z = thrust_cones[0].triangles[1][0][2]
        tip_z = thrust_cones[0].triangles[0][2][2]
        assert tip_z > base_z

        # Flipping to Pusher keeps thrust +Z while flipping pitch to -90°.
        api.set_field(propulsor, "propulsion_mode", PROPULSION_MODE_PUSHER)
        assert propulsor["transform"]["rotation"]["pitch"] == pytest.approx(-90.0)
        prims_push = _propulsor_primitives(propulsor, {propulsor["id"]: propulsor})
        thrust_push = next(
            p
            for p in prims_push
            if isinstance(p, TrianglesPrimitive) and p.color == pytest.approx(_THRUST_ARROW_COLOR)
        )
        assert thrust_push.triangles[0][2][2] > thrust_push.triangles[1][0][2]

        # 3D spin cones reflect CW vs CCW and bilateral counter vs co-rotating.
        api.set_field(propulsor, "thrust_direction", "-x")
        api.set_field(propulsor, "propulsion_mode", PROPULSION_MODE_PULLER)
        api.set_field(propulsor, "rotation_direction", ROTATION_CW)
        propulsor["transform"]["position"]["y"] = 250.0
        propulsor["mirror"] = "XZ"

        def _top_cone_dy(mirror_mode: str) -> tuple[float, float]:
            propulsor["parameters"]["mirror_rotation"] = mirror_mode
            pr = _propulsor_primitives(propulsor, {propulsor["id"]: propulsor})
            spin_cones = [
                p
                for p in pr
                if isinstance(p, TrianglesPrimitive)
                and p.color == pytest.approx((1.0, 1.0, 1.0, 1.0))
            ]
            # 2 cones per unit × 2 mirrored units = 4 cones; index 0 and 2 are the top cones.
            assert len(spin_cones) == 4
            return (
                spin_cones[0].triangles[0][2][1] - spin_cones[0].triangles[1][0][1],
                spin_cones[2].triangles[0][2][1] - spin_cones[2].triangles[1][0][1],
            )

        dy_primary, dy_counter = _top_cone_dy(MIRROR_ROTATION_COUNTER)
        assert dy_primary * dy_counter < 0.0
        dy_primary_same, dy_same = _top_cone_dy(MIRROR_ROTATION_SAME)
        assert dy_primary_same * dy_same > 0.0

        api.set_field(propulsor, "rotation_direction", ROTATION_CCW)
        assert propulsor["parameters"]["rotation_direction"] == ROTATION_CCW
        api.undo()
        assert propulsor["parameters"]["rotation_direction"] == ROTATION_CW

        # Unchecking Show Arrows hides both thrust and spin arrows while keeping ring + shapes.
        assert editor.show_arrows_checkbox.isChecked()
        editor.show_arrows_checkbox.setChecked(False)
        assert propulsor["parameters"]["show_arrows"] is False
        pr_hidden = _propulsor_primitives(propulsor, {propulsor["id"]: propulsor})
        assert not any(
            getattr(p, "color", None) == pytest.approx(_THRUST_ARROW_COLOR) for p in pr_hidden
        )
        assert not any(
            isinstance(p, TrianglesPrimitive) and p.color == pytest.approx((1.0, 1.0, 1.0, 1.0))
            for p in pr_hidden
        )
        assert any(isinstance(p, RingPrimitive) for p in pr_hidden)
        api.undo()
        assert propulsor["parameters"]["show_arrows"] is True
    finally:
        editor.deleteLater()


def test_propulsor_fields_turn_it_and_keep_catalog_values_read_only() -> None:
    api, propulsor = _propulsor()
    api.set_field(propulsor, "propulsion_mode", PROPULSION_MODE_PULLER)
    api.set_field(propulsor, "thrust_direction", "+z")
    assert propulsor["transform"]["rotation"]["pitch"] == pytest.approx(90.0)
    api.set_field(propulsor, "propulsion_mode", PROPULSION_MODE_PUSHER)
    assert propulsor["transform"]["rotation"]["pitch"] == pytest.approx(-90.0)
    with pytest.raises(ValueError, match="not set directly"):
        api.set_field(propulsor, "motor_kv", 1200.0)
    with pytest.raises(ValueError, match="#RRGGBB"):
        api.set_field(propulsor, "motor_color", "red")
    api.set_field(propulsor, "motor_color", "#112233")
    api.set_field(propulsor, "motor_color", None)
    assert propulsor["parameters"]["motor_color"] is None
    api.set_field(propulsor, "motor_type", "open_bell")
    assert propulsor["parameters"]["motor_bolt_circle"] == 19.0
