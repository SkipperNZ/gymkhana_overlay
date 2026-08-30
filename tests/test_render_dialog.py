from __future__ import annotations

from pathlib import Path

from gymkhana_overlay.domain.models import Point, Project, Route, SyncPoint, Track, Video
from gymkhana_overlay.ui.render_dialog import RenderDialog


def test_render_dialog_uses_non_destructive_default_name(qtbot, tmp_path: Path) -> None:
    project = Project(
        track=Track(
            map_path="assets/map.png",
            route=Route(points=[Point(x=0, y=0), Point(x=1, y=1)]),
        ),
        video=Video(path="ride.mp4"),
        sync_points=[
            SyncPoint(id="start", time_ms=0, s=0),
            SyncPoint(id="goal", time_ms=1_000, s=1),
        ],
    )
    dialog = RenderDialog(project, tmp_path / "project.gko.json")
    qtbot.addWidget(dialog)

    assert Path(dialog.output_edit.text()).name == "ride_with_overlay.mp4"
    assert dialog.output_edit.text() != str(tmp_path / "ride.mp4")
    assert not dialog.is_rendering

    dialog.mode_combo.setCurrentIndex(1)
    assert Path(dialog.output_edit.text()).name == "ride_overlay_alpha.mov"
    assert not dialog.preset_combo.isEnabled()
