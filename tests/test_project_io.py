from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from gymkhana_overlay.domain.models import Point, Project, Route, Track, Video
from gymkhana_overlay.domain.validation import ProjectValidationError, validate_project_for_render
from gymkhana_overlay.services.project_service import (
    copy_asset_into_project,
    load_project,
    resolve_project_asset,
    save_project,
)
from gymkhana_overlay.services.autosave_service import autosave_project


def sample_project() -> Project:
    return Project(
        track=Track(
            map_path="assets/track.png",
            route=Route(points=[Point(x=0.1, y=0.9), Point(x=0.8, y=0.2)]),
        ),
        video=Video(path="ride.mp4"),
    )


def test_project_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "project.gko.json"
    save_project(sample_project(), path)

    assert load_project(path) == sample_project()
    assert not list(tmp_path.glob("*.tmp"))


def test_windows_separators_are_normalized() -> None:
    project = sample_project()
    project.track.map_path = r"assets\track.png"

    assert project.track.map_path == "assets/track.png"


@pytest.mark.parametrize("path", ["/Users/name/track.png", r"C:\Users\name\track.png", "../track.png"])
def test_absolute_or_escaping_paths_are_rejected(path: str) -> None:
    with pytest.raises(ValidationError):
        Track(map_path=path)


def test_resolve_asset_is_relative_to_project(tmp_path: Path) -> None:
    project_path = tmp_path / "run" / "project.gko.json"
    resolved = resolve_project_asset(project_path, "assets/track.png")

    assert resolved == (tmp_path / "run" / "assets" / "track.png").resolve()


def test_portable_fixture_contains_no_absolute_paths() -> None:
    fixture = Path(__file__).parent / "fixtures" / "portable_project" / "project.gko.json"
    project = load_project(fixture)
    raw = json.loads(fixture.read_text(encoding="utf-8"))

    assert project.track.map_path == "assets/track.png"
    assert raw["video"]["path"] == "ride.mp4"


def test_incomplete_project_is_rejected_for_render() -> None:
    with pytest.raises(ProjectValidationError, match="two sync points"):
        validate_project_for_render(sample_project())


def test_copy_asset_is_portable_and_idempotent(tmp_path: Path) -> None:
    source = tmp_path / "source" / "track.png"
    source.parent.mkdir()
    source.write_bytes(b"map")
    project_path = tmp_path / "run" / "project.gko.json"

    first = copy_asset_into_project(source, project_path)
    second = copy_asset_into_project(source, project_path)

    assert first == "assets/track.png"
    assert second == first
    assert (project_path.parent / first).read_bytes() == b"map"


def test_autosave_retains_previous_project_as_backup(tmp_path: Path) -> None:
    path = tmp_path / "project.gko.json"
    original = sample_project()
    save_project(original, path)
    changed = original.model_copy(deep=True)
    changed.overlay.marker_radius = 20

    backup = autosave_project(changed, path)

    assert load_project(path).overlay.marker_radius == 20
    assert load_project(backup) == original
