"""Propulsor domain entity model: an electric motor with the propeller on its shaft."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from setuav_studio.api import ParameterField
from setuav_studio.model import Component

PROPULSOR_TYPE = "org.setuav.core:propulsor"

# Masses summed into a single propulsor unit's mass.
PROPULSOR_MASS_KEYS = ("motor_mass", "propeller_mass")

PROPULSOR_SYMMETRY_MODES = ("auto", "bilateral", "single")
PROPULSOR_SYMMETRY_OPTIONS = (
    ("auto", "Follow Parent"),
    ("bilateral", "Bilateral"),
    ("single", "Single"),
)

THRUST_DIRECTIONS = ("-x", "+x", "+z", "-z", "+y", "-y")
THRUST_DIRECTION_OPTIONS = (
    ("-x", "-X (Forward)"),
    ("+x", "+X (Aft)"),
    ("+z", "+Z (Up)"),
    ("-z", "-Z (Down)"),
    ("+y", "+Y (Right)"),
    ("-y", "-Y (Left)"),
)
PROPULSION_MODE_PULLER = "puller"
PROPULSION_MODE_PUSHER = "pusher"
PROPULSION_MODE_OPTIONS = (
    (PROPULSION_MODE_PULLER, "Puller"),
    (PROPULSION_MODE_PUSHER, "Pusher"),
)
ROTATION_CCW = "ccw"
ROTATION_CW = "cw"
ROTATION_DIRECTION_OPTIONS = (
    (ROTATION_CCW, "CCW"),
    (ROTATION_CW, "CW"),
)
MIRROR_ROTATION_COUNTER = "counter"
MIRROR_ROTATION_SAME = "same"
MIRROR_ROTATION_OPTIONS = (
    (MIRROR_ROTATION_COUNTER, "Counter-Rotating"),
    (MIRROR_ROTATION_SAME, "Co-Rotating"),
)

_THRUST_VECTORS: dict[str, tuple[int, int, int]] = {
    "-x": (-1, 0, 0),
    "+x": (1, 0, 0),
    "+y": (0, 1, 0),
    "-y": (0, -1, 0),
    "+z": (0, 0, 1),
    "-z": (0, 0, -1),
}
# Euler (roll, pitch, yaw) in degrees mapping local +X (motor axis) to each unit vector.
_MOTOR_AXIS_ROTATION: dict[tuple[int, int, int], tuple[float, float, float]] = {
    (1, 0, 0): (0.0, 0.0, 0.0),
    (-1, 0, 0): (0.0, 0.0, 180.0),
    (0, 1, 0): (0.0, 0.0, 90.0),
    (0, -1, 0): (0.0, 0.0, -90.0),
    (0, 0, 1): (0.0, -90.0, 0.0),
    (0, 0, -1): (0.0, 90.0, 0.0),
}

MOTOR_TYPE_NONE = "none"
MOTOR_TYPE_CLOSED_CAN = "closed_can"
MOTOR_TYPE_OPEN_BELL = "open_bell"
MOTOR_TYPE_OPTIONS = (
    (MOTOR_TYPE_NONE, "Not Set"),
    (MOTOR_TYPE_CLOSED_CAN, "Closed Can"),
    (MOTOR_TYPE_OPEN_BELL, "Open Bell"),
)

_X_MOUNT_DEFAULTS: dict[str, Any] = {
    "motor_x_mount_span": 44.0,
    "motor_x_mount_thickness": 3.0,
    "motor_x_mount_arm_width": 7.5,
    "motor_x_mount_hole_diameter": 3.2,
}
# The dimensions of each motor type, with those of a common motor of that type:
# a SunnySky X2820 and a BrotherHobby Avenger V3 2812.
MOTOR_TYPE_DIMENSIONS: dict[str, dict[str, Any]] = {
    MOTOR_TYPE_NONE: {},
    MOTOR_TYPE_CLOSED_CAN: {
        "motor_body_diameter": 35.0,
        "motor_body_length": 40.0,
        "motor_shaft_diameter": 5.0,
        "motor_shaft_length": 18.5,
        "motor_boss_diameter": 11.0,
        "motor_boss_height": 2.0,
        "motor_bolt_spacing_a": 19.0,
        "motor_bolt_spacing_b": 25.0,
        "motor_bolt_diameter": 3.0,
        "motor_x_mount": True,
        **_X_MOUNT_DEFAULTS,
    },
    MOTOR_TYPE_OPEN_BELL: {
        "motor_body_diameter": 33.9,
        "motor_body_length": 19.5,
        "motor_base_height": 6.5,
        "motor_shaft_diameter": 5.0,
        "motor_shaft_length": 16.0,
        "motor_bolt_circle": 19.0,
        "motor_bolt_diameter": 3.0,
        "motor_x_mount": False,
        **_X_MOUNT_DEFAULTS,
    },
}


def is_propulsor_mirrored(parameters: Mapping[str, Any]) -> bool:
    """Whether the propulsor represents a bilateral pair of motor+propeller units."""
    return bool(parameters.get("mirror", False))


def thrust_direction(parameters: Mapping[str, Any]) -> str:
    """Target thrust axis (``-x``, ``+x``, ``+y``, ``-y``, ``+z``, ``-z``)."""
    raw = str(parameters.get("thrust_direction") or "-x").lower()
    return raw if raw in _THRUST_VECTORS else "-x"


def propulsion_mode(parameters: Mapping[str, Any]) -> str:
    """Propulsor configuration: ``puller`` (thrust away from motor) or ``pusher`` (toward motor)."""
    raw = str(parameters.get("propulsion_mode") or PROPULSION_MODE_PULLER).lower()
    return (
        raw if raw in (PROPULSION_MODE_PULLER, PROPULSION_MODE_PUSHER) else PROPULSION_MODE_PULLER
    )


def is_pusher(parameters: Mapping[str, Any]) -> bool:
    """Whether thrust pushes toward the motor (``pusher``) rather than away (``puller``)."""
    return propulsion_mode(parameters) == PROPULSION_MODE_PUSHER


def rotation_direction(parameters: Mapping[str, Any]) -> str:
    """Spin direction viewed from the shaft tip toward the motor: ``ccw`` or ``cw``."""
    raw = str(parameters.get("rotation_direction") or ROTATION_CCW).lower()
    return raw if raw in (ROTATION_CCW, ROTATION_CW) else ROTATION_CCW


def is_clockwise(parameters: Mapping[str, Any]) -> bool:
    """Whether the propeller spins clockwise when viewed from the shaft tip toward the motor."""
    return rotation_direction(parameters) == ROTATION_CW


def mirror_rotation(parameters: Mapping[str, Any]) -> str:
    """How the mirrored twin spins: ``counter`` (opposite) or ``same`` (co-rotating)."""
    raw = str(parameters.get("mirror_rotation") or MIRROR_ROTATION_COUNTER).lower()
    return (
        raw if raw in (MIRROR_ROTATION_COUNTER, MIRROR_ROTATION_SAME) else MIRROR_ROTATION_COUNTER
    )


def show_arrows(parameters: Mapping[str, Any]) -> bool:
    """Whether to draw the 3D spin and thrust direction arrows in the viewport."""
    raw = parameters.get("show_arrows")
    return True if raw is None else bool(raw)


def orientation_for_thrust(direction: str, mode: str) -> tuple[float, float, float]:
    """Return ``(roll, pitch, yaw)`` in degrees that orients motor and propeller for
    ``direction`` and ``mode`` (``puller`` or ``pusher``).
    """
    tx, ty, tz = _THRUST_VECTORS[direction]
    motor_vec = (tx, ty, tz) if mode == PROPULSION_MODE_PUSHER else (-tx, -ty, -tz)
    return _MOTOR_AXIS_ROTATION[motor_vec]


def propulsor_unit_count(parameters: Mapping[str, Any]) -> int:
    """Return 2 when the propulsor is mirrored across the symmetry plane, else 1."""
    return 2 if is_propulsor_mirrored(parameters) else 1


def propulsor_mass(parameters: Mapping[str, Any]) -> float:
    """Return total mass in grams of the propulsor (2× when bilateral)."""
    unit_mass = sum(
        float(parameters[key]) for key in PROPULSOR_MASS_KEYS if parameters.get(key) is not None
    )
    return unit_mass * propulsor_unit_count(parameters)


def resolve_propulsor_symmetry(
    component: dict[str, Any],
    components: Mapping[str, dict[str, Any]],
) -> bool:
    """Sync ``parameters['mirror']`` from ``symmetry`` (``auto``/``bilateral``/``single``)."""
    params = component.get("parameters")
    if not isinstance(params, dict):
        return False

    sym = params.get("symmetry")
    if sym == "bilateral":
        mirror = True
    elif sym == "single":
        mirror = False
    elif sym == "auto":
        parent_id = str(component.get("attach_to") or "")
        parent = components.get(parent_id) if parent_id else None
        if parent is not None:
            from setuav_studio.utilities.mass_balance import is_mirrored_component

            mirror = is_mirrored_component(parent, dict(components))
        else:
            mirror = False
    else:
        return bool(params.get("mirror", False))

    params["mirror"] = mirror
    return mirror


def has_motor(parameters: Mapping[str, Any]) -> bool:
    """Whether a motor has been picked from the catalog."""
    return parameters.get("motor_model") is not None


def has_propeller(parameters: Mapping[str, Any]) -> bool:
    """Whether a propeller has been picked from the catalog."""
    return parameters.get("propeller_catalog_id") is not None


def motor_type(parameters: Mapping[str, Any]) -> str:
    """The motor's geometry type; projects saved before motors had one have none set."""
    return str(parameters.get("motor_type", MOTOR_TYPE_NONE))


