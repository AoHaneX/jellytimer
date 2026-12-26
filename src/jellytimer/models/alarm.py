"""Alarm model."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date as Date
from datetime import datetime, timedelta
from datetime import time as Time
from typing import Any

from .common import (
    ValidationError,
    as_dict,
    get_bool,
    get_choice,
    get_datetime,
    get_int,
    get_str,
    iso,
    new_id,
)
from .sound import SoundPlan

REPEATS = ("once", "dates", "daily", "days", "workdays", "weekend")
REPEAT_LABELS = {
    "once": "Une seule fois",
    "dates": "Dates précises",
    "daily": "Tous les jours",
    "days": "Certains jours",
    "workdays": "Jours ouvrés",
    "weekend": "Week-end",
}
WEEKDAYS = ("Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim")


_HHMM = re.compile(r"([0-9]{1,2}):([0-9]{1,2})")  # "7:5" is 07:05


def parse_hhmm(text: str) -> Time:
    match = _HHMM.fullmatch(text) if isinstance(text, str) else None
    try:
        if match is None:
            raise ValueError(text)
        return Time(int(match[1]), int(match[2]))
    except ValueError as exc:
        raise ValidationError("time: HH:MM expected") from exc


@dataclass
class Alarm:
    id: str = field(default_factory=new_id)
    name: str = "Alarme"
    time: str = "07:00"
    date: str | None = None  # ISO date, only meaningful for repeat == "once"
    description: str = ""
    sound: SoundPlan = field(default_factory=lambda: SoundPlan(max_seconds=30, loop=True))
    ring_seconds: int = 30
    enabled: bool = True
    repeat: str = "once"
    days: list[int] = field(default_factory=list)  # 0 = Monday, used when repeat == "days"
    dates: list[str] = field(default_factory=list)  # ISO dates, used when repeat == "dates"
    snooze_minutes: int = 5
    armed_at: datetime | None = None  # reference point: occurrences before it never ring
    last_fired: datetime | None = None  # last occurrence handled (rang or reported missed)

    @property
    def at(self) -> Time:
        return parse_hhmm(self.time)

    @property
    def on_dates(self) -> list[Date]:
        return sorted(Date.fromisoformat(d) for d in self.dates)

    @property
    def on_date(self) -> Date | None:
        return Date.fromisoformat(self.date) if self.date else None

    @property
    def is_next_occurrence(self) -> bool:
        """A one-shot whose day was not chosen: it rings the next time its hour comes. Older ones stored that day when
        they were switched on: a date that is just the next occurrence of the hour does not count as chosen."""
        if self.repeat != "once":
            return False
        if self.date is None:
            return True
        if self.armed_at is None:
            return False
        natural = self.armed_at.date() + (timedelta(days=1) if self.armed_at.time() >= self.at else timedelta(0))
        return self.on_date == natural

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "time": self.time,
            "date": self.date,
            "description": self.description,
            "sound": self.sound.to_dict(),
            "ring_seconds": self.ring_seconds,
            "enabled": self.enabled,
            "repeat": self.repeat,
            "days": list(self.days),
            "dates": list(self.dates),
            "snooze_minutes": self.snooze_minutes,
            "armed_at": iso(self.armed_at),
            "last_fired": iso(self.last_fired),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> Alarm:
        data = as_dict(raw, "alarm")
        at = parse_hhmm(get_str(data, "time", "07:00", 20))
        hhmm = f"{at.hour:02d}:{at.minute:02d}"  # always HH:MM: the editor and the sort rely on it
        raw_date = data.get("date")
        if raw_date not in (None, ""):
            try:
                Date.fromisoformat(str(raw_date))
            except ValueError as exc:
                raise ValidationError("date: ISO date expected") from exc
        days_raw = data.get("days", [])
        if not isinstance(days_raw, list) or any(isinstance(d, bool) or not isinstance(d, int) for d in days_raw):
            raise ValidationError("days: list of integers expected")
        dates_raw = data.get("dates", [])
        if not isinstance(dates_raw, list):
            raise ValidationError("dates: list of ISO dates expected")
        try:
            dates = sorted({Date.fromisoformat(str(d)).isoformat() for d in dates_raw})
        except ValueError as exc:
            raise ValidationError("dates: ISO dates expected") from exc
        alarm = cls(
            id=get_str(data, "id", "", 40) or new_id(),
            name=get_str(data, "name", "Alarme", 120) or "Alarme",
            time=hhmm,
            date=str(raw_date) if raw_date else None,
            description=get_str(data, "description", "", 1000),
            sound=SoundPlan.from_dict(data.get("sound", {})),
            ring_seconds=get_int(data, "ring_seconds", 30, 5, 3600),
            enabled=get_bool(data, "enabled", True),
            repeat=get_choice(data, "repeat", "once", REPEATS),
            days=sorted({d for d in days_raw if 0 <= d <= 6}),
            dates=dates[:366],
            snooze_minutes=get_int(data, "snooze_minutes", 5, 1, 180),
            armed_at=get_datetime(data, "armed_at"),
            last_fired=get_datetime(data, "last_fired"),
        )
        if alarm.repeat == "days" and not alarm.days:
            raise ValidationError("days: at least one weekday expected")
        if alarm.repeat == "dates" and not alarm.dates:
            raise ValidationError("dates: at least one date expected")
        return alarm
