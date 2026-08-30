from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from math import hypot

from gymkhana_overlay.domain.models import Point

_EPSILON = 1e-12


def _as_point(value: Point | tuple[float, float]) -> Point:
    if isinstance(value, Point):
        return value
    return Point(x=value[0], y=value[1])


def distance(a: Point, b: Point) -> float:
    return hypot(b.x - a.x, b.y - a.y)


@dataclass(frozen=True, slots=True)
class Polyline:
    points: tuple[Point, ...]
    cumulative_lengths: tuple[float, ...]
    total_length: float

    def __init__(self, points: Iterable[Point | tuple[float, float]]) -> None:
        normalized = tuple(_as_point(point) for point in points)
        if len(normalized) < 2:
            raise ValueError("Route must contain at least two points.")

        cumulative = [0.0]
        for first, second in zip(normalized, normalized[1:]):
            cumulative.append(cumulative[-1] + distance(first, second))
        if cumulative[-1] <= _EPSILON:
            raise ValueError("Route length must be greater than zero.")

        object.__setattr__(self, "points", normalized)
        object.__setattr__(self, "cumulative_lengths", tuple(cumulative))
        object.__setattr__(self, "total_length", cumulative[-1])

    @property
    def normalized_progress(self) -> tuple[float, ...]:
        return tuple(length / self.total_length for length in self.cumulative_lengths)

    def position_at_s(self, s: float) -> Point:
        clamped = min(1.0, max(0.0, s))
        if clamped <= 0.0:
            return self.points[0]
        if clamped >= 1.0:
            return self.points[-1]

        target_length = clamped * self.total_length
        right = bisect_right(self.cumulative_lengths, target_length)
        segment_index = min(right - 1, len(self.points) - 2)

        while (
            segment_index < len(self.points) - 2
            and self.cumulative_lengths[segment_index + 1]
            - self.cumulative_lengths[segment_index]
            <= _EPSILON
        ):
            segment_index += 1

        start_length = self.cumulative_lengths[segment_index]
        segment_length = (
            self.cumulative_lengths[segment_index + 1] - start_length
        )
        if segment_length <= _EPSILON:
            return self.points[segment_index + 1]
        fraction = (target_length - start_length) / segment_length
        first = self.points[segment_index]
        second = self.points[segment_index + 1]
        return Point(
            x=first.x + fraction * (second.x - first.x),
            y=first.y + fraction * (second.y - first.y),
        )

    def resample(self, point_count: int) -> "Polyline":
        if point_count < 2:
            raise ValueError("Resampled route must contain at least two points.")
        return Polyline(
            self.position_at_s(index / (point_count - 1))
            for index in range(point_count)
        )
