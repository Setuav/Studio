"""The skin of a fuselage or pod segment, as rows of points along it.

This is the only place that knows how a body runs between its sections, and it follows the
loft of the CAD engine, so what is drawn, weighed and analysed is what gets built: a
quadratic B-spline through the sections, a few more sections towards a pointed end, a dome
where such an end asks for one, and one more section wherever two rounded rectangles would
make the skin fold on itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, Final, Literal

import numpy as np
from numpy.typing import NDArray

from .section_outline import SECTION_SAMPLES, facing_outlines, sample_profile
from .transforms import number_field, section_transform

_Array = NDArray[np.float64]

_ROW_SPACING: Final = 5.0  # mm
_MAX_ROWS_BETWEEN: Final = 64
_DOME_ROWS: Final = 12
# How far out the handles of a cubic run along a quarter of an ellipse.
_QUARTER_ELLIPSE: Final = 0.5523
_SLIDE_DAMPING: Final = 0.05
# Where a pointed end takes its extra sections, from its tip to the next section.
_DOME_SECTIONS: Final = (0.20, 0.45, 0.72)
_SHARP_SECTIONS: Final = (0.25, 0.55, 0.80)
_DOME_TANGENT: Final = 1.65
_UNFOLDING_ROUNDS: Final = 4
# The points between the flats and the corners of a rounded rectangle.
_BOX_EDGES: Final = np.arange(SECTION_SAMPLES // 16, SECTION_SAMPLES, SECTION_SAMPLES // 8)


@dataclass(frozen=True, slots=True)
class BodyRows:
    """Rows of points along a body: row, point around it, x/y/z. ``stations`` are the rows
    that stand at the segment's own sections. A ``straight`` body has only those, for it runs
    straight between them; a curved one has them as close as it needs."""

    points: _Array
    stations: tuple[int, ...]
    straight: bool


@dataclass(frozen=True, slots=True)
class _LoftSection:
    """A section the skin passes through; ``own`` when it is one of the segment's."""

    section: dict[str, Any]
    own: bool

    @property
    def pointed(self) -> bool:
        return self.section["profile"].get("type") == "point"

    @property
    def position(self) -> _Array:
        position = self.section.get("position")
        position = position if isinstance(position, dict) else {}
        return np.array([number_field(position, axis, 0.0) for axis in "xyz"])

    @property
    def size(self) -> _Array:
        """Width and height of its outline."""
        return np.ptp(np.array(sample_profile(self.section["profile"])), axis=0)

    @property
    def box(self) -> tuple[float, float, float] | None:
        """Width, height and corner radius of a rounded rectangle, or of a circle: a square
        of nothing but corners."""
        profile = self.section["profile"]
        if profile.get("type") == "circle":
            diameter = number_field(profile, "diameter")
            return (diameter, diameter, 0.5 * diameter)
        if profile.get("type") == "rectangle" and number_field(profile, "corner_radius") > 0.0:
            return (
                number_field(profile, "width"),
                number_field(profile, "height"),
                number_field(profile, "corner_radius"),
            )
        return None


def point_tangent_weight(condition: object) -> float | None:
    """How full a pointed end's dome is; None for an end that stays sharp."""
    if not isinstance(condition, dict) or condition.get("type") != "point_tangent":
        return None
    return max(0.05, number_field(condition, "weight", 1.0))


