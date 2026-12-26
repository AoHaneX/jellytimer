"""Several simultaneous countdown timers, each with its own state, name and sound."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ..models.common import new_id
from ..models.sound import SoundPlan
from .clock import Clock
from .countdown import FINISHED, IDLE, PAUSED, RUNNING, Countdown


@dataclass
class TimerItem:
    name: str
    countdown: Countdown
    sound: SoundPlan = field(default_factory=SoundPlan)
    program_id: str = ""
    id: str = field(default_factory=new_id)
    started_at: datetime | None = None  # first start of the current session (for the history)
    recorded: bool = False  # True once the session is written to the history

    @property
    def state(self) -> str:
        return self.countdown.state


class TimerEngine:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.items: dict[str, TimerItem] = {}

    def create(self, name: str, seconds: int, sound: SoundPlan | None = None, program_id: str = "") -> TimerItem:
        item = TimerItem(name or "Minuteur", Countdown(seconds * 1000), sound or SoundPlan(), program_id)
        self.items[item.id] = item
        return item

    def remove(self, timer_id: str) -> None:
        self.items.pop(timer_id, None)

    def start(self, timer_id: str) -> None:
        item = self.items[timer_id]
        if item.state in (IDLE, FINISHED):
            item.started_at, item.recorded = self.clock.now(), False
        item.countdown.start(self.clock)

    def pause(self, timer_id: str) -> None:
        self.items[timer_id].countdown.pause(self.clock)

    def toggle(self, timer_id: str) -> None:
        if self.items[timer_id].state == RUNNING:
            self.pause(timer_id)
        else:
            self.start(timer_id)

    def reset(self, timer_id: str) -> None:
        self.items[timer_id].countdown.reset()

    def add_time(self, timer_id: str, seconds: int) -> None:
        item = self.items[timer_id]
        was_idle = item.state == IDLE
        item.countdown.add_ms(self.clock, seconds * 1000)
        if was_idle and item.state == RUNNING:  # removing a whole idle timer rings it at once, like a start would
            item.started_at, item.recorded = self.clock.now(), False

    def remaining_ms(self, timer_id: str) -> int:
        return self.items[timer_id].countdown.remaining_ms(self.clock)

    def end_time(self, timer_id: str) -> datetime | None:
        item = self.items[timer_id]
        if item.state != RUNNING:
            return None
        return self.clock.now() + timedelta(milliseconds=item.countdown.remaining_ms(self.clock))

    def active(self) -> list[TimerItem]:
        return [i for i in self.items.values() if i.state in (RUNNING, PAUSED)]

    def tick(self) -> list[TimerItem]:
        """Items that reached zero during this tick."""
        return [i for i in self.items.values() if i.countdown.tick(self.clock)]

    def resync(self) -> None:
        for item in self.items.values():
            item.countdown.resync(self.clock)

    # --- persistence ---------------------------------------------------------------------------------------
    def to_list(self) -> list[dict[str, Any]]:
        return [
            {
                "id": i.id,
                "name": i.name,
                "sound": i.sound.to_dict(),
                "program_id": i.program_id,
                "started_at": i.started_at.isoformat() if i.started_at else None,
                "recorded": i.recorded,
                "countdown": i.countdown.to_dict(self.clock),
            }
            for i in self.items.values()
        ]

    def restore(self, rows: list[dict[str, Any]]) -> list[TimerItem]:
        """Reload timers; returns those that expired while the application was closed (reported once)."""
        expired: list[TimerItem] = []
        for row in rows:
            try:
                countdown, was_expired = Countdown.from_dict(row["countdown"], self.clock)
                started = row.get("started_at")
                item = TimerItem(
                    name=str(row.get("name", "Minuteur"))[:120],
                    countdown=countdown,
                    sound=SoundPlan.from_dict(row.get("sound", {})),
                    program_id=str(row.get("program_id", "")),
                    id=str(row["id"]),
                    started_at=datetime.fromisoformat(started) if started else None,
                    recorded=bool(row.get("recorded", False)),
                )
            except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
                continue  # a damaged row must never prevent the application from starting
            self.items[item.id] = item
            if was_expired and not item.recorded:
                expired.append(item)
        return expired
