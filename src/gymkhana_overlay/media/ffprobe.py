from __future__ import annotations

import json
import subprocess
from fractions import Fraction
from pathlib import Path

from gymkhana_overlay.media.video_info import VideoInfo


class FFprobeError(RuntimeError):
    pass


def _fraction(value: str | None) -> Fraction | None:
    if not value or value == "0/0":
        return None
    try:
        result = Fraction(value)
    except (ValueError, ZeroDivisionError):
        return None
    return result if result > 0 else None


def probe_video(ffprobe_path: Path, video_path: Path) -> VideoInfo:
    command = [
        str(ffprobe_path),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(video_path),
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.strip() or "ffprobe exited with an error"
        raise FFprobeError(message)
    try:
        payload = json.loads(result.stdout)
        streams = payload.get("streams", [])
        video_stream = next(stream for stream in streams if stream.get("codec_type") == "video")
        width = int(video_stream["width"])
        height = int(video_stream["height"])
        avg_rate = _fraction(video_stream.get("avg_frame_rate"))
        real_rate = _fraction(video_stream.get("r_frame_rate"))
        fps = avg_rate or real_rate
        if fps is None:
            raise ValueError("missing frame rate")
        duration_value = video_stream.get("duration") or payload.get("format", {}).get("duration")
        duration = float(duration_value)
        frame_count_value = video_stream.get("nb_frames")
        frame_count = int(frame_count_value) if frame_count_value not in {None, "N/A"} else None
    except (KeyError, StopIteration, TypeError, ValueError) as error:
        raise FFprobeError(f"Invalid ffprobe metadata: {error}") from error
    if width <= 0 or height <= 0 or duration <= 0:
        raise FFprobeError("Video metadata contains invalid dimensions or duration")
    return VideoInfo(
        width=width,
        height=height,
        fps=fps,
        duration_seconds=duration,
        has_audio=any(stream.get("codec_type") == "audio" for stream in streams),
        avg_frame_rate=avg_rate,
        real_frame_rate=real_rate,
        frame_count=frame_count,
    )


def encoder_available(ffmpeg_path: Path, encoder: str) -> bool:
    result = subprocess.run(
        [str(ffmpeg_path), "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        check=False,
    )
    return result.returncode == 0 and any(
        line.split()[1:2] == [encoder] for line in result.stdout.splitlines()
    )