def loft_body(sections: list[dict[str, Any]], loft: dict[str, Any]) -> BodyRows:
    """The skin through at least two ``sections``, lofted as ``loft`` asks."""
    own = [_LoftSection(section, own=True) for section in sections]
    one_span = len(own) == 2 and own[0].pointed == own[1].pointed
    if loft.get("method") == "ruled" or one_span:
        return BodyRows(_rings(own), tuple(range(len(own))), straight=True)

    start = point_tangent_weight(loft.get("start_condition")) if own[0].pointed else None
    end = point_tangent_weight(loft.get("end_condition")) if own[-1].pointed else None
    place = _placing(own, start, end)
    through = list(own)
    if own[-1].pointed and not own[-2].pointed:
        fractions = [1.0 - f for f in reversed(_DOME_SECTIONS if end else _SHARP_SECTIONS)]
        through[-1:-1] = [_resized(own[-2], *place(len(own) - 2, f)) for f in fractions]
    if own[0].pointed and not own[1].pointed:
        fractions = list(_DOME_SECTIONS if start else _SHARP_SECTIONS)
        through[1:1] = [_resized(own[1], *place(0, f)) for f in fractions]
    # A dome's tip is not on the loft, which ends in an opening the dome closes.
    front_tip = through.pop(0) if start and not own[1].pointed else None
    rear_tip = through.pop() if end and not own[-2].pointed else None
    return _smooth_rows(_unfolded(through, own, place), front_tip, rear_tip)


def _smooth_rows(
    sections: list[_LoftSection], front_tip: _LoftSection | None, rear_tip: _LoftSection | None
) -> BodyRows:
    """Rows on the smooth skin through ``sections``, closed onto either tip in a dome."""
    rings = _rings(sections)
    values = _skin_parameters(rings)
    at = _skin(rings, values)
    rows: list[_Array] = []
    stations: list[int] = []
    if front_tip is not None:
        stations.append(0)
        rows += _dome(front_tip.position, rings[0], at(np.zeros(1), 1)[0])
    if sections[0].own:
        stations.append(len(rows))
    rows.append(rings[0])
    for index, (before, after) in enumerate(pairwise(sections)):
        fractions = _steps(before, after)
        rows += list(at(values[index] + (values[index + 1] - values[index]) * fractions))
        if after.own:
            stations.append(len(rows) - 1)
    if rear_tip is not None:
        rows += reversed(_dome(rear_tip.position, rings[-1], -at(np.ones(1), 1)[0]))
        stations.append(len(rows) - 1)
    return BodyRows(np.stack(rows), tuple(stations), straight=False)


def _rings(sections: list[_LoftSection]) -> _Array:
    """The outlines of ``sections`` where they stand, facing each other."""
    outlines = facing_outlines([section.section["profile"] for section in sections])
    matrices = [np.array(section_transform(section.section)) for section in sections]
    return np.stack(
        [
            outline @ matrix[:3, 1:3].T + matrix[:3, 3]
            for outline, matrix in zip(outlines, matrices, strict=True)
        ]
    )


def _steps(before: _LoftSection, after: _LoftSection) -> _Array:
    """Where between two sections rows stand, the second section's own row included."""
    length = float(np.linalg.norm(after.position - before.position))
    between = min(max(round(length / _ROW_SPACING), 1), _MAX_ROWS_BETWEEN)
    return np.arange(1, between + 2) / (between + 1)


def _skin_parameters(rings: _Array) -> _Array:
    """Where each of ``rings`` lies along the skin, 0 to 1, by how far its points moved."""
    moved = np.sqrt(np.sum(np.diff(rings, axis=0) ** 2, axis=(1, 2)))
    values = np.concatenate([[0.0], np.cumsum(np.maximum(moved, 1e-6))])
    return values / values[-1]


def _skin(rings: _Array, values: _Array) -> Callable[..., _Array]:
    """The quadratic B-spline through ``rings`` at ``values``, called with where along it and
    which derivative."""
    # Loading it takes a tenth of a second Studio's start does not need.
    from scipy.interpolate import make_interp_spline

    count = len(rings)
    # As OCCT's approximation places them: as many as fit, evenly over the sections.
    inner = np.interp(np.arange(1, count - 2) * (count - 1) / (count - 2), np.arange(count), values)
    knots = np.concatenate([np.zeros(3), inner, np.ones(3)])
    return make_interp_spline(values, rings, k=2, t=knots)


