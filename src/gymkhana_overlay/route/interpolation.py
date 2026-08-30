from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass

from gymkhana_overlay.domain.models import SyncPoint
from gymkhana_overlay.domain.validation import validate_sync_points


@dataclass(frozen=True, slots=True)
class ProgressInterpolator:
    sync_points: tuple[SyncPoint, ...]
    before_progress: float = 0.0
    after_progress: float = 1.0

    def __init__(
        self,
        sync_points: Iterable[SyncPoint],
        *,
        before_progress: float = 0.0,
        after_progress: float = 1.0,
    ) -> None:
        points = validate_sync_points(sync_points)
        if len(points) < 2:
            raise ValueError("At least two sync points are required for interpolation.")
        object.__setattr__(self, "sync_points", points)
        object.__setattr__(self, "before_progress", before_progress)
        object.__setattr__(self, "after_progress", after_progress)

    @property
    def start_time_ms(self) -> int:
        return self.sync_points[0].time_ms

    @property
    def finish_time_ms(self) -> int:
        return self.sync_points[-1].time_ms

    def progress_at(self, time_ms: int | float) -> float:
        if time_ms < self.start_time_ms:
            return self.before_progress
        if time_ms > self.finish_time_ms:
            return self.after_progress

        times = [point.time_ms for point in self.sync_points]
        right = bisect_right(times, time_ms)
        if right == 0:
            return self.sync_points[0].s
        if right >= len(self.sync_points):
            return self.sync_points[-1].s

        first = self.sync_points[right - 1]
        second = self.sync_points[right]
        fraction = (time_ms - first.time_ms) / (second.time_ms - first.time_ms)
        return first.s + fraction * (second.s - first.s)

    def elapsed_ms_at(self, time_ms: int | float) -> int:
        elapsed = min(max(time_ms - self.start_time_ms, 0), self.finish_time_ms - self.start_time_ms)
        return int(round(elapsed))


def format_timer(elapsed_ms: int, precision_ms: int = 1) -> str:
    if precision_ms <= 0 or precision_ms > 1000:
        raise ValueError("Timer precision must be between 1 and 1000 ms.")
    clamped = max(0, elapsed_ms)
    rounded = int(round(clamped / precision_ms) * precision_ms)
    minutes, remainder = divmod(rounded, 60_000)
    seconds, milliseconds = divmod(remainder, 1_000)
    return f"{minutes:02d}:{seconds:02d}.{milliseconds:03d}"
