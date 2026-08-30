from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage

from gymkhana_overlay.domain.models import Point
from gymkhana_overlay.services.project_service import load_project
from gymkhana_overlay.ui.main_window import MainWindow
from gymkhana_overlay.ui.track_editor import TrackEditorWidget


def make_map(path: Path) -> Path:
    image = QImage(160, 100, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(path))
    return path


def route() -> list[Point]:
    return [
        Point(x=0.1, y=0.9),
        Point(x=0.5, y=0.25),
        Point(x=0.9, y=0.1),
    ]


def test_map_route_smooth_undo_and_redo(qtbot, tmp_path: Path) -> None:
    editor = TrackEditorWidget()
    qtbot.addWidget(editor)
    editor.load_map(make_map(tmp_path / "track.png"), reset_route=True)
    editor.set_route(route())

    editor.smooth()
    smoothed = editor.route
    assert len(smoothed) > len(route())
    editor.undo()
    assert editor.route == route()
    editor.redo()
    assert editor.route == smoothed
    editor.reset_smoothing()
    assert editor.route == route()


def test_double_click_inserts_route_control_point(qtbot, tmp_path: Path) -> None:
    editor = TrackEditorWidget()
    qtbot.addWidget(editor)
    editor.resize(800, 600)
    editor.show()
    editor.load_map(make_map(tmp_path / "track.png"), reset_route=True)
    editor.set_route(route())
    editor.canvas.set_mode("edit")
    scene_position = editor.canvas._normalized_to_scene(Point(x=0.3, y=0.7))
    viewport_position = editor.canvas.mapFromScene(scene_position)

    qtbot.mouseDClick(
        editor.canvas.viewport(), Qt.MouseButton.LeftButton, pos=viewport_position
    )

    assert len(editor.route) == 4


def test_edit_mode_caps_visible_handles_for_dense_route(qtbot, tmp_path: Path) -> None:
    editor = TrackEditorWidget()
    qtbot.addWidget(editor)
    editor.load_map(make_map(tmp_path / "track.png"), reset_route=True)
    dense = [Point(x=index / 199, y=0.5) for index in range(200)]
    editor.set_route(dense)

    editor.canvas.set_mode("edit")

    assert editor.canvas.visible_handle_count == 48
    assert len(editor.canvas._handles) == 48
    assert editor.route == dense


def test_sparse_handle_warps_intermediate_dense_points(qtbot, tmp_path: Path) -> None:
    editor = TrackEditorWidget()
    qtbot.addWidget(editor)
    editor.load_map(make_map(tmp_path / "track.png"), reset_route=True)
    dense = [Point(x=index / 199, y=0.5) for index in range(200)]
    editor.set_route(dense)
    editor.canvas.set_mode("edit")
    handle_position = len(editor.canvas._editable_indices) // 2
    route_index = editor.canvas._editable_indices[handle_position]
    left_anchor = editor.canvas._editable_indices[handle_position - 1]
    between = (left_anchor + route_index) // 2
    target = editor.canvas._normalized_to_scene(
        Point(x=dense[route_index].x, y=0.65)
    )

    editor.canvas._handle_moved(route_index, target)

    assert editor.canvas.points[route_index].y == pytest.approx(0.65)
    assert 0.5 < editor.canvas.points[between].y < 0.65
    assert editor.canvas.points[left_anchor].y == pytest.approx(0.5)


def test_second_stroke_continues_existing_route(qtbot, tmp_path: Path) -> None:
    editor = TrackEditorWidget()
    qtbot.addWidget(editor)
    editor.resize(800, 600)
    editor.show()
    editor.load_map(make_map(tmp_path / "track.png"), reset_route=True)
    initial = [Point(x=0.1, y=0.8), Point(x=0.5, y=0.5)]
    editor.set_route(initial)
    start = editor.canvas.mapFromScene(
        editor.canvas._normalized_to_scene(initial[-1])
    )
    middle = editor.canvas.mapFromScene(
        editor.canvas._normalized_to_scene(Point(x=0.7, y=0.35))
    )
    finish = editor.canvas.mapFromScene(
        editor.canvas._normalized_to_scene(Point(x=0.9, y=0.2))
    )

    qtbot.mousePress(editor.canvas.viewport(), Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(editor.canvas.viewport(), pos=middle)
    qtbot.mouseMove(editor.canvas.viewport(), pos=finish)
    qtbot.mouseRelease(editor.canvas.viewport(), Qt.MouseButton.LeftButton, pos=finish)

    assert editor.route[:2] == initial
    assert editor.route[-1].x > 0.85
    assert editor.route[-1].y < 0.25


def test_window_saves_and_reopens_portable_track_project(qtbot, tmp_path: Path) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.track_editor.load_map(make_map(tmp_path / "source.png"), reset_route=True)
    window.track_editor.set_route(route())
    project_path = tmp_path / "run" / "project.gko.json"

    assert window._save_to(project_path)
    saved = load_project(project_path)
    assert saved.track.map_path == "assets/source.png"
    assert (project_path.parent / saved.track.map_path).is_file()

    reopened = MainWindow()
    qtbot.addWidget(reopened)
    reopened.open_project(project_path)
    assert reopened.track_editor.route == route()
    assert reopened.project_path == project_path.resolve()
