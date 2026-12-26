"""Stopwatch based on the high-resolution monotonic clock.

Elapsed time never depends on how often the display refreshes. The displayed resolution (1/100 or 1/1000 s)
is a formatting choice: real accuracy is bounded by the OS timer and by the delay between a click and its handling.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any

from .clock import Clock

IDLE, RUNNING, PAUSED = "idle", "running", "paused"
_NS_PER_MS = 1_000_000


@dataclass
class Lap:
    index: int
    lap_ms: int  # time of this lap alone
    total_ms: int  # cumulative time when the lap was taken


class Stopwatch:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.state = IDLE
        self.laps: list[Lap] = []
        self._base_ns = 0  # time accumulated before the current run
        self._start_ns = 0
        self._last_lap_total_ms = 0

    def elapsed_ns(self) -> int:
        if self.state == RUNNING:
            return self._base_ns + self.clock.mono_ns() - self._start_ns
        return self._base_ns

    def elapsed_ms(self) -> int:
        return self.elapsed_ns() // _NS_PER_MS

    def start(self) -> None:
        if self.state != RUNNING:
            self.state, self._start_ns = RUNNING, self.clock.mono_ns()

    def pause(self) -> None:
        if self.state == RUNNING:
            self._base_ns = self.elapsed_ns()
            self.state = PAUSED

    def toggle(self) -> None:
        self.pause() if self.state == RUNNING else self.start()

    def reset(self) -> None:
        self.state, self._base_ns, self._last_lap_total_ms = IDLE, 0, 0
        self.laps.clear()

    def lap(self) -> Lap | None:
        if self.state != RUNNING:
            return None
        total = self.elapsed_ms()
        lap = Lap(len(self.laps) + 1, total - self._last_lap_total_ms, total)
        self._last_lap_total_ms = total
        self.laps.append(lap)
        return lap

    def delete_lap(self, index: int) -> None:
        """Remove a lap; the following laps keep their own times, numbering restarts from 1."""
        self.laps = [lp for lp in self.laps if lp.index != index]
        for number, lap in enumerate(self.laps, start=1):
            lap.index = number
        self._last_lap_total_ms = self.laps[-1].total_ms if self.laps else 0

    def best_worst(self) -> tuple[int | None, int | None]:
        """Index of the best (shortest) and worst (longest) lap; None until two laps exist."""
        if len(self.laps) < 2:
            return None, None
        best = min(self.laps, key=lambda lp: lp.lap_ms)
        worst = max(self.laps, key=lambda lp: lp.lap_ms)
        return best.index, worst.index

    # --- export --------------------------------------------------------------------------------------------
    def to_csv(self, precision: str = "milli") -> str:
        from .formatting import format_stopwatch

        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["lap", "lap_time", "total_time"])
        for lap in self.laps:
            writer.writerow(
                [lap.index, format_stopwatch(lap.lap_ms, precision), format_stopwatch(lap.total_ms, precision)]
            )
        return out.getvalue()

    def to_text(self, precision: str = "milli") -> str:
        from .formatting import format_stopwatch

        lines = [f"Total {format_stopwatch(self.elapsed_ms(), precision)}"]
        lines += [
            f"Tour {lap.index}: {format_stopwatch(lap.lap_ms, precision)} (cumulé {format_stopwatch(lap.total_ms, precision)})"
            for lap in self.laps
        ]
        return "\n".join(lines)

    # --- persistence (a running stopwatch is restored paused: predictable, never counts the closed time) ----
    def to_dict(self) -> dict[str, Any]:
        return {
            "elapsed_ms": self.elapsed_ms(),
            "laps": [[lp.index, lp.lap_ms, lp.total_ms] for lp in self.laps],
            "was_running": self.state == RUNNING,
        }

    def restore(self, data: dict[str, Any]) -> bool:
        try:
            elapsed = max(0, int(data["elapsed_ms"]))
            laps = [Lap(int(a), int(b), int(c)) for a, b, c in data.get("laps", [])]
        except (KeyError, TypeError, ValueError):
            return False
        self._base_ns = elapsed * _NS_PER_MS
        self.laps = laps
        self._last_lap_total_ms = laps[-1].total_ms if laps else 0
        self.state = PAUSED if elapsed or laps else IDLE
        return bool(elapsed)
