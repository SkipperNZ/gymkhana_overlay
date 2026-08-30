from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from gymkhana_overlay.domain.models import Point
from gymkhana_overlay.route.geometry import Polyline
from gymkhana_overlay.route.projection import project_onto_route
from gymkhana_overlay.route.resample import (
    chaikin,
    remove_near_duplicates,
    simplify_rdp,
)

_MAX_EDIT_HANDLES = 48
_CONTINUE_SNAP_DISTANCE_PX = 32.0


class ControlPointItem(QGraphicsEllipseItem):
    def __init__(
        self,
        index: int,
        radius: float,
        bounds: QRectF,
        moved: Callable[[int, QPointF], None],
        committed: Callable[[], None],
    ) -> None:
        super().__init__(-radius, -radius, radius * 2, radius * 2)
        self.index = index
        self._bounds = bounds
        self._moved = moved
        self._committed = committed
        self.setBrush(QColor("#FFFFFF"))
        self.setPen(QPen(QColor("#007A8A"), max(1.0, radius / 2)))
        self.setZValue(5)
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )

    def itemChange(self, change, value):  # noqa: N802 - Qt override
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            position = value
            return QPointF(
                min(self._bounds.right(), max(self._bounds.left(), position.x())),
                min(self._bounds.bottom(), max(self._bounds.top(), position.y())),
            )
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self._moved(self.index, self.pos())
        return super().itemChange(change, value)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        super().mouseReleaseEvent(event)
        self._committed()


