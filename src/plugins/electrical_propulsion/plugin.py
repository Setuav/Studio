"""Electrical Propulsion Plugin for Setuav Studio."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from plugins.electrical_propulsion.battery import (
    BATTERY_TYPE,
    PACK_FORMAT_NONE,
    battery_geometry,
    battery_pack,
    resolved_pack_format,
)
from plugins.electrical_propulsion.components import Battery, Propulsor
from plugins.electrical_propulsion.components.battery import check_battery
from plugins.electrical_propulsion.components.propulsor import check_propulsor
from plugins.electrical_propulsion.creation import (
    PropulsionCreationController,
    new_battery,
    new_propulsor,
)
from plugins.electrical_propulsion.propulsor import (
    MOTOR_SELECTION_KIND,
    MOTOR_TYPE_NONE,
    MOTOR_TYPE_OPEN_BELL,
    PROPELLER_SELECTION_KIND,
    PROPULSION_MODE_PULLER,
    PROPULSION_MODE_PUSHER,
    PROPULSOR_TYPE,
    motor_type,
    orientation_for_thrust,
    propulsor_mass,
    propulsor_part_nodes,
    propulsor_unit_count,
)
from plugins.electrical_propulsion.shapes import propulsor_mounting_offset
from plugins.electrical_propulsion.solver import (
    SOLVER_ID_AIRSPEED_SWEEP,
    SOLVER_ID_OPERATING_POINT,
    SOLVER_ID_THROTTLE_SWEEP,
    AirspeedSweepSolver,
    OperatingPointSolver,
    ThrottleSweepSolver,
)
from plugins.geometry.engine.boom_geometry import boom_parameters
from setuav_studio.api import (
    ComponentTreeNodeContribution,
    ComponentTypeContribution,
    ParameterField,
    SceneContribution,
    StudioAPI,
    StudioPlugin,
    ToolContribution,
)
from setuav_studio.model.expression import set_expression
from setuav_studio.utilities.envelope import resolve_envelope_definition
from setuav_studio.utilities.transform import anchor_offset, euler_to_matrix, rotate_vector

_ANALYSIS_TOOLBAR_PREFIX = "propulsion.add-"
_ANALYSIS_KEYS = ("throttle-sweep", "airspeed-sweep", "operating-point")
_ANALYSIS_ICONS = {
    "throttle-sweep": "propulsion_throttle_sweep",
    "airspeed-sweep": "propulsion_airspeed_sweep",
    "operating-point": "propulsion_operating_point",
}
_TREE_PROVIDER_ID = "org.setuav.studio.electrical_propulsion.propulsor-parts"
# A body's end anchors, nose and tail, on which a propulsor's mounting face sits flush.
_BODY_TAIL_ANCHORS = frozenset({"fuselage_tail", "pod_tail"})
_BODY_END_ANCHORS = frozenset({"fuselage_nose", "pod_nose"}) | _BODY_TAIL_ANCHORS
_BOOM_STATION_ANCHOR = "boom_station"
_BOOM_END_PLACEMENT_OPTIONS = (
    ("on_boom", "Over / Under Boom"),
    ("boom_end", "Boom End (Inline)"),
)
# Standard geometric clearances for boom-mounted propulsors (independent of 3D Print).
_BOOM_MOUNT_CLEARANCE_MM = 5.0
_BOOM_END_INSET_MM = 10.0
_BOOM_END_OFFSET_DEFAULT_MM = 5.0
# A motor whose axis is closer than 45° to the boom's stands on its end face.
_AXIAL_COSINE = math.sqrt(0.5)
_PART_ICONS = {
    MOTOR_SELECTION_KIND: "propulsion_motor",
    PROPELLER_SELECTION_KIND: "propulsion_propeller",
}


class ElectricalPropulsionPlugin(StudioPlugin):
    """Integrates propulsors (a motor and its propeller) and battery packs."""

    id = "org.setuav.studio.electrical_propulsion"
    icons = "assets/icons"
    name = "Electrical Propulsion"
    author = "Setuav Team"
    description = "Propulsors, battery packs and electrical propulsion analyses."

    def __init__(self) -> None:
        super().__init__()

    def activate(self, api: StudioAPI) -> None:
        component_types = (
            ComponentTypeContribution(
                id=PROPULSOR_TYPE,
                name="Propulsor",
                create=new_propulsor,
                icon="propulsion_propulsor",
                model=Propulsor,
                # A propulsor's fuselage-end and boom mount alignment and mass
                # follow from its parameters, including parameters given by formulas.
                derive=lambda comp, comps: _derive_propulsor(api, comp, comps),
                category="Propulsion",
                derived_mass=True,
                can_be_attach_target=False,
                mirrors=True,
                on_anchor_changed=_on_propulsor_anchor_changed,
                anchor_fields=_propulsor_anchor_fields,
                check=check_propulsor,
            ),
            ComponentTypeContribution(
                id=BATTERY_TYPE,
                name="Battery",
                create=new_battery,
                icon="propulsion_battery",
                model=Battery,
                derive=_derive_battery_mass,
                category="Electrical",
                check=check_battery,
                derived_mass=True,
                derived_envelope=_has_pack_shape,
                can_be_attach_target=False,
            ),
        )
        for ct in component_types:
            api.register_component_type(ct)
        from plugins.electrical_propulsion.upgrade import (
            upgrade_battery_energy,
            upgrade_propulsor_mirror_planes,
        )

        api.register_project_upgrades(
            self.id, (upgrade_propulsor_mirror_planes, upgrade_battery_energy)
        )
        from plugins.electrical_propulsion.operations import CATALOGS, OPERATIONS

        for operation in OPERATIONS:
            api.register_operation(operation)
        for catalog in CATALOGS:
            api.register_catalog(catalog)
        api.derive_components()

        # A propulsor's motor and propeller are nodes beneath it with pages of their own.
        api.register_component_tree_provider(_TREE_PROVIDER_ID, _propulsor_part_tree_nodes)
        from plugins.electrical_propulsion.scene_objects import (
            PROPULSION_LAYER,
            PROPULSION_LAYER_NAME,
            propulsion_scene_objects,
        )

        api.register_scene_provider(
            SceneContribution(PROPULSION_LAYER, PROPULSION_LAYER_NAME, propulsion_scene_objects)
        )

        api.register_solver(
            SOLVER_ID_THROTTLE_SWEEP, ThrottleSweepSolver, icon="propulsion_throttle_sweep"
        )
        api.register_solver(
            SOLVER_ID_AIRSPEED_SWEEP, AirspeedSweepSolver, icon="propulsion_airspeed_sweep"
        )
        api.register_solver(
            SOLVER_ID_OPERATING_POINT, OperatingPointSolver, icon="propulsion_operating_point"
        )
        if api.has_ui:
            self._activate_ui(api)

    def _activate_ui(self, api: StudioAPI) -> None:
        """Contribute the editors, toolbar items, tools and 3D scene of the plugin."""
        from plugins.electrical_propulsion.ui.catalog_dialog import ComponentCatalogDialog
        from plugins.electrical_propulsion.ui.editors import BatteryEditor, PropulsorEditor
        from plugins.electrical_propulsion.ui.editors.propulsor import (
            PropulsorMotorEditor,
            PropulsorPropellerEditor,
        )
        from setuav_studio.api import ToolbarContribution
        from setuav_studio.solver.launch import analysis_available

        for contribution in PropulsionCreationController(api).contributions():
            api.ui.register_toolbar_item(contribution)

        api.ui.register_component_editor(PROPULSOR_TYPE, lambda comp: PropulsorEditor(api, comp))
        api.ui.register_component_editor(BATTERY_TYPE, lambda comp: BatteryEditor(api, comp))
        api.ui.register_kind_editor(
            MOTOR_SELECTION_KIND,
            lambda selection: PropulsorMotorEditor(api, _selected_propulsor(api, selection)),
        )
        api.ui.register_kind_editor(
            PROPELLER_SELECTION_KIND,
            lambda selection: PropulsorPropellerEditor(api, _selected_propulsor(api, selection)),
        )

        def open_component_database() -> None:
            dialog = ComponentCatalogDialog(component_type="all")
            dialog.exec()

        api.ui.register_tool(
            ToolContribution(
                group="Electrical Propulsion",
                title="Component Database…",
                callback=open_component_database,
                icon="propulsion_component_database",
            )
        )

        analyses = (
            (
                ThrottleSweepSolver,
                SOLVER_ID_THROTTLE_SWEEP,
                "Add Throttle Sweep Analysis",
            ),
            (
                AirspeedSweepSolver,
                SOLVER_ID_AIRSPEED_SWEEP,
                "Add Airspeed Sweep Analysis",
            ),
            (
                OperatingPointSolver,
                SOLVER_ID_OPERATING_POINT,
                "Add Propulsion Operating Point Analysis",
            ),
        )
        for index, (key, (solver_cls, solver_id, title)) in enumerate(
            zip(_ANALYSIS_KEYS, analyses, strict=True)
        ):
            api.ui.register_toolbar_item(
                ToolbarContribution(
                    id=f"{_ANALYSIS_TOOLBAR_PREFIX}{key}",
                    title=title,
                    callback=lambda i=solver_id: _add_analysis(api, i),
                    icon=_ANALYSIS_ICONS[key],
                    enabled_when=lambda solver_cls=solver_cls: analysis_available(api, solver_cls),
                    group="analysis",
                    order=210 + index,
                )
            )


def _add_analysis(api: StudioAPI, solver_id: str) -> None:
    """Add an analysis of ``solver_id`` with its default parameters to the project."""
    if api.project is None:
        api.show_status("Open or create a project first.", "warning", 3000)
        return
    config = api.add_analysis(solver_id)
    api.show_status(f"Added {config.name} configuration.", "success", 3000)


def _propulsor_part_tree_nodes(
    component: dict[str, Any],
) -> tuple[ComponentTreeNodeContribution, ...]:
    if component.get("type") != PROPULSOR_TYPE:
        return ()
    return tuple(
        ComponentTreeNodeContribution(
            id=selection["id"],
            title=selection["name"],
            selection=selection,
            icon=_PART_ICONS[selection["kind"]],
        )
        for selection in propulsor_part_nodes(component)
    )


def _selected_propulsor(api: StudioAPI, selection: dict[str, Any]) -> dict[str, Any]:
    project = api.project
    component = project.get_component(selection["component_id"]) if project is not None else None
    if component is None:
        raise LookupError(f"Propulsor '{selection['component_id']}' is not in the project.")
    return component


def _on_propulsor_anchor_changed(component: dict[str, Any], anchor_id: str | None) -> None:
    """Orient a propulsor forward on a fuselage or pod nose (puller) or aft on its tail
    (pusher), and upward on a boom, keeping its configuration there."""
    params = component.get("parameters")
    if anchor_id in _BODY_END_ANCHORS:
        thrust = "-x"
        mode = PROPULSION_MODE_PUSHER if anchor_id in _BODY_TAIL_ANCHORS else PROPULSION_MODE_PULLER
    elif anchor_id == _BOOM_STATION_ANCHOR:
        thrust = "+z"
        mode = (
            str(params.get("propulsion_mode") or PROPULSION_MODE_PULLER)
            if isinstance(params, dict)
            else PROPULSION_MODE_PULLER
        )
    else:
        return
    if isinstance(params, dict):
        params["thrust_direction"] = thrust
        params["propulsion_mode"] = mode
    roll, pitch, yaw = orientation_for_thrust(thrust, mode)
    tf = component.setdefault("transform", {})
    if not isinstance(tf, dict):
        tf = {}
        component["transform"] = tf
    rot = tf.setdefault("rotation", {})
    if not isinstance(rot, dict):
        rot = {}
        tf["rotation"] = rot
    for axis, angle in (("roll", roll), ("pitch", pitch), ("yaw", yaw)):
        rot[axis] = angle
        set_expression(rot, axis, None)


def _align_body_end_mount(
    api: StudioAPI,
    component: dict[str, Any],
    components: Mapping[str, Any],
) -> None:
    """Shift a propulsor on a fuselage or pod nose or tail so its motor mounting face sits
    flush on the surface."""
    anchor = component.get("anchor")
    if not isinstance(anchor, Mapping):
        return
    anchor_id = str(anchor.get("type") or "")
    if anchor_id not in _BODY_END_ANCHORS:
        return
    contrib = api.attachment_anchor(anchor_id)
    if contrib is None:
        return
    target_id = str(component.get("attach_to") or "")
    target = components.get(target_id) if target_id else None
    if target is None or str(target.get("type") or "") != contrib.target_type:
        return
    base = contrib.resolve(component, target, anchor, dict(components))
    if base is None:
        return

    _seat_mounting_face(component, anchor, base)


def _boom_station_fraction(anchor: Mapping[str, Any]) -> float:
    raw = anchor.get("fraction", 1.0)
    try:
        val = float(1.0 if raw is None else raw)
    except (TypeError, ValueError):
        val = 1.0
    return max(0.0, min(1.0, val))


def _propulsor_anchor_fields(
    anchor: Mapping[str, Any],
    anchor_id: str,
) -> tuple[ParameterField, ...]:
    """Return boom-end placement fields when a propulsor sits at a boom end (0 or 1)."""
    if anchor_id != _BOOM_STATION_ANCHOR:
        return ()
    frac = _boom_station_fraction(anchor)
    if 1e-6 < frac < 1.0 - 1e-6:
        return ()
    fields: list[ParameterField] = [
        ParameterField(
            key="end_placement",
            label="End Placement",
            field_type=str,
            default="on_boom",
            options=_BOOM_END_PLACEMENT_OPTIONS,
        )
    ]
    if str(anchor.get("end_placement") or "on_boom") == "boom_end":
        fields.append(
            ParameterField(
                key="end_offset",
                label="End Offset",
                unit="mm",
                quantity="length",
                default=_BOOM_END_OFFSET_DEFAULT_MM,
                min_value=0.0,
                max_value=500.0,
                step=1.0,
                decimals=1,
            )
        )
    return tuple(fields)


def _align_boom_mount(
    api: StudioAPI,
    component: dict[str, Any],
    components: Mapping[str, Any],
) -> None:
    """Seat a boom-station propulsor's motor mounting face relative to the boom.

    - Over/under boom (default): a motor across the boom stands on the side its
      mounting face looks to with standard mount clearance, pulled inward near
      boom ends so its body and mounting hardware stay on the boom.
    - Boom end (inline, when fraction is 0 or 1 and ``end_placement == 'boom_end'``):
      the motor extends past the boom tip by ``end_offset`` and sits inline with
      the boom centerline rather than perched above/below it.
    """
    anchor = component.get("anchor")
    if not isinstance(anchor, Mapping) or anchor.get("type") != _BOOM_STATION_ANCHOR:
        return
    contrib = api.attachment_anchor(_BOOM_STATION_ANCHOR)
    if contrib is None:
        return
    target_id = str(component.get("attach_to") or "")
    target = components.get(target_id) if target_id else None
    if target is None or str(target.get("type") or "") != contrib.target_type:
        return
    base = contrib.resolve(component, target, anchor, dict(components))
    if base is None:
        return

    boom = boom_parameters(target["parameters"]["geometry"])
    x_front, x_rear = -boom.forward_extension, boom.aft_length
    frac = _boom_station_fraction(anchor)
    at_front = frac <= 1e-6
    at_rear = frac >= 1.0 - 1e-6
    inline_end = (at_front or at_rear) and str(
        anchor.get("end_placement") or "on_boom"
    ) == "boom_end"
    raw_end_offset = anchor.get("end_offset", _BOOM_END_OFFSET_DEFAULT_MM)
    try:
        end_offset = max(
            0.0, float(_BOOM_END_OFFSET_DEFAULT_MM if raw_end_offset is None else raw_end_offset)
        )
    except (TypeError, ValueError):
        end_offset = _BOOM_END_OFFSET_DEFAULT_MM

    ax, ay, az = _motor_axis(component)
    if abs(ax) >= _AXIAL_COSINE:
        if inline_end:
            x_axial = (x_front - end_offset) if at_front else (x_rear + end_offset)
            _seat_mounting_face(component, anchor, (x_axial, 0.0, 0.0))
        else:
            _seat_mounting_face(component, anchor, base)
        return

    params = component["parameters"]
    kind = motor_type(params)
    has_motor_geom = kind != MOTOR_TYPE_NONE
    radius = 0.5 * float(params["motor_body_diameter"]) if has_motor_geom else 0.0

    def _boom_half_yz(x_val: float) -> tuple[float, float]:
        if boom.construction == "tube":
            return 0.5 * boom.diameter, 0.5 * boom.diameter
        span_x = x_rear - x_front
        t = max(0.0, min(1.0, (x_val - x_front) / span_x)) if span_x > 1e-9 else 0.0
        diameter = boom.root_diameter + t * (boom.tip_diameter - boom.root_diameter)
        return 0.5 * diameter, 0.5 * diameter * boom.aspect_ratio

    across = math.hypot(ay, az)
    uy, uz = ay / across, az / across

    if inline_end:
        x = (x_front - radius - end_offset) if at_front else (x_rear + radius + end_offset)
        half_y, half_z = _boom_half_yz(x_front if at_front else x_rear)
        reach = math.hypot(half_y * uy, half_z * uz)
        if has_motor_geom:
            body_h = float(params["motor_body_length"]) + (
                float(params["motor_base_height"]) if kind == MOTOR_TYPE_OPEN_BELL else 0.0
            )
            inline_reach = min(reach, 0.5 * body_h)
        else:
            inline_reach = 0.0
        _seat_mounting_face(component, anchor, (x, uy * inline_reach, uz * inline_reach))
        return

    inset = (radius + _BOOM_END_INSET_MM) if has_motor_geom else 0.0
    if x_rear - x_front <= 2.0 * inset:
        x = 0.5 * (x_front + x_rear)
    else:
        x = min(max(base[0], x_front + inset), x_rear - inset)

    half_y, half_z = _boom_half_yz(x)
    reach = math.hypot(half_y * uy, half_z * uz)
    clearance = _BOOM_MOUNT_CLEARANCE_MM if has_motor_geom else 0.0
    # The face looks along the axis into the boom, so it lies against the axis.
    _seat_mounting_face(
        component, anchor, (x, -uy * (reach + clearance), -uz * (reach + clearance))
    )


def _motor_axis(component: Mapping[str, Any]) -> tuple[float, float, float]:
    """The direction from the propeller to the motor's mounting face, in the frame
    of the component the propulsor is attached to."""
    tf = component.get("transform")
    rot = tf.get("rotation") if isinstance(tf, Mapping) else None
    roll = float(rot.get("roll", 0.0)) if isinstance(rot, Mapping) else 0.0
    pitch = float(rot.get("pitch", 0.0)) if isinstance(rot, Mapping) else 0.0
    yaw = float(rot.get("yaw", 0.0)) if isinstance(rot, Mapping) else 0.0
    return rotate_vector((1.0, 0.0, 0.0), euler_to_matrix(roll, pitch, yaw))


def _seat_mounting_face(
    component: dict[str, Any],
    anchor: Mapping[str, Any],
    face: tuple[float, float, float],
) -> None:
    """Place the propulsor so its motor mounting face sits on ``face``, moved by
    the anchor's offset."""
    mount_offset = propulsor_mounting_offset(component["parameters"])
    tf = component.setdefault("transform", {})
    if not isinstance(tf, dict):
        tf = {}
        component["transform"] = tf
    pos = tf.setdefault("position", {})
    if not isinstance(pos, dict):
        pos = {}
        tf["position"] = pos

    ax, ay, az = _motor_axis(component)
    offset = anchor_offset(anchor)
    nx = round(face[0] + float(offset["x"]) - mount_offset * ax, 3)
    ny = round(face[1] + float(offset["y"]) - mount_offset * ay, 3)
    nz = round(face[2] + float(offset["z"]) - mount_offset * az, 3)
    if pos.get("x") != nx or pos.get("y") != ny or pos.get("z") != nz:
        pos["x"] = nx
        pos["y"] = ny
        pos["z"] = nz
        pos.pop("_expressions", None)


