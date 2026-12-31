from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta


@dataclass(frozen=True, slots=True)
class Interval:
    """Runs a loop again after a fixed time."""

    seconds: float

    def __post_init__(self) -> None:
        if self.seconds < 0:
            raise ValueError("The time between two iterations cannot be negative.")

    def first(self, now: datetime) -> datetime:
        return now

    def after(self, previous: datetime, now: datetime) -> datetime:
        return max(previous + timedelta(seconds=self.seconds), now)


@dataclass(frozen=True, slots=True)
class DailyTimes:
    """Runs a loop at fixed times of each day. A time without a time zone is UTC."""

    times: tuple[time, ...]

    @classmethod
    def read(cls, value: time | Sequence[time]) -> DailyTimes:
        times = [value] if isinstance(value, time) else list(value)
        if not times:
            raise ValueError("time must contain at least one time.")
        for item in times:
            if not isinstance(item, time):
                raise TypeError(f"time must contain datetime.time objects, not {type(item).__name__}.")
        aware = {item if item.tzinfo else item.replace(tzinfo=UTC) for item in times}
        return cls(tuple(sorted(aware, key=lambda item: item.replace(tzinfo=None))))

    def first(self, now: datetime) -> datetime:
        return min(self._next(item, now) for item in self.times)

    def after(self, previous: datetime, now: datetime) -> datetime:
        return self.first(max(previous, now))

    @staticmethod
    def _next(item: time, now: datetime) -> datetime:
        day = now.astimezone(item.tzinfo).date()
        while (moment := datetime.combine(day, item).astimezone(UTC)) <= now:
            day += timedelta(days=1)
        return moment


Schedule = Interval | DailyTimes