class TrackCanvas(QGraphicsView):
    userRouteCommitted = Signal(object)
    mapClicked = Signal(object)
    editorMessage = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setBackgroundBrush(QColor("#202428"))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._map_item: QGraphicsPixmapItem | None = None
        self._route_item = QGraphicsPathItem()
        self._route_item.setPen(
            QPen(QColor("#00E5FF"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        self._route_item.setZValue(2)
        self._scene.addItem(self._route_item)
        self._points: list[Point] = []
        self._handles: list[ControlPointItem] = []
        self._editable_indices: list[int] = []
        self._debug_items: list[QGraphicsItem] = []
        self._mode = "draw"
        self._drawing = False
        self._route_before_draw: list[Point] = []
        self._last_sample_view: QPointF | None = None
        self._updating_handles = False
        self.set_mode("draw")

    @property
    def has_map(self) -> bool:
        return self._map_item is not None

    @property
    def points(self) -> list[Point]:
        return list(self._points)

    @property
    def image_rect(self) -> QRectF:
        if self._map_item is None:
            return QRectF()
        return self._map_item.boundingRect()

    def load_map(self, path: Path) -> None:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            raise ValueError(f"Не удалось открыть изображение карты: {path}")
        if self._map_item is not None:
            self._scene.removeItem(self._map_item)
        self._map_item = QGraphicsPixmapItem(pixmap)
        self._map_item.setZValue(0)
        self._scene.addItem(self._map_item)
        self._scene.setSceneRect(self._map_item.boundingRect())
        self._route_item.setZValue(2)
        self.resetTransform()
        self.fitInView(self.image_rect, Qt.AspectRatioMode.KeepAspectRatio)
        self._rebuild_route_items()

    def set_mode(self, mode: str) -> None:
        if mode not in {"draw", "edit", "sync"}:
            raise ValueError(f"Unknown track editor mode: {mode}")
        self._mode = mode
        self.setDragMode(
            QGraphicsView.DragMode.NoDrag
            if mode in {"draw", "sync"}
            else QGraphicsView.DragMode.ScrollHandDrag
        )
        self._rebuild_handles()

    def set_route(self, points: list[Point]) -> None:
        self._points = list(points)
        self._rebuild_route_items()

    @property
    def visible_handle_count(self) -> int:
        return len(self._editable_indices) if self._mode == "edit" else 0

    def simplification_tolerance(self, screen_pixels: float = 5.0) -> float:
        if not self.has_map:
            return 0.002
        displayed_short_side = (
            min(self.image_rect.width(), self.image_rect.height())
            * abs(self.transform().m11())
        )
        if displayed_short_side <= 0:
            return 0.002
        return max(1e-6, screen_pixels / displayed_short_side)

    def _scene_to_normalized(self, position: QPointF) -> Point:
        rect = self.image_rect
        return Point(
            x=(position.x() - rect.left()) / rect.width(),
            y=(position.y() - rect.top()) / rect.height(),
        )

    def _normalized_to_scene(self, point: Point) -> QPointF:
        rect = self.image_rect
        return QPointF(
            rect.left() + point.x * rect.width(),
            rect.top() + point.y * rect.height(),
        )

    def _route_path(self) -> QPainterPath:
        path = QPainterPath()
        if not self._points or not self.has_map:
            return path
        first = self._normalized_to_scene(self._points[0])
        path.moveTo(first)
        for point in self._points[1:]:
            path.lineTo(self._normalized_to_scene(point))
        return path

    def _rebuild_route_items(self) -> None:
        self._route_item.setPath(self._route_path())
        self._rebuild_handles()
        self._rebuild_debug_markers()

    def _remove_items(self, items: list[QGraphicsItem]) -> None:
        for item in items:
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        items.clear()

    def _rebuild_handles(self) -> None:
        self._remove_items(self._handles)  # type: ignore[arg-type]
        self._editable_indices = []
        if self._mode != "edit" or not self.has_map:
            return
        if len(self._points) <= _MAX_EDIT_HANDLES:
            self._editable_indices = list(range(len(self._points)))
        elif self._points:
            self._editable_indices = sorted(
                {
                    round(index * (len(self._points) - 1) / (_MAX_EDIT_HANDLES - 1))
                    for index in range(_MAX_EDIT_HANDLES)
                }
            )
        radius = max(4.0, min(self.image_rect.width(), self.image_rect.height()) * 0.006)
        self._updating_handles = True
        try:
            for index in self._editable_indices:
                point = self._points[index]
                handle = ControlPointItem(
                    index,
                    radius,
                    self.image_rect,
                    self._handle_moved,
                    self._handle_committed,
                )
                self._scene.addItem(handle)
                handle.setPos(self._normalized_to_scene(point))
                self._handles.append(handle)
        finally:
            self._updating_handles = False

    def _handle_moved(self, index: int, position: QPointF) -> None:
        if self._updating_handles or index >= len(self._points):
            return
        target = self._scene_to_normalized(position)
        current = self._points[index]
        dx = target.x - current.x
        dy = target.y - current.y
        editable_position = bisect_left(self._editable_indices, index)
        left = (
            self._editable_indices[editable_position - 1]
            if editable_position > 0
            else index
        )
        right = (
            self._editable_indices[editable_position + 1]
            if editable_position + 1 < len(self._editable_indices)
            else index
        )
        for route_index in range(left, right + 1):
            if route_index <= index:
                denominator = index - left
                weight = 1.0 if denominator == 0 else (route_index - left) / denominator
            else:
                denominator = right - index
                weight = 1.0 if denominator == 0 else (right - route_index) / denominator
            point = self._points[route_index]
            self._points[route_index] = Point(
                x=min(1.0, max(0.0, point.x + dx * weight)),
                y=min(1.0, max(0.0, point.y + dy * weight)),
            )
        self._route_item.setPath(self._route_path())
        self._rebuild_debug_markers()

    def _handle_committed(self) -> None:
        self.userRouteCommitted.emit(self.points)

    def _rebuild_debug_markers(self) -> None:
        self._remove_items(self._debug_items)
        if len(self._points) < 2 or not self.has_map:
            return
        try:
            route = Polyline(self._points)
        except ValueError:
            return
        radius = max(3.0, min(self.image_rect.width(), self.image_rect.height()) * 0.004)
        for s in (0.0, 0.25, 0.5, 0.75, 1.0):
            position = self._normalized_to_scene(route.position_at_s(s))
            marker = self._scene.addEllipse(
                position.x() - radius,
                position.y() - radius,
                radius * 2,
                radius * 2,
                QPen(QColor("#111111"), 1),
                QColor("#FFD54F") if s not in {0.0, 1.0} else QColor("#FF5252"),
            )
            marker.setZValue(4)
            label = QGraphicsSimpleTextItem(f"{s:g}")
            label.setBrush(QColor("#FFFFFF"))
            label.setPos(position + QPointF(radius + 2, -radius - 2))
            label.setZValue(4)
            self._debug_items.extend([marker, label])

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._mode == "sync" and event.button() == Qt.MouseButton.LeftButton and self.has_map:
            scene_position = self.mapToScene(event.position().toPoint())
            if self.image_rect.contains(scene_position):
                self.mapClicked.emit(self._scene_to_normalized(scene_position))
                event.accept()
                return
        if self._mode == "draw" and event.button() == Qt.MouseButton.LeftButton and self.has_map:
            scene_position = self.mapToScene(event.position().toPoint())
            if self.image_rect.contains(scene_position):
                if self._points:
                    goal_in_view = self.mapFromScene(
                        self._normalized_to_scene(self._points[-1])
                    )
                    delta = event.position() - QPointF(goal_in_view)
                    if (
                        delta.x() * delta.x() + delta.y() * delta.y()
                        > _CONTINUE_SNAP_DISTANCE_PX**2
                    ):
                        self.editorMessage.emit(
                            "Чтобы продолжить, начните новый штрих рядом с красной точкой GOAL"
                        )
                        event.accept()
                        return
                self._drawing = True
                self._route_before_draw = self.points
                if not self._points:
                    self._points = [self._scene_to_normalized(scene_position)]
                self._last_sample_view = event.position()
                self._rebuild_route_items()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drawing and self._last_sample_view is not None:
            delta = event.position() - self._last_sample_view
            if delta.x() * delta.x() + delta.y() * delta.y() >= 9.0:
                scene_position = self.mapToScene(event.position().toPoint())
                rect = self.image_rect
                clamped = QPointF(
                    min(rect.right(), max(rect.left(), scene_position.x())),
                    min(rect.bottom(), max(rect.top(), scene_position.y())),
                )
                self._points.append(self._scene_to_normalized(clamped))
                self._last_sample_view = event.position()
                self._route_item.setPath(self._route_path())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drawing and event.button() == Qt.MouseButton.LeftButton:
            self._drawing = False
            self._last_sample_view = None
            base = self._route_before_draw
            if base:
                stroke = [base[-1], *self._points[len(base) :]]
            else:
                stroke = list(self._points)
            stroke = remove_near_duplicates(stroke, minimum_distance=1e-5)
            if len(stroke) >= 2:
                simplified_stroke = simplify_rdp(
                    stroke, self.simplification_tolerance(5.0)
                )
                self._points = (
                    [*base[:-1], *simplified_stroke]
                    if base
                    else simplified_stroke
                )
                self._rebuild_route_items()
                self.userRouteCommitted.emit(self.points)
                self.editorMessage.emit(
                    "Штрих добавлен. Продолжайте рисовать от красной точки GOAL"
                )
            else:
                self._points = self._route_before_draw
                self._rebuild_route_items()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if (
            self._mode == "edit"
            and event.button() == Qt.MouseButton.LeftButton
            and len(self._points) >= 2
        ):
            scene_position = self.mapToScene(event.position().toPoint())
            if self.image_rect.contains(scene_position):
                click = self._scene_to_normalized(scene_position)
                candidate = project_onto_route(Polyline(self._points), click)
                self._points.insert(candidate.segment_index + 1, candidate.point)
                self._rebuild_route_items()
                self.userRouteCommitted.emit(self.points)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if event.key() in {Qt.Key.Key_Delete, Qt.Key.Key_Backspace} and self._mode == "edit":
            selected = [handle.index for handle in self._handles if handle.isSelected()]
            if selected and len(self._points) - len(selected) >= 2:
                for index in sorted(selected, reverse=True):
                    del self._points[index]
                self._rebuild_route_items()
                self.userRouteCommitted.emit(self.points)
                event.accept()
                return
        super().keyPressEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        current_scale = self.transform().m11()
        next_scale = current_scale * factor
        if 0.05 <= next_scale <= 50:
            self.scale(factor, factor)
        event.accept()

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if self.has_map and self.transform().m11() == 1.0:
            self.fitInView(self.image_rect, Qt.AspectRatioMode.KeepAspectRatio)


class TrackEditorWidget(QWidget):
    projectChanged = Signal()
    mapPathChanged = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.canvas = TrackCanvas()
        self._map_path: Path | None = None
        self._route: list[Point] = []
        self._undo: list[list[Point]] = []
        self._redo: list[list[Point]] = []
        self._pre_smooth: list[Point] | None = None

        toolbar = QHBoxLayout()
        open_map = QPushButton("Открыть карту…")
        open_map.clicked.connect(self.choose_map)
        toolbar.addWidget(open_map)

        mode_group = QButtonGroup(self)
        mode_group.setExclusive(True)
        for label, mode in (("Рисовать / продолжить", "draw"), ("Править", "edit")):
            button = QToolButton()
            button.setText(label)
            button.setCheckable(True)
            button.setChecked(mode == "draw")
            button.clicked.connect(lambda _checked=False, value=mode: self.canvas.set_mode(value))
            mode_group.addButton(button)
            toolbar.addWidget(button)

        self.undo_button = QPushButton("Отменить")
        self.undo_button.clicked.connect(self.undo)
        toolbar.addWidget(self.undo_button)
        self.redo_button = QPushButton("Повторить")
        self.redo_button.clicked.connect(self.redo)
        toolbar.addWidget(self.redo_button)
        smooth_button = QPushButton("Сгладить")
        smooth_button.clicked.connect(self.smooth)
        toolbar.addWidget(smooth_button)
        simplify_button = QPushButton("Упростить узлы")
        simplify_button.clicked.connect(self.simplify_nodes)
        toolbar.addWidget(simplify_button)
        reset_smoothing = QPushButton("Сбросить сглаживание")
        reset_smoothing.clicked.connect(self.reset_smoothing)
        toolbar.addWidget(reset_smoothing)
        clear_button = QPushButton("Очистить")
        clear_button.clicked.connect(self.clear_route)
        toolbar.addWidget(clear_button)
        toolbar.addStretch()

        self.status = QLabel("Откройте PNG, JPG или WebP со схемой трассы")
        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.status)

        self.canvas.userRouteCommitted.connect(self._apply_user_route)
        self.canvas.editorMessage.connect(self.status.setText)
        self._update_status()

    @property
    def map_path(self) -> Path | None:
        return self._map_path

    @property
    def route(self) -> list[Point]:
        return list(self._route)

    def choose_map(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть схему трассы",
            "",
            "Изображения (*.png *.jpg *.jpeg *.webp)",
        )
        if filename:
            self.load_map(Path(filename), reset_route=True)

    def load_map(self, path: Path, *, reset_route: bool = False) -> None:
        self.canvas.load_map(path)
        self._map_path = Path(path).resolve()
        if reset_route:
            self._route = []
            self._undo.clear()
            self._redo.clear()
            self.canvas.set_route([])
        self.mapPathChanged.emit(self._map_path)
        self.projectChanged.emit()
        self._update_status()

    def set_route(self, points: list[Point], *, clear_history: bool = True) -> None:
        self._route = list(points)
        self.canvas.set_route(self._route)
        if clear_history:
            self._undo.clear()
            self._redo.clear()
        self._update_status()

    def _apply_user_route(self, points: list[Point]) -> None:
        if points == self._route:
            return
        self._undo.append(list(self._route))
        self._redo.clear()
        self._route = list(points)
        self.canvas.set_route(self._route)
        self.projectChanged.emit()
        self._update_status()

    def undo(self) -> None:
        if not self._undo:
            return
        self._redo.append(list(self._route))
        self._route = self._undo.pop()
        self.canvas.set_route(self._route)
        self.projectChanged.emit()
        self._update_status()

    def redo(self) -> None:
        if not self._redo:
            return
        self._undo.append(list(self._route))
        self._route = self._redo.pop()
        self.canvas.set_route(self._route)
        self.projectChanged.emit()
        self._update_status()

    def clear_route(self) -> None:
        if self._route:
            self._apply_user_route([])

    def smooth(self) -> None:
        if len(self._route) < 2:
            return
        self._pre_smooth = list(self._route)
        smoothed = chaikin(self._route, iterations=1, ratio=0.2)
        self._apply_user_route(
            simplify_rdp(smoothed, self.canvas.simplification_tolerance(2.0))
        )

    def simplify_nodes(self) -> None:
        if len(self._route) < 3:
            return
        simplified = simplify_rdp(
            self._route, self.canvas.simplification_tolerance(8.0)
        )
        before = len(self._route)
        self._apply_user_route(simplified)
        self.status.setText(f"Узлы упрощены: {before} → {len(simplified)}")

    def reset_smoothing(self) -> None:
        if self._pre_smooth is not None:
            original = self._pre_smooth
            self._pre_smooth = None
            self._apply_user_route(original)

    def _update_status(self) -> None:
        self.undo_button.setEnabled(bool(self._undo))
        self.redo_button.setEnabled(bool(self._redo))
        if self._map_path is None:
            self.status.setText("Откройте PNG, JPG или WebP со схемой трассы")
        elif len(self._route) < 2:
            self.status.setText("Проведите маршрут мышью от START до GOAL")
        else:
            length = Polyline(self._route).total_length
            handles = min(len(self._route), _MAX_EDIT_HANDLES)
            self.status.setText(
                f"Точек маршрута: {len(self._route)} · узлов правки: до {handles} · "
                f"длина: {length:.3f}"
            )