def _derive_propulsor(
    api: StudioAPI,
    component: dict[str, Any],
    components: Mapping[str, Any],
) -> None:
    """Align fuselage-end and boom mounts, and derive propulsor mass."""
    _align_body_end_mount(api, component, components)
    _align_boom_mount(api, component, components)
    _derive_propulsor_mass(component, components)


def _derive_propulsor_mass(
    component: dict[str, Any],
    components: Mapping[str, Any],
) -> None:
    """Set the propulsor's mass (2× when mirrored)."""
    units = propulsor_unit_count(component, components)
    component["mass"] = propulsor_mass(component["parameters"], units)


def _has_pack_shape(component: Mapping[str, Any]) -> bool:
    """Whether the battery's pack format gives it a shape, which its envelope follows."""
    parameters = component.get("parameters") or {}
    known = Battery.pack_format.chosen(parameters) is not None
    return known and resolved_pack_format(parameters) != PACK_FORMAT_NONE


def _derive_battery_mass(component: dict[str, Any], _components: Mapping[str, Any]) -> None:
    """Set the battery's mass to its pack mass and keep its box envelope aligned."""
    params = component["parameters"]
    component["mass"] = battery_pack(params).mass_g
    geom = battery_geometry(params)
    if geom.pack_format == PACK_FORMAT_NONE:
        return
    existing = component.get("envelope")
    raw_offset = existing.get("offset_mm") if isinstance(existing, Mapping) else None
    offset: Mapping[str, Any] = raw_offset if isinstance(raw_offset, Mapping) else {}
    component["envelope"] = resolve_envelope_definition(
        {
            "shape": "box",
            "size_mm": {
                "x": geom.length_mm,
                "y": geom.width_mm,
                "z": geom.height_mm,
            },
            "offset_mm": {
                "x": float(offset.get("x", 0.0)),
                "y": float(offset.get("y", 0.0)),
                "z": float(offset.get("z", 0.0)),
            },
        }
    )
