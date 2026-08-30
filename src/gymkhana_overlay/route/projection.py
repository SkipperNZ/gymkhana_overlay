from __future__ import annotations

from dataclasses import dataclass
from math import hypot

from gymkhana_overlay.domain.models import Point
from gymkhana_overlay.route.geometry import Polyline

_EPSILON = 1e-12


@dataclass(frozen=True, slots=True)
class ProjectionCandidate:
    distance: float
    s: float
    point: Point
    segment_index: int


def projection_candidates(
    route: Polyline,
    click: Point | tuple[float, float],
    *,
    prev_s: float | None = None,
    next_s: float | None = None,
    progress_tolerance: float = 1e-9,
) -> list[ProjectionCandidate]:
    click_point = click if isinstance(click, Point) else Point(x=click[0], y=click[1])
    candidates: list[ProjectionCandidate] = []

    for index, (first, second) in enumerate(zip(route.points, route.points[1:])):
        dx = second.x - first.x
        dy = second.y - first.y
        squared_length = dx * dx + dy * dy
        if squared_length <= _EPSILON:
            continue
        fraction = (
            (click_point.x - first.x) * dx + (click_point.y - first.y) * dy
        ) / squared_length
        fraction = min(1.0, max(0.0, fraction))
        projected = Point(x=first.x + fraction * dx, y=first.y + fraction * dy)
        length = route.cumulative_lengths[index] + fraction * squared_length**0.5
        s = length / route.total_length
        if prev_s is not None and s < prev_s - progress_tolerance:
            continue
        if next_s is not None and s > next_s + progress_tolerance:
            continue
        candidates.append(
            ProjectionCandidate(
                distance=hypot(click_point.x - projected.x, click_point.y - projected.y),
                s=s,
                point=projected,
                segment_index=index,
            )
        )

    return sorted(candidates, key=lambda candidate: (candidate.distance, candidate.s))


def project_onto_route(
    route: Polyline,
    click: Point | tuple[float, float],
    *,
    prev_s: float | None = None,
    next_s: float | None = None,
) -> ProjectionCandidate:
    candidates = projection_candidates(
        route, click, prev_s=prev_s, next_s=next_s
    )
    if not candidates:
        raise ValueError("No route segment satisfies the progress constraints.")
    return candidates[0]
