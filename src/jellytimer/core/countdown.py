"""A pausable countdown measured with the monotonic clock and mirrored by a UTC deadline.

The monotonic deadline drives the display. The UTC deadline is refreshed on every tick and is used
only to (a) restore a countdown after a restart and (b) catch up after the PC slept.
"""

from __future__ import annotations

from typing import Any

from .clock import Clock

IDLE, RUNNING, PAUSED, FINISHED = "idle", "running", "paused", "finished"
_NS_PER_MS = 1_000_000


class Countdown:
    def __init__(self, duration_ms: int) -> None:
        self.duration_ms = max(1, int(duration_ms))
        self.base_ms = self.duration_ms  # what it was set to: adding time stretches the duration, a reset goes back
        self.state = IDLE
        self._remaining_ms = self.duration_ms
        self._end_ns = 0
        self._end_utc = 0.0

    # --- reading -------------------------------------------------------------------------------------------
    def remaining_ms(self, clock: Clock) -> int:
        if self.state == RUNNING:
            return max(0, (self._end_ns - clock.mono_ns()) // _NS_PER_MS)
        return self._remaining_ms

    def elapsed_ms(self, clock: Clock) -> int:
        return max(0, self.duration_ms - self.remaining_ms(clock))

    def progress(self, clock: Clock) -> float:
        return min(1.0, self.elapsed_ms(clock) / self.duration_ms)

    # --- control -------------------------------------------------------------------------------------------
    def start(self, clock: Clock) -> None:
        if self.state == RUNNING:
            return
        if self.state in (IDLE, FINISHED):
            self._remaining_ms = self.duration_ms
        self.state = RUNNING
        self._arm(clock, self._remaining_ms)

    def pause(self, clock: Clock) -> None:
        if self.state == RUNNING:
            self._remaining_ms = self.remaining_ms(clock)
            self.state = PAUSED

    def reset(self) -> None:
        self.state = IDLE
        self.duration_ms = self.base_ms
        self._remaining_ms = self.duration_ms

    def add_ms(self, clock: Clock, delta_ms: int) -> None:
        """Add (or remove, if negative) time; the progress keeps a coherent base.

        Removing at least what is left runs the countdown out: it is running at zero, so the next tick rings it.
        """
        if self.state == FINISHED:
            return
        remaining = max(0, self.remaining_ms(clock) + delta_ms)
        if delta_ms < 0 and remaining == 0:
            self.state, self._remaining_ms = RUNNING, 0
            self._arm(clock, 0)
            return
        self.duration_ms = max(1, self.duration_ms + delta_ms, remaining)
        self._remaining_ms = remaining
        if self.state == RUNNING:
            self._arm(clock, remaining)

    def tick(self, clock: Clock) -> bool:
        """Advance the state; True exactly once, when the countdown reaches zero."""
        if self.state != RUNNING:
            return False
        remaining = self.remaining_ms(clock)
        if remaining <= 0:
            self.state, self._remaining_ms = FINISHED, 0
            return True
        self._end_utc = clock.utc() + remaining / 1000
        return False

    def resync(self, clock: Clock) -> None:
        """After a suspension: the PC slept, so the deadline is recomputed from the last UTC mirror."""
        if self.state == RUNNING:
            remaining = max(0, round((self._end_utc - clock.utc()) * 1000))
            self._end_ns = clock.mono_ns() + remaining * _NS_PER_MS

    def _arm(self, clock: Clock, remaining_ms: int) -> None:
        self._end_ns = clock.mono_ns() + remaining_ms * _NS_PER_MS
        self._end_utc = clock.utc() + remaining_ms / 1000

    # --- persistence ---------------------------------------------------------------------------------------
    def to_dict(self, clock: Clock) -> dict[str, Any]:
        return {
            "duration_ms": self.duration_ms,
            "base_ms": self.base_ms,
            "remaining_ms": self.remaining_ms(clock),
            "state": self.state,
            "end_utc": self._end_utc,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], clock: Clock) -> tuple[Countdown, bool]:
        """Rebuild a countdown; the flag is True when it should have finished while the app was closed."""
        duration = int(min(max(1, data.get("duration_ms", 1)), 24 * 3600 * 1000))
        countdown = cls(duration)
        countdown.base_ms = int(min(max(1, data.get("base_ms", duration)), 24 * 3600 * 1000))  # older saves: as is
        state = data.get("state", IDLE)
        remaining = int(min(max(0, data.get("remaining_ms", duration)), duration))
        if state == RUNNING:
            end_utc = float(data.get("end_utc", 0.0))
            left_ms = round((end_utc - clock.utc()) * 1000)
            if left_ms <= 0:
                countdown.state, countdown._remaining_ms = FINISHED, 0
                return countdown, True
            countdown.state = RUNNING
            countdown._remaining_ms = min(left_ms, duration)
            countdown._arm(clock, countdown._remaining_ms)
        elif state == PAUSED:
            countdown.state, countdown._remaining_ms = PAUSED, remaining
        elif state == FINISHED:
            countdown.state, countdown._remaining_ms = FINISHED, 0
        return countdown, False