def motor_geometry_keys(parameters: Mapping[str, Any]) -> tuple[str, ...]:
    """The geometry parameters in use: those of the motor's type, and the X mount's when fitted."""
    return tuple(
        key
        for key in MOTOR_TYPE_DIMENSIONS[motor_type(parameters)]
        if key not in _X_MOUNT_DEFAULTS or parameters.get("motor_x_mount")
    )


def motor_type_parameters(new_type: str) -> dict[str, Any]:
    """Every geometry parameter after ``new_type`` is picked; those it does not use are empty."""
    unused = {
        key: False if key == "motor_x_mount" else None
        for dimensions in MOTOR_TYPE_DIMENSIONS.values()
        for key in dimensions
    }
    return {"motor_type": new_type, **unused, **MOTOR_TYPE_DIMENSIONS[new_type]}


def _length_field(
    key: str, label: str, tooltip: str = "", *, min_value: float = 0.1, max_value: float = 500.0
) -> ParameterField:
    return ParameterField(
        key=key,
        label=label,
        unit="mm",
        quantity="length",
        field_type=float,
        default=None,
        min_value=min_value,
        max_value=max_value,
        decimals=1,
        tooltip=tooltip,
    )


class PropulsorModel(Component):
    """Domain model for Propulsor (org.setuav.core:propulsor).

    A propulsor is one electric motor and the propeller on its shaft, each picked
    from the PyThrust catalogs. A new propulsor has neither; until they are picked
    their parameters are empty. The component mass is stored and kept equal to the
    motor and propeller masses.
    """

    COMPONENT_TYPE = PROPULSOR_TYPE

    motor_manufacturer = ParameterField(
        key="motor_manufacturer", label="Manufacturer", field_type=str, default=None
    )
    motor_model = ParameterField(key="motor_model", label="Model", field_type=str, default=None)
    motor_kv = ParameterField(
        key="motor_kv",
        label="Velocity Constant (KV)",
        unit="RPM/V",
        field_type=float,
        default=None,
        min_value=10.0,
        max_value=20000.0,
        decimals=0,
        tooltip="Motor velocity constant in revolutions per minute per volt.",
    )
    motor_resistance = ParameterField(
        key="motor_resistance",
        label="Winding Resistance (Rm)",
        unit="Ω",
        quantity="resistance",
        field_type=float,
        default=None,
        min_value=0.0001,
        max_value=10.0,
        decimals=4,
        tooltip="Phase-to-phase winding resistance.",
    )
    motor_no_load_current = ParameterField(
        key="motor_no_load_current",
        label="No-Load Current (I0)",
        unit="A",
        quantity="current",
        field_type=float,
        default=None,
        min_value=0.0,
        max_value=50.0,
        decimals=2,
        tooltip="No-load current at the reference test voltage.",
    )
    motor_max_current = ParameterField(
        key="motor_max_current",
        label="Max Current",
        unit="A",
        quantity="current",
        field_type=float,
        default=None,
        min_value=0.1,
        max_value=1000.0,
        decimals=1,
        tooltip="Maximum continuous motor current.",
    )
    motor_mass = ParameterField(
        key="motor_mass",
        label="Mass",
        unit="g",
        quantity="mass",
        field_type=float,
        default=None,
        min_value=0.0,
        max_value=1e5,
        decimals=1,
    )
    motor_type = ParameterField(
        key="motor_type",
        label="Motor Type",
        field_type=str,
        default=MOTOR_TYPE_NONE,
        options=MOTOR_TYPE_OPTIONS,
        tooltip="Closed Can: a long can on a flat base. Open Bell: a short bell on a base with feet.",
    )
    motor_body_diameter = _length_field("motor_body_diameter", "Body Diameter")
    motor_body_length = _length_field(
        "motor_body_length", "Body Length", "Length of the can or bell, without shaft and base."
    )
    motor_base_height = _length_field(
        "motor_base_height", "Base Height", "From the back of the bell to the mounting face."
    )
    motor_shaft_diameter = _length_field("motor_shaft_diameter", "Shaft Diameter")
    motor_shaft_length = _length_field(
        "motor_shaft_length", "Shaft Length", "From the front of the body to the shaft's tip."
    )
    motor_boss_diameter = _length_field(
        "motor_boss_diameter", "Rear Boss Diameter", "Bearing boss under the motor base."
    )
    motor_boss_height = _length_field(
        "motor_boss_height", "Rear Boss Height", "0 for no boss.", min_value=0.0
    )
    motor_bolt_spacing_a = _length_field(
        "motor_bolt_spacing_a", "Bolt Spacing A", "Between the two bolts on the first diagonal."
    )
    motor_bolt_spacing_b = _length_field(
        "motor_bolt_spacing_b", "Bolt Spacing B", "Between the two bolts on the second diagonal."
    )
    motor_bolt_circle = _length_field(
        "motor_bolt_circle", "Bolt Circle", "Diameter of the circle through the four bolts."
    )
    motor_bolt_diameter = _length_field(
        "motor_bolt_diameter", "Bolt Diameter", "Thread of the mounting bolts: 3 for M3."
    )
    motor_x_mount = ParameterField(
        key="motor_x_mount",
        label="X Mount",
        field_type=bool,
        default=False,
        tooltip="The X-shaped adapter plate between the motor and the airframe.",
    )
    motor_x_mount_span = _length_field(
        "motor_x_mount_span", "X Mount Hole Span", "Between opposite airframe holes."
    )
    motor_x_mount_thickness = _length_field("motor_x_mount_thickness", "X Mount Thickness")
    motor_x_mount_arm_width = _length_field("motor_x_mount_arm_width", "X Mount Arm Width")
    motor_x_mount_hole_diameter = _length_field("motor_x_mount_hole_diameter", "X Mount Hole")
    motor_color = ParameterField(
        key="motor_color",
        label="Body Color",
        field_type=str,
        default=None,
        tooltip="Motor side/bell housing color (#RRGGBB).",
    )
    motor_accent_color = ParameterField(
        key="motor_accent_color",
        label="Top Color",
        field_type=str,
        default=None,
        tooltip="Motor front cap/ring accent color (#RRGGBB).",
    )
    propeller_catalog_id = ParameterField(
        key="propeller_catalog_id",
        label="Catalog Entry",
        field_type=str,
        default=None,
        tooltip="PyThrust catalog entry of the propeller's thrust and power data.",
    )
    propeller_diameter = ParameterField(
        key="propeller_diameter",
        label="Diameter",
        unit="mm",
        quantity="length",
        field_type=float,
        default=None,
        min_value=1.0,
        max_value=1e4,
        decimals=1,
    )
    propeller_pitch = ParameterField(
        key="propeller_pitch",
        label="Pitch",
        unit="mm",
        quantity="length",
        field_type=float,
        default=None,
        min_value=0.0,
        max_value=1e4,
        decimals=1,
    )
    propeller_blade_count = ParameterField(
        key="propeller_blade_count",
        label="Blades",
        field_type=int,
        default=None,
        min_value=1,
        max_value=12,
        decimals=0,
    )
    propeller_mass = ParameterField(
        key="propeller_mass",
        label="Mass",
        unit="g",
        quantity="mass",
        field_type=float,
        default=None,
        min_value=0.0,
        max_value=1e5,
        decimals=1,
        tooltip="The catalog has no propeller masses; enter the propeller's own.",
    )
    propeller_color = ParameterField(
        key="propeller_color",
        label="Color",
        field_type=str,
        default=None,
        tooltip="Propeller hub and blade color (#RRGGBB).",
    )

    thrust_direction = ParameterField(
        key="thrust_direction",
        label="Thrust Direction",
        field_type=str,
        default="-x",
        options=THRUST_DIRECTION_OPTIONS,
        tooltip="Target thrust axis in the parent frame (-X is forward, +Z is up).",
    )
    propulsion_mode = ParameterField(
        key="propulsion_mode",
        label="Configuration",
        field_type=str,
        default=PROPULSION_MODE_PULLER,
        options=PROPULSION_MODE_OPTIONS,
        tooltip="Puller pulls away from the motor; Pusher pushes toward the motor.",
    )
    rotation_direction = ParameterField(
        key="rotation_direction",
        label="Rotation",
        field_type=str,
        default=ROTATION_CCW,
        options=ROTATION_DIRECTION_OPTIONS,
        tooltip="Spin direction viewed from the shaft tip looking toward the motor (top-down for vertical rotors).",
    )
    mirror_rotation = ParameterField(
        key="mirror_rotation",
        label="Mirror Spin",
        field_type=str,
        default=MIRROR_ROTATION_COUNTER,
        options=MIRROR_ROTATION_OPTIONS,
        tooltip="Counter-Rotating cancels torque on bilateral pairs; Co-Rotating uses identical propellers.",
    )
    show_arrows = ParameterField(
        key="show_arrows",
        label="Show Arrows",
        field_type=bool,
        default=True,
        tooltip="Show 3D rotation and thrust direction arrows in the viewport.",
    )
    symmetry = ParameterField(
        key="symmetry",
        label="Symmetry",
        field_type=str,
        default="auto",
        options=PROPULSOR_SYMMETRY_OPTIONS,
    )
    mirror = ParameterField(
        key="mirror",
        label="Mirrored",
        field_type=bool,
        default=False,
    )

    @property
    def unit_count(self) -> int:
        return propulsor_unit_count(self.parameters)

    @classmethod
    def default_parameters(cls) -> dict[str, Any]:
        """Parameter set of a new propulsor, with no motor or propeller picked."""
        return {field.key: field.default for field in cls.get_scalar_fields()}


# The selection kinds of a propulsor's motor and propeller nodes in the project tree.
MOTOR_SELECTION_KIND = "propulsor-motor"
PROPELLER_SELECTION_KIND = "propulsor-propeller"


def propulsor_part_nodes(component: dict[str, Any]) -> tuple[dict[str, str], ...]:
    """Selections of a propulsor's motor and propeller nodes in the project tree.

    The nodes are named after their part; the picked catalog model shows in the editor.
    """
    component_id = str(component["id"])
    return (
        {
            "kind": MOTOR_SELECTION_KIND,
            "id": f"{component_id}:motor",
            "component_id": component_id,
            "name": "Motor",
        },
        {
            "kind": PROPELLER_SELECTION_KIND,
            "id": f"{component_id}:propeller",
            "component_id": component_id,
            "name": "Propeller",
        },
    )
