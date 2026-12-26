"""Alarm scheduling on civil time.

Policy (documented in docs/temps.md):
* An occurrence is identified by its local date-time and rings at most once (``Alarm.last_fired``), also when
  the clock repeats an hour at the end of daylight-saving time.
* An occurrence that is late by at most ``grace`` still rings (flagged late); an older one is reported as
  missed, never rung. Several missed occurrences of a recurring alarm are summarised in a single report.
* A forward jump of the local clock without a UTC jump is a daylight-saving change: skipped occurrences ring now.
* A backward change of the system clock re-arms the alarms that already rang "in the future".
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from ..models.alarm import Alarm
from .clock import Clock

MAX_SCAN = 400  # occurrences examined per alarm and tick (a year of daily alarms)


@dataclass
class Ring:
    alarm: Alarm
    occurrence: datetime
    late_seconds: int = 0
    snoozed: bool = False


@dataclass
class Missed:
    alarm: Alarm
    occurrence: datetime  # the latest missed occurrence
    count: int = 1


def _day_matches(alarm: Alarm, day: date) -> bool:
    weekday = day.weekday()
    if alarm.repeat == "daily":
        return True
    if alarm.repeat == "workdays":
        return weekday < 5
    if alarm.repeat == "weekend":
        return weekday >= 5
    if alarm.repeat == "days":
        return weekday in alarm.days
    return True  # "once": any day, restricted by the explicit date below


def next_occurrence(alarm: Alarm, after: datetime) -> datetime | None:
    """First occurrence strictly after ``after``; None if the alarm can never ring again."""
    at = alarm.at
    if alarm.repeat == "dates":
        later = [t for d in alarm.on_dates if (t := datetime.combine(d, at)) > after]
        return min(later) if later else None
    if alarm.repeat == "once" and alarm.on_date is not None:
        target = datetime.combine(alarm.on_date, at)
        return target if target > after else None
    for offset in range(0, 9):
        day = after.date() + timedelta(days=offset)
        if not _day_matches(alarm, day):
            continue
        candidate = datetime.combine(day, at)
        if candidate > after:
            return candidate
    return None


class AlarmScheduler:
    def __init__(self, clock: Clock, grace_minutes: int = 15) -> None:
        self.clock = clock
        self.grace = timedelta(minutes=grace_minutes)
        self.snoozed: dict[str, datetime] = {}  # alarm id -> local time the snooze ends
        self._last_utc: float | None = None
        self._last_now: datetime | None = None

    def arm(self, alarm: Alarm) -> None:
        """(Re)start the alarm from now: earlier occurrences never ring. A date-less one-shot keeps no date: it
        always means the next time its hour comes, whenever it is switched on."""
        alarm.armed_at, alarm.last_fired = self.clock.now(), None

    def next_ring(self, alarm: Alarm) -> datetime | None:
        """When this alarm will ring next (a pending snooze counts)."""
        if not alarm.enabled and alarm.id not in self.snoozed:
            return None
        candidates = []
        if alarm.id in self.snoozed:
            candidates.append(self.snoozed[alarm.id])
        refs = [x for x in (alarm.armed_at, alarm.last_fired) if x is not None]
        occurrence = next_occurrence(alarm, max(refs) if refs else self.clock.now()) if alarm.enabled else None
        if occurrence:
            candidates.append(occurrence)
        return min(candidates) if candidates else None

    def upcoming(self, alarms: Iterable[Alarm], limit: int = 5) -> list[tuple[datetime, Alarm]]:
        pairs = [(when, a) for a in alarms if (when := self.next_ring(a)) is not None]
        return sorted(pairs, key=lambda pair: pair[0])[:limit]

    def snooze(self, alarm: Alarm, minutes: int) -> datetime:
        due = self.clock.now() + timedelta(minutes=max(1, minutes))
        self.snoozed[alarm.id] = due
        return due

    def cancel_snooze(self, alarm_id: str) -> None:
        self.snoozed.pop(alarm_id, None)

    def tick(self, alarms: list[Alarm]) -> tuple[list[Ring], list[Missed], list[Alarm]]:
        """Examine the alarms; returns (rings, missed reports, alarms whose stored state changed)."""
        now, utc = self.clock.now(), self.clock.utc()
        rings: list[Ring] = []
        missed: list[Missed] = []
        changed: dict[str, Alarm] = {}

        clock_set_back = self._last_utc is not None and utc < self._last_utc - 2
        dst_jump = False
        if self._last_utc is not None and self._last_now is not None and not clock_set_back:
            dst_jump = (now - self._last_now).total_seconds() - (utc - self._last_utc) > 60
        self._last_utc, self._last_now = utc, now

        if clock_set_back:
            for alarm in alarms:
                if alarm.last_fired and alarm.last_fired > now:
                    alarm.last_fired = None
                    changed[alarm.id] = alarm
                if alarm.armed_at and alarm.armed_at > now:
                    alarm.armed_at = now
                    changed[alarm.id] = alarm
            self.snoozed = {k: min(v, now + timedelta(days=1)) for k, v in self.snoozed.items()}

        by_id = {a.id: a for a in alarms}
        for alarm_id, due in list(self.snoozed.items()):
            if due <= now:
                del self.snoozed[alarm_id]
                if alarm_id in by_id:  # a snooze rings even if a one-shot alarm was disabled when it first rang
                    rings.append(Ring(by_id[alarm_id], due, snoozed=True))

        for alarm in alarms:
            if not alarm.enabled:
                continue
            if alarm.armed_at is None:
                alarm.armed_at = now
                changed[alarm.id] = alarm
            reference = max(x for x in (alarm.armed_at, alarm.last_fired) if x is not None)
            due_list: list[datetime] = []
            occurrence = next_occurrence(alarm, reference)
            while occurrence is not None and occurrence <= now and len(due_list) < MAX_SCAN:
                due_list.append(occurrence)
                occurrence = next_occurrence(alarm, occurrence)
            if not due_list:
                if occurrence is None and (
                    (alarm.repeat == "once" and alarm.date is not None) or alarm.repeat == "dates"
                ):
                    alarm.enabled = False  # every date is in the past and none rang (clock moved): park it
                    changed[alarm.id] = alarm
                continue
            latest = due_list[-1]
            alarm.last_fired = latest
            changed[alarm.id] = alarm
            late = timedelta(0) if dst_jump else now - latest
            if late <= self.grace:
                rings.append(Ring(alarm, latest, int(late.total_seconds())))
                if len(due_list) > 1:
                    missed.append(Missed(alarm, due_list[-2], len(due_list) - 1))
            else:
                missed.append(Missed(alarm, latest, len(due_list)))
            if alarm.repeat == "once" or (alarm.repeat == "dates" and next_occurrence(alarm, latest) is None):
                alarm.enabled = False  # a one-shot, or the last of its dates
        return rings, missed, list(changed.values())

    # --- persistence of pending snoozes --------------------------------------------------------------------
    def to_state(self) -> dict[str, str]:
        return {k: v.isoformat(timespec="seconds") for k, v in self.snoozed.items()}

    def restore_state(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        for alarm_id, value in data.items():
            try:
                self.snoozed[str(alarm_id)] = datetime.fromisoformat(value)
            except (TypeError, ValueError):
                continue
