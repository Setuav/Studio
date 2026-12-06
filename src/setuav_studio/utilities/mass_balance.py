"""Universal mass, center-of-gravity, and inertia tensor aggregation for aircraft components."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any, cast

from setuav_studio.model.mass import (
    ComponentMassProperties,
    InertiaTensor,
    MassProperties,
    Vector3,
)
from setuav_studio.utilities.transform import (
    Matrix3,
    euler_to_matrix,
    inverse_rotate_vector,
    resolve_world_transform,
    rotate_vector,
    transpose_matrix,
)

Matrix3x3 = tuple[
    tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]
]


def _matmul(left: Matrix3 | Matrix3x3, right: Matrix3 | Matrix3x3) -> Matrix3x3:
    return (
        (
            sum(left[0][k] * right[k][0] for k in range(3)),
            sum(left[0][k] * right[k][1] for k in range(3)),
            sum(left[0][k] * right[k][2] for k in range(3)),
        ),
        (
            sum(left[1][k] * right[k][0] for k in range(3)),
            sum(left[1][k] * right[k][1] for k in range(3)),
            sum(left[1][k] * right[k][2] for k in range(3)),
        ),
        (
            sum(left[2][k] * right[k][0] for k in range(3)),
            sum(left[2][k] * right[k][1] for k in range(3)),
            sum(left[2][k] * right[k][2] for k in range(3)),
        ),
    )


def _parallel_axis(mass_kg: float, offset_m: Vector3) -> Matrix3x3:
    dx, dy, dz = offset_m
    return (
        (mass_kg * (dy * dy + dz * dz), -mass_kg * dx * dy, -mass_kg * dx * dz),
        (-mass_kg * dx * dy, mass_kg * (dx * dx + dz * dz), -mass_kg * dy * dz),
        (-mass_kg * dx * dz, -mass_kg * dy * dz, mass_kg * (dx * dx + dy * dy)),
    )


def _add_matrix(left: Matrix3x3, right: Matrix3x3) -> Matrix3x3:
    return (
        (left[0][0] + right[0][0], left[0][1] + right[0][1], left[0][2] + right[0][2]),
        (left[1][0] + right[1][0], left[1][1] + right[1][1], left[1][2] + right[1][2]),
        (left[2][0] + right[2][0], left[2][1] + right[2][1], left[2][2] + right[2][2]),
    )


def _number(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def resolve_component_local_cg(component: dict[str, Any]) -> tuple[float, float, float]:
    """Resolve component local CG offset in mm relative to its coordinate origin.

    Each axis comes from ``local_cg_mm`` when that axis is declared there, otherwise
    from the envelope centroid, otherwise 0.
    """
    declared = component.get("local_cg_mm")
    declared = declared if isinstance(declared, dict) else {}
    envelope = component.get("envelope")
    offset = envelope.get("offset_mm") if isinstance(envelope, dict) else None
    offset = offset if isinstance(offset, dict) else {}
    x, y, z = (
        _number(declared[axis]) if axis in declared else _number(offset.get(axis))
        for axis in ("x", "y", "z")
    )
    return x, y, z


def resolve_component_local_inertia(
    component: dict[str, Any],
    mass_kg: float,
) -> InertiaTensor:
    """Resolve local inertia tensor in kg·m².

    Each entry comes from ``inertia_kg_m2`` when it is declared there, otherwise from
    the envelope's unit inertia times ``mass_kg``, otherwise 0.
    """
    declared = component.get("inertia_kg_m2")
    declared = declared if isinstance(declared, dict) else {}
    envelope = component.get("envelope")
    unit = envelope.get("unit_inertia") if isinstance(envelope, dict) else None
    unit = unit if isinstance(unit, dict) else {}
    values = {
        key: _number(declared[key]) if key in declared else mass_kg * _number(unit.get(key))
        for key in ("ixx", "iyy", "izz", "ixy", "ixz", "iyz")
    }
    return InertiaTensor(**values)


def _mirrored_pair_local_inertia(
    inertia_local: InertiaTensor,
    mass_kg: float,
    world_rot_deg: tuple[float, float, float],
    frame_rot_deg: tuple[float, float, float],
    y_in_frame_m: float,
) -> InertiaTensor:
    """Return the combined inertia tensor of a mirrored pair expressed in the local frame.

    The component's declared or envelope ``inertia_local`` covers a single side scaled to
    ``mass_kg`` (so each half of mass ``mass_kg / 2`` has half that intrinsic inertia about
    its own half-CG). Reflecting across the mirror frame's XZ plane cancels ``Ixy`` and
    ``Iyz`` in the mirror frame, and the symmetric ``±y_in_frame_m`` separation adds the
    exact parallel-axis (Steiner) contribution ``mass_kg * y_in_frame_m**2`` to ``Ixx``
    and ``Izz``.
    """
    r_world = euler_to_matrix(*world_rot_deg)
    r_frame = euler_to_matrix(*frame_rot_deg)
    r_frame_t = transpose_matrix(r_frame)
    r_rel = _matmul(r_frame_t, r_world)
    r_rel_t = transpose_matrix(r_rel)

    local_mat = cast(Matrix3x3, inertia_local.as_matrix())
    in_frame = _matmul(_matmul(r_rel, local_mat), r_rel_t)

    # Average with XZ-plane reflection S = diag(1, -1, 1): keeps xx, yy, zz, xz; zeroes xy, yz.
    # Add Steiner term m * y^2 for the two half-masses at ±y_in_frame_m.
    steiner = mass_kg * (y_in_frame_m * y_in_frame_m)
    pair_frame: Matrix3x3 = (
        (in_frame[0][0] + steiner, 0.0, in_frame[0][2]),
        (0.0, in_frame[1][1], 0.0),
        (in_frame[2][0], 0.0, in_frame[2][2] + steiner),
    )
    pair_local = _matmul(_matmul(r_rel_t, pair_frame), r_rel)
    return InertiaTensor.from_matrix(pair_local)


def _mat_vec_mul(matrix: Matrix3 | Matrix3x3, vec: Vector3) -> Vector3:
    return (
        matrix[0][0] * vec[0] + matrix[0][1] * vec[1] + matrix[0][2] * vec[2],
        matrix[1][0] * vec[0] + matrix[1][1] * vec[1] + matrix[1][2] * vec[2],
        matrix[2][0] * vec[0] + matrix[2][1] * vec[1] + matrix[2][2] * vec[2],
    )


def get_all_components(project_or_components: Any) -> list[dict[str, Any]]:
    from setuav_studio.project.document import ProjectDocument

    if isinstance(project_or_components, ProjectDocument):
        raw_components = project_or_components.data.get("components", [])
    elif isinstance(project_or_components, dict):
        raw_components = project_or_components.get("components", [])
        if not isinstance(raw_components, list):
            raw_components = list(project_or_components.values())
    elif isinstance(project_or_components, (list, tuple)):
        raw_components = list(project_or_components)
    else:
        raw_components = []
    return [c for c in raw_components if isinstance(c, dict) and c.get("id")]


def get_component_subparts(
    comp_id: str,
    project_or_components: Any,
    subpart_types: Collection[str],
) -> list[dict[str, Any]]:
    """Return the subparts of ``comp_id``: components of ``subpart_types`` attached to it,
    and their own subparts."""
    all_comps = get_all_components(project_or_components)
    result: list[dict[str, Any]] = []
    owners = {comp_id}
    while owners:
        found = [
            c
            for c in all_comps
            if c.get("type") in subpart_types
            and str(c.get("attach_to") or "") in owners
            and c not in result
        ]
        result.extend(found)
        owners = {str(c["id"]) for c in found}
    return result


def get_component_intrinsic_mass_g(component: dict[str, Any]) -> float:
    """Return component intrinsic mass in grams, without its subparts."""
    mass_g = _number(component.get("mass", 0.0))
    return max(0.0, mass_g)


def resolve_aircraft_total_mass_g(project_or_components: Any) -> float:
    """Return total aircraft mass in grams across all project components."""
    components = get_all_components(project_or_components)
    return sum(get_component_intrinsic_mass_g(comp) for comp in components)


def resolve_component_intrinsic_mass_properties(
    comp_or_id: str | dict[str, Any],
    project_or_components: Any,
) -> ComponentMassProperties:
    """Resolve intrinsic mass properties for a single component in local and body frames."""
    all_comps = get_all_components(project_or_components)
    by_id = {str(c["id"]): c for c in all_comps}
    comp = by_id.get(comp_or_id) if isinstance(comp_or_id, str) else comp_or_id
    comp_id = str(comp.get("id") or "") if isinstance(comp, dict) else ""
    if not comp or not comp_id:
        return ComponentMassProperties(
            component_id="",
            component_name="",
            mass_kg=0.0,
            cg_local_m=(0.0, 0.0, 0.0),
            cg_body_m=(0.0, 0.0, 0.0),
            inertia_local_kg_m2=InertiaTensor(),
            source="declared",
            quality="valid",
            component_type="",
        )

    comp_type = str(comp.get("type") or "").lower()
    mass_g = get_component_intrinsic_mass_g(comp)
    mass_kg = mass_g / 1000.0

    cg_local_mm = resolve_component_local_cg(comp)
    cg_local_m: Vector3 = (
        cg_local_mm[0] / 1000.0,
        cg_local_mm[1] / 1000.0,
        cg_local_mm[2] / 1000.0,
    )
    inertia_local = resolve_component_local_inertia(comp, mass_kg)

    world_pos_mm, world_rot_deg = resolve_world_transform(comp_id, by_id)
    rx, ry, rz = rotate_vector(cg_local_mm, world_rot_deg)
    cg_body_mm = (world_pos_mm[0] + rx, world_pos_mm[1] + ry, world_pos_mm[2] + rz)

    mirror_frame = resolve_mirror_frame(comp, by_id)
    if mirror_frame is not None:
        # The mass covers both halves; the mirrored half is reflected in the XZ
        # plane of the frame the surface is attached in, so the pair's CG lies in
        # that plane and the ±y_frame separation contributes m·y_frame² to Ixx/Izz.
        frame_pos_mm, frame_rot_deg = mirror_frame
        offset = tuple(cg_body_mm[i] - frame_pos_mm[i] for i in range(3))
        in_frame = inverse_rotate_vector((offset[0], offset[1], offset[2]), frame_rot_deg)
        mx, my, mz = rotate_vector((in_frame[0], 0.0, in_frame[2]), frame_rot_deg)
        cg_body_mm = (frame_pos_mm[0] + mx, frame_pos_mm[1] + my, frame_pos_mm[2] + mz)
        inertia_local = _mirrored_pair_local_inertia(
            inertia_local,
            mass_kg,
            world_rot_deg,
            frame_rot_deg,
            in_frame[1] / 1000.0,
        )

    cg_body_m: Vector3 = (
        cg_body_mm[0] / 1000.0,
        cg_body_mm[1] / 1000.0,
        cg_body_mm[2] / 1000.0,
    )

    return ComponentMassProperties(
        component_id=comp_id,
        component_name=str(comp.get("name") or comp_id),
        mass_kg=mass_kg,
        cg_local_m=cg_local_m,
        cg_body_m=cg_body_m,
        inertia_local_kg_m2=inertia_local,
        source="declared",
        quality="valid",
        component_type=comp_type,
    )


def resolve_component_aggregate_mass_properties(
    comp_id: str,
    project_or_components: Any,
    subpart_types: Collection[str],
) -> ComponentMassProperties:
    """Aggregate mass, center of gravity, and inertia tensor for comp_id and its subparts."""
    all_comps = get_all_components(project_or_components)
    by_id = {str(c["id"]): c for c in all_comps}
    root_comp = by_id.get(comp_id)
    if root_comp is None:
        return ComponentMassProperties(
            component_id=comp_id,
            component_name=comp_id,
            mass_kg=0.0,
            cg_local_m=(0.0, 0.0, 0.0),
            cg_body_m=(0.0, 0.0, 0.0),
            inertia_local_kg_m2=InertiaTensor(),
            source="aggregated",
            quality="valid",
            component_type="",
        )

    descendants = get_component_subparts(comp_id, all_comps, subpart_types)
    if not descendants:
        intrinsic = resolve_component_intrinsic_mass_properties(root_comp, all_comps)
        return ComponentMassProperties(
            component_id=comp_id,
            component_name=intrinsic.component_name,
            mass_kg=round(intrinsic.mass_kg, 6),
            cg_local_m=intrinsic.cg_local_m,
            cg_body_m=intrinsic.cg_body_m,
            inertia_local_kg_m2=intrinsic.inertia_local_kg_m2,
            source="declared",
            quality=intrinsic.quality,
            component_type=intrinsic.component_type,
        )

    # The component itself and its subparts
    subtree = [root_comp, *descendants]
    items: list[ComponentMassProperties] = []
    for c in subtree:
        c_item = resolve_component_intrinsic_mass_properties(c, all_comps)
        if c_item.mass_kg > 0.0:
            items.append(c_item)

    comp_name = str(root_comp.get("name") or comp_id)
    comp_type = str(root_comp.get("type") or "").lower()

    world_pos_mm, world_rot_deg = resolve_world_transform(comp_id, by_id)
    world_pos_m: Vector3 = (
        world_pos_mm[0] / 1000.0,
        world_pos_mm[1] / 1000.0,
        world_pos_mm[2] / 1000.0,
    )
    r_root = euler_to_matrix(*world_rot_deg)
    r_root_inv = transpose_matrix(r_root)

    total_mass_kg = sum(it.mass_kg for it in items)
    if total_mass_kg <= 0.0:
        cg_local_mm = resolve_component_local_cg(root_comp)
        cg_local_m: Vector3 = (
            cg_local_mm[0] / 1000.0,
            cg_local_mm[1] / 1000.0,
            cg_local_mm[2] / 1000.0,
        )
        rx, ry, rz = rotate_vector(cg_local_mm, world_rot_deg)
        cg_body_m: Vector3 = (
            world_pos_m[0] + rx / 1000.0,
            world_pos_m[1] + ry / 1000.0,
            world_pos_m[2] + rz / 1000.0,
        )
        return ComponentMassProperties(
            component_id=comp_id,
            component_name=comp_name,
            mass_kg=0.0,
            cg_local_m=cg_local_m,
            cg_body_m=cg_body_m,
            inertia_local_kg_m2=InertiaTensor(),
            source="aggregated",
            quality="valid",
            component_type=comp_type,
        )

    # 1. Body CG
    total_cg_body_m = cast(
        Vector3,
        tuple(
            sum(it.mass_kg * it.cg_body_m[axis] for it in items) / total_mass_kg
            for axis in range(3)
        ),
    )

    # 2. Local CG in root component's coordinate frame
    delta_world_m = cast(
        Vector3,
        tuple(total_cg_body_m[i] - world_pos_m[i] for i in range(3)),
    )
    total_cg_local_m = _mat_vec_mul(r_root_inv, delta_world_m)

    # 3. Total inertia tensor about total_cg_body_m in world frame
    zero_mat: Matrix3x3 = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    total_inertia_world = zero_mat

    for it in items:
        _, item_world_rot_deg = resolve_world_transform(it.component_id, by_id)
        r_item = euler_to_matrix(*item_world_rot_deg)
        r_item_t = transpose_matrix(r_item)

        local_mat = cast(Matrix3x3, it.inertia_local_kg_m2.as_matrix())
        body_mat = _matmul(_matmul(r_item, local_mat), r_item_t)

        offset_m = cast(
            Vector3,
            tuple(it.cg_body_m[i] - total_cg_body_m[i] for i in range(3)),
        )
        parallel_mat = _parallel_axis(it.mass_kg, offset_m)
        total_inertia_world = _add_matrix(total_inertia_world, _add_matrix(body_mat, parallel_mat))

    # Transform total inertia from world frame into root component's local frame
    total_inertia_local = _matmul(_matmul(r_root_inv, total_inertia_world), r_root)

    return ComponentMassProperties(
        component_id=comp_id,
        component_name=comp_name,
        mass_kg=round(total_mass_kg, 6),
        cg_local_m=cast(
            Vector3,
            (
                round(total_cg_local_m[0], 6),
                round(total_cg_local_m[1], 6),
                round(total_cg_local_m[2], 6),
            ),
        ),
        cg_body_m=cast(
            Vector3,
            (
                round(total_cg_body_m[0], 6),
                round(total_cg_body_m[1], 6),
                round(total_cg_body_m[2], 6),
            ),
        ),
        inertia_local_kg_m2=InertiaTensor.from_matrix(total_inertia_local),
        source="aggregated",
        quality="valid",
        component_type=comp_type,
    )


def resolve_aircraft_mass_properties(
    project_or_components: Any,
) -> MassProperties:
    """Aggregate total aircraft mass, center of gravity, and 3D inertia tensor in body frame.

    All components with intrinsic mass are aggregated directly in aircraft body frame without
    requiring hardcoded component type or ID exceptions. Result masses are in kg, CG in meters,
    and inertia in kg·m².
    """
    components = get_all_components(project_or_components)
    by_id: dict[str, dict[str, Any]] = {str(c["id"]): c for c in components}

    result_items: list[ComponentMassProperties] = []

    for comp in components:
        item = resolve_component_intrinsic_mass_properties(comp, components)
        if item.mass_kg > 0.0:
            result_items.append(item)

    if not result_items:
        return MassProperties(
            mass_kg=0.0,
            cg_body_m=(0.0, 0.0, 0.0),
            inertia_cg_kg_m2=InertiaTensor(),
        )

    total_mass_kg = sum(item.mass_kg for item in result_items)
    if total_mass_kg <= 0.0:
        return MassProperties(
            mass_kg=0.0,
            cg_body_m=(0.0, 0.0, 0.0),
            inertia_cg_kg_m2=InertiaTensor(),
        )

    total_cg_m = cast(
        Vector3,
        tuple(
            sum(item.mass_kg * item.cg_body_m[axis] for item in result_items) / total_mass_kg
            for axis in range(3)
        ),
    )

    zero_mat: Matrix3x3 = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    total_inertia = zero_mat

    for item in result_items:
        _, world_rot_deg = resolve_world_transform(item.component_id, by_id)
        r_mat = euler_to_matrix(*world_rot_deg)
        r_mat_t = transpose_matrix(r_mat)

        local_mat = cast(Matrix3x3, item.inertia_local_kg_m2.as_matrix())
        body_mat = _matmul(_matmul(r_mat, local_mat), r_mat_t)

        offset_m = cast(
            Vector3,
            tuple(item.cg_body_m[i] - total_cg_m[i] for i in range(3)),
        )
        parallel_mat = _parallel_axis(item.mass_kg, offset_m)
        total_inertia = _add_matrix(total_inertia, _add_matrix(body_mat, parallel_mat))

    return MassProperties(
        mass_kg=round(total_mass_kg, 6),
        cg_body_m=cast(
            Vector3,
            (round(total_cg_m[0], 6), round(total_cg_m[1], 6), round(total_cg_m[2], 6)),
        ),
        inertia_cg_kg_m2=InertiaTensor.from_matrix(total_inertia),
    )


def is_mirrored_component(
    component: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
) -> bool:
    """Return whether the component has a mirrored half.

    A component is mirrored by its own geometry or top-level ``parameters.mirror``;
    a control surface follows the lifting surface it attaches to unless its Symmetry Mode
    is None (Single).
    """
    return resolve_mirror_frame(component, by_id) is not None


def resolve_mirror_frame(
    component: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    """World position and rotation of the frame a mirrored component is reflected in.

    None when the component has no mirrored half.
    """
    mirrored = component
    if not _geometry_mirror(component):
        if component.get("type") != "org.setuav.core:control-surface":
            return None
        geometry = component.get("parameters", {}).get("geometry", {})
        if str(geometry.get("symmetry_mode") or "auto").lower() == "none":
            return None
        surface = by_id.get(str(component.get("attach_to") or ""))
        if surface is None or not _geometry_mirror(surface):
            return None
        mirrored = surface
    seen = {str(mirrored.get("id") or "")}
    while True:
        parent_id = str(mirrored.get("attach_to") or "")
        if not parent_id or parent_id in seen:
            break
        parent = by_id.get(parent_id)
        if parent is None or not _geometry_mirror(parent):
            break
        seen.add(parent_id)
        mirrored = parent
    frame_id = str(mirrored.get("attach_to") or "")
    if frame_id not in by_id:
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
    return resolve_world_transform(frame_id, by_id)


def _geometry_mirror(component: dict[str, Any]) -> bool:
    parameters = component.get("parameters")
    if not isinstance(parameters, dict):
        return False
    geometry = parameters.get("geometry")
    if isinstance(geometry, dict) and bool(geometry.get("mirror")):
        return True
    return bool(parameters.get("mirror"))
