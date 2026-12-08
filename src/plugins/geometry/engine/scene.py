from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument

from dataclasses import replace

from .data import (
    EnvelopeWireGeometry,
    GeometryData,
    LoftGeometry,
    Point3D,
    Section,
    SurfaceMeshGeometry,
)
from .envelope import GEOMETRY_COMPONENT_TYPES
from .fuselage_fillet_trim import trim_fuselage_loft_with_holes
from .lifting_surface_geometry import build_lifting_surface_geometry
from .lifting_surface_root_fillet import (
    FuselageFilletHole,
    FuselageSurface,
    build_stitched_wing_fillet,
    root_fillet_parameters,
)
from .transforms import (
    Matrix4,
    derivation_matrix,
    identity_matrix,
    multiply_matrix,
    transform_matrix,
    transform_point,
)

_FUSELAGE_TYPE = "org.setuav.core:fuselage"
_LIFTING_SURFACE_TYPE = "org.setuav.core:lifting-surface"
_CONTROL_SURFACE_TYPE = "org.setuav.core:control-surface"
_ROOT_FAIRING_TYPE = "org.setuav.core:root-fairing"
_WINGLET_TYPE = "org.setuav.core:winglet"
_BOOM_TYPE = "org.setuav.core:boom"
_POD_TYPE = "org.setuav.core:pod"
_BILATERAL_TYPES = frozenset({_LIFTING_SURFACE_TYPE, _BOOM_TYPE, _POD_TYPE})

GeometryProvider = Callable[[dict[str, Any], list[dict[str, Any]]], tuple[LoftGeometry, ...]]


def _attach_target(item: dict[str, Any]) -> str | None:
    """Return the component this component's transform is relative to."""
    target = item.get("attach_to")
    if isinstance(target, str) and target:
        return target
    return None


def build_project_geometry(
    project: ProjectDocument,
    providers: Mapping[str, GeometryProvider],
    *,
    include_root_fillets: bool = False,
) -> GeometryData:
    items = _project_items(project)
    if items is None:
        return GeometryData()

    world_matrix = _WorldMatrixResolver(items)
    lofts: list[LoftGeometry] = []
    meshes: list[SurfaceMeshGeometry] = []
    fuselage_raw_lofts: dict[str, tuple[tuple[LoftGeometry, ...], Matrix4]] = {}
    fuselage_surfaces: dict[str, FuselageSurface] = {}
    pending_fillets: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = []

    for item_id, item in items.items():
        controls = _child_control_surfaces(item, item_id, items)
        root_fairing = _child_single_subpart(item, item_id, items, _ROOT_FAIRING_TYPE)
        winglet = _child_single_subpart(item, item_id, items, _WINGLET_TYPE)
        source_lofts = _append_component_geometry(
            lofts,
            item_id,
            item,
            controls,
            providers,
            world_matrix,
            items,
            root_fairing=root_fairing,
            winglet=winglet,
        )
        if item.get("type") == _FUSELAGE_TYPE and source_lofts:
            fuselage_raw_lofts[item_id] = (source_lofts, world_matrix(item_id))
        elif item.get("type") == _LIFTING_SURFACE_TYPE:
            pending_fillets.append((item_id, item, root_fairing))

    if include_root_fillets and pending_fillets and fuselage_raw_lofts:
        _apply_root_fillets_and_trim(
            lofts,
            meshes,
            pending_fillets,
            fuselage_raw_lofts,
            fuselage_surfaces,
        )

    envelopes: list[EnvelopeWireGeometry] = []
    for item_id, item in items.items():
        env_geom = _build_component_envelope_geometry(item_id, item, world_matrix, items)
        if env_geom is not None:
            envelopes.append(env_geom)

    return GeometryData(tuple(lofts), tuple(envelopes), meshes=tuple(meshes))


def _project_items(project: ProjectDocument) -> dict[str, dict[str, Any]] | None:
    components = project.data.get("components")
    if not isinstance(components, list):
        return None
    return {
        item["id"]: item
        for item in components
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }


class _WorldMatrixResolver:
    def __init__(self, items: dict[str, dict[str, Any]]) -> None:
        self.items = items
        self.cache: dict[str, Matrix4] = {}

    def __call__(
        self,
        item_id: str,
        resolving: frozenset[str] = frozenset(),
    ) -> Matrix4:
        if item_id in self.cache:
            return self.cache[item_id]
        if item_id in resolving:
            raise ValueError(f"Component attachment cycle at {item_id!r}")
        item = self.items.get(item_id)
        if item is None:
            return identity_matrix()

        target_id = _attach_target(item)
        target = (
            self(target_id, resolving | {item_id})
            if isinstance(target_id, str)
            else identity_matrix()
        )
        local = transform_matrix(item.get("transform"))
        result = multiply_matrix(target, local)
        self.cache[item_id] = result
        return result