def _placing(
    sections: list[_LoftSection], start: float | None, end: float | None
) -> Callable[[int, float], tuple[_Array, _Array]]:
    """The position and size a section takes a fraction of the way from the section of an
    index to the next: on a cubic spline through ``sections``, opening from a domed end by
    its weight."""
    from scipy.interpolate import CubicSpline

    rows = np.stack([np.concatenate([section.position, section.size]) for section in sections])
    gaps = np.maximum(np.linalg.norm(np.diff(rows[:, :3], axis=0), axis=1), 1e-6)
    values = np.concatenate([[0.0], np.cumsum(gaps)])

    def ending(weight: float | None, gap: float, neighbour: _Array) -> tuple[Literal[1, 2], _Array]:
        if weight is None:
            return (2, np.zeros(5))
        return (1, np.concatenate([np.zeros(3), neighbour[3:] * (_DOME_TANGENT * weight / gap)]))

    front = ending(start, gaps[0], rows[1])
    rear = ending(end, -gaps[-1], rows[-2])
    spline = CubicSpline(values, rows, bc_type=(front, rear))  # type: ignore[arg-type]

    def place(index: int, fraction: float) -> tuple[_Array, _Array]:
        row = spline(values[index] + gaps[index] * fraction)
        return row[:3], row[3:]

    return place


def _resized(like: _LoftSection, position: _Array, size: _Array) -> _LoftSection:
    """A section shaped and turned as ``like``, of another ``size`` at ``position``."""
    across, up = np.maximum(size / np.maximum(like.size, 1e-3), 0.05).tolist()
    corner = min(across, up)
    scales = {
        "diameter": corner,
        "width": across,
        "top_width": across,
        "bottom_width": across,
        "base_width": across,
        "height": up,
        "corner_radius": corner,
    }
    profile = {
        key: value * scales[key] if key in scales else value
        for key, value in like.section["profile"].items()
    }
    if "vertices" in profile:
        profile["vertices"] = [
            {"y": v["y"] * across, "z": v["z"] * up, "radius": v["radius"] * corner}
            for v in profile["vertices"]
        ]
    return _LoftSection(_section(profile, position, like.section.get("rotation")), own=False)


def _section(profile: dict[str, Any], position: _Array, rotation: object) -> dict[str, Any]:
    return {
        "profile": profile,
        "position": dict(zip("xyz", position.tolist(), strict=True)),
        "rotation": rotation,
    }


def _dome(tip: _Array, rim: _Array, leaving: _Array) -> list[_Array]:
    """Rows from ``tip`` up to, but without, ``rim``: flat at the tip, and at the rim in the
    slope the skin has there, ``leaving`` it away from the tip."""
    spokes = rim - tip
    lengths = np.maximum(np.hypot(spokes[:, 1], spokes[:, 2]), 1e-9)
    around = np.roll(rim, -1, axis=0) - np.roll(rim, 1, axis=0)
    around /= np.maximum(np.hypot(around[:, 1], around[:, 2]), 1e-12)[:, None]
    # The skin leaves the rim along the spoke from the tip and by sliding around the rim.
    # Where the rim runs along the spoke the two are alike: it hardly slides.
    turn = np.sum(around[:, 1:] * spokes[:, 1:], axis=1) / lengths
    by_spoke = np.sum(leaving[:, 1:] * spokes[:, 1:], axis=1) / lengths
    by_rim = np.sum(leaving[:, 1:] * around[:, 1:], axis=1)
    slide = (by_rim - turn * by_spoke) / (1.0 - turn**2 + _SLIDE_DAMPING)
    # How fast it opens away from the tip, against a cone from it: 1 along the cone, 0
    # where it runs straight back, less where it narrows again.
    ahead = np.where(np.abs(spokes[:, 0]) > 1e-9, spokes[:, 0], np.inf)
    back = (leaving[:, 0] - slide * around[:, 0]) / ahead
    opening = (by_spoke - turn * slide) / lengths / np.maximum(back, 1e-12)
    opening = np.clip(opening, -1.0, 10.0)
    # The straighter back the skin runs, the nearer to an ellipse; else a cubic by the
    # distance from the tip. Neither passes the tip.
    blunt = np.clip(1.0 - 3.0 * opening, 0.0, 1.0)
    reach = np.where(
        blunt > 0.0,
        1.0 - (1.0 - _QUARTER_ELLIPSE) * blunt,
        1.0 / np.maximum(3.0 * opening, 1.0),
    )
    out_by_tip = (1.0 - blunt) / 3.0 + blunt * _QUARTER_ELLIPSE
    out_by_rim = 1.0 - opening * reach
    rows = []
    for at in np.arange(_DOME_ROWS) / _DOME_ROWS:
        near_tip = 3.0 * at * (1.0 - at) ** 2
        near_rim = 3.0 * at**2 * (1.0 - at)
        out = near_tip * out_by_tip + near_rim * out_by_rim + at**3
        row = tip + spokes * out[:, None]
        row[:, 0] = tip[0] + spokes[:, 0] * (near_rim * (1.0 - reach) + at**3)
        rows.append(row)
    return rows


