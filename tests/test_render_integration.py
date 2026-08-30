from __future__ import annotations

import hashlib
import subprocess
import threading
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from gymkhana_overlay.domain.models import (
    OverlaySettings,
    Point,
    Project,
    Route,
    SyncPoint,
    Track,
    Video,
)
from gymkhana_overlay.media.ffprobe import encoder_available, probe_video
from gymkhana_overlay.platform.ffmpeg_locator import locate_ffmpeg
from gymkhana_overlay.services.render_service import (
    FAST_PREVIEW,
    RenderCancelled,
    render_overlay_only,
    render_video,
)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.integration
def test_synthetic_video_render_preserves_media_and_adds_hud(tmp_path: Path) -> None:
    toolchain = locate_ffmpeg()
    if toolchain is None or not encoder_available(toolchain.ffmpeg, "libx264"):
        pytest.skip("FFmpeg with libx264 is not available")
    project_directory = tmp_path / "run"
    assets = project_directory / "assets"
    assets.mkdir(parents=True)
    source = project_directory / "ride.mp4"
    subprocess.run(
        [
            str(toolchain.ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=1000:sample_rate=44100",
            "-t",
            "1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
        shell=False,
    )
    map_path = assets / "track.png"
    map_image = Image.new("RGB", (200, 120), "white")
    ImageDraw.Draw(map_image).line((20, 100, 180, 20), fill="black", width=8)
    map_image.save(map_path)
    project = Project(
        track=Track(
            map_path="assets/track.png",
            route=Route(points=[Point(x=0.1, y=0.83), Point(x=0.9, y=0.17)]),
        ),
        video=Video(path="ride.mp4"),
        sync_points=[
            SyncPoint(id="start", time_ms=0, s=0),
            SyncPoint(id="goal", time_ms=900, s=1),
        ],
        overlay=OverlaySettings(map_width_ratio=0.4, margin_x=8, margin_y=8),
    )
    project_path = project_directory / "project.gko.json"
    output = project_directory / "ride_overlay.mp4"
    source_before = file_hash(source)
    progress: list[tuple[int, int]] = []

    input_info = render_video(
        project,
        project_path,
        output,
        toolchain,
        preset=FAST_PREVIEW,
        progress=lambda current, total: progress.append((current, total)),
    )
    output_info = probe_video(toolchain.ffprobe, output)

    assert output.is_file()
    assert file_hash(source) == source_before
    assert (output_info.width, output_info.height) == (input_info.width, input_info.height)
    assert output_info.fps == input_info.fps
    assert output_info.duration_seconds == pytest.approx(input_info.duration_seconds, abs=0.1)
    assert output_info.has_audio
    assert progress[-1][0] == progress[-1][1]
    assert not list(project_directory.glob("*.partial.mp4"))

    source_frame = tmp_path / "source.png"
    output_frame = tmp_path / "output.png"
    for video, frame in ((source, source_frame), (output, output_frame)):
        subprocess.run(
            [
                str(toolchain.ffmpeg),
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                "0.5",
                "-i",
                str(video),
                "-frames:v",
                "1",
                str(frame),
            ],
            check=True,
            shell=False,
        )
    original = np.asarray(Image.open(source_frame).convert("RGB"), dtype=np.int16)
    rendered = np.asarray(Image.open(output_frame).convert("RGB"), dtype=np.int16)
    top_right = np.abs(original[:180, 170:] - rendered[:180, 170:])
    assert top_right.mean() > 10


@pytest.mark.integration
def test_cancel_removes_partial_output(tmp_path: Path) -> None:
    toolchain = locate_ffmpeg()
    if toolchain is None or not encoder_available(toolchain.ffmpeg, "libx264"):
        pytest.skip("FFmpeg with libx264 is not available")
    run = tmp_path / "run"
    (run / "assets").mkdir(parents=True)
    source = run / "ride.mp4"
    subprocess.run(
        [
            str(toolchain.ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:size=160x120:rate=10",
            "-t",
            "0.5",
            "-c:v",
            "libx264",
            str(source),
        ],
        check=True,
        shell=False,
    )
    Image.new("RGB", (200, 100), "white").save(run / "assets" / "map.png")
    project = Project(
        track=Track(
            map_path="assets/map.png",
            route=Route(points=[Point(x=0, y=0), Point(x=1, y=1)]),
        ),
        video=Video(path="ride.mp4"),
        sync_points=[
            SyncPoint(id="a", time_ms=0, s=0),
            SyncPoint(id="b", time_ms=400, s=1),
        ],
    )
    cancelled = threading.Event()
    cancelled.set()
    output = run / "cancelled.mp4"

    with pytest.raises(RenderCancelled):
        render_video(
            project,
            run / "project.gko.json",
            output,
            toolchain,
            preset=FAST_PREVIEW,
            cancel_event=cancelled,
        )

    assert not output.exists()
    assert not list(run.glob("*.partial.mp4"))


@pytest.mark.integration
def test_overlay_only_mov_is_tightly_cropped_and_preserves_alpha(tmp_path: Path) -> None:
    toolchain = locate_ffmpeg()
    if toolchain is None or not encoder_available(toolchain.ffmpeg, "prores_ks"):
        pytest.skip("FFmpeg with prores_ks is not available")
    run = tmp_path / "run"
    (run / "assets").mkdir(parents=True)
    source = run / "ride.mp4"
    subprocess.run(
        [
            str(toolchain.ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:size=320x240:rate=12",
            "-t",
            "0.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        check=True,
        shell=False,
    )
    map_image = Image.new("RGB", (200, 100), "white")
    ImageDraw.Draw(map_image).line((20, 80, 180, 20), fill="black", width=6)
    map_image.save(run / "assets" / "map.png")
    project = Project(
        track=Track(
            map_path="assets/map.png",
            route=Route(points=[Point(x=0.1, y=0.8), Point(x=0.9, y=0.2)]),
        ),
        video=Video(path="ride.mp4"),
        sync_points=[
            SyncPoint(id="start", time_ms=0, s=0),
            SyncPoint(id="goal", time_ms=400, s=1),
        ],
        overlay=OverlaySettings(map_width_ratio=0.4, margin_x=8, margin_y=8),
    )
    output = run / "ride_overlay.mov"

    input_info = render_overlay_only(
        project, run / "project.gko.json", output, toolchain
    )
    output_info = probe_video(toolchain.ffprobe, output)
    decoded = subprocess.run(
        [
            str(toolchain.ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(output),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        shell=False,
    )
    frame = np.frombuffer(decoded.stdout, dtype=np.uint8).reshape(
        output_info.height, output_info.width, 4
    )

    assert output.is_file()
    assert (output_info.width, output_info.height) == (128, 116)
    assert output_info.width < input_info.width
    assert output_info.height < input_info.height
    assert output_info.fps == input_info.fps
    assert output_info.duration_seconds == pytest.approx(0.5, abs=0.1)
    assert not output_info.has_audio
    assert frame[0, 0, 3] == 0
    assert frame[:, :, 3].max() > 0
    assert frame[30, 30, 3] > 0
