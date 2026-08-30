from __future__ import annotations

from collections.abc import Iterable

from gymkhana_overlay.domain.models import Project, SyncPoint
from gymkhana_overlay.route.geometry import Polyline


class ProjectValidationError(ValueError):
    pass


def validate_sync_points(sync_points: Iterable[SyncPoint]) -> tuple[SyncPoint, ...]:
    points = tuple(sync_points)
    for index, (previous, current) in enumerate(zip(points, points[1:]), start=2):
        if current.time_ms <= previous.time_ms:
            raise ProjectValidationError(
                f"Sync point #{index} must be later in time than sync point #{index - 1}."
            )
        if current.s < previous.s:
            raise ProjectValidationError(
                f"Sync point #{index} must not move backwards along the route."
            )
    return points


def validate_project_for_render(project: Project) -> None:
    if len(project.track.route.points) < 2:
        raise ProjectValidationError("Route must contain at least two points.")
    try:
        Polyline(project.track.route.points)
    except ValueError as error:
        raise ProjectValidationError(str(error)) from error
    points = validate_sync_points(project.sync_points)
    if len(points) < 2:
        raise ProjectValidationError("At least two sync points are required.")
