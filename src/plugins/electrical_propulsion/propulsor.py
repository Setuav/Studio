"""A propulsor: an electric motor with the propeller on its shaft, how it is turned, its
motor's dimensions and its mass."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from setuav_studio.model.mirror import mirror_plane

PROPULSOR_TYPE = "org.setuav.core:propulsor"

# Masses summed into a single propulsor unit's mass.
PROPULSOR_MASS_KEYS = ("motor_mass", "propeller_mass")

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


def propulsor_unit_count(
    component: Mapping[str, Any], components: Mapping[str, Mapping[str, Any]]
) -> int:
    """Return 2 when the propulsor is mirrored across a plane of the vehicle, else 1."""
    return 2 if mirror_plane(component, components) is not None else 1


def propulsor_mass(parameters: Mapping[str, Any], units: int) -> float:
    """Return the total mass in grams of ``units`` motor and propeller units."""
    unit_mass = sum(
        float(parameters[key]) for key in PROPULSOR_MASS_KEYS if parameters.get(key) is not None
    )
    return unit_mass * units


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
