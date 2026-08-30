from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from gymkhana_overlay.domain.models import Project
from gymkhana_overlay.config import locate_media_toolchain, save_media_toolchain
from gymkhana_overlay.platform.ffmpeg_locator import FFmpegToolchain, locate_ffmpeg
from gymkhana_overlay.services.render_service import (
    FAST_PREVIEW,
    HIGH_QUALITY,
    RenderCancelled,
    RenderPreset,
    render_overlay_only,
    render_video,
)


class RenderWorker(QObject):
    progressChanged = Signal(int, int)
    completed = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        project: Project,
        project_path: Path,
        output_path: Path,
        toolchain: FFmpegToolchain,
        preset: RenderPreset,
        mode: str,
    ) -> None:
        super().__init__()
        self.project = project
        self.project_path = project_path
        self.output_path = output_path
        self.toolchain = toolchain
        self.preset = preset
        self.mode = mode
        self.cancel_event = threading.Event()

    @Slot()
    def run(self) -> None:
        try:
            if self.mode == "overlay_only":
                render_overlay_only(
                    self.project,
                    self.project_path,
                    self.output_path,
                    self.toolchain,
                    progress=self.progressChanged.emit,
                    cancel_event=self.cancel_event,
                )
            else:
                render_video(
                    self.project,
                    self.project_path,
                    self.output_path,
                    self.toolchain,
                    preset=self.preset,
                    progress=self.progressChanged.emit,
                    cancel_event=self.cancel_event,
                )
        except RenderCancelled:
            self.cancelled.emit()
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.completed.emit(str(self.output_path))

    def cancel(self) -> None:
        self.cancel_event.set()


