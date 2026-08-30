from __future__ import annotations

from pathlib import Path

from gymkhana_overlay.platform.ffmpeg_locator import locate_ffmpeg


def make_binary(path: Path) -> Path:
    path.write_bytes(b"")
    path.chmod(0o755)
    return path


def test_configured_tools_have_priority(tmp_path: Path) -> None:
    ffmpeg = make_binary(tmp_path / "ffmpeg")
    ffprobe = make_binary(tmp_path / "ffprobe")

    result = locate_ffmpeg(configured_ffmpeg=ffmpeg, configured_ffprobe=ffprobe)

    assert result is not None
    assert result.ffmpeg == ffmpeg.resolve()
    assert result.ffprobe == ffprobe.resolve()


def test_ffprobe_is_found_beside_configured_ffmpeg(tmp_path: Path) -> None:
    ffmpeg = make_binary(tmp_path / "ffmpeg")
    ffprobe = make_binary(tmp_path / "ffprobe")

    result = locate_ffmpeg(configured_ffmpeg=ffmpeg)

    assert result is not None
    assert result.ffprobe == ffprobe.resolve()


def test_bundled_windows_named_tools_are_supported(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _name: None)
    make_binary(tmp_path / "ffmpeg.exe")
    make_binary(tmp_path / "ffprobe.exe")

    result = locate_ffmpeg(bundled_directory=tmp_path)

    assert result is not None
    assert result.ffmpeg.name == "ffmpeg.exe"
