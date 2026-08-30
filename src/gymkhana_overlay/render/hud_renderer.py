from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

from gymkhana_overlay.domain.models import OverlaySettings
from gymkhana_overlay.route.geometry import Polyline
from gymkhana_overlay.route.interpolation import format_timer


@dataclass(frozen=True, slots=True)
class _PanelGeometry:
    width: int
    height: int
    map_left: int
    map_top: int
    map_width: int
    map_height: int
    info_top: int


class HudRenderer:
    """Render a compact RGBA HUD panel independent of Qt and video encoding."""

    def __init__(
        self,
        map_image: Image.Image,
        route: Polyline,
        settings: OverlaySettings | None = None,
    ) -> None:
        self._map_source = map_image.convert("RGBA")
        self.route = route
        self.settings = settings or OverlaySettings()
        self._static_cache: dict[int, tuple[Image.Image, _PanelGeometry]] = {}

    @classmethod
    def from_map_path(
        cls,
        map_path,
        route: Polyline,
        settings: OverlaySettings | None = None,
    ) -> "HudRenderer":
        with Image.open(map_path) as image:
            return cls(image.copy(), route, settings)

    def render(self, panel_width: int, s: float, elapsed_ms: int) -> Image.Image:
        if panel_width < 120:
            raise ValueError("HUD panel width must be at least 120 pixels.")
        base, geometry = self._static_panel(panel_width)
        frame = base.copy()
        draw = ImageDraw.Draw(frame)

        marker = self.route.position_at_s(s)
        marker_x = geometry.map_left + round(marker.x * geometry.map_width)
        marker_y = geometry.map_top + round(marker.y * geometry.map_height)
        radius = max(2, round(self.settings.marker_radius * panel_width / 500))
        if self.settings.marker_glow:
            glow = Image.new("RGBA", frame.size, (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow)
            glow_draw.ellipse(
                (marker_x - radius * 2, marker_y - radius * 2, marker_x + radius * 2, marker_y + radius * 2),
                fill=(*ImageColor.getrgb(self.settings.marker_fill), 150),
            )
            frame.alpha_composite(glow.filter(ImageFilter.GaussianBlur(radius)))
            draw = ImageDraw.Draw(frame)
        draw.ellipse(
            (marker_x - radius, marker_y - radius, marker_x + radius, marker_y + radius),
            fill=ImageColor.getrgb(self.settings.marker_fill),
            outline=ImageColor.getrgb(self.settings.marker_outline),
            width=max(1, radius // 3),
        )

        font_size = max(10, round(panel_width * 0.037))
        value_size = max(12, round(panel_width * 0.047))
        label_font = ImageFont.load_default(size=font_size)
        value_font = ImageFont.load_default(size=value_size)
        text_y = geometry.info_top + max(4, self.settings.panel_padding // 2)
        left = geometry.map_left
        if self.settings.progress_enabled:
            draw.text((left, text_y), "PROGRESS", font=label_font, fill=(180, 190, 198, 255))
            draw.text(
                (left, text_y + font_size + 1),
                f"{min(100, max(0, s * 100)):.0f}%",
                font=value_font,
                fill=(255, 255, 255, 255),
            )
        if self.settings.timer_enabled:
            timer = format_timer(elapsed_ms, self.settings.time_precision_ms)
            timer_box = draw.textbbox((0, 0), timer, font=value_font)
            timer_width = timer_box[2] - timer_box[0]
            timer_x = geometry.width - geometry.map_left - timer_width
            draw.text((timer_x, text_y), "TIME", font=label_font, fill=(180, 190, 198, 255))
            draw.text(
                (timer_x, text_y + font_size + 1),
                timer,
                font=value_font,
                fill=(255, 255, 255, 255),
            )
        return frame

    def _static_panel(self, panel_width: int) -> tuple[Image.Image, _PanelGeometry]:
        if cached := self._static_cache.get(panel_width):
            return cached
        padding = max(4, round(self.settings.panel_padding * panel_width / 500))
        map_width = panel_width - padding * 2
        map_height = max(1, round(map_width * self._map_source.height / self._map_source.width))
        info_height = max(48, round(panel_width * 0.15))
        panel_height = padding + map_height + info_height + padding
        geometry = _PanelGeometry(
            width=panel_width,
            height=panel_height,
            map_left=padding,
            map_top=padding,
            map_width=map_width,
            map_height=map_height,
            info_top=padding + map_height,
        )
        base = Image.new("RGBA", (panel_width, panel_height), (0, 0, 0, 0))
        if self.settings.panel_enabled:
            panel_alpha = round(255 * self.settings.panel_opacity)
            radius = round(self.settings.rounded_corners * panel_width / 500)
            ImageDraw.Draw(base).rounded_rectangle(
                (0, 0, panel_width - 1, panel_height - 1),
                radius=radius,
                fill=(12, 17, 22, panel_alpha),
            )
        map_image = self._map_source.resize((map_width, map_height), Image.Resampling.LANCZOS)
        if self.settings.near_white_transparent:
            pixels = np.asarray(map_image).copy()
            near_white = np.min(pixels[:, :, :3], axis=2) >= self.settings.white_threshold
            pixels[:, :, 3] = np.where(near_white, 0, pixels[:, :, 3])
            map_image = Image.fromarray(pixels, "RGBA")
        if self.settings.map_opacity < 1:
            alpha = map_image.getchannel("A").point(
                lambda value: round(value * self.settings.map_opacity)
            )
            map_image.putalpha(alpha)
        base.alpha_composite(map_image, (padding, padding))
        separator_y = geometry.info_top
        ImageDraw.Draw(base).line(
            (padding, separator_y, panel_width - padding, separator_y),
            fill=(255, 255, 255, 45),
            width=1,
        )
        self._static_cache[panel_width] = (base, geometry)
        return base, geometry