class RenderDialog(QDialog):
    def __init__(
        self,
        project: Project,
        project_path: Path,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Экспорт видео")
        self.setModal(True)
        self.resize(620, 240)
        self.project = project.model_copy(deep=True)
        self.project_path = Path(project_path)
        self._thread: QThread | None = None
        self._worker: RenderWorker | None = None

        self._video_name = Path(project.video.path).stem if project.video is not None else "video"
        default_output = self.project_path.parent / f"{self._video_name}_with_overlay.mp4"
        self.output_edit = QLineEdit(str(default_output))
        browse = QPushButton("Обзор…")
        browse.clicked.connect(self.choose_output)
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(browse)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Готовое видео с HUD · H.264 MP4", "baked")
        self.mode_combo.addItem(
            "Только HUD без полного кадра · ProRes 4444 MOV", "overlay_only"
        )
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("High quality · CRF 18", HIGH_QUALITY)
        self.preset_combo.addItem("Fast preview · CRF 24", FAST_PREVIEW)
        form = QFormLayout()
        form.addRow("Режим:", self.mode_combo)
        form.addRow("Файл:", output_row)
        form.addRow("Preset:", self.preset_combo)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status = QLabel("Готово к экспорту")
        self.render_button = QPushButton("Render")
        self.render_button.clicked.connect(self.start_render)
        self.cancel_button = QPushButton("Закрыть")
        self.cancel_button.clicked.connect(self.cancel_or_close)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.render_button)
        buttons.addWidget(self.cancel_button)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addLayout(buttons)

    @property
    def is_rendering(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def choose_output(self) -> None:
        overlay_only = self.mode_combo.currentData() == "overlay_only"
        file_filter = (
            "ProRes 4444 with alpha (*.mov)" if overlay_only else "MP4 video (*.mp4)"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self, "Экспортировать видео", self.output_edit.text(), file_filter
        )
        if filename:
            path = Path(filename)
            expected_suffix = ".mov" if overlay_only else ".mp4"
            if path.suffix.lower() != expected_suffix:
                path = path.with_suffix(expected_suffix)
            self.output_edit.setText(str(path))

    def _mode_changed(self, _index: int) -> None:
        overlay_only = self.mode_combo.currentData() == "overlay_only"
        filename = (
            f"{self._video_name}_overlay_alpha.mov"
            if overlay_only
            else f"{self._video_name}_with_overlay.mp4"
        )
        self.output_edit.setText(str(self.project_path.parent / filename))
        self.preset_combo.setEnabled(not overlay_only and not self.is_rendering)

    def start_render(self) -> None:
        if self.is_rendering:
            return
        output_text = self.output_edit.text().strip()
        if not output_text:
            QMessageBox.warning(self, "Нет output", "Выберите путь для экспортируемого файла.")
            return
        toolchain = locate_media_toolchain()
        if toolchain is None:
            answer = QMessageBox.question(
                self,
                "FFmpeg не найден",
                "FFmpeg не найден в PATH. Выбрать executable вручную?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            toolchain = self._choose_toolchain()
            if toolchain is None:
                return
        mode = self.mode_combo.currentData()
        expected_suffix = ".mov" if mode == "overlay_only" else ".mp4"
        output = Path(output_text)
        if output.suffix.lower() != expected_suffix:
            output = output.with_suffix(expected_suffix)
            self.output_edit.setText(str(output))
        if output.exists():
            answer = QMessageBox.question(
                self,
                "Файл уже существует",
                f"Перезаписать файл?\n{output}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        preset = self.preset_combo.currentData()
        self._thread = QThread(self)
        self._worker = RenderWorker(
            self.project,
            self.project_path,
            output,
            toolchain,
            preset,
            mode,
        )
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progressChanged.connect(self._progress_changed)
        self._worker.completed.connect(self._completed)
        self._worker.failed.connect(self._failed)
        self._worker.cancelled.connect(self._cancelled)
        for signal in (
            self._worker.completed,
            self._worker.failed,
            self._worker.cancelled,
        ):
            signal.connect(self._thread.quit)
        self._thread.finished.connect(self._thread_finished)
        self.render_button.setEnabled(False)
        self.output_edit.setEnabled(False)
        self.preset_combo.setEnabled(False)
        self.mode_combo.setEnabled(False)
        self.cancel_button.setText("Отменить")
        self.status.setText("Rendering…")
        self.progress.setValue(0)
        self._thread.start()

    def _choose_toolchain(self) -> FFmpegToolchain | None:
        ffmpeg_name, _ = QFileDialog.getOpenFileName(
            self, "Выберите ffmpeg executable", "", "Executable (*)"
        )
        if not ffmpeg_name:
            return None
        toolchain = locate_ffmpeg(configured_ffmpeg=Path(ffmpeg_name))
        if toolchain is None:
            ffprobe_name, _ = QFileDialog.getOpenFileName(
                self, "Выберите ffprobe executable", str(Path(ffmpeg_name).parent), "Executable (*)"
            )
            if not ffprobe_name:
                return None
            toolchain = locate_ffmpeg(
                configured_ffmpeg=Path(ffmpeg_name),
                configured_ffprobe=Path(ffprobe_name),
            )
        if toolchain is None:
            QMessageBox.critical(
                self,
                "Некорректные файлы",
                "Не удалось найти одновременно ffmpeg и ffprobe.",
            )
            return None
        save_media_toolchain(toolchain)
        return toolchain

    @Slot(int, int)
    def _progress_changed(self, current: int, total: int) -> None:
        percent = round(current * 100 / total) if total else 0
        self.progress.setValue(percent)
        self.status.setText(f"Rendering… {current} / {total} frames")

    @Slot(str)
    def _completed(self, output: str) -> None:
        self.progress.setValue(100)
        self.status.setText(f"Готово: {output}")
        self.cancel_button.setText("Закрыть")
        QMessageBox.information(self, "Экспорт завершён", f"Видео сохранено:\n{output}")

    @Slot(str)
    def _failed(self, message: str) -> None:
        self.status.setText("Ошибка экспорта")
        self.cancel_button.setText("Закрыть")
        QMessageBox.critical(self, "Render error", message)

    @Slot()
    def _cancelled(self) -> None:
        self.status.setText("Экспорт отменён")
        self.cancel_button.setText("Закрыть")

    @Slot()
    def _thread_finished(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
        if self._thread is not None:
            self._thread.deleteLater()
        self._worker = None
        self._thread = None
        self.output_edit.setEnabled(True)
        self.preset_combo.setEnabled(True)
        self.mode_combo.setEnabled(True)
        self.preset_combo.setEnabled(self.mode_combo.currentData() != "overlay_only")
        self.render_button.setEnabled(True)

    def cancel_or_close(self) -> None:
        if self.is_rendering and self._worker is not None:
            self.cancel_button.setEnabled(False)
            self.status.setText("Отмена…")
            self._worker.cancel()
        else:
            self.accept()

    def reject(self) -> None:
        if self.is_rendering:
            self.cancel_or_close()
            return
        super().reject()