def _unfolded(
    through: list[_LoftSection],
    own: list[_LoftSection],
    place: Callable[[int, float], tuple[_Array, _Array]],
) -> list[_LoftSection]:
    """``through`` with one more section between two rounded rectangles wherever the skin
    would fold on itself."""
    for _ in range(_UNFOLDING_ROUNDS):
        if len(through) < 3 or not any(map(_between_boxes, through, through[1:])):
            break
        folds = _folds(through)
        result = [through[0]]
        for before, after in pairwise(through):
            x0, x1 = before.position[0], after.position[0]
            if _between_boxes(before, after) and np.any((folds > x0) & (folds < x1)):
                result.append(_halfway(before, after, own, place))
            result.append(after)
        if len(result) == len(through):
            break
        through = result
    return through


def _between_boxes(before: _LoftSection, after: _LoftSection) -> bool:
    circles = [side.section["profile"].get("type") == "circle" for side in (before, after)]
    return before.box is not None and after.box is not None and not all(circles)


def _folds(sections: list[_LoftSection]) -> _Array:
    """Where along x the flats and corners of the skin turn back on themselves the furthest:
    a strip that narrows quickly overshoots past nothing, and its neighbours cross."""
    rings = _rings(sections)
    edges = _skin(rings[:, _BOX_EDGES], _skin_parameters(rings))(np.linspace(0.0, 1.0, 201))
    across = np.roll(edges, -1, axis=1) - edges
    middles = edges[:, :, 0] + 0.5 * across[:, :, 0]
    strips = np.arange(len(_BOX_EDGES))
    widths = np.linalg.norm(across, axis=2)
    widest = widths.argmax(axis=0)
    ways = across[widest, strips] / np.maximum(widths[widest, strips], 1e-9)[:, None]
    signed = np.sum(across * ways, axis=2)
    least = signed.argmin(axis=0)
    return middles[least, strips][signed[least, strips] < -1e-3]


def _halfway(
    before: _LoftSection,
    after: _LoftSection,
    own: list[_LoftSection],
    place: Callable[[int, float], tuple[_Array, _Array]],
) -> _LoftSection:
    """The rounded rectangle halfway between two, its corners no rounder than leaves its
    flats halfway between theirs."""
    assert before.box is not None and after.box is not None
    x = 0.5 * (before.position[0] + after.position[0])
    stations = np.array([section.position[0] for section in own])
    index = int(np.clip(np.searchsorted(stations, x) - 1, 0, len(own) - 2))
    fraction = (x - stations[index]) / (stations[index + 1] - stations[index])
    position, size = place(index, float(fraction))

    boxes = np.array([before.box, after.box])
    radius = float(boxes[:, 2].mean())
    flats = (boxes[:, :2] - 2.0 * boxes[:, 2:]).mean(axis=0)
    radius = min(radius, *(0.5 * (size - flats)).tolist(), *(0.49 * size).tolist())
    turns = [side.section.get("rotation") or {} for side in (before, after)]
    rotation = {axis: 0.5 * sum(turn.get(axis, 0.0) for turn in turns) for axis in "xyz"}
    profile = {
        "type": "rectangle",
        "width": float(size[0]),
        "height": float(size[1]),
        "corner_radius": max(radius, 0.0),
    }
    return _LoftSection(_section(profile, position, rotation), own=False)
