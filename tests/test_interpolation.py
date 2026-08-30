from __future__ import annotations

import pytest

from gymkhana_overlay.domain.models import SyncPoint
from gymkhana_overlay.domain.validation import ProjectValidationError
from gymkhana_overlay.route.interpolation import ProgressInterpolator, format_timer


def anchors() -> list[SyncPoint]:
    return [
        SyncPoint(id="start", time_ms=1_000, s=0),
        SyncPoint(id="middle", time_ms=2_000, s=0.4),
        SyncPoint(id="goal", time_ms=4_000, s=1),
    ]


def test_anchor_exactness_and_linear_midpoint() -> None:
    interpolation = ProgressInterpolator(anchors())

    assert interpolation.progress_at(1_000) == pytest.approx(0)
    assert interpolation.progress_at(2_000) == pytest.approx(0.4)
    assert interpolation.progress_at(3_000) == pytest.approx(0.7)
    assert interpolation.progress_at(4_000) == pytest.approx(1)


def test_progress_and_timer_clamp_outside_run() -> None:
    interpolation = ProgressInterpolator(anchors())

    assert interpolation.progress_at(0) == 0
    assert interpolation.progress_at(5_000) == 1
    assert interpolation.elapsed_ms_at(0) == 0
    assert interpolation.elapsed_ms_at(2_500) == 1_500
    assert interpolation.elapsed_ms_at(9_000) == 3_000


def test_non_monotonic_sync_points_are_rejected() -> None:
    with pytest.raises(ProjectValidationError, match="backwards"):
        ProgressInterpolator(
            [
                SyncPoint(id="a", time_ms=0, s=0.5),
                SyncPoint(id="b", time_ms=1, s=0.4),
            ]
        )


def test_duplicate_timestamps_are_rejected() -> None:
    with pytest.raises(ProjectValidationError, match="later in time"):
        ProgressInterpolator(
            [
                SyncPoint(id="a", time_ms=1, s=0),
                SyncPoint(id="b", time_ms=1, s=1),
            ]
        )


@pytest.mark.parametrize(
    ("milliseconds", "expected"),
    [(0, "00:00.000"), (31_428, "00:31.428"), (61_001, "01:01.001")],
)
def test_timer_format(milliseconds: int, expected: str) -> None:
    assert format_timer(milliseconds) == expected
