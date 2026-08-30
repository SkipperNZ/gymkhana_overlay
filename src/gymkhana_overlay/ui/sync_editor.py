from __future__ import annotations

from bisect import bisect_left
from pathlib import Path
from uuid import uuid4

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QEvent, Qt, QUrl, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gymkhana_overlay.domain.models import OverlaySettings, Point, SyncPoint
from gymkhana_overlay.domain.validation import ProjectValidationError, validate_sync_points
from gymkhana_overlay.config import locate_media_toolchain
from gymkhana_overlay.media.ffprobe import FFprobeError, probe_video
from gymkhana_overlay.route.geometry import Polyline
from gymkhana_overlay.route.interpolation import ProgressInterpolator
from gymkhana_overlay.route.projection import project_onto_route
from gymkhana_overlay.render.hud_renderer import HudRenderer
from gymkhana_overlay.ui.track_editor import TrackCanvas


def format_video_time(time_ms: int) -> str:
    minutes, remainder = divmod(max(0, time_ms), 60_000)
    seconds, milliseconds = divmod(remainder, 1_000)
    return f"{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


class SyncEditorWidget(QWidget):
    syncPointsChanged = Signal(object)
    videoPathChanged = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._route: list[Point] = []
        self._sync_points: list[SyncPoint] = []
        self._video_path: Path | None = None
        self._frame_duration_ms = 1000 / 60
        self._waiting_for_map = False
        self._map_path: Path | None = None
        self._hud_renderer: HudRenderer | None = None
        self._overlay_settings = OverlaySettings()

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.video_widget = QVideoWidget()
        self.video_widget.installEventFilter(self)
        self.hud_preview = QLabel(self.video_widget)
        self.hud_preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hud_preview.hide()
        self.player.setVideoOutput(self.video_widget)
        self.map_canvas = TrackCanvas()
        self.map_canvas.set_mode("sync")
        self.map_canvas.mapClicked.connect(self._map_clicked)

        media_splitter = QSplitter(Qt.Orientation.Horizontal)
        media_splitter.addWidget(self.video_widget)
        media_splitter.addWidget(self.map_canvas)
        media_splitter.setSizes([700, 500])

        open_video = QPushButton("Открыть видео…")
        open_video.clicked.connect(self.choose_video)
        self.play_button = QPushButton("▶")
        self.play_button.clicked.connect(self.toggle_playback)
        previous_frame = QPushButton("◀ кадр")
        previous_frame.clicked.connect(lambda: self.step_frames(-1))
        next_frame = QPushButton("кадр ▶")
        next_frame.clicked.connect(lambda: self.step_frames(1))
        back_second = QPushButton("−1 c")
        back_second.clicked.connect(lambda: self.seek_relative(-1000))
        forward_second = QPushButton("+1 c")
        forward_second.clicked.connect(lambda: self.seek_relative(1000))
        controls = QHBoxLayout()
        for widget in (
            open_video,
            self.play_button,
            previous_frame,
            next_frame,
            back_second,
            forward_second,
        ):
            controls.addWidget(widget)
        for label, rate in (("0.25×", 0.25), ("0.5×", 0.5), ("1×", 1.0)):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, value=rate: self.player.setPlaybackRate(value))
            controls.addWidget(button)
        controls.addStretch()
        self.time_label = QLabel("00:00.000 / 00:00.000")
        controls.addWidget(self.time_label)

        self.timeline = QSlider(Qt.Orientation.Horizontal)
        self.timeline.setRange(0, 0)
        self.timeline.sliderMoved.connect(self.player.setPosition)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.playbackStateChanged.connect(self._playback_state_changed)

        sync_controls = QHBoxLayout()
        self.add_button = QPushButton("Добавить точку по карте (A)")
        self.add_button.setCheckable(True)
        self.add_button.clicked.connect(self.arm_map_sync)
        delete_button = QPushButton("Удалить выбранную")
        delete_button.clicked.connect(self.delete_selected)
        sync_controls.addWidget(self.add_button)
        sync_controls.addWidget(delete_button)
        sync_controls.addStretch()
        self.hint = QLabel("Поставьте видео на кадр и нажмите A")
        sync_controls.addWidget(self.hint)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["#", "Метка", "Видео", "Прогресс", "ID"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self._seek_to_row)

        layout = QVBoxLayout(self)
        layout.addWidget(media_splitter, 1)
        layout.addLayout(controls)
        layout.addWidget(self.timeline)
        layout.addLayout(sync_controls)
        layout.addWidget(self.table)

        QShortcut(QKeySequence(Qt.Key.Key_Space), self, activated=self.toggle_playback)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=lambda: self.step_frames(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=lambda: self.step_frames(1))
        QShortcut(QKeySequence("Shift+Left"), self, activated=lambda: self.step_frames(-10))
        QShortcut(QKeySequence("Shift+Right"), self, activated=lambda: self.step_frames(10))
        QShortcut(QKeySequence("A"), self, activated=self.arm_map_sync)
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self, activated=self.delete_selected)

    @property
    def video_path(self) -> Path | None:
        return self._video_path

    @property
    def sync_points(self) -> list[SyncPoint]:
        return list(self._sync_points)

    def choose_video(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Открыть видео", "", "Видео (*.mp4 *.mov *.m4v);;Все файлы (*)"
        )
        if filename:
            self.set_video(Path(filename))

    def set_video(self, path: Path) -> None:
        self._video_path = Path(path).resolve()
        toolchain = locate_media_toolchain()
        if toolchain is not None:
            try:
                info = probe_video(toolchain.ffprobe, self._video_path)
            except FFprobeError:
                pass
            else:
                self._frame_duration_ms = 1000 / float(info.fps)
                if info.looks_vfr:
                    self.hint.setText(
                        f"VFR warning · frame step использует avg FPS {float(info.fps):.3f}"
                    )
        self.player.setSource(QUrl.fromLocalFile(str(self._video_path)))
        self.videoPathChanged.emit(self._video_path)

    def set_map(self, path: Path) -> None:
        self._map_path = Path(path)
        self.map_canvas.load_map(path)
        self._rebuild_hud_renderer()

    def set_route(self, points: list[Point]) -> None:
        self._route = list(points)
        self.map_canvas.set_route(self._route)
        self._rebuild_hud_renderer()

    def set_sync_points(self, points: list[SyncPoint]) -> None:
        validate_sync_points(points)
        self._sync_points = sorted(points, key=lambda point: point.time_ms)
        self._refresh_table()
        self._update_hud(self.player.position())

    def set_overlay_settings(self, settings: OverlaySettings) -> None:
        self._overlay_settings = settings.model_copy(deep=True)
        self._rebuild_hud_renderer()

    def toggle_playback(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def step_frames(self, frames: int) -> None:
        self.player.pause()
        self.player.setPosition(
            max(0, min(self.player.duration(), round(self.player.position() + frames * self._frame_duration_ms)))
        )

    def seek_relative(self, milliseconds: int) -> None:
        self.player.setPosition(
            max(0, min(self.player.duration(), self.player.position() + milliseconds))
        )

    def arm_map_sync(self) -> None:
        if len(self._route) < 2:
            QMessageBox.warning(self, "Нет маршрута", "Сначала нарисуйте маршрут на вкладке «Трасса».")
            return
        self._waiting_for_map = True
        self.add_button.setChecked(True)
        self.hint.setText("Кликните по текущей позиции на маршруте")

    def _map_clicked(self, click: Point) -> None:
        if not self._waiting_for_map:
            return
        try:
            point = self.add_sync_point(self.player.position(), click)
        except (ValueError, ProjectValidationError) as error:
            QMessageBox.warning(self, "Нельзя добавить точку", str(error))
            return
        self._waiting_for_map = False
        self.add_button.setChecked(False)
        self.hint.setText(f"Добавлено: {point.s * 100:.1f}%")

    def add_sync_point(self, time_ms: int, click: Point) -> SyncPoint:
        """Project a map click and insert a validated sync point by timestamp."""
        times = [point.time_ms for point in self._sync_points]
        insertion_index = bisect_left(times, time_ms)
        if insertion_index < len(times) and times[insertion_index] == time_ms:
            raise ProjectValidationError("На этом таймкоде уже есть sync point.")
        prev_s = self._sync_points[insertion_index - 1].s if insertion_index > 0 else None
        next_s = self._sync_points[insertion_index].s if insertion_index < len(self._sync_points) else None
        candidate = project_onto_route(
            Polyline(self._route), click, prev_s=prev_s, next_s=next_s
        )
        point = SyncPoint(
            id=f"sync_{uuid4().hex[:10]}",
            time_ms=time_ms,
            s=candidate.s,
        )
        updated = list(self._sync_points)
        updated.insert(insertion_index, point)
        validate_sync_points(updated)
        self._sync_points = updated
        self._refresh_table()
        self.syncPointsChanged.emit(self.sync_points)
        self._update_hud(time_ms)
        return point

    def delete_selected(self) -> None:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()}, reverse=True)
        if not rows:
            return
        for row in rows:
            del self._sync_points[row]
        self._refresh_table()
        self.syncPointsChanged.emit(self.sync_points)
        self._update_hud(self.player.position())

    def _refresh_table(self) -> None:
        self.table.setRowCount(len(self._sync_points))
        for row, point in enumerate(self._sync_points):
            values = (
                str(row + 1),
                point.label or "—",
                format_video_time(point.time_ms),
                f"{point.s * 100:.1f}%",
                point.id,
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))

    def _seek_to_row(self, row: int, _column: int) -> None:
        if 0 <= row < len(self._sync_points):
            self.player.setPosition(self._sync_points[row].time_ms)

    def _position_changed(self, position: int) -> None:
        if not self.timeline.isSliderDown():
            self.timeline.setValue(position)
        self.time_label.setText(
            f"{format_video_time(position)} / {format_video_time(self.player.duration())}"
        )
        self._update_hud(position)

    def _duration_changed(self, duration: int) -> None:
        self.timeline.setRange(0, max(0, duration))
        self._position_changed(self.player.position())

    def _playback_state_changed(self, state) -> None:
        self.play_button.setText(
            "Ⅱ" if state == QMediaPlayer.PlaybackState.PlayingState else "▶"
        )

    def _rebuild_hud_renderer(self) -> None:
        self._hud_renderer = None
        if self._map_path is not None and len(self._route) >= 2:
            try:
                self._hud_renderer = HudRenderer.from_map_path(
                    self._map_path, Polyline(self._route), self._overlay_settings
                )
            except (OSError, ValueError):
                pass
        self._update_hud(self.player.position())

    def _update_hud(self, position: int) -> None:
        if self._hud_renderer is None or len(self._sync_points) < 2:
            self.hud_preview.hide()
            return
        try:
            interpolation = ProgressInterpolator(self._sync_points)
            panel_width = min(420, max(180, self.video_widget.width() // 2))
            frame = self._hud_renderer.render(
                panel_width,
                interpolation.progress_at(position),
                interpolation.elapsed_ms_at(position),
            )
            pixmap = QPixmap.fromImage(ImageQt(frame))
        except (ValueError, OSError):
            self.hud_preview.hide()
            return
        self.hud_preview.setPixmap(pixmap)
        self.hud_preview.resize(pixmap.size())
        self._position_hud()
        self.hud_preview.show()
        self.hud_preview.raise_()

    def _position_hud(self) -> None:
        margin = 16
        self.hud_preview.move(
            max(margin, self.video_widget.width() - self.hud_preview.width() - margin),
            margin,
        )

    def eventFilter(self, watched, event):  # noqa: N802 - Qt override
        if watched is self.video_widget and event.type() == QEvent.Type.Resize:
            self._position_hud()
        return super().eventFilter(watched, event)
