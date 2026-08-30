from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

from gymkhana_overlay.platform.ffmpeg_locator import FFmpegToolchain, locate_ffmpeg


def _settings() -> QSettings:
    return QSettings("Gymkhana Overlay", "Gymkhana Overlay")


def configured_media_paths() -> tuple[Path | None, Path | None]:
    settings = _settings()
    ffmpeg_value = settings.value("media/ffmpeg", "", type=str)
    ffprobe_value = settings.value("media/ffprobe", "", type=str)
    return (
        Path(ffmpeg_value) if ffmpeg_value else None,
        Path(ffprobe_value) if ffprobe_value else None,
    )


def locate_media_toolchain() -> FFmpegToolchain | None:
    ffmpeg, ffprobe = configured_media_paths()
    return locate_ffmpeg(configured_ffmpeg=ffmpeg, configured_ffprobe=ffprobe)


def save_media_toolchain(toolchain: FFmpegToolchain) -> None:
    settings = _settings()
    settings.setValue("media/ffmpeg", str(toolchain.ffmpeg))
    settings.setValue("media/ffprobe", str(toolchain.ffprobe))
    settings.sync()
