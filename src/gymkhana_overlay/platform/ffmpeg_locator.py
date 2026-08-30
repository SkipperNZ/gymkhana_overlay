from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FFmpegToolchain:
    ffmpeg: Path
    ffprobe: Path


def _valid_executable(path: Path | None) -> Path | None:
    if path is None:
        return None
    candidate = Path(path).expanduser()
    return candidate.resolve() if candidate.is_file() else None


def _sibling(binary: Path, name: str) -> Path | None:
    suffix = binary.suffix if binary.suffix.lower() == ".exe" else ""
    return _valid_executable(binary.with_name(f"{name}{suffix}"))


def locate_ffmpeg(
    *,
    configured_ffmpeg: Path | None = None,
    configured_ffprobe: Path | None = None,
    bundled_directory: Path | None = None,
) -> FFmpegToolchain | None:
    ffmpeg = _valid_executable(configured_ffmpeg)
    ffprobe = _valid_executable(configured_ffprobe)
    if ffmpeg is not None:
        ffprobe = ffprobe or _sibling(ffmpeg, "ffprobe")
        if ffprobe is not None:
            return FFmpegToolchain(ffmpeg=ffmpeg, ffprobe=ffprobe)

    path_ffmpeg = _valid_executable(Path(found)) if (found := shutil.which("ffmpeg")) else None
    path_ffprobe = _valid_executable(Path(found)) if (found := shutil.which("ffprobe")) else None
    if path_ffmpeg is not None and path_ffprobe is not None:
        return FFmpegToolchain(ffmpeg=path_ffmpeg, ffprobe=path_ffprobe)

    if bundled_directory is not None:
        directory = Path(bundled_directory)
        for suffix in ("", ".exe"):
            bundled_ffmpeg = _valid_executable(directory / f"ffmpeg{suffix}")
            bundled_ffprobe = _valid_executable(directory / f"ffprobe{suffix}")
            if bundled_ffmpeg is not None and bundled_ffprobe is not None:
                return FFmpegToolchain(ffmpeg=bundled_ffmpeg, ffprobe=bundled_ffprobe)
    return None
