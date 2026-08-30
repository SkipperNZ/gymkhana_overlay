from __future__ import annotations

from gymkhana_overlay.domain.models import MapPosition, OverlaySettings
from gymkhana_overlay.ui.settings_panel import SettingsPanel


def test_settings_panel_roundtrip(qtbot) -> None:
    panel = SettingsPanel()
    qtbot.addWidget(panel)
    settings = OverlaySettings(
        map_position=MapPosition.BOTTOM_LEFT,
        map_width_ratio=0.4,
        map_opacity=0.75,
        near_white_transparent=True,
        white_threshold=230,
        marker_radius=14,
        marker_fill="#12AB34",
        progress_enabled=False,
        time_precision_ms=100,
    )

    panel.set_settings(settings)

    assert panel.settings == settings


def test_user_change_emits_complete_settings(qtbot) -> None:
    panel = SettingsPanel()
    qtbot.addWidget(panel)
    received: list[OverlaySettings] = []
    panel.settingsChanged.connect(received.append)

    panel.marker_radius.setValue(22)

    assert received[-1].marker_radius == 22
