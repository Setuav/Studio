"""Rolling-ball fillets of the edges of a fuselage or pod segment's flat ends.

The ball touches the flat end and the skin at once, as the CAD engine rounds the edge: where
the skin opens out from the end it rounds less of it than where the skin runs straight back.
"""

from __future__ import annotations

from typing import Final

import numpy as np
from numpy.typing import NDArray

from .body_loft import BodyRows

_Array = NDArray[np.float64]

_ARC_STEPS: Final = 8


def round_ends(rows: BodyRows, front_radius: float, rear_radius: float) -> BodyRows:
    """``rows`` with the edges of their front and rear ends rounded by the radii, 0 for none.

    A radius is limited to what fits in its end and in half the body's length.
    """
    points, stations = rows.points, np.array(rows.stations)
    middles = points.mean(axis=1)
    longest = 0.49 * float(np.sum(np.linalg.norm(np.diff(middles, axis=0), axis=1)))
    for radius in (front_radius, rear_radius):
        # The front first, and then, turned around, the rear.
        radius = min(end_fillet_radius(points[0], radius), longest)
        if radius > 1e-4:
            rounded, passed = _rounded(points, radius, rows.straight)
            points = np.concatenate([rounded, points[passed:]])
            stations = stations[stations >= passed] + len(rounded) - passed
            stations = np.concatenate([[0], stations])
        points = points[::-1]
        stations = len(points) - 1 - stations[::-1]
    return BodyRows(points, tuple(stations.tolist()), rows.straight)


def end_fillet_radius(ring: _Array, radius: float) -> float:
    """As much of ``radius`` as fits in a flat end of outline ``ring``."""
    return min(radius, 0.98 * _inscribed_radius(ring))


def _rounded(points: _Array, radius: float, straight: bool) -> tuple[_Array, int]:
    """The rows that round the first of ``points`` by ``radius`` and lead on along the skin,
    and the row they lead to."""
    ring = points[0]
    back, out = _end_directions(points)
    # The skin behind each point of the end: how far back it runs and how far out.
    depth = (points - ring) @ back
    rise = np.sum((points - ring) * out, axis=2)

    # The way the skin runs, at the start and end of each piece of it between two rows.
    runs = np.stack([np.diff(depth, axis=0), np.diff(rise, axis=0)])
    if straight or len(points) < 3:
        starts = ends = _unit(runs)
    else:
        along = np.concatenate([[0.0], np.cumsum(np.linalg.norm(runs, axis=0).mean(axis=1))])
        slopes = np.stack([depth, rise])
        slopes = _unit(np.gradient(slopes, along, axis=1, edge_order=2))
        starts, ends = slopes[:, :-1], slopes[:, 1:]

    # Its centre is a radius behind the end, and a radius inside the skin where it touches it.
    before = depth[:-1] + radius * starts[1] - radius
    after = depth[1:] + radius * ends[1] - radius
    piece = np.where(np.any(after >= 0.0, axis=0), np.argmax(after >= 0.0, axis=0), len(after) - 1)
    columns = np.arange(len(ring))
    before, after = before[piece, columns], after[piece, columns]
    share = np.clip(-before / np.maximum(after - before, 1e-9), 0.0, 1.0)
    touch = piece + share
    run = _unit(starts[:, piece, columns] * (1.0 - share) + ends[:, piece, columns] * share)

    skin = _on_skin(points, touch)
    back_there = (skin - ring) @ back
    out_there = np.sum((skin - ring) * out, axis=1)
    aside = skin - ring - back_there[:, None] * back - out_there[:, None] * out
    turn = np.arctan2(run[0], run[1])
    rows = []
    for step in np.arange(_ARC_STEPS) / _ARC_STEPS:
        angle = turn * step
        moved_back = back_there * (1.0 - np.cos(angle)) / np.maximum(1.0 - np.cos(turn), 1e-12)
        moved_out = out_there - radius * (np.sin(turn) - np.sin(angle))
        row = ring + moved_out[:, None] * out + step * aside
        rows.append(_uncrossed(row, ring, out) + moved_back[:, None] * back)
    rows.append(skin)

    passed = min(int(np.floor(touch.max())) + 1, len(points) - 1)
    pieces = passed - int(np.floor(touch.min()))
    rows += [
        _on_skin(points, touch + (passed - touch) * step)
        for step in np.arange(1, pieces) / max(pieces, 1)
    ]
    return np.stack(rows), passed


def _end_directions(points: _Array) -> tuple[_Array, _Array]:
    """The way from the flat first row into the body, and the ways out of its outline."""
    ring = points[0]
    spokes = ring - ring.mean(axis=0)
    back = np.sum(np.cross(spokes, np.roll(spokes, -1, axis=0)), axis=0)
    back = back / max(float(np.linalg.norm(back)), 1e-12)
    if back @ (points[1].mean(axis=0) - ring.mean(axis=0)) < 0.0:
        back = -back
    out = np.cross(np.roll(ring, -1, axis=0) - np.roll(ring, 1, axis=0), back)
    out = out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
    return back, out if np.sum(spokes * out) > 0.0 else -out


def _uncrossed(row: _Array, ring: _Array, out: _Array) -> _Array:
    """``row``, the outline ``ring`` moved in, without the loops it makes where it moved by
    more than a corner's radius: every point stays inside the others' tangents."""
    centre = ring.mean(axis=0)
    reach = (row - centre) @ out.T
    allowed = np.sum((row - centre) * out, axis=1)
    # An outline that turns inwards has points outside some of its own tangents.
    outside = (ring - centre) @ out.T > np.sum((ring - centre) * out, axis=1) + 1e-6
    crossed = (reach > np.maximum(allowed, 0.0)) & (reach > 1e-9) & ~outside
    shares = np.where(crossed, np.maximum(allowed, 0.0) / np.maximum(reach, 1e-9), 1.0)
    return centre + (row - centre) * shares.min(axis=1, keepdims=True)


def _on_skin(points: _Array, places: _Array) -> _Array:
    """The points at ``places`` along the rows, each in its own column."""
    index = np.minimum(places.astype(int), len(points) - 2)
    columns = np.arange(points.shape[1])
    share = (places - index)[:, None]
    return points[index, columns] * (1.0 - share) + points[index + 1, columns] * share


def _inscribed_radius(ring: _Array) -> float:
    """How far the middle of the closed ``ring`` is from its nearest edge."""
    edges = np.roll(ring, -1, axis=0) - ring
    lengths = np.linalg.norm(edges, axis=1)
    if float(lengths.sum()) < 1e-9:
        return 0.0
    middle = np.average(ring + 0.5 * edges, axis=0, weights=lengths)
    shares = np.sum((middle - ring) * edges, axis=1) / np.maximum(lengths**2, 1e-12)
    nearest = ring + edges * np.clip(shares, 0.0, 1.0)[:, None]
    return float(np.linalg.norm(nearest - middle, axis=1).min())


def _unit(vectors: _Array) -> _Array:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=0), 1e-12)
