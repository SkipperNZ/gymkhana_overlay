from __future__ import annotations

from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Normalized = Annotated[float, Field(ge=0.0, le=1.0)]


def normalize_project_path(value: str) -> str:
    """Return a portable, project-relative path using POSIX separators."""
    if not value or not value.strip():
        raise ValueError("project path cannot be empty")
    if PureWindowsPath(value).is_absolute():
        raise ValueError("project paths must be relative, not Windows absolute paths")

    portable = PurePosixPath(value.replace("\\", "/"))
    if portable.is_absolute() or ".." in portable.parts:
        raise ValueError("project paths must stay inside the project directory")
    if portable == PurePosixPath("."):
        raise ValueError("project path must point to a file")
    return portable.as_posix()


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Point(DomainModel):
    x: Normalized
    y: Normalized


class Route(DomainModel):
    points: list[Point] = Field(default_factory=list)


class Checkpoint(DomainModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    s: Normalized


class SyncPoint(DomainModel):
    id: str = Field(min_length=1)
    time_ms: int = Field(ge=0)
    s: Normalized
    label: str | None = None


class MapPosition(StrEnum):
    TOP_RIGHT = "top_right"
    TOP_LEFT = "top_left"
    BOTTOM_RIGHT = "bottom_right"
    BOTTOM_LEFT = "bottom_left"
    CUSTOM = "custom"


class OverlaySettings(DomainModel):
    map_position: MapPosition = MapPosition.TOP_RIGHT
    margin_x: int = Field(default=40, ge=0)
    margin_y: int = Field(default=40, ge=0)
    map_width_ratio: float = Field(default=0.25, gt=0.0, le=1.0)
    map_opacity: float = Field(default=0.92, ge=0.0, le=1.0)
    panel_enabled: bool = True
    panel_opacity: float = Field(default=0.68, ge=0.0, le=1.0)
    panel_padding: int = Field(default=16, ge=0)
    rounded_corners: int = Field(default=16, ge=0)
    near_white_transparent: bool = False
    white_threshold: int = Field(default=245, ge=0, le=255)
    marker_radius: int = Field(default=9, ge=1)
    marker_fill: str = "#00E5FF"
    marker_outline: str = "#FFFFFF"
    marker_glow: bool = True
    progress_enabled: bool = True
    timer_enabled: bool = True
    time_precision_ms: int = Field(default=10, ge=1, le=1000)


class Track(DomainModel):
    map_path: str
    route: Route = Field(default_factory=Route)
    checkpoints: list[Checkpoint] = Field(default_factory=list)

    _portable_map_path = field_validator("map_path")(normalize_project_path)


class Video(DomainModel):
    path: str

    _portable_video_path = field_validator("path")(normalize_project_path)


class Project(DomainModel):
    version: Literal[1] = 1
    track: Track
    video: Video | None = None
    sync_points: list[SyncPoint] = Field(default_factory=list)
    overlay: OverlaySettings = Field(default_factory=OverlaySettings)
