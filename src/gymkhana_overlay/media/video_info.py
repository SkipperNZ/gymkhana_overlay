from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class VideoInfo:
    width: int
    height: int
    fps: Fraction
    duration_seconds: float
    has_audio: bool
    avg_frame_rate: Fraction | None = None
    real_frame_rate: Fraction | None = None
    frame_count: int | None = None

    @property
    def duration_ms(self) -> int:
        return round(self.duration_seconds * 1000)

    @property
    def effective_frame_count(self) -> int:
        if self.frame_count is not None and self.frame_count > 0:
            return self.frame_count
        return max(1, round(self.duration_seconds * float(self.fps)))

    @property
    def looks_vfr(self) -> bool:
        if self.avg_frame_rate is None or self.real_frame_rate is None:
            return False
        return abs(float(self.avg_frame_rate) - float(self.real_frame_rate)) > 0.01