def _mirrored_deflection(control: dict[str, Any]) -> float | None:
    """Deflection of a control surface's mirrored copy; None when it has none.

    Follows the control's Symmetry Mode as the aerodynamic model does: Auto deflects
    ailerons and elevons opposite and everything else alike.
    """
    mode = str(control.get("symmetry_mode") or "auto").lower()
    deflection = float(control.get("deflection", 0.0))
    if mode == "none":
        return None
    if mode in ("antisymmetric", "anti-symmetric"):
        return -deflection
    if mode == "symmetric":
        return deflection
    differential = str(control.get("type", "aileron")).lower() in ("aileron", "elevon")
    return -deflection if differential else deflection


def _mirrored_controls(controls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The control surfaces of a surface's mirrored copy, with their mirrored deflection."""
    mirrored: list[dict[str, Any]] = []
    for control in controls:
        deflection = _mirrored_deflection(control)
        if deflection is not None:
            mirrored.append({**deepcopy(control), "deflection": deflection})
    return mirrored


def _child_control_surfaces(
    item: dict[str, Any],
    item_id: str,
    items: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if item.get("type") != "org.setuav.core:lifting-surface" or not item_id:
        return []
    return [
        control
        for child in items.values()
        if (control := _child_control_surface(child, item_id)) is not None
    ]


def _child_control_surface(
    child: dict[str, Any],
    surface_id: str,
) -> dict[str, Any] | None:
    if (
        child.get("type") != "org.setuav.core:control-surface"
        or (_attach_target(child) or "") != surface_id
    ):
        return None
    parameters = child.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    geometry = parameters.get("geometry")
    control = deepcopy(geometry) if isinstance(geometry, dict) else {}
    if "id" in child:
        control["id"] = child["id"]
    if "name" in child:
        control["name"] = child["name"]
    return control


def _child_single_subpart(
    item: dict[str, Any],
    item_id: str,
    items: dict[str, dict[str, Any]],
    subpart_type: str,
) -> dict[str, Any] | None:
    if item.get("type") != _LIFTING_SURFACE_TYPE or not item_id:
        return None
    matches = [
        child
        for child in items.values()
        if child.get("type") == subpart_type and (_attach_target(child) or "") == item_id
    ]
    if len(matches) > 1:
        raise ValueError(
            f"Lifting surface '{item_id}' can only have one '{subpart_type}' subpart, "
            f"found {len(matches)}"
        )
    return matches[0] if matches else None


def _invoke_geometry_provider(
    provider: GeometryProvider,
    item: dict[str, Any],
    controls: list[dict[str, Any]],
    *,
    root_fairing: dict[str, Any] | None = None,
    winglet: dict[str, Any] | None = None,
    parent_body: dict[str, Any] | None = None,
    wing_world_matrix: Matrix4 | None = None,
) -> tuple[LoftGeometry, ...]:
    if provider is build_lifting_surface_geometry:
        return build_lifting_surface_geometry(
            item,
            controls,
            root_fairing=root_fairing,
            winglet=winglet,
            parent_body=parent_body,
            wing_world_matrix=wing_world_matrix,
        )
    return provider(item, controls)


def _append_component_geometry(
    lofts: list[LoftGeometry],
    item_id: str,
    item: dict[str, Any],
    controls: list[dict[str, Any]],
    providers: Mapping[str, GeometryProvider],
    world_matrix: Callable[[str], Matrix4],
    items: Mapping[str, dict[str, Any]],
    *,
    root_fairing: dict[str, Any] | None = None,
    winglet: dict[str, Any] | None = None,
) -> tuple[LoftGeometry, ...]:
    component_type = item.get("type")
    provider = providers.get(component_type) if isinstance(component_type, str) else None
    if provider is None:
        return ()
    matrix = world_matrix(item_id)
    parent_body: dict[str, Any] | None = None
    if component_type == _LIFTING_SURFACE_TYPE:
        from .lifting_surface_root_fairing import resolve_parent_body

        resolved = resolve_parent_body(item, items)
        if isinstance(resolved, dict):
            parent_body = resolved
    source_lofts = _invoke_geometry_provider(
        provider,
        item,
        controls,
        root_fairing=root_fairing,
        winglet=winglet,
        parent_body=parent_body,
        wing_world_matrix=matrix if component_type == _LIFTING_SURFACE_TYPE else None,
    )
    lofts.extend(_transform_loft(loft, matrix, item_id, item_id, item_id) for loft in source_lofts)
    if component_type in _BILATERAL_TYPES and _is_bilateral(item):
        _append_mirrored_geometry(
            lofts,
            item_id,
            item,
            controls,
            provider,
            world_matrix,
            items,
            root_fairing=root_fairing,
            winglet=winglet,
        )
    return source_lofts


def _mirrored_world_matrix(
    item: dict[str, Any],
    world_matrix: Callable[[str], Matrix4],
    items: Mapping[str, dict[str, Any]],
) -> Matrix4:
    """Return the XZ-mirrored world matrix, reflecting across the outermost bilateral ancestor."""
    chain: list[dict[str, Any]] = [item]
    seen = {str(item.get("id") or "")}
    cur = item
    while True:
        parent_id = _attach_target(cur)
        if not parent_id or parent_id in seen:
            break
        parent = items.get(parent_id)
        if parent is None or not _is_bilateral(parent):
            break
        seen.add(parent_id)
        chain.append(parent)
        cur = parent

    frame_id = _attach_target(cur)
    frame_matrix = world_matrix(frame_id) if isinstance(frame_id, str) else identity_matrix()
    chain_local = identity_matrix()
    for node in reversed(chain):
        chain_local = multiply_matrix(chain_local, transform_matrix(node.get("transform")))
    mirror = derivation_matrix({"type": "mirror", "plane": "XZ"})
    return multiply_matrix(frame_matrix, multiply_matrix(mirror, chain_local))


def _get_fuselage_surface(
    fuselage_id: str,
    fuselage_raw_lofts: dict[str, tuple[tuple[LoftGeometry, ...], Matrix4]],
    cache: dict[str, FuselageSurface],
) -> FuselageSurface | None:
    if fuselage_id in cache:
        return cache[fuselage_id]
    entry = fuselage_raw_lofts.get(fuselage_id)
    if entry is None:
        return None
    raw_lofts, mat = entry
    surface = FuselageSurface([(loft, mat) for loft in raw_lofts])
    cache[fuselage_id] = surface
    return surface


def _find_inboard_wing_indices(
    lofts: list[LoftGeometry],
    wing_id: str,
    side_prefix: str,
    fairing_id: str | None,
) -> list[int]:
    """Return indices in ``lofts`` of the inboard wing loft(s) for one side (stbd or mirror)."""
    inward_cid = f"{side_prefix}:{fairing_id}" if fairing_id else None
    indices: list[int] = []
    for idx, loft in enumerate(lofts):
        if loft.owner_id != wing_id:
            continue
        if inward_cid is not None and loft.component_id == inward_cid:
            indices.append(idx)
            continue
        if loft.component_id == side_prefix:
            indices.append(idx)
            break
    return indices


def _apply_side_fillet(
    lofts: list[LoftGeometry],
    *,
    wing_id: str,
    side_prefix: str,
    fairing_id: str | None,
    surface: FuselageSurface,
    fillet_params: Any,
) -> FuselageFilletHole | None:
    inboard_indices = _find_inboard_wing_indices(lofts, wing_id, side_prefix, fairing_id)
    if not inboard_indices:
        return None
    inboard_lofts = [lofts[i] for i in inboard_indices]
    result = build_stitched_wing_fillet(
        component_id=f"{side_prefix}:root-fillet",
        owner_id=wing_id,
        inboard_lofts=inboard_lofts,
        fuselage=surface,
        params=fillet_params,
        stitch_wing=True,
    )
    if result is None:
        return None
    if result.replaces_inboard:
        # Replace the last inboard loft with the stitched [fillet + trimmed wing] loft and drop
        # any preceding submerged inward carry-through/bridge loft.
        lofts[inboard_indices[-1]] = result.loft
        for rem_idx in reversed(inboard_indices[:-1]):
            del lofts[rem_idx]
    else:
        lofts.append(result.loft)
    return result.fuselage_hole


def _trim_fuselage_lofts(
    lofts: list[LoftGeometry],
    meshes: list[SurfaceMeshGeometry],
    fuselage_holes: dict[str, list[FuselageFilletHole]],
    fuselage_raw_lofts: dict[str, tuple[tuple[LoftGeometry, ...], Matrix4]],
) -> None:
    """Cut fillet holes out of each target fuselage loft and replace its solid with a stitched mesh."""
    for fuse_id, holes in fuselage_holes.items():
        if not holes:
            continue
        _raw, fuse_mat = fuselage_raw_lofts[fuse_id]
        for idx, loft in enumerate(lofts):
            if loft.owner_id != fuse_id or loft.component_id != fuse_id:
                continue
            trimmed = trim_fuselage_loft_with_holes(loft, fuse_mat, holes)
            if trimmed is not None:
                meshes.append(trimmed)
                lofts[idx] = replace(loft, solid=False, wireframe=True)


def _apply_root_fillets_and_trim(
    lofts: list[LoftGeometry],
    meshes: list[SurfaceMeshGeometry],
    pending_fillets: list[tuple[str, dict[str, Any], dict[str, Any] | None]],
    fuselage_raw_lofts: dict[str, tuple[tuple[LoftGeometry, ...], Matrix4]],
    fuselage_surfaces: dict[str, FuselageSurface],
) -> None:
    fuselage_holes: dict[str, list[FuselageFilletHole]] = {}

    for item_id, item, root_fairing in pending_fillets:
        params = item.get("parameters")
        geom = params.get("geometry") if isinstance(params, dict) else None
        if not isinstance(geom, dict):
            continue
        fillet_params = root_fillet_parameters(geom)
        if fillet_params is None:
            continue

        attached_id = _attach_target(item)
        if attached_id in fuselage_raw_lofts:
            candidate_ids = [
                attached_id,
                *(fid for fid in fuselage_raw_lofts if fid != attached_id),
            ]
        else:
            candidate_ids = list(fuselage_raw_lofts.keys())

        fairing_id = (
            str(root_fairing.get("id"))
            if isinstance(root_fairing, dict) and root_fairing.get("id")
            else None
        )
        bilateral = _is_bilateral(item)

        for fuse_id in candidate_ids:
            surface = _get_fuselage_surface(fuse_id, fuselage_raw_lofts, fuselage_surfaces)
            if surface is None or not surface.valid:
                continue
            stbd_hole = _apply_side_fillet(
                lofts,
                wing_id=item_id,
                side_prefix=item_id,
                fairing_id=fairing_id,
                surface=surface,
                fillet_params=fillet_params,
            )
            port_hole = (
                _apply_side_fillet(
                    lofts,
                    wing_id=item_id,
                    side_prefix=f"{item_id}:mirror",
                    fairing_id=fairing_id,
                    surface=surface,
                    fillet_params=fillet_params,
                )
                if bilateral
                else None
            )
            if stbd_hole is not None:
                fuselage_holes.setdefault(fuse_id, []).append(stbd_hole)
            if port_hole is not None:
                fuselage_holes.setdefault(fuse_id, []).append(port_hole)
            if stbd_hole is not None or port_hole is not None:
                break

    _trim_fuselage_lofts(lofts, meshes, fuselage_holes, fuselage_raw_lofts)


def _is_bilateral(source: dict[str, Any]) -> bool:
    parameters = source.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    geometry = parameters.get("geometry")
    geometry = geometry if isinstance(geometry, dict) else {}
    return geometry.get("mirror") is True


def _append_mirrored_geometry(
    lofts: list[LoftGeometry],
    item_id: str,
    item: dict[str, Any],
    controls: list[dict[str, Any]],
    provider: GeometryProvider,
    world_matrix: Callable[[str], Matrix4],
    items: Mapping[str, dict[str, Any]],
    *,
    root_fairing: dict[str, Any] | None = None,
    winglet: dict[str, Any] | None = None,
) -> None:
    mirrored_matrix = _mirrored_world_matrix(item, world_matrix, items)
    parent_body: dict[str, Any] | None = None
    if item.get("type") == _LIFTING_SURFACE_TYPE:
        from .lifting_surface_root_fairing import resolve_parent_body

        resolved = resolve_parent_body(item, items)
        if isinstance(resolved, dict):
            parent_body = resolved
    mirrored_lofts = _invoke_geometry_provider(
        provider,
        item,
        _mirrored_controls(controls),
        root_fairing=root_fairing,
        winglet=winglet,
        parent_body=parent_body,
        wing_world_matrix=world_matrix(item_id)
        if item.get("type") == _LIFTING_SURFACE_TYPE
        else None,
    )
    lofts.extend(
        _transform_loft(loft, mirrored_matrix, f"{item_id}:mirror", item_id, item_id)
        for loft in mirrored_lofts
    )


def _transform_loft(
    loft: LoftGeometry, matrix: Matrix4, component_id: str, source_id: str, item_id: str
) -> LoftGeometry:
    # The source's own lofts draw the placed item; a control surface's loft keeps
    # its own component.
    owner_id = item_id if loft.owner_id == source_id else loft.owner_id
    target_id = component_id
    if ":" in loft.component_id:
        sub_tag = loft.component_id.split(":", 1)[1]
        target_id = f"{component_id}:{sub_tag}"
    return LoftGeometry(
        component_id=target_id,
        sections=tuple(
            Section(
                tuple(transform_point(matrix, point) for point in section.points),
                is_station=section.is_station,
            )
            for section in loft.sections
        ),
        interpolation=loft.interpolation,
        station_spacing=loft.station_spacing,
        closed_ends=loft.closed_ends,
        owner_id=owner_id,
        feature_wire=loft.feature_wire,
        feature_rails=loft.feature_rails,
    )


def _build_component_envelope_geometry(
    item_id: str,
    item: dict[str, Any],
    world_matrix: Callable[[str], Matrix4],
    items: dict[str, dict[str, Any]],
) -> EnvelopeWireGeometry | None:
    """Build the wireframe of the envelope stored on the component.

    Geometry envelopes are kept on the component by ``sync_component_envelope``;
    the wireframe draws exactly the envelope that mass properties are derived from.
    """
    component_type = item.get("type")
    if component_type not in GEOMETRY_COMPONENT_TYPES:
        return None
    envelope = item.get("envelope")
    if not isinstance(envelope, dict) or not envelope:
        return None

    target_id = _attach_target(item)
    target_source = items.get(str(target_id)) if target_id else None

    matrix = world_matrix(item_id)
    lines: list[tuple[Point3D, Point3D]] = []

    cs_deflection = 0.0
    cs_geometry: dict[str, Any] = {}
    if component_type == "org.setuav.core:control-surface":
        params = item.get("parameters")
        geom = params.get("geometry") if isinstance(params, dict) else {}
        if isinstance(geom, dict):
            cs_geometry = geom
            cs_deflection = float(geom.get("deflection", 0.0))

    env_to_draw = (
        _rotate_control_surface_envelope(envelope, cs_deflection)
        if component_type == "org.setuav.core:control-surface"
        else envelope
    )
    _append_envelope_lines(lines, env_to_draw, matrix)

    attached_winglet = (
        _child_single_subpart(item, item_id, items, _WINGLET_TYPE)
        if component_type == _LIFTING_SURFACE_TYPE
        else None
    )
    if component_type == _LIFTING_SURFACE_TYPE:
        _append_lifting_surface_tip_envelope_lines(lines, item, matrix, winglet=attached_winglet)

    if component_type in _BILATERAL_TYPES and _is_bilateral(item):
        mirrored_matrix = _mirrored_world_matrix(item, world_matrix, items)
        _append_envelope_lines(lines, envelope, mirrored_matrix)
        if component_type == _LIFTING_SURFACE_TYPE:
            _append_lifting_surface_tip_envelope_lines(
                lines, item, mirrored_matrix, winglet=attached_winglet
            )

    mirrored_deflection = _mirrored_deflection(cs_geometry)
    if (
        component_type == _CONTROL_SURFACE_TYPE
        and target_source
        and _is_bilateral(target_source)
        and mirrored_deflection is not None
    ):
        outer_target_id = _attach_target(target_source)
        pp_matrix = (
            world_matrix(outer_target_id) if isinstance(outer_target_id, str) else identity_matrix()
        )
        target_local_matrix = transform_matrix(target_source.get("transform"))
        cs_local_matrix = transform_matrix(item.get("transform"))
        mirror = derivation_matrix({"type": "mirror", "plane": "XZ"})
        mirrored_matrix = multiply_matrix(
            pp_matrix,
            multiply_matrix(mirror, multiply_matrix(target_local_matrix, cs_local_matrix)),
        )
        mirrored_env = _rotate_control_surface_envelope(envelope, mirrored_deflection)
        _append_envelope_lines(lines, mirrored_env, mirrored_matrix)

    if not lines:
        return None
    return EnvelopeWireGeometry(component_id=item_id, lines=tuple(lines))


def _rotate_control_surface_envelope(
    envelope: dict[str, Any],
    angle_deg: float,
) -> dict[str, Any]:
    if abs(angle_deg) <= 1e-4:
        return envelope

    hinge_axis = envelope.get("hinge_axis")
    if isinstance(hinge_axis, (list, tuple)) and len(hinge_axis) >= 2:
        p0 = hinge_axis[0]
        p1 = hinge_axis[-1]
        ox = float(p0["x"])
        oy = float(p0["y"])
        oz = float(p0["z"])
        dx = float(p1["x"]) - ox
        dy = float(p1["y"]) - oy
        dz = float(p1["z"]) - oz
    else:
        secs = envelope.get("sections")
        if not isinstance(secs, list) or len(secs) < 2:
            return envelope
        c0 = secs[0].get("corners_3d") or []
        cN = secs[-1].get("corners_3d") or []
        if len(c0) < 4 or len(cN) < 4:
            return envelope
        ox = float(c0[0]["x"])
        oy = float(c0[0]["y"])
        oz = (float(c0[0]["z"]) + float(c0[3]["z"])) * 0.5
        end_x = float(cN[0]["x"])
        end_y = float(cN[0]["y"])
        end_z = (float(cN[0]["z"]) + float(cN[3]["z"])) * 0.5
        dx = end_x - ox
        dy = end_y - oy
        dz = end_z - oz

    length = math.sqrt(dx**2 + dy**2 + dz**2)
    if length < 1e-6:
        return envelope
    kx, ky, kz = dx / length, dy / length, dz / length

    rad = math.radians(angle_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    one_minus_cos = 1.0 - cos_a

    def rot(pt: dict[str, Any]) -> dict[str, Any]:
        px = float(pt.get("x", 0.0))
        py = float(pt.get("y", 0.0))
        pz = float(pt.get("z", 0.0))
        vx, vy, vz = px - ox, py - oy, pz - oz
        dot = kx * vx + ky * vy + kz * vz
        cx = ky * vz - kz * vy
        cy = kz * vx - kx * vz
        cz = kx * vy - ky * vx
        rx = vx * cos_a + cx * sin_a + kx * dot * one_minus_cos + ox
        ry = vy * cos_a + cy * sin_a + ky * dot * one_minus_cos + oy
        rz = vz * cos_a + cz * sin_a + kz * dot * one_minus_cos + oz
        return {"x": round(rx, 2), "y": round(ry, 2), "z": round(rz, 2)}

    deflected_env = deepcopy(envelope)
    sections = deflected_env.get("sections")
    if isinstance(sections, list):
        for sec in sections:
            if isinstance(sec, dict) and "corners_3d" in sec:
                sec["corners_3d"] = [rot(c) for c in sec["corners_3d"] if isinstance(c, dict)]
    return deflected_env


def _append_envelope_lines(  # noqa: C901
    lines: list[tuple[Point3D, Point3D]],
    envelope: dict[str, Any],
    matrix: Matrix4,
) -> None:
    sections = envelope.get("sections")
    local_lines: list[tuple[Point3D, Point3D]] = []

    if isinstance(sections, list) and sections:
        section_loops: list[list[Point3D]] = []
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            corners_raw = sec.get("corners_3d")
            if isinstance(corners_raw, (list, tuple)) and len(corners_raw) >= 3:
                parsed_loop: list[Point3D] = []
                for pt in corners_raw:
                    if isinstance(pt, dict):
                        parsed_loop.append(
                            (
                                float(pt.get("x", 0.0)),
                                float(pt.get("y", 0.0)),
                                float(pt.get("z", 0.0)),
                            )
                        )
                    elif isinstance(pt, (list, tuple)) and len(pt) >= 3:
                        parsed_loop.append(
                            (
                                float(pt[0]),
                                float(pt[1]),
                                float(pt[2]),
                            )
                        )
                if len(parsed_loop) >= 3:
                    section_loops.append(parsed_loop)
            elif "x_bounds_mm" in sec and "z_bounds_mm" in sec:
                xb = sec["x_bounds_mm"]
                zb = sec["z_bounds_mm"]
                y = float(sec.get("span_y_mm", 0.0))
                if (
                    isinstance(xb, (list, tuple))
                    and len(xb) == 2
                    and isinstance(zb, (list, tuple))
                    and len(zb) == 2
                ):
                    loop = [
                        (float(xb[0]), y, float(zb[0])),
                        (float(xb[1]), y, float(zb[0])),
                        (float(xb[1]), y, float(zb[1])),
                        (float(xb[0]), y, float(zb[1])),
                    ]
                    section_loops.append(loop)
            elif "station_x_mm" in sec and "bounds" in sec:
                sx = float(sec.get("station_x_mm", 0.0))
                b = sec.get("bounds")
                if isinstance(b, dict):
                    ymin = float(b.get("ymin", 0.0))
                    ymax = float(b.get("ymax", 0.0))
                    zmin = float(b.get("zmin", 0.0))
                    zmax = float(b.get("zmax", 0.0))
                    loop = [
                        (sx, ymin, zmin),
                        (sx, ymax, zmin),
                        (sx, ymax, zmax),
                        (sx, ymin, zmax),
                    ]
                    section_loops.append(loop)

        # Section loops
        for loop in section_loops:
            n = len(loop)
            for i in range(n):
                local_lines.append((loop[i], loop[(i + 1) % n]))

        # Longitudinal connecting rails
        for i in range(len(section_loops) - 1):
            loop1 = section_loops[i]
            loop2 = section_loops[i + 1]
            m = min(len(loop1), len(loop2))
            for j in range(m):
                local_lines.append((loop1[j], loop2[j]))

    if not local_lines:
        size = envelope.get("size_mm")
        offset = envelope.get("offset_mm")
        if isinstance(size, dict):
            sx = float(size.get("x", 0.0))
            sy = float(size.get("y", 0.0))
            sz = float(size.get("z", 0.0))
            ox = float(offset.get("x", 0.0)) if isinstance(offset, dict) else 0.0
            oy = float(offset.get("y", 0.0)) if isinstance(offset, dict) else 0.0
            oz = float(offset.get("z", 0.0)) if isinstance(offset, dict) else 0.0

            shape = str(envelope.get("shape") or "box").lower()
            if sx > 0.0 and sy > 0.0 and sz > 0.0:
                hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
                if shape == "cylinder":
                    local_lines.extend(
                        _cylinder_wire_lines(
                            (ox, oy, oz), (hx, hy, hz), "xyz".index(str(envelope["axis"]))
                        )
                    )
                elif shape == "sphere":
                    segments = 24
                    for k in range(segments):
                        a1 = 2.0 * math.pi * k / segments
                        a2 = 2.0 * math.pi * (k + 1) / segments
                        local_lines.append(
                            (
                                (ox + hx * math.cos(a1), oy + hy * math.sin(a1), oz),
                                (ox + hx * math.cos(a2), oy + hy * math.sin(a2), oz),
                            )
                        )
                        local_lines.append(
                            (
                                (ox + hx * math.cos(a1), oy, oz + hz * math.sin(a1)),
                                (ox + hx * math.cos(a2), oy, oz + hz * math.sin(a2)),
                            )
                        )
                        local_lines.append(
                            (
                                (ox, oy + hy * math.cos(a1), oz + hz * math.sin(a1)),
                                (ox, oy + hy * math.cos(a2), oz + hz * math.sin(a2)),
                            )
                        )
                else:
                    p0 = (ox - hx, oy - hy, oz - hz)
                    p1 = (ox + hx, oy - hy, oz - hz)
                    p2 = (ox + hx, oy + hy, oz - hz)
                    p3 = (ox - hx, oy + hy, oz - hz)
                    p4 = (ox - hx, oy - hy, oz + hz)
                    p5 = (ox + hx, oy - hy, oz + hz)
                    p6 = (ox + hx, oy + hy, oz + hz)
                    p7 = (ox - hx, oy + hy, oz + hz)

                    local_lines.extend([(p0, p1), (p1, p2), (p2, p3), (p3, p0)])
                    local_lines.extend([(p4, p5), (p5, p6), (p6, p7), (p7, p4)])
                    local_lines.extend([(p0, p4), (p1, p5), (p2, p6), (p3, p7)])

    for start, end in local_lines:
        lines.append(
            (
                transform_point(matrix, start),
                transform_point(matrix, end),
            )
        )


def _append_lifting_surface_tip_envelope_lines(  # noqa: C901
    lines: list[tuple[Point3D, Point3D]],
    source: dict[str, Any],
    matrix: Matrix4,
    *,
    winglet: dict[str, Any] | None = None,
) -> None:
    lofts = build_lifting_surface_geometry(source, winglet=winglet)
    comp_id = str(source["id"])
    winglet_tag = f":{winglet['id']}" if isinstance(winglet, dict) and winglet.get("id") else None
    tip_lofts = [
        loft
        for loft in lofts
        if loft.component_id != comp_id
        and (
            ":tip-cap" in loft.component_id
            or (winglet_tag is not None and loft.component_id.endswith(winglet_tag))
        )
    ]

    for tip_loft in tip_lofts:
        if not tip_loft.sections:
            continue

        if winglet_tag is not None and tip_loft.component_id.endswith(winglet_tag):
            n_sec = len(tip_loft.sections)
            if n_sec <= 6:
                sampled_indices = list(range(n_sec))
            else:
                step = max(1, (n_sec - 1) // 5)
                sampled_indices = list(range(0, n_sec - 1, step))
                if (n_sec - 1) not in sampled_indices:
                    sampled_indices.append(n_sec - 1)

            quad_loops: list[list[Point3D]] = []
            for idx in sampled_indices:
                pts = tip_loft.sections[idx].points
                if not pts:
                    continue
                le = min(pts, key=lambda p: p[0])
                te = max(pts, key=lambda p: p[0])
                top_z = max(p[2] for p in pts)
                bot_z = min(p[2] for p in pts)
                quad_loops.append(
                    [
                        (le[0], le[1], bot_z),
                        (te[0], te[1], bot_z),
                        (te[0], te[1], top_z),
                        (le[0], le[1], top_z),
                    ]
                )

            local_lines: list[tuple[Point3D, Point3D]] = []
            for loop in quad_loops:
                for k in range(4):
                    local_lines.append((loop[k], loop[(k + 1) % 4]))
            for k in range(len(quad_loops) - 1):
                loop1 = quad_loops[k]
                loop2 = quad_loops[k + 1]
                for j in range(4):
                    local_lines.append((loop1[j], loop2[j]))

            for start, end in local_lines:
                lines.append((transform_point(matrix, start), transform_point(matrix, end)))
            continue

        all_pts = [p for sec in tip_loft.sections for p in sec.points]
        if not all_pts or not tip_loft.sections[0].points:
            continue

        y_junc = sum(p[1] for p in tip_loft.sections[0].points) / len(tip_loft.sections[0].points)
        y_outer = max((p[1] for p in all_pts), key=lambda y: abs(y - y_junc))
        tip_span = abs(y_outer - y_junc)
        if tip_span < 1e-3:
            continue

        span_dir = 1.0 if (y_outer - y_junc) >= 0 else -1.0
        n_stations = 3
        fractions = [i / (n_stations - 1) for i in range(n_stations)]

        quad_loops: list[list[Point3D]] = []
        for f in fractions:
            y_s = y_junc + span_dir * (f * tip_span)
            band_tol = max(tip_span * 0.15, 1.0)
            band = [p for p in all_pts if abs(p[1] - y_s) <= band_tol]
            if not band:
                band = [min(all_pts, key=lambda p: abs(p[1] - y_s))]

            min_x = min(p[0] for p in band)
            max_x = max(p[0] for p in band)
            min_z = min(p[2] for p in band)
            max_z = max(p[2] for p in band)

            p0 = (min_x, y_s, min_z)
            p1 = (max_x, y_s, min_z)
            p2 = (max_x, y_s, max_z)
            p3 = (min_x, y_s, max_z)
            quad_loops.append([p0, p1, p2, p3])

        local_lines: list[tuple[Point3D, Point3D]] = []
        for loop in quad_loops:
            for k in range(4):
                local_lines.append((loop[k], loop[(k + 1) % 4]))
        for k in range(len(quad_loops) - 1):
            loop1 = quad_loops[k]
            loop2 = quad_loops[k + 1]
            for j in range(4):
                local_lines.append((loop1[j], loop2[j]))

        for start, end in local_lines:
            lines.append(
                (
                    transform_point(matrix, start),
                    transform_point(matrix, end),
                )
            )


def _cylinder_wire_lines(
    center: tuple[float, float, float],
    half_size: tuple[float, float, float],
    axis: int,
    segments: int = 24,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
    """Return the end rings and four rails of a cylinder along ``axis`` (0, 1 or 2)."""
    first, second = (i for i in range(3) if i != axis)

    def point(along: float, angle: float) -> tuple[float, float, float]:
        coords = list(center)
        coords[axis] += along
        coords[first] += half_size[first] * math.cos(angle)
        coords[second] += half_size[second] * math.sin(angle)
        return (coords[0], coords[1], coords[2])

    lines = []
    for along in (-half_size[axis], half_size[axis]):
        ring = [point(along, 2.0 * math.pi * k / segments) for k in range(segments)]
        lines.extend((ring[k], ring[(k + 1) % segments]) for k in range(segments))
    for angle in (0.0, math.pi * 0.5, math.pi, math.pi * 1.5):
        lines.append((point(-half_size[axis], angle), point(half_size[axis], angle)))
    return lines
