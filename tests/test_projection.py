from __future__ import annotations

import pytest

from gymkhana_overlay.route.geometry import Polyline
from gymkhana_overlay.route.projection import project_onto_route, projection_candidates


def test_click_projects_to_segment() -> None:
    route = Polyline([(0, 0), (1, 0)])

    candidate = project_onto_route(route, (0.4, 0.2))

    assert candidate.point.x == pytest.approx(0.4)
    assert candidate.point.y == pytest.approx(0)
    assert candidate.s == pytest.approx(0.4)
    assert candidate.distance == pytest.approx(0.2)


def test_click_on_vertex_has_zero_distance() -> None:
    route = Polyline([(0, 0), (0.5, 0), (1, 0)])

    assert project_onto_route(route, (0.5, 0)).distance == pytest.approx(0)


def test_progress_constraint_disambiguates_self_crossing() -> None:
    route = Polyline([(0, 0), (1, 1), (0, 1), (1, 0)])
    candidates = projection_candidates(route, (0.5, 0.5))
    crossing = [candidate for candidate in candidates if candidate.distance < 1e-10]
    assert len(crossing) == 2
    assert crossing[0].s < crossing[1].s

    later = project_onto_route(route, (0.5, 0.5), prev_s=0.6)
    assert later.distance == pytest.approx(0)
    assert later.s > 0.6


def test_impossible_constraints_are_reported() -> None:
    route = Polyline([(0, 0), (1, 0)])
    with pytest.raises(ValueError, match="constraints"):
        project_onto_route(route, (0.5, 0.1), prev_s=0.8, next_s=0.2)
