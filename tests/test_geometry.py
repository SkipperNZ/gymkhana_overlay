from __future__ import annotations

import pytest

from gymkhana_overlay.domain.models import Point
from gymkhana_overlay.route.geometry import Polyline
from gymkhana_overlay.route.resample import chaikin, resample_by_spacing, simplify_rdp


def test_cumulative_lengths_and_normalization() -> None:
    route = Polyline([(0.0, 0.0), (0.3, 0.0), (0.3, 0.4)])

    assert route.cumulative_lengths == pytest.approx((0.0, 0.3, 0.7))
    assert route.normalized_progress == pytest.approx((0.0, 3 / 7, 1.0))


def test_position_at_endpoints_and_midpoint() -> None:
    route = Polyline([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)])

    assert route.position_at_s(0) == Point(x=0, y=0)
    assert route.position_at_s(0.25) == Point(x=0.5, y=0)
    assert route.position_at_s(0.75) == Point(x=1, y=0.5)
    assert route.position_at_s(1) == Point(x=1, y=1)


def test_position_ignores_zero_length_segments() -> None:
    route = Polyline([(0.0, 0.0), (0.0, 0.0), (1.0, 0.0)])

    assert route.position_at_s(0.5) == Point(x=0.5, y=0)


def test_zero_length_route_is_rejected() -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        Polyline([(0.2, 0.2), (0.2, 0.2)])


def test_self_intersection_preserves_route_order() -> None:
    route = Polyline([(0, 0), (1, 1), (0, 1), (1, 0)])

    assert route.position_at_s(0.1) != route.position_at_s(0.9)
    assert route.position_at_s(0).model_dump() == {"x": 0.0, "y": 0.0}
    assert route.position_at_s(1).model_dump() == {"x": 1.0, "y": 0.0}


def test_resampling_is_uniform_by_arc_length() -> None:
    points = resample_by_spacing(
        [Point(x=0, y=0), Point(x=1, y=0)], spacing=0.25
    )

    assert [point.x for point in points] == pytest.approx([0, 0.25, 0.5, 0.75, 1])


def test_rdp_and_chaikin_keep_endpoints() -> None:
    points = [Point(x=0, y=0), Point(x=0.5, y=0.01), Point(x=1, y=0)]

    assert simplify_rdp(points, tolerance=0.02) == [points[0], points[-1]]
    smoothed = chaikin(points, iterations=1)
    assert smoothed[0] == points[0]
    assert smoothed[-1] == points[-1]
