"""Outlines of fuselage and pod sections, and which point of one faces which of the next."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from functools import partial
from itertools import pairwise
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from .transforms import number_field

SECTION_SAMPLES: Final = 128

_CURVED: Final = ("circle", "ellipse", "super_ellipse")

_Point2D = tuple[float, float]
# The point a fraction of the way along a flat or a rounded corner.
_Edge = Callable[[float], _Point2D]


def sample_profile(profile: dict[str, Any]) -> tuple[_Point2D, ...]:
    """Sample a fuselage profile outline in the section's (y, z) plane, counter-clockwise
    from its +y side.

    Raises ``ValueError`` for an unknown profile type or a polygon with fewer than
    three vertices.
    """
    return _edge_samples(_outline_edges(profile))


def facing_outlines(profiles: Sequence[dict[str, Any]]) -> list[NDArray[np.float64]]:
    """The outlines of ``profiles``, each point of one facing the same point of the others.

    As the CAD engine pairs them: edge by edge when they have as many and one of them has
    flats, and otherwise cut at every angle where one of them has the end of an edge.
    """
    outlines = [_outline_edges(profile) for profile in profiles]
    # One without any size is a point.
    outlines = [edges if _has_size(edges) else edges[:1] for edges in outlines]
    curved = [
        len(edges) > 1 and profile.get("type") in _CURVED
        for edges, profile in zip(outlines, profiles, strict=True)
    ]
    if len({len(edges) for edges in outlines}) == 1 and not all(curved):
        return [np.array(_edge_samples(edges)) for edges in outlines]
    return _cut_at_same_angles(outlines)


def _has_size(edges: list[_Edge]) -> bool:
    return any(math.dist(edge(0.0), edges[0](0.0)) > 1e-9 for edge in edges)


def _outline_edges(profile: dict[str, Any]) -> list[_Edge]:
    """The edges of a profile's outline, counter-clockwise from the one on its +y side: its
    flats and rounded corners, eight arcs of a curved one, or a point alone."""
    profile_type = profile.get("type")
    if profile_type == "point":
        return [partial(_on_flat, (0.0, 0.0), (0.0, 0.0))]
    if profile_type == "circle":
        radius = number_field(profile, "diameter") * 0.5
        return _super_ellipse_edges(radius, radius, 2.0, 2.0)
    if profile_type in ("ellipse", "super_ellipse"):
        half_width = number_field(profile, "width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        top_n, bottom_n = (
            (2.0, 2.0) if profile_type == "ellipse" else _super_ellipse_exponents(profile)
        )
        return _super_ellipse_edges(half_width, half_height, top_n, bottom_n)

    vertices: list[tuple[float, float, float]]
    if profile_type == "rectangle":
        half_width = number_field(profile, "width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        radius = number_field(profile, "corner_radius")
        vertices = [
            (half_width, -half_height, radius),
            (half_width, half_height, radius),
            (-half_width, half_height, radius),
            (-half_width, -half_height, radius),
        ]
    elif profile_type == "trapezoid":
        top = number_field(profile, "top_width") * 0.5
        bottom = number_field(profile, "bottom_width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        radius = number_field(profile, "corner_radius")
        vertices = [
            (bottom, -half_height, radius),
            (top, half_height, radius),
            (-top, half_height, radius),
            (-bottom, -half_height, radius),
        ]
    elif profile_type == "triangle":
        half_width = number_field(profile, "base_width") * 0.5
        half_height = number_field(profile, "height") * 0.5
        radius = number_field(profile, "corner_radius")
        if profile.get("orientation") == "down":
            vertices = [
                (half_width, half_height, radius),
                (-half_width, half_height, radius),
                (0.0, -half_height, radius),
            ]
        else:
            vertices = [
                (half_width, -half_height, radius),
                (0.0, half_height, radius),
                (-half_width, -half_height, radius),
            ]
    elif profile_type == "polygon":
        raw_vertices = profile.get("vertices")
        if not isinstance(raw_vertices, list) or not all(
            isinstance(vertex, dict) for vertex in raw_vertices
        ):
            raise ValueError("Polygon profile 'vertices' must be a list of vertex objects")
        if len(raw_vertices) < 3:
            raise ValueError(f"Polygon profile needs at least 3 vertices, got {len(raw_vertices)}")
        vertices = [
            (
                number_field(vertex, "y"),
                number_field(vertex, "z"),
                max(0.0, number_field(vertex, "radius")),
            )
            for vertex in raw_vertices
        ]
    else:
        raise ValueError(f"Unknown fuselage profile type {profile_type!r}")

    edges = _polygon_edges(vertices)
    first = _edge_towards_y(edges)
    return edges[first:] + edges[:first]


def _super_ellipse_exponents(profile: dict[str, Any]) -> tuple[float, float]:
    """Resolve ``(top_n, bottom_n)`` super-ellipse exponents, validating positivity."""
    raw_n = profile.get("n")
    n = 2.0 if raw_n is None else number_field(profile, "n")
    raw_top = profile.get("top_n")
    raw_bot = profile.get("bottom_n")
    top_n = n if raw_top is None else number_field(profile, "top_n")
    bottom_n = n if raw_bot is None else number_field(profile, "bottom_n")
    if top_n <= 0.0 or bottom_n <= 0.0:
        raise ValueError(
            f"Super-ellipse exponents must be positive, got top_n={top_n!r}, bottom_n={bottom_n!r}"
        )
    return top_n, bottom_n


def _super_ellipse_edges(
    radius_y: float, radius_z: float, top_n: float, bottom_n: float
) -> list[_Edge]:
    """Eighths of ``|y/a|^n + |z/b|^n = 1``, with an exponent of its own above and below; an
    ellipse where both are 2."""
    return [
        partial(_on_super_ellipse, radius_y, radius_z, top_n, bottom_n, eighth)
        for eighth in range(8)
    ]


def _on_super_ellipse(
    radius_y: float, radius_z: float, top_n: float, bottom_n: float, eighth: int, fraction: float
) -> _Point2D:
    angle = (eighth - 0.5 + fraction) * math.pi / 4.0
    # Exactly 0 on the axes, which a small power would lift off them.
    y, z = round(math.cos(angle), 12), round(math.sin(angle), 12)
    power = 2.0 / (top_n if z >= 0.0 else bottom_n)
    return (
        radius_y * math.copysign(abs(y) ** power, y),
        radius_z * math.copysign(abs(z) ** power, z),
    )


def _on_flat(start: _Point2D, end: _Point2D, fraction: float) -> _Point2D:
    return (
        start[0] + (end[0] - start[0]) * fraction,
        start[1] + (end[1] - start[1]) * fraction,
    )


def _on_corner(
    centre: _Point2D, radius: float, start: float, sweep: float, fraction: float
) -> _Point2D:
    angle = start + sweep * fraction
    return (centre[0] + radius * math.cos(angle), centre[1] + radius * math.sin(angle))


def _polygon_edges(vertices: list[tuple[float, float, float]]) -> list[_Edge]:
    """The flats and rounded corners of the outline through ``vertices`` (y, z and corner
    radius), counter-clockwise. A corner leaves a strip of the flats on both its sides."""
    if _signed_area(vertices) < 0:
        vertices = list(reversed(vertices))
    count = len(vertices)
    corners: list[tuple[_Point2D, _Edge | None, _Point2D]] = []
    for index, (y, z, requested_radius) in enumerate(vertices):
        previous = vertices[index - 1]
        following = vertices[(index + 1) % count]
        incoming = _unit(previous[0] - y, previous[1] - z)
        outgoing = _unit(following[0] - y, following[1] - z)
        dot = max(-1.0, min(1.0, incoming[0] * outgoing[0] + incoming[1] * outgoing[1]))
        angle = math.acos(dot)
        tangent = min(
            requested_radius / max(math.tan(angle * 0.5), 1e-9),
            math.hypot(previous[0] - y, previous[1] - z) * 0.49,
            math.hypot(following[0] - y, following[1] - z) * 0.49,
        )
        if tangent <= 1e-6 or not 1e-3 <= angle <= math.pi - 1e-3:
            corners.append(((y, z), None, (y, z)))
            continue
        radius = tangent * math.tan(angle * 0.5)
        bisector = _unit(incoming[0] + outgoing[0], incoming[1] + outgoing[1])
        reach = radius / math.sin(angle * 0.5)
        centre = (y + bisector[0] * reach, z + bisector[1] * reach)
        before = (y + incoming[0] * tangent, z + incoming[1] * tangent)
        after = (y + outgoing[0] * tangent, z + outgoing[1] * tangent)
        start = math.atan2(before[1] - centre[1], before[0] - centre[0])
        end = math.atan2(after[1] - centre[1], after[0] - centre[0])
        # The short way round, which is clockwise in a corner that points inwards.
        sweep = (end - start + math.pi) % (2.0 * math.pi) - math.pi
        corners.append((before, partial(_on_corner, centre, radius, start, sweep), after))

    edges: list[_Edge] = []
    for index, (_, corner, after) in enumerate(corners):
        if corner is not None:
            edges.append(corner)
        edges.append(partial(_on_flat, after, corners[(index + 1) % count][0]))
    return edges


def _edge_samples(edges: list[_Edge]) -> tuple[_Point2D, ...]:
    """``SECTION_SAMPLES`` points spread evenly over ``edges``, from the middle of the first
    one, both ends of every edge among them."""
    return _points_at(edges, _spread(np.arange(len(edges) + 1.0)))


def _points_at(edges: list[_Edge], places: NDArray[np.float64]) -> tuple[_Point2D, ...]:
    """The points at ``places`` around ``edges``, one apart from the start of one to the next."""
    split = (divmod(place, 1.0) for place in places.tolist())
    return tuple(edges[int(edge) % len(edges)](fraction) for edge, fraction in split)


def _spread(ends: NDArray[np.float64]) -> NDArray[np.float64]:
    """``SECTION_SAMPLES`` places spread evenly over the pieces between ``ends``, from the
    middle of the first one, every end among them."""
    count = len(ends) - 1
    starts = np.round(SECTION_SAMPLES * (np.arange(count + 1) - 0.5) / count)
    indices = np.arange(SECTION_SAMPLES)
    indices = np.where(indices < starts[-1], indices, indices - SECTION_SAMPLES)
    return np.interp(indices, starts, ends)


class _Walk:
    """The way once around an outline: the angle it is seen at from its middle, by place."""

    def __init__(self, edges: list[_Edge]) -> None:
        steps = 32
        self.count = len(edges)
        places = np.arange(self.count * steps + 1) / steps
        points = np.array(_points_at(edges, places))
        moves = np.diff(points, axis=0)
        weights = np.linalg.norm(moves, axis=1)
        spokes = points - np.average(points[:-1] + 0.5 * moves, axis=0, weights=weights)
        angles = np.unwrap(np.arctan2(spokes[:, 1], spokes[:, 0]))
        angles[-1] = angles[0] + 2.0 * math.pi
        self._angles = np.maximum.accumulate(angles).reshape(-1)
        self._places = places
        self._steps = steps
        self.starts = self._angles[:-1:steps]
        self.spans = np.diff(self._angles[::steps])

    def along(self, edge: int, angle: float) -> float:
        """How far along ``edge`` it is seen at ``angle``, 0 before it and 1 past it."""
        part = slice(edge * self._steps, (edge + 1) * self._steps + 1)
        turn = 2.0 * math.pi
        angle += turn * round((self.starts[edge] + 0.5 * self.spans[edge] - angle) / turn)
        return float(np.interp(angle, self._angles[part], self._places[part])) - edge


def _facing_places(walks: list[_Walk]) -> list[list[float]]:
    """Where each of ``walks`` is cut: at as many places as the others, facing theirs."""
    turn = 2.0 * math.pi
    # The angle an edge starts at, which one of which outline it is, and how far off the end
    # of another it may face.
    ends = sorted(
        (
            walk.starts[edge] % turn,
            index,
            edge,
            max(0.1 * min(walk.spans[edge - 1], walk.spans[edge]), math.radians(1.0)),
        )
        for index, walk in enumerate(walks)
        for edge in range(walk.count)
    )
    # From after the widest gap, so no ends that face each other are taken apart.
    gaps = [end[0] - before[0] for before, end in pairwise([ends[-1], *ends])]
    gaps[0] += turn
    first = gaps.index(max(gaps))
    ends = ends[first:] + [(angle + turn, *rest) for angle, *rest in ends[:first]]

    # Each cut: its angle, how far off an end may be to share it, and whose ends do.
    cuts: list[tuple[float, float, dict[int, int]]] = []
    for angle, index, edge, near in ends:
        if not cuts or index in cuts[-1][2] or angle - cuts[-1][0] > min(cuts[-1][1], near):
            cuts.append((angle, near, {}))
        cuts[-1][2][index] = edge

    places = []
    for index, walk in enumerate(walks):
        own = [number for number, cut in enumerate(cuts) if index in cut[2]]
        found = [0.0] * len(cuts)
        for number, following in pairwise([*own, own[0] + len(cuts)]):
            edge = cuts[number][2][index]
            # The others' ends along this edge, apart from its own and each other.
            between = following - number - 1
            apart = min(0.01, 0.5 / (between + 1))
            along = [0.0]
            for step in range(1, between + 1):
                angle = cuts[(number + step) % len(cuts)][0]
                along.append(max(walk.along(edge, angle), along[-1] + apart))
            limit = 1.0
            for step in range(between, 0, -1):
                along[step] = limit = min(along[step], limit - apart)
            for step, part in enumerate(along):
                found[(number + step) % len(cuts)] = edge + part
        places.append(found)
    return places


def _cut_at_same_angles(outlines: list[list[_Edge]]) -> list[NDArray[np.float64]]:
    """``outlines`` cut at every angle where one of them has the end of an edge, seen from
    its own middle, with as many points in each piece of one as in that of the others."""
    tracks = _facing_places([_Walk(edges) for edges in outlines if len(edges) > 1])
    # From the piece on the first one's +y side.
    first = max(range(len(tracks[0])), key=lambda cut: (tracks[0][cut] <= 0.5, tracks[0][cut]))
    remaining = iter(tracks)
    result = []
    for edges in outlines:
        if len(edges) == 1:
            result.append(np.array(_edge_samples(edges)))
            continue
        track = next(remaining)
        ends = np.unwrap(track[first:] + track[:first], period=len(edges))
        ends = np.append(ends, ends[0] + len(edges))
        result.append(np.array(_points_at(edges, _spread(ends))))
    return result


def _edge_towards_y(edges: list[_Edge]) -> int:
    """The edge the ray from the outline's centroid along +y leaves through."""
    steps = 8
    outline = [edge(step / steps) for edge in edges for step in range(steps)]
    centre_y, centre_z = _centroid(outline)
    best = (-math.inf, 0)
    for index, (start, end) in enumerate(zip(outline, outline[1:] + outline[:1], strict=True)):
        if (start[1] > centre_z) != (end[1] > centre_z):
            share = (centre_z - start[1]) / (end[1] - start[1])
            best = max(best, (start[0] + (end[0] - start[0]) * share - centre_y, index))
    return best[1] // steps


def _centroid(outline: list[_Point2D]) -> _Point2D:
    """Area centroid of a closed outline, or its vertex mean when it encloses no area."""
    area = 0.0
    sum_y = 0.0
    sum_z = 0.0
    for start, end in zip(outline, outline[1:] + outline[:1], strict=True):
        cross = start[0] * end[1] - start[1] * end[0]
        area += cross
        sum_y += (start[0] + end[0]) * cross
        sum_z += (start[1] + end[1]) * cross
    if abs(area) < 1e-12:
        count = len(outline)
        return (sum(y for y, _ in outline) / count, sum(z for _, z in outline) / count)
    return (sum_y / (3.0 * area), sum_z / (3.0 * area))


def _signed_area(vertices: list[tuple[float, float, float]]) -> float:
    return 0.5 * sum(
        start[0] * end[1] - end[0] * start[1]
        for start, end in zip(vertices, vertices[1:] + vertices[:1], strict=True)
    )


def _unit(y: float, z: float) -> _Point2D:
    length = math.hypot(y, z)
    return (y / length, z / length) if length > 1e-9 else (0.0, 0.0)
