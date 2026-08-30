from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox, QTabWidget

from gymkhana_overlay.domain.models import OverlaySettings, Project, Route, Track, Video
from gymkhana_overlay.services.project_service import (
    copy_asset_into_project,
    load_project,
    resolve_project_asset,
    save_project,
)
from gymkhana_overlay.services.autosave_service import autosave_project
from gymkhana_overlay.ui.track_editor import TrackEditorWidget
from gymkhana_overlay.ui.sync_editor import SyncEditorWidget
from gymkhana_overlay.ui.render_dialog import RenderDialog
from gymkhana_overlay.ui.settings_panel import SettingsPanel


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Gymkhana Overlay")
        self.resize(1200, 800)
        self.track_editor = TrackEditorWidget()
        self.sync_editor = SyncEditorWidget()
        self.settings_panel = SettingsPanel()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.track_editor, "1. Трасса")
        self.tabs.addTab(self.sync_editor, "2. Синхронизация")
        self.tabs.addTab(self.settings_panel, "3. HUD")
        self.setCentralWidget(self.tabs)
        self._project_path: Path | None = None
        self._project: Project | None = None
        self._dirty = False
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(1500)
        self._autosave_timer.timeout.connect(self._autosave)
        self.track_editor.projectChanged.connect(self._track_changed)
        self.track_editor.mapPathChanged.connect(self._map_changed)
        self.sync_editor.syncPointsChanged.connect(self._sync_changed)
        self.sync_editor.videoPathChanged.connect(self._mark_dirty)
        self.settings_panel.settingsChanged.connect(self._settings_changed)
        self._create_actions()
        self._create_menus()
        self.statusBar().showMessage("Готово")

    @property
    def project_path(self) -> Path | None:
        return self._project_path

    def _create_actions(self) -> None:
        self.open_action = QAction("Открыть проект…", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.open_project_dialog)
        self.save_action = QAction("Сохранить", self)
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(self.save_project)
        self.save_as_action = QAction("Сохранить как…", self)
        self.save_as_action.setShortcut(QKeySequence.StandardKey.SaveAs)
        self.save_as_action.triggered.connect(self.save_project_as)
        self.undo_action = QAction("Отменить", self)
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.triggered.connect(self.track_editor.undo)
        self.redo_action = QAction("Повторить", self)
        self.redo_action.setShortcut(QKeySequence.StandardKey.Redo)
        self.redo_action.triggered.connect(self.track_editor.redo)
        self.render_action = QAction("Экспорт видео…", self)
        self.render_action.triggered.connect(self.open_render_dialog)

    def _create_menus(self) -> None:
        file_menu = self.menuBar().addMenu("Файл")
        file_menu.addAction(self.open_action)
        file_menu.addSeparator()
        file_menu.addAction(self.save_action)
        file_menu.addAction(self.save_as_action)
        file_menu.addSeparator()
        file_menu.addAction(self.render_action)
        edit_menu = self.menuBar().addMenu("Правка")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)

    def _mark_dirty(self) -> None:
        self._dirty = True
        self.setWindowModified(True)
        if self._project_path is not None:
            self._autosave_timer.start()

    def _track_changed(self) -> None:
        self.sync_editor.set_route(self.track_editor.route)
        self._mark_dirty()

    def _map_changed(self, path: Path) -> None:
        try:
            self.sync_editor.set_map(path)
        except ValueError:
            return

    def _sync_changed(self, _points: object) -> None:
        self._mark_dirty()

    def _settings_changed(self, settings: OverlaySettings) -> None:
        self.sync_editor.set_overlay_settings(settings)
        self._mark_dirty()

    def open_project_dialog(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Открыть проект", "", "Gymkhana Overlay (*.gko.json);;JSON (*.json)"
        )
        if filename:
            self.open_project(Path(filename))

    def open_project(self, path: Path) -> None:
        try:
            project = load_project(path)
            map_path = resolve_project_asset(path, project.track.map_path)
            self.track_editor.load_map(map_path)
            self.track_editor.set_route(project.track.route.points)
            self.sync_editor.set_route(project.track.route.points)
            self.sync_editor.set_sync_points(project.sync_points)
            self.settings_panel.set_settings(project.overlay)
            self.sync_editor.set_overlay_settings(project.overlay)
            if project.video is not None:
                self.sync_editor.set_video(resolve_project_asset(path, project.video.path))
        except Exception as error:
            QMessageBox.critical(self, "Не удалось открыть проект", str(error))
            return
        self._project = project
        self._project_path = Path(path).resolve()
        self._dirty = False
        self.setWindowModified(False)
        self._update_title()
        self.statusBar().showMessage(f"Открыт проект: {self._project_path.name}", 5000)

    def save_project(self) -> bool:
        if self._project_path is None:
            return self.save_project_as()
        return self._save_to(self._project_path)

    def save_project_as(self) -> bool:
        filename, _ = QFileDialog.getSaveFileName(
            self, "Сохранить проект", "project.gko.json", "Gymkhana Overlay (*.gko.json)"
        )
        if not filename:
            return False
        path = Path(filename)
        if not path.name.endswith(".gko.json"):
            path = path.with_name(f"{path.name}.gko.json")
        return self._save_to(path)

    def _save_to(self, path: Path) -> bool:
        map_source = self.track_editor.map_path
        if map_source is None:
            QMessageBox.warning(self, "Нет карты", "Сначала откройте схему трассы.")
            return False
        try:
            map_path = copy_asset_into_project(map_source, path)
            if self._project is None:
                project = Project(
                    track=Track(
                        map_path=map_path,
                        route=Route(points=self.track_editor.route),
                    ),
                    sync_points=self.sync_editor.sync_points,
                    overlay=self.settings_panel.settings,
                )
            else:
                project = self._project.model_copy(deep=True)
                project.track.map_path = map_path
                project.track.route = Route(points=self.track_editor.route)
                project.sync_points = self.sync_editor.sync_points
                project.overlay = self.settings_panel.settings
            if self.sync_editor.video_path is not None:
                project.video = Video(
                    path=copy_asset_into_project(
                        self.sync_editor.video_path, path, subdirectory=""
                    )
                )
            save_project(project, path)
        except Exception as error:
            QMessageBox.critical(self, "Не удалось сохранить проект", str(error))
            return False
        self._project = project
        self._project_path = Path(path).resolve()
        self._dirty = False
        self.setWindowModified(False)
        self._update_title()
        self.statusBar().showMessage(f"Проект сохранён: {self._project_path.name}", 5000)
        return True

    def _autosave(self) -> None:
        if not self._dirty or self._project is None or self._project_path is None:
            return
        project = self._project.model_copy(deep=True)
        if self.track_editor.map_path is None:
            return
        project.track.route = Route(points=self.track_editor.route)
        project.sync_points = self.sync_editor.sync_points
        project.overlay = self.settings_panel.settings
        try:
            project.track.map_path = copy_asset_into_project(
                self.track_editor.map_path, self._project_path
            )
            if self.sync_editor.video_path is not None:
                project.video = Video(
                    path=copy_asset_into_project(
                        self.sync_editor.video_path,
                        self._project_path,
                        subdirectory="",
                    )
                )
            autosave_project(project, self._project_path)
        except (OSError, ValueError) as error:
            self.statusBar().showMessage(f"Autosave error: {error}", 8000)
            return
        self._project = project
        self._dirty = False
        self.setWindowModified(False)
        self.statusBar().showMessage("Автосохранение выполнено", 3000)

    def _update_title(self) -> None:
        name = self._project_path.name if self._project_path else "Новый проект"
        self.setWindowTitle(f"{name}[*] — Gymkhana Overlay")

    def open_render_dialog(self) -> None:
        if self._project_path is None or self._dirty:
            if not self.save_project():
                return
        if self._project is None or self._project_path is None:
            return
        dialog = RenderDialog(self._project, self._project_path, self)
        dialog.exec()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt override
        if not self._dirty:
            event.accept()
            return
        answer = QMessageBox.question(
            self,
            "Сохранить изменения?",
            "В проекте есть несохранённые изменения.",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            event.ignore()
        elif answer == QMessageBox.StandardButton.Save:
            event.accept() if self.save_project() else event.ignore()
        else:
            event.accept()
