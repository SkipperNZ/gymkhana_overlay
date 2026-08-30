from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from gymkhana_overlay.domain.models import OverlaySettings
from gymkhana_overlay.render.hud_renderer import HudRenderer
from gymkhana_overlay.route.geometry import Polyline


def map_image() -> Image.Image:
    image = Image.new("RGB", (200, 100), "white")
    for x in range(20, 181):
        image.putpixel((x, 50), (30, 30, 30))
    return image


def test_hud_is_rgba_deterministic_and_expected_size() -> None:
    renderer = HudRenderer(map_image(), Polyline([(0.1, 0.5), (0.9, 0.5)]))

    first = renderer.render(500, 0.5, 31_428)
    second = renderer.render(500, 0.5, 31_428)

    assert first.mode == "RGBA"
    assert first.size == second.size
    assert first.tobytes() == second.tobytes()
    assert first.width == 500
    assert first.height > 250


def test_marker_moves_between_zero_and_full_progress() -> None:
    renderer = HudRenderer(map_image(), Polyline([(0.1, 0.5), (0.9, 0.5)]))

    start = np.asarray(renderer.render(400, 0, 0), dtype=np.int16)
    finish = np.asarray(renderer.render(400, 1, 10_000), dtype=np.int16)

    assert np.abs(start - finish).sum() > 0


def test_near_white_removal_makes_map_background_transparent() -> None:
    settings = OverlaySettings(
        panel_enabled=False,
        near_white_transparent=True,
        marker_glow=False,
    )
    renderer = HudRenderer(map_image(), Polyline([(0.1, 0.5), (0.9, 0.5)]), settings)
    frame = renderer.render(500, 0.5, 0)

    assert frame.getpixel((100, 30))[3] == 0


def test_too_small_panel_is_rejected() -> None:
    renderer = HudRenderer(map_image(), Polyline([(0, 0), (1, 1)]))
    with pytest.raises(ValueError, match="at least 120"):
        renderer.render(100, 0.5, 0)
