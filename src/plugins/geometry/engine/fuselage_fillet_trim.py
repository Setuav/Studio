"""Fuselage mesh trimming and annular Delaunay stitching around wing-root fillet holes.

Removes fuselage surface quads hidden behind active wing-fuselage fillets and
stitches the cutout opening directly onto each fillet's fuselage-contact seam
``P_f(u)`` using shared 3D vertex positions and shared smooth outward normals.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import Delaunay

from setuav_studio.ui.viewport.loft_mesh import tessellated_loops

from .data import LoftGeometry, Point3D, SurfaceMeshGeometry
from .lifting_surface_root_fillet import FuselageFilletHole
from .transforms import Matrix4, invert_matrix, transform_point

_CREASE_COS = math.cos(math.radians(38.0))


def _wrap_pi(angles: NDArray[np.float64]) -> NDArray[np.float64]:
    return (angles + math.pi) % (2.0 * math.pi) - math.pi


def _wrap_pi_scalar(angle: float) -> float:
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _points_in_polygon(
    pts: NDArray[np.float64],
    poly: NDArray[np.float64],
) -> NDArray[np.bool_]:
    """Vectorized ray-casting inside test for ``pts`` ``(K, 2)`` against closed ``poly`` ``(M, 2)``."""
    px = pts[:, 0:1]  # (K, 1)
    py = pts[:, 1:2]  # (K, 1)
    x0 = poly[:, 0][None, :]  # (1, M)
    y0 = poly[:, 1][None, :]
    x1 = np.roll(poly[:, 0], -1)[None, :]
    y1 = np.roll(poly[:, 1], -1)[None, :]
    cond = (y0 > py) != (y1 > py)
    denom = np.where(cond, y1 - y0, 1.0)
    x_int = x0 + (py - y0) * (x1 - x0) / denom
    crossings = np.sum(cond & (px < x_int), axis=1)
    return (crossings % 2) == 1


def _min_dist_to_polygon(
    pts: NDArray[np.float64],
    poly: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Minimum Euclidean distance from each 2D point in ``pts`` ``(K, 2)`` to closed ``poly`` ``(M, 2)``."""
    p0 = poly[None, :, :]  # (1, M, 2)
    p1 = np.roll(poly, -1, axis=0)[None, :, :]
    seg = p1 - p0
    seg_len2 = np.sum(seg * seg, axis=2)  # (1, M)
    diff = pts[:, None, :] - p0  # (K, M, 2)
    t = np.where(seg_len2 > 1e-12, np.sum(diff * seg, axis=2) / np.maximum(seg_len2, 1e-12), 0.0)
    t = np.clip(t, 0.0, 1.0)
    closest = p0 + t[:, :, None] * seg
    d2 = np.sum((pts[:, None, :] - closest) ** 2, axis=2)
    return np.sqrt(np.min(d2, axis=1))


def _compute_outward_grid_normals(pts: NDArray[np.float64]) -> NDArray[np.float64]:
    """Compute crease-aware smooth outward vertex normals for fuselage grid ``pts`` ``(R, N, 3)``."""
    p00 = pts[:-1]
    p01 = np.roll(p00, -1, axis=1)
    p10 = pts[1:]
    p11 = np.roll(p10, -1, axis=1)

    fn = np.cross(p11 - p00, p10 - p01)  # (R-1, N, 3)
    ring_centers = pts.mean(axis=1, keepdims=True)
    quad_centers = 0.25 * (p00 + p01 + p10 + p11)
    radial = quad_centers - 0.5 * (ring_centers[:-1] + ring_centers[1:])
    if float(np.sum(fn * radial)) < 0.0:
        fn = -fn

    fn_len = np.linalg.norm(fn, axis=2, keepdims=True)
    valid = fn_len > 1e-12
    unit_fn = np.where(valid, fn / np.where(valid, fn_len, 1.0), np.array([0.0, 0.0, 1.0]))

    # Accumulate smooth vertex normals at every grid vertex (R, N, 3)
    v_acc = np.zeros_like(pts)
    v_acc[:-1] += fn
    v_acc[:-1] += np.roll(fn, 1, axis=1)
    v_acc[1:] += fn
    v_acc[1:] += np.roll(fn, 1, axis=1)

    v_len = np.linalg.norm(v_acc, axis=2, keepdims=True)
    v_valid = v_len > 1e-12
    fallback_n = np.vstack([unit_fn, unit_fn[-1:]])
    return np.where(v_valid, v_acc / np.where(v_valid, v_len, 1.0), fallback_n)


