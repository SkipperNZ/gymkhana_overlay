from __future__ import annotations

import logging
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from gymkhana_overlay.domain.models import MapPosition, Project
from gymkhana_overlay.domain.validation import ProjectValidationError, validate_project_for_render
from gymkhana_overlay.media.ffprobe import encoder_available, probe_video
from gymkhana_overlay.media.video_info import VideoInfo
from gymkhana_overlay.platform.ffmpeg_locator import FFmpegToolchain
from gymkhana_overlay.render.hud_renderer import HudRenderer
from gymkhana_overlay.route.geometry import Polyline
from gymkhana_overlay.route.interpolation import ProgressInterpolator
from gymkhana_overlay.services.project_service import resolve_project_asset

ProgressCallback = Callable[[int, int], None]


class RenderError(RuntimeError):
    pass


class RenderCancelled(RenderError):
    pass


@dataclass(frozen=True, slots=True)
class RenderPreset:
    name: str
    crf: int
    encoder_preset: str


FAST_PREVIEW = RenderPreset("fast_preview", crf=24, encoder_preset="veryfast")
HIGH_QUALITY = RenderPreset("high_quality", crf=18, encoder_preset="medium")


def _overlay_position(project: Project, info: VideoInfo, panel_width: int, panel_height: int) -> tuple[int, int]:
    settings = project.overlay
    left = settings.margin_x
    right = max(0, info.width - panel_width - settings.margin_x)
    top = settings.margin_y
    bottom = max(0, info.height - panel_height - settings.margin_y)
    positions = {
        MapPosition.TOP_LEFT: (left, top),
        MapPosition.TOP_RIGHT: (right, top),
        MapPosition.BOTTOM_LEFT: (left, bottom),
        MapPosition.BOTTOM_RIGHT: (right, bottom),
        MapPosition.CUSTOM: (right, top),
    }
    return positions[settings.map_position]


