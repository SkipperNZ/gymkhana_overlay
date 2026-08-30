from __future__ import annotations

import pytest

from gymkhana_overlay.domain.models import Point
from gymkhana_overlay.domain.validation import ProjectValidationError
from gymkhana_overlay.ui.sync_editor import SyncEditorWidget, format_video_time


def test_format_video_time() -> None:
    assert format_video_time(61_234) == "01:01.234"


def test_sync_points_are_projected_inserted_and_shown(qtbot) -> None:
    editor = SyncEditorWidget()
    qtbot.addWidget(editor)
    editor.set_route([Point(x=0, y=0), Point(x=1, y=0)])

    first = editor.add_sync_point(1_000, Point(x=0.2, y=0.1))
    second = editor.add_sync_point(2_000, Point(x=0.8, y=0.1))

    assert first.s == pytest.approx(0.2)
    assert second.s == pytest.approx(0.8)
    assert editor.table.rowCount() == 2
    assert editor.table.item(1, 3).text() == "80.0%"


def test_duplicate_sync_timestamp_is_rejected(qtbot) -> None:
    editor = SyncEditorWidget()
    qtbot.addWidget(editor)
    editor.set_route([Point(x=0, y=0), Point(x=1, y=0)])
    editor.add_sync_point(1_000, Point(x=0.2, y=0))

    with pytest.raises(ProjectValidationError, match="таймкоде"):
        editor.add_sync_point(1_000, Point(x=0.3, y=0))


def test_temporal_constraint_prevents_backward_progress(qtbot) -> None:
    editor = SyncEditorWidget()
    qtbot.addWidget(editor)
    editor.set_route([Point(x=0, y=0), Point(x=1, y=0)])
    editor.add_sync_point(1_000, Point(x=0.8, y=0))

    with pytest.raises(ValueError, match="constraints"):
        editor.add_sync_point(2_000, Point(x=0.2, y=0))
