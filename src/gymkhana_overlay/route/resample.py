from __future__ import annotations

from collections.abc import Iterable

from gymkhana_overlay.domain.models import Point
from gymkhana_overlay.route.geometry import Polyline, distance


def remove_near_duplicates(
    points: Iterable[Point], minimum_distance: float = 1e-4
) -> list[Point]:
    result: list[Point] = []
    for point in points:
        if not result or distance(result[-1], point) >= minimum_distance:
            result.append(point)
    if result and len(result) == 1:
        return result
    return result


def simplify_rdp(points: Iterable[Point], tolerance: float) -> list[Point]:
    """Simplify an ordered polyline without changing its endpoints."""
    source = list(points)
    if tolerance < 0:
        raise ValueError("Tolerance cannot be negative.")
    if len(source) <= 2:
        return source

    first = source[0]
    last = source[-1]
    dx = last.x - first.x
    dy = last.y - first.y
    squared_length = dx * dx + dy * dy

    maximum_distance = -1.0
    split_index = 0
    for index, point in enumerate(source[1:-1], start=1):
        if squared_length == 0:
            candidate_distance = distance(first, point)
        else:
            fraction = ((point.x - first.x) * dx + (point.y - first.y) * dy) / squared_length
            fraction = min(1.0, max(0.0, fraction))
            projected = Point(x=first.x + fraction * dx, y=first.y + fraction * dy)
            candidate_distance = distance(point, projected)
        if candidate_distance > maximum_distance:
            maximum_distance = candidate_distance
            split_index = index

    if maximum_distance > tolerance:
        left = simplify_rdp(source[: split_index + 1], tolerance)
        right = simplify_rdp(source[split_index:], tolerance)
        return left[:-1] + right
    return [first, last]


def chaikin(points: Iterable[Point], iterations: int = 1, ratio: float = 0.25) -> list[Point]:
    current = list(points)
    if not 0.0 < ratio < 0.5:
        raise ValueError("Chaikin ratio must be between 0 and 0.5.")
    if iterations < 0:
        raise ValueError("Iterations cannot be negative.")
    for _ in range(iterations):
        if len(current) < 2:
            break
        smoothed = [current[0]]
        for first, second in zip(current, current[1:]):
            smoothed.extend(
                [
                    Point(
                        x=(1 - ratio) * first.x + ratio * second.x,
                        y=(1 - ratio) * first.y + ratio * second.y,
                    ),
                    Point(
                        x=ratio * first.x + (1 - ratio) * second.x,
                        y=ratio * first.y + (1 - ratio) * second.y,
                    ),
                ]
            )
        smoothed.append(current[-1])
        current = smoothed
    return current


def resample_by_spacing(points: Iterable[Point], spacing: float) -> list[Point]:
    if spacing <= 0:
        raise ValueError("Spacing must be greater than zero.")
    route = Polyline(points)
    segment_count = max(1, round(route.total_length / spacing))
    return list(route.resample(segment_count + 1).points)