def render_video(
    project: Project,
    project_path: Path,
    output_path: Path,
    toolchain: FFmpegToolchain,
    *,
    preset: RenderPreset = HIGH_QUALITY,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> VideoInfo:
    validate_project_for_render(project)
    if project.video is None:
        raise ProjectValidationError("Project does not contain a video.")
    source = resolve_project_asset(project_path, project.video.path)
    map_path = resolve_project_asset(project_path, project.track.map_path)
    output = Path(output_path).resolve()
    if not source.is_file():
        raise RenderError(f"Video file does not exist: {source}")
    if not map_path.is_file():
        raise RenderError(f"Map file does not exist: {map_path}")
    if output == source.resolve():
        raise RenderError("Output path must not overwrite the source video.")
    output.parent.mkdir(parents=True, exist_ok=True)
    if not encoder_available(toolchain.ffmpeg, "libx264"):
        raise RenderError("Selected FFmpeg build does not provide the libx264 encoder.")

    info = probe_video(toolchain.ffprobe, source)
    if info.looks_vfr:
        logging.getLogger(__name__).warning(
            "Input appears to be VFR; rendering with avg_frame_rate=%s", info.fps
        )
    if project.sync_points[-1].time_ms > info.duration_ms + 1:
        raise RenderError("The final sync point is outside the video duration.")
    route = Polyline(project.track.route.points)
    interpolation = ProgressInterpolator(project.sync_points)
    renderer = HudRenderer.from_map_path(map_path, route, project.overlay)
    panel_width = max(120, min(info.width, round(info.width * project.overlay.map_width_ratio)))
    sample_frame = renderer.render(panel_width, 0, 0)
    available_height = info.height - project.overlay.margin_y * 2
    if sample_frame.height > available_height and available_height > 0:
        panel_width = max(120, round(panel_width * available_height / sample_frame.height))
        sample_frame = renderer.render(panel_width, 0, 0)
    if sample_frame.height > info.height:
        raise RenderError("HUD panel does not fit inside the video frame.")
    panel_height = sample_frame.height
    x, y = _overlay_position(project, info, panel_width, panel_height)
    frame_count = info.effective_frame_count
    fps_text = f"{info.fps.numerator}/{info.fps.denominator}"
    partial = output.with_name(f".{output.stem}.partial{output.suffix}")
    if partial.exists():
        partial.unlink()

    command = [
        str(toolchain.ffmpeg),
        "-hide_banner",
        "-y",
        "-i",
        str(source),
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        f"{panel_width}x{panel_height}",
        "-framerate",
        fps_text,
        "-i",
        "pipe:0",
        "-filter_complex",
        f"[0:v][1:v]overlay={x}:{y}:shortest=1[v]",
        "-map",
        "[v]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-crf",
        str(preset.crf),
        "-preset",
        preset.encoder_preset,
        "-pix_fmt",
        "yuv420p",
    ]
    if info.has_audio:
        command.extend(["-c:a", "aac", "-b:a", "192k"])
    else:
        command.append("-an")
    command.extend(
        ["-movflags", "+faststart", "-progress", "pipe:2", "-nostats", str(partial)]
    )
    logging.getLogger(__name__).info("Render command: %s", command)
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        shell=False,
    )
    stderr_lines: list[str] = []

    def read_stderr() -> None:
        assert process.stderr is not None
        for raw_line in iter(process.stderr.readline, b""):
            stderr_lines.append(raw_line.decode("utf-8", errors="replace").rstrip())
            if len(stderr_lines) > 200:
                del stderr_lines[:100]

    stderr_thread = threading.Thread(target=read_stderr, daemon=True)
    stderr_thread.start()
    last_reported = -1
    render_succeeded = False
    try:
        assert process.stdin is not None
        for frame_index in range(frame_count):
            if cancel_event is not None and cancel_event.is_set():
                raise RenderCancelled("Rendering was cancelled.")
            time_ms = round(frame_index * 1000 / float(info.fps))
            frame = renderer.render(
                panel_width,
                interpolation.progress_at(time_ms),
                interpolation.elapsed_ms_at(time_ms),
            )
            process.stdin.write(frame.tobytes())
            percent = frame_index * 100 // frame_count
            if progress is not None and percent != last_reported:
                progress(frame_index, frame_count)
                last_reported = percent
        process.stdin.close()
        return_code = process.wait()
        stderr_thread.join(timeout=2)
        if return_code != 0:
            details = "\n".join(stderr_lines[-20:])
            raise RenderError(f"FFmpeg render failed (exit {return_code}).\n{details}")
        partial.replace(output)
        render_succeeded = True
        if progress is not None:
            progress(frame_count, frame_count)
        return info
    except (BrokenPipeError, OSError) as error:
        if process.poll() is None:
            process.terminate()
        process.wait()
        stderr_thread.join(timeout=2)
        details = "\n".join(stderr_lines[-20:])
        raise RenderError(f"FFmpeg pipe failed: {error}\n{details}") from error
    except RenderCancelled:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        raise
    finally:
        if process.stdin is not None and not process.stdin.closed:
            process.stdin.close()
        if partial.exists() and not render_succeeded:
            partial.unlink()


