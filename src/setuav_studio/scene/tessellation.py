"""Loops a loft is drawn and measured with: its sections and stations between them."""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import pairwise

from .primitives import Point3D
from .types import LoftGeometry

_MIN_STATIONS = 1
_MAX_STATIONS = 64


def lerp(start: Point3D, end: Point3D, fraction: float) -> Point3D:
    """The point ``fraction`` of the way from ``start`` to ``end``."""
    return (
        start[0] * (1.0 - fraction) + end[0] * fraction,
        start[1] * (1.0 - fraction) + end[1] * fraction,
        start[2] * (1.0 - fraction) + end[2] * fraction,
    )


def centroid(loop: Sequence[Point3D]) -> Point3D:
    """The average of the points of ``loop``."""
    count = len(loop)
    return (
        sum(point[0] for point in loop) / count,
        sum(point[1] for point in loop) / count,
        sum(point[2] for point in loop) / count,
    )


def tessellated_loops(loft: LoftGeometry) -> list[tuple[Point3D, ...]]:
    """The loops the viewport draws ``loft`` with: its sections and the stations
    interpolated between them."""
    sections = [section.points for section in loft.sections]
    if len(sections) < 2:
        return []
    point_count = len(sections[0])
    if point_count < 3:
        raise ValueError(f"Loft {loft.component_id!r} sections require at least 3 points")
    if any(len(section) != point_count for section in sections):
        raise ValueError(f"Loft {loft.component_id!r} sections must have equal point counts")

    spacing = loft.station_spacing
    if spacing <= 0.0:
        return sections
    parameters = _section_parameters(sections)
    use_spline = loft.interpolation == "smooth" and len(sections) > 2
    effective_spacing = spacing * 0.5 if use_spline else spacing
    splines = _build_splines(sections, parameters) if use_spline else None
    centres = [centroid(section) for section in sections]
    result: list[tuple[Point3D, ...]] = []
    for gap in range(len(sections) - 1):
        result.append(sections[gap])
        phys_dist = math.dist(centres[gap], centres[gap + 1])
        inserted = _station_count(phys_dist, effective_spacing)
        for step in range(1, inserted + 1):
            fraction = step / (inserted + 1)
            if splines is None:
                result.append(
                    tuple(
                        lerp(start, end, fraction)
                        for start, end in zip(sections[gap], sections[gap + 1], strict=True)
                    )
                )
            else:
                value = parameters[gap] + fraction * (parameters[gap + 1] - parameters[gap])
                result.append(
                    tuple(
                        (
                            _spline_eval(parameters, splines[0][index], splines[3][index], value),
                            _spline_eval(parameters, splines[1][index], splines[4][index], value),
                            _spline_eval(parameters, splines[2][index], splines[5][index], value),
                        )
                        for index in range(point_count)
                    )
                )
    result.append(sections[-1])
    return result


def _station_count(gap_length: float, spacing: float) -> int:
    count = round(gap_length / spacing)
    return min(max(count, _MIN_STATIONS), _MAX_STATIONS)


def _section_parameters(
    sections: list[tuple[Point3D, ...]],
) -> list[float]:
    centres = [centroid(section) for section in sections]
    distances = [math.dist(start, end) for start, end in pairwise(centres)]
    if any(distance < 1e-6 for distance in distances):
        return [float(index) for index in range(len(sections))]

    values = [0.0]
    for distance in distances:
        values.append(values[-1] + max(distance, 1e-9))
    return values


def _build_splines(sections: list[tuple[Point3D, ...]], parameters: list[float]):
    point_count = len(sections[0])
    x = [[section[index][0] for section in sections] for index in range(point_count)]
    y = [[section[index][1] for section in sections] for index in range(point_count)]
    z = [[section[index][2] for section in sections] for index in range(point_count)]
    return (
        x,
        y,
        z,
        [_spline_sigma(parameters, values) for values in x],
        [_spline_sigma(parameters, values) for values in y],
        [_spline_sigma(parameters, values) for values in z],
    )


def _spline_sigma(parameters: list[float], values: list[float]) -> list[float]:
    count = len(parameters)
    intervals = [parameters[index + 1] - parameters[index] for index in range(count - 1)]
    slopes = [(values[index + 1] - values[index]) / intervals[index] for index in range(count - 1)]
    diagonal = [0.0] * count
    right = [0.0] * count
    sigma = [0.0] * count
    if count > 2:
        diagonal[1] = 2.0 * (intervals[0] + intervals[1])
        right[1] = 6.0 * (slopes[1] - slopes[0])
        for index in range(2, count - 1):
            diagonal[index] = (
                2.0 * (intervals[index - 1] + intervals[index])
                - intervals[index - 1] ** 2 / diagonal[index - 1]
            )
            right[index] = (
                6.0 * (slopes[index] - slopes[index - 1])
                - intervals[index - 1] * right[index - 1] / diagonal[index - 1]
            )
        for index in range(count - 2, 0, -1):
            sigma[index] = (right[index] - intervals[index] * sigma[index + 1]) / diagonal[index]
    return sigma


def _spline_eval(
    parameters: list[float],
    values: list[float],
    sigma: list[float],
    position: float,
) -> float:
    low, high = 0, len(parameters) - 2
    while low < high:
        middle = (low + high) // 2
        if parameters[middle + 1] < position:
            low = middle + 1
        else:
            high = middle
    interval = parameters[low + 1] - parameters[low]
    start = (parameters[low + 1] - position) / interval
    end = (position - parameters[low]) / interval
    return (
        start * values[low]
        + end * values[low + 1]
        + ((start**3 - start) * sigma[low] + (end**3 - end) * sigma[low + 1]) * interval**2 / 6.0
    )