def _dedup_hole_loop(
    points: Sequence[Point3D],
    normals: Sequence[Point3D],
    min_spacing: float = 0.35,
) -> tuple[list[Point3D], list[Point3D]]:
    """Remove near-coincident consecutive points along a closed hole seam."""
    out_pts: list[Point3D] = []
    out_norms: list[Point3D] = []
    for pt, nm in zip(points, normals, strict=True):
        if out_pts and math.dist(pt, out_pts[-1]) < min_spacing:
            continue
        out_pts.append(pt)
        out_norms.append(nm)
    while len(out_pts) > 3 and math.dist(out_pts[0], out_pts[-1]) < min_spacing:
        out_pts.pop()
        out_norms.pop()
    return out_pts, out_norms


def _regularize_removed_mask(removed: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """Ensure every removed-quad connected component has a clean degree-2 Jordan boundary."""
    mask = removed.copy()
    q_cnt, n_cnt = mask.shape
    for _ in range(4):
        changed = False
        # Fill 1-quad kept pockets surrounded on >= 3 sides
        for r in range(q_cnt):
            for j in range(n_cnt):
                if mask[r, j]:
                    continue
                nb = int(mask[r, (j - 1) % n_cnt]) + int(mask[r, (j + 1) % n_cnt])
                if r > 0:
                    nb += int(mask[r - 1, j])
                if r + 1 < q_cnt:
                    nb += int(mask[r + 1, j])
                if nb >= 3:
                    mask[r, j] = True
                    changed = True
        # Resolve diagonal pinch vertices (2x2 checkerboard patterns)
        for r in range(q_cnt - 1):
            for j in range(n_cnt):
                jn = (j + 1) % n_cnt
                a, b = bool(mask[r, j]), bool(mask[r, jn])
                c, d = bool(mask[r + 1, j]), bool(mask[r + 1, jn])
                if (a and d and not b and not c) or (b and c and not a and not d):
                    mask[r, jn] = True
                    mask[r + 1, j] = True
                    changed = True
        if not changed:
            break
    return mask


def _connected_components(mask: NDArray[np.bool_]) -> list[set[tuple[int, int]]]:
    """4-connected components of True quads in ``mask`` (cyclic in column ``j``)."""
    q_cnt, n_cnt = mask.shape
    visited = np.zeros_like(mask)
    comps: list[set[tuple[int, int]]] = []
    for r in range(q_cnt):
        for j in range(n_cnt):
            if not mask[r, j] or visited[r, j]:
                continue
            comp: set[tuple[int, int]] = set()
            queue: deque[tuple[int, int]] = deque([(r, j)])
            visited[r, j] = True
            while queue:
                cr, cj = queue.popleft()
                comp.add((cr, cj))
                for nr, nj in (
                    (cr - 1, cj),
                    (cr + 1, cj),
                    (cr, (cj - 1) % n_cnt),
                    (cr, (cj + 1) % n_cnt),
                ):
                    if 0 <= nr < q_cnt and mask[nr, nj] and not visited[nr, nj]:
                        visited[nr, nj] = True
                        queue.append((nr, nj))
            comps.append(comp)
    return comps


def _trace_outer_boundary(
    comp: set[tuple[int, int]],
    q_cnt: int,
    n_cnt: int,
) -> list[tuple[int, int]]:
    """Trace the ordered outer boundary vertex loop ``[(r, j), ...]`` of removed quad set ``comp``."""
    next_map: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def _add_edge(a: tuple[int, int], b: tuple[int, int]) -> None:
        next_map.setdefault(a, []).append(b)

    for r, j in comp:
        jn = (j + 1) % n_cnt
        v00 = (r, j)
        v01 = (r, jn)
        v10 = (r + 1, j)
        v11 = (r + 1, jn)
        if r == 0 or (r - 1, j) not in comp:
            _add_edge(v00, v01)
        if (r, jn) not in comp:
            _add_edge(v01, v11)
        if r == q_cnt - 1 or (r + 1, j) not in comp:
            _add_edge(v11, v10)
        if (r, (j - 1) % n_cnt) not in comp:
            _add_edge(v10, v00)

    if not next_map:
        return []

    # Trace closed loops; pick the longest loop (outer boundary).
    used_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    best_loop: list[tuple[int, int]] = []
    for start in next_map:
        for nxt in next_map[start]:
            if (start, nxt) in used_edges:
                continue
            loop = [start]
            cur = nxt
            used_edges.add((start, cur))
            while cur != start:
                loop.append(cur)
                candidates = next_map.get(cur, ())
                chosen = next((cand for cand in candidates if (cur, cand) not in used_edges), None)
                if chosen is None:
                    break
                used_edges.add((cur, chosen))
                cur = chosen
            if len(loop) > len(best_loop):
                best_loop = loop
    return best_loop


def _orient_triangle(
    p0: Point3D,
    p1: Point3D,
    p2: Point3D,
    n0: Point3D,
    n1: Point3D,
    n2: Point3D,
) -> tuple[tuple[Point3D, Point3D, Point3D], tuple[Point3D, Point3D, Point3D]]:
    e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
    cx = e1[1] * e2[2] - e1[2] * e2[1]
    cy = e1[2] * e2[0] - e1[0] * e2[2]
    cz = e1[0] * e2[1] - e1[1] * e2[0]
    nx = n0[0] + n1[0] + n2[0]
    ny = n0[1] + n1[1] + n2[1]
    nz = n0[2] + n1[2] + n2[2]
    if cx * nx + cy * ny + cz * nz < 0.0:
        return (p0, p2, p1), (n0, n2, n1)
    return (p0, p1, p2), (n0, n1, n2)


def _append_cap_triangles(
    triangles: list[tuple[Point3D, Point3D, Point3D]],
    normals: list[tuple[Point3D, Point3D, Point3D]],
    loop: NDArray[np.float64],
    flip: bool,
) -> None:
    center_arr = loop.mean(axis=0)
    center: Point3D = (float(center_arr[0]), float(center_arr[1]), float(center_arr[2]))
    n_pts = len(loop)
    # Compute flat cap normal from first non-degenerate triangle
    cap_n: Point3D = (0.0, 0.0, 1.0)
    for i in range(n_pts):
        p1 = loop[i]
        p2 = loop[(i + 1) % n_pts]
        a, b = (p2, p1) if flip else (p1, p2)
        cr = np.cross(a - center_arr, b - center_arr)
        ln = float(np.linalg.norm(cr))
        if ln > 1e-9:
            cap_n = (float(cr[0] / ln), float(cr[1] / ln), float(cr[2] / ln))
            break
    n_trip = (cap_n, cap_n, cap_n)
    for i in range(n_pts):
        p1: Point3D = (float(loop[i, 0]), float(loop[i, 1]), float(loop[i, 2]))
        nxt = (i + 1) % n_pts
        p2: Point3D = (float(loop[nxt, 0]), float(loop[nxt, 1]), float(loop[nxt, 2]))
        triangles.append((center, p2, p1) if flip else (center, p1, p2))
        normals.append(n_trip)


def _stitch_component_annulus(
    *,
    comp_outer: list[tuple[int, int]],
    comp_holes: list[tuple[list[Point3D], list[Point3D], NDArray[np.float64], NDArray[np.float64]]],
    pts_grid: NDArray[np.float64],
    norms_grid: NDArray[np.float64],
    gx: NDArray[np.float64],
    g_phi: NDArray[np.float64],
    r_scale: float,
    triangles: list[tuple[Point3D, Point3D, Point3D]],
    normals: list[tuple[Point3D, Point3D, Point3D]],
) -> None:
    """Delaunay-triangulate the annular region between ``comp_outer`` and ``comp_holes``."""
    if len(comp_outer) < 3 or not comp_holes:
        return

    all_phis = np.concatenate([h[3] for h in comp_holes])
    phi_c = math.atan2(float(np.mean(np.sin(all_phis))), float(np.mean(np.cos(all_phis))))

    pts_2d: list[tuple[float, float]] = []
    pts_3d: list[Point3D] = []
    norms_3d: list[Point3D] = []

    outer_2d_list: list[tuple[float, float]] = []
    for r, j in comp_outer:
        u2d = (float(gx[r, j]), r_scale * _wrap_pi_scalar(float(g_phi[r, j]) - phi_c))
        outer_2d_list.append(u2d)
        pts_2d.append(u2d)
        p = pts_grid[r, j]
        n = norms_grid[r, j]
        pts_3d.append((float(p[0]), float(p[1]), float(p[2])))
        norms_3d.append((float(n[0]), float(n[1]), float(n[2])))
    outer_poly = np.asarray(outer_2d_list, dtype=np.float64)

    hole_polys: list[NDArray[np.float64]] = []
    for h_pts, h_norms, h_x, h_phi in comp_holes:
        h_2d = np.column_stack([h_x, r_scale * _wrap_pi(h_phi - phi_c)])
        hole_polys.append(h_2d)
        for idx, (pt, nm) in enumerate(zip(h_pts, h_norms, strict=True)):
            pts_2d.append((float(h_2d[idx, 0]), float(h_2d[idx, 1])))
            pts_3d.append(pt)
            norms_3d.append(nm)

    pts_2d_arr = np.asarray(pts_2d, dtype=np.float64)
    if len(pts_2d_arr) < 4:
        return
    try:
        tri = Delaunay(pts_2d_arr)
    except Exception:
        return

    simplices = tri.simplices
    centroids = (
        pts_2d_arr[simplices[:, 0]] + pts_2d_arr[simplices[:, 1]] + pts_2d_arr[simplices[:, 2]]
    ) / 3.0
    keep = _points_in_polygon(centroids, outer_poly)
    for hp in hole_polys:
        keep &= ~_points_in_polygon(centroids, hp)

    for a, b, c in simplices[keep]:
        ia, ib, ic = int(a), int(b), int(c)
        t_pts, t_nms = _orient_triangle(
            pts_3d[ia], pts_3d[ib], pts_3d[ic], norms_3d[ia], norms_3d[ib], norms_3d[ic]
        )
        triangles.append(t_pts)
        normals.append(t_nms)


def trim_fuselage_loft_with_holes(
    fuselage_loft_world: LoftGeometry,
    world_matrix: Matrix4,
    holes: Sequence[FuselageFilletHole],
) -> SurfaceMeshGeometry | None:
    """Cut fillet holes out of a fuselage loft and stitch them smoothly onto ``holes``."""
    if not holes:
        return None
    loops = tessellated_loops(fuselage_loft_world)
    if len(loops) < 2 or len(loops[0]) < 3:
        return None

    pts_grid = np.asarray(loops, dtype=np.float64)  # (R, N, 3)
    r_cnt, n_cnt, _ = pts_grid.shape
    norms_grid = _compute_outward_grid_normals(pts_grid)

    inv_mat = invert_matrix(world_matrix)
    # Vectorized transform of pts_grid into fuselage-local coordinates
    inv_rot = np.array([row[:3] for row in inv_mat[:3]], dtype=np.float64)
    inv_t = np.array([inv_mat[0][3], inv_mat[1][3], inv_mat[2][3]], dtype=np.float64)
    local_grid = pts_grid @ inv_rot.T + inv_t  # (R, N, 3)

    gx = local_grid[:, :, 0]
    gy = local_grid[:, :, 1]
    gz = local_grid[:, :, 2]
    ring_x = gx.mean(axis=1)
    ring_cy = gy.mean(axis=1)
    ring_cz = gz.mean(axis=1)
    g_phi = np.arctan2(gz - ring_cz[:, None], gy - ring_cy[:, None])

    x_min, x_max = float(ring_x.min()), float(ring_x.max())
    dx_step = max((x_max - x_min) / max(r_cnt - 1, 1), 1.0)
    radii_grid = np.hypot(gy - ring_cy[:, None], gz - ring_cz[:, None])
    mean_r = max(float(np.mean(radii_grid)), 5.0)
    darc_step = (2.0 * math.pi * mean_r) / n_cnt
    margin_mm = max(2.5, 0.75 * max(dx_step, darc_step))

    # Ensure strictly ascending ring_x for np.interp
    order_asc = ring_x[-1] >= ring_x[0]
    rx_asc = ring_x if order_asc else ring_x[::-1]
    cy_asc = ring_cy if order_asc else ring_cy[::-1]
    cz_asc = ring_cz if order_asc else ring_cz[::-1]

    cut_vertex = np.zeros((r_cnt, n_cnt), dtype=np.bool_)
    prepared_holes: list[
        tuple[
            list[Point3D],
            list[Point3D],
            NDArray[np.float64],
            NDArray[np.float64],
            float,
            float,
            NDArray[np.bool_],
        ]
    ] = []

    for hole in holes:
        h_pts, h_norms = _dedup_hole_loop(hole.points, hole.normals)
        if len(h_pts) < 6:
            continue
        h_local = np.array([transform_point(inv_mat, p) for p in h_pts], dtype=np.float64)
        hx = h_local[:, 0]
        if float(hx.max()) < x_min - 1.0 or float(hx.min()) > x_max + 1.0:
            continue
        h_cy = np.interp(hx, rx_asc, cy_asc)
        h_cz = np.interp(hx, rx_asc, cz_asc)
        h_phi = np.arctan2(h_local[:, 2] - h_cz, h_local[:, 1] - h_cy)
        phi_c = math.atan2(float(np.mean(np.sin(h_phi))), float(np.mean(np.cos(h_phi))))
        r_scale = max(float(np.mean(np.hypot(h_local[:, 1] - h_cy, h_local[:, 2] - h_cz))), 5.0)
        hole_2d = np.column_stack([hx, r_scale * _wrap_pi(h_phi - phi_c)])

        # Narrow candidate vertices by X range + margin
        hx_lo = float(hx.min()) - margin_mm - dx_step
        hx_hi = float(hx.max()) + margin_mm + dx_step
        cand_rows = np.where((ring_x >= hx_lo) & (ring_x <= hx_hi))[0]
        if len(cand_rows) == 0:
            continue

        hole_cut = np.zeros((r_cnt, n_cnt), dtype=np.bool_)
        sub_x = gx[cand_rows].ravel()
        sub_y = r_scale * _wrap_pi(g_phi[cand_rows].ravel() - phi_c)
        sub_2d = np.column_stack([sub_x, sub_y])
        inside = _points_in_polygon(sub_2d, hole_2d)
        near = _min_dist_to_polygon(sub_2d, hole_2d) < margin_mm
        hole_cut[cand_rows] = (inside | near).reshape(len(cand_rows), n_cnt)
        # Keep nose/tail pole rings intact so end caps stay clean
        hole_cut[0, :] = False
        hole_cut[-1, :] = False

        if np.any(hole_cut):
            cut_vertex |= hole_cut
            prepared_holes.append((h_pts, h_norms, hx, h_phi, phi_c, r_scale, hole_cut))

    if not prepared_holes or not np.any(cut_vertex):
        return None

    removed_quad = (
        cut_vertex[:-1, :]
        | np.roll(cut_vertex[:-1, :], -1, axis=1)
        | cut_vertex[1:, :]
        | np.roll(cut_vertex[1:, :], -1, axis=1)
    )
    removed_quad = _regularize_removed_mask(removed_quad)

    triangles: list[tuple[Point3D, Point3D, Point3D]] = []
    normals: list[tuple[Point3D, Point3D, Point3D]] = []

    # 1. Emit all untouched kept fuselage quads with smooth outward normals.
    q_cnt = r_cnt - 1
    kept_r, kept_j = np.where(~removed_quad)
    for r_i, j_i in zip(kept_r.tolist(), kept_j.tolist(), strict=True):
        jn = (j_i + 1) % n_cnt
        p00 = (
            float(pts_grid[r_i, j_i, 0]),
            float(pts_grid[r_i, j_i, 1]),
            float(pts_grid[r_i, j_i, 2]),
        )
        p01 = (
            float(pts_grid[r_i, jn, 0]),
            float(pts_grid[r_i, jn, 1]),
            float(pts_grid[r_i, jn, 2]),
        )
        p10 = (
            float(pts_grid[r_i + 1, j_i, 0]),
            float(pts_grid[r_i + 1, j_i, 1]),
            float(pts_grid[r_i + 1, j_i, 2]),
        )
        p11 = (
            float(pts_grid[r_i + 1, jn, 0]),
            float(pts_grid[r_i + 1, jn, 1]),
            float(pts_grid[r_i + 1, jn, 2]),
        )
        n00 = (
            float(norms_grid[r_i, j_i, 0]),
            float(norms_grid[r_i, j_i, 1]),
            float(norms_grid[r_i, j_i, 2]),
        )
        n01 = (
            float(norms_grid[r_i, jn, 0]),
            float(norms_grid[r_i, jn, 1]),
            float(norms_grid[r_i, jn, 2]),
        )
        n10 = (
            float(norms_grid[r_i + 1, j_i, 0]),
            float(norms_grid[r_i + 1, j_i, 1]),
            float(norms_grid[r_i + 1, j_i, 2]),
        )
        n11 = (
            float(norms_grid[r_i + 1, jn, 0]),
            float(norms_grid[r_i + 1, jn, 1]),
            float(norms_grid[r_i + 1, jn, 2]),
        )
        t1, nm1 = _orient_triangle(p00, p01, p10, n00, n01, n10)
        t2, nm2 = _orient_triangle(p01, p11, p10, n01, n11, n10)
        triangles.append(t1)
        normals.append(nm1)
        triangles.append(t2)
        normals.append(nm2)

    # 2. Stitch each connected cutout component's outer boundary to its inner fillet hole(s).
    for comp in _connected_components(removed_quad):
        comp_verts = {
            v
            for r, j in comp
            for v in ((r, j), (r, (j + 1) % n_cnt), (r + 1, j), (r + 1, (j + 1) % n_cnt))
        }
        comp_holes: list[
            tuple[list[Point3D], list[Point3D], NDArray[np.float64], NDArray[np.float64]]
        ] = []
        r_scales: list[float] = []
        for h_pts, h_norms, hx, h_phi, _phi_c, r_sc, h_cut in prepared_holes:
            if any(h_cut[rv, jv] for rv, jv in comp_verts):
                comp_holes.append((h_pts, h_norms, hx, h_phi))
                r_scales.append(r_sc)
        if not comp_holes:
            continue
        outer_loop = _trace_outer_boundary(comp, q_cnt, n_cnt)
        _stitch_component_annulus(
            comp_outer=outer_loop,
            comp_holes=comp_holes,
            pts_grid=pts_grid,
            norms_grid=norms_grid,
            gx=gx,
            g_phi=g_phi,
            r_scale=sum(r_scales) / len(r_scales),
            triangles=triangles,
            normals=normals,
        )

    # 3. Preserve fuselage nose & tail end caps.
    if fuselage_loft_world.closed_ends:
        _append_cap_triangles(triangles, normals, pts_grid[0], flip=True)
        _append_cap_triangles(triangles, normals, pts_grid[-1], flip=False)

    return SurfaceMeshGeometry(
        component_id=fuselage_loft_world.component_id,
        owner_id=fuselage_loft_world.owner_id,
        triangles=tuple(triangles),
        normals=tuple(normals),
    )


__all__ = ["trim_fuselage_loft_with_holes"]