def render_overlay_only(
    project: Project,
    project_path: Path,
    output_path: Path,
    toolchain: FFmpegToolchain,
    *,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> VideoInfo:
    """Export a tightly cropped ProRes 4444 MOV containing only the HUD canvas."""
    validate_project_for_render(project)
    if project.video is None:
        raise ProjectValidationError("Project does not contain a video.")
    source = resolve_project_asset(project_path, project.video.path)
    map_path = resolve_project_asset(project_path, project.track.map_path)
    output = Path(output_path).resolve()
    if output.suffix.lower() != ".mov":
        raise RenderError("Overlay-only ProRes output must use the .mov extension.")
    if not source.is_file():
        raise RenderError(f"Video file does not exist: {source}")
    if not map_path.is_file():
        raise RenderError(f"Map file does not exist: {map_path}")
    if output == source.resolve():
        raise RenderError("Output path must not overwrite the source video.")
    output.parent.mkdir(parents=True, exist_ok=True)
    if not encoder_available(toolchain.ffmpeg, "prores_ks"):
        raise RenderError("Selected FFmpeg build does not provide the prores_ks encoder.")

    info = probe_video(toolchain.ffprobe, source)
    if info.looks_vfr:
        logging.getLogger(__name__).warning(
            "Input appears to be VFR; overlay uses avg_frame_rate=%s", info.fps
        )
    if project.sync_points[-1].time_ms > info.duration_ms + 1:
        raise RenderError("The final sync point is outside the video duration.")
    route = Polyline(project.track.route.points)
    interpolation = ProgressInterpolator(project.sync_points)
    renderer = HudRenderer.from_map_path(map_path, route, project.overlay)
    panel_width = max(
        120,
        min(info.width, round(info.width * project.overlay.map_width_ratio)),
    )
    sample_frame = renderer.render(panel_width, 0, 0)
    available_height = info.height - project.overlay.margin_y * 2
    if sample_frame.height > available_height and available_height > 0:
        panel_width = max(
            120, round(panel_width * available_height / sample_frame.height)
        )
        sample_frame = renderer.render(panel_width, 0, 0)
    if sample_frame.height > info.height:
        raise RenderError("HUD panel does not fit inside the video frame.")
    panel_height = sample_frame.height
    frame_count = info.effective_frame_count
    fps_text = f"{info.fps.numerator}/{info.fps.denominator}"
    partial = output.with_name(f".{output.stem}.partial{output.suffix}")
    if partial.exists():
        partial.unlink()

    command = [
        str(toolchain.ffmpeg),
        "-hide_banner",
        "-y",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgba",
        "-video_size",
        f"{panel_width}x{panel_height}",
        "-framerate",
        fps_text,
        "-i",
        "pipe:0",
        "-vf",
        "format=yuva444p10le",
        "-an",
        "-c:v",
        "prores_ks",
        "-profile:v",
        "4",
        "-pix_fmt",
        "yuva444p10le",
        "-alpha_bits",
        "16",
        "-movflags",
        "+faststart",
        "-progress",
        "pipe:2",
        "-nostats",
        str(partial),
    ]
    logging.getLogger(__name__).info("Overlay-only render command: %s", command)
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        shell=False,
    )
    stderr_lines: list[str] = []

    def read_stderr() -> None:
        assert process.stderr is not None
        for raw_line in iter(process.stderr.readline, b""):
            stderr_lines.append(raw_line.decode("utf-8", errors="replace").rstrip())
            if len(stderr_lines) > 200:
                del stderr_lines[:100]

    stderr_thread = threading.Thread(target=read_stderr, daemon=True)
    stderr_thread.start()
    last_reported = -1
    render_succeeded = False
    try:
        assert process.stdin is not None
        for frame_index in range(frame_count):
            if cancel_event is not None and cancel_event.is_set():
                raise RenderCancelled("Rendering was cancelled.")
            time_ms = round(frame_index * 1000 / float(info.fps))
            frame = renderer.render(
                panel_width,
                interpolation.progress_at(time_ms),
                interpolation.elapsed_ms_at(time_ms),
            )
            process.stdin.write(frame.tobytes())
            percent = frame_index * 100 // frame_count
            if progress is not None and percent != last_reported:
                progress(frame_index, frame_count)
                last_reported = percent
        process.stdin.close()
        return_code = process.wait()
        stderr_thread.join(timeout=2)
        if return_code != 0:
            details = "\n".join(stderr_lines[-20:])
            raise RenderError(
                f"FFmpeg overlay render failed (exit {return_code}).\n{details}"
            )
        partial.replace(output)
        render_succeeded = True
        if progress is not None:
            progress(frame_count, frame_count)
        return info
    except (BrokenPipeError, OSError) as error:
        if process.poll() is None:
            process.terminate()
        process.wait()
        stderr_thread.join(timeout=2)
        details = "\n".join(stderr_lines[-20:])
        raise RenderError(f"FFmpeg pipe failed: {error}\n{details}") from error
    except RenderCancelled:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        raise
    finally:
        if process.stdin is not None and not process.stdin.closed:
            process.stdin.close()
        if partial.exists() and not render_succeeded:
            partial.unlink()
