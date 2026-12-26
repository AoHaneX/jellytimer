"""Clocks. Durations use the monotonic clock, alarms use civil time, deadlines are also kept as UTC."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def mono_ns(self) -> int:
        """High-resolution monotonic time, only meaningful as a difference."""

    def now(self) -> datetime:
        """Naive local civil time (what an alarm clock shows)."""

    def utc(self) -> float:
        """Seconds since the epoch; unaffected by time-zone or DST changes."""


class SystemClock:
    def mono_ns(self) -> int:
        return time.perf_counter_ns()

    def now(self) -> datetime:
        return datetime.now()

    def utc(self) -> float:
        return time.time()


class FakeClock:
    """Deterministic clock for tests: advance time, suspend the PC, change the clock, jump DST."""

    def __init__(self, start: datetime | None = None) -> None:
        self._wall = start or datetime(2026, 1, 5, 8, 0, 0)
        self._utc = 1_800_000_000.0
        self._mono = 10**12

    def mono_ns(self) -> int:
        return self._mono

    def now(self) -> datetime:
        return self._wall

    def utc(self) -> float:
        return self._utc

    def advance(self, seconds: float) -> None:
        self._wall += timedelta(seconds=seconds)
        self._utc += seconds
        self._mono += int(seconds * 1e9)

    def suspend(self, seconds: float) -> None:
        """The PC sleeps: civil and UTC time move on, the monotonic clock does not."""
        self._wall += timedelta(seconds=seconds)
        self._utc += seconds

    def set_wall(self, value: datetime) -> None:
        """The user changes the system clock (UTC moves with it)."""
        self._utc += (value - self._wall).total_seconds()
        self._wall = value

    def dst_shift(self, hours: float) -> None:
        """Daylight-saving change: local time jumps, the UTC instant does not."""
        self._wall += timedelta(hours=hours)
