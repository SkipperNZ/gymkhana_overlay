from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gymkhana_overlay.domain.models import MapPosition, OverlaySettings


class ColorButton(QPushButton):
    colorChanged = Signal(str)

    def __init__(self, color: str) -> None:
        super().__init__()
        self._color = color
        self.clicked.connect(self.choose_color)
        self.set_color(color)

    @property
    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        self._color = QColor(color).name().upper()
        self.setText(self._color)
        self.setStyleSheet(
            f"background-color: {self._color}; color: "
            f"{'black' if QColor(self._color).lightness() > 150 else 'white'}; padding: 5px;"
        )

    def choose_color(self) -> None:
        selected = QColorDialog.getColor(QColor(self._color), self)
        if selected.isValid():
            self.set_color(selected.name())
            self.colorChanged.emit(self._color)


class SettingsPanel(QWidget):
    settingsChanged = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._loading = False

        self.position = QComboBox()
        for label, value in (
            ("Справа сверху", MapPosition.TOP_RIGHT),
            ("Слева сверху", MapPosition.TOP_LEFT),
            ("Справа снизу", MapPosition.BOTTOM_RIGHT),
            ("Слева снизу", MapPosition.BOTTOM_LEFT),
        ):
            self.position.addItem(label, value)
        self.width_ratio = QDoubleSpinBox()
        self.width_ratio.setRange(0.10, 0.80)
        self.width_ratio.setSingleStep(0.05)
        self.width_ratio.setDecimals(2)
        self.margin_x = QSpinBox()
        self.margin_x.setRange(0, 1000)
        self.margin_y = QSpinBox()
        self.margin_y.setRange(0, 1000)
        self.map_opacity = self._opacity_spin()
        self.panel_enabled = QCheckBox("Тёмная подложка")
        self.panel_opacity = self._opacity_spin()
        self.rounded_corners = QSpinBox()
        self.rounded_corners.setRange(0, 100)
        self.white_removal = QCheckBox("Белый фон карты → transparent")
        self.white_threshold = QSpinBox()
        self.white_threshold.setRange(0, 255)

        panel_form = QFormLayout()
        panel_form.addRow("Положение", self.position)
        panel_form.addRow("Ширина / video width", self.width_ratio)
        panel_form.addRow("Отступ X", self.margin_x)
        panel_form.addRow("Отступ Y", self.margin_y)
        panel_form.addRow("Прозрачность карты", self.map_opacity)
        panel_form.addRow(self.panel_enabled)
        panel_form.addRow("Прозрачность панели", self.panel_opacity)
        panel_form.addRow("Скругление", self.rounded_corners)
        panel_form.addRow(self.white_removal)
        panel_form.addRow("White threshold", self.white_threshold)
        panel_group = QGroupBox("Карта и панель")
        panel_group.setLayout(panel_form)

        self.marker_radius = QSpinBox()
        self.marker_radius.setRange(2, 100)
        self.marker_fill = ColorButton("#00E5FF")
        self.marker_outline = ColorButton("#FFFFFF")
        self.marker_glow = QCheckBox("Glow")
        marker_form = QFormLayout()
        marker_form.addRow("Радиус", self.marker_radius)
        marker_form.addRow("Цвет", self.marker_fill)
        marker_form.addRow("Обводка", self.marker_outline)
        marker_form.addRow(self.marker_glow)
        marker_group = QGroupBox("Marker")
        marker_group.setLayout(marker_form)

        self.progress_enabled = QCheckBox("Progress")
        self.timer_enabled = QCheckBox("Timer")
        self.time_precision = QComboBox()
        for label, value in (("1 ms", 1), ("10 ms", 10), ("100 ms", 100)):
            self.time_precision.addItem(label, value)
        values_layout = QHBoxLayout()
        values_layout.addWidget(self.progress_enabled)
        values_layout.addWidget(self.timer_enabled)
        values_layout.addWidget(QLabel("Точность:"))
        values_layout.addWidget(self.time_precision)
        values_layout.addStretch()
        values_group = QGroupBox("Значения")
        values_group.setLayout(values_layout)

        layout = QVBoxLayout(self)
        layout.addWidget(panel_group)
        layout.addWidget(marker_group)
        layout.addWidget(values_group)
        layout.addStretch()

        for widget in (
            self.position,
            self.width_ratio,
            self.margin_x,
            self.margin_y,
            self.map_opacity,
            self.panel_enabled,
            self.panel_opacity,
            self.rounded_corners,
            self.white_removal,
            self.white_threshold,
            self.marker_radius,
            self.marker_glow,
            self.progress_enabled,
            self.timer_enabled,
            self.time_precision,
        ):
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._emit_settings)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                widget.valueChanged.connect(self._emit_settings)
            else:
                widget.toggled.connect(self._emit_settings)
        self.marker_fill.colorChanged.connect(self._emit_settings)
        self.marker_outline.colorChanged.connect(self._emit_settings)
        self.set_settings(OverlaySettings())

    @staticmethod
    def _opacity_spin() -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0, 1)
        spin.setSingleStep(0.05)
        spin.setDecimals(2)
        return spin

    @property
    def settings(self) -> OverlaySettings:
        return OverlaySettings(
            map_position=self.position.currentData(),
            margin_x=self.margin_x.value(),
            margin_y=self.margin_y.value(),
            map_width_ratio=self.width_ratio.value(),
            map_opacity=self.map_opacity.value(),
            panel_enabled=self.panel_enabled.isChecked(),
            panel_opacity=self.panel_opacity.value(),
            rounded_corners=self.rounded_corners.value(),
            near_white_transparent=self.white_removal.isChecked(),
            white_threshold=self.white_threshold.value(),
            marker_radius=self.marker_radius.value(),
            marker_fill=self.marker_fill.color,
            marker_outline=self.marker_outline.color,
            marker_glow=self.marker_glow.isChecked(),
            progress_enabled=self.progress_enabled.isChecked(),
            timer_enabled=self.timer_enabled.isChecked(),
            time_precision_ms=self.time_precision.currentData(),
        )

    def set_settings(self, settings: OverlaySettings) -> None:
        self._loading = True
        try:
            self.position.setCurrentIndex(self.position.findData(settings.map_position))
            self.width_ratio.setValue(settings.map_width_ratio)
            self.margin_x.setValue(settings.margin_x)
            self.margin_y.setValue(settings.margin_y)
            self.map_opacity.setValue(settings.map_opacity)
            self.panel_enabled.setChecked(settings.panel_enabled)
            self.panel_opacity.setValue(settings.panel_opacity)
            self.rounded_corners.setValue(settings.rounded_corners)
            self.white_removal.setChecked(settings.near_white_transparent)
            self.white_threshold.setValue(settings.white_threshold)
            self.marker_radius.setValue(settings.marker_radius)
            self.marker_fill.set_color(settings.marker_fill)
            self.marker_outline.set_color(settings.marker_outline)
            self.marker_glow.setChecked(settings.marker_glow)
            self.progress_enabled.setChecked(settings.progress_enabled)
            self.timer_enabled.setChecked(settings.timer_enabled)
            self.time_precision.setCurrentIndex(
                self.time_precision.findData(settings.time_precision_ms)
            )
        finally:
            self._loading = False

    def _emit_settings(self, *_args) -> None:
        if not self._loading:
            self.settingsChanged.emit(self.settings)
