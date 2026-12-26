"""Assistant API: alarms (one-off, dated, weekly), their next occurrences, batches, copies and deletion."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ..core.alarms import next_occurrence
from ..models.alarm import Alarm
from ..models.common import ValidationError
from ..models.sound import SoundPlan
from .api_base import ApiBase, ApiError, int_arg, iso, norm, page_of, paged, text_arg

MAX_BATCH = 50
_WEEKDAYS = {
    "mon": 0, "lun": 0, "tue": 1, "mar": 1, "wed": 2, "mer": 2, "thu": 3, "jeu": 3,
    "fri": 4, "ven": 4, "sat": 5, "sam": 5, "sun": 6, "dim": 6,
}  # fmt: skip
_FIELDS = (
    "name", "time", "date", "dates", "days", "repeat", "description", "ring_seconds", "snooze_minutes", "enabled",
)  # fmt: skip
_SCHEDULE = ("time", "date", "dates", "days", "repeat")


def parse_days(value: Any) -> list[int]:
    """Weekdays as numbers (0 = Monday) or as names (« lundi », « Mon »…)."""
    if not isinstance(value, list):
        raise ApiError("days: a list of weekdays expected")
    days: list[int] = []
    for item in value:
        if isinstance(item, bool):
            raise ApiError("days: weekday numbers (0 = Monday) or names expected")
        if isinstance(item, int):
            number = item
        elif isinstance(item, str) and norm(item)[:3] in _WEEKDAYS:
            number = _WEEKDAYS[norm(item)[:3]]
        else:
            raise ApiError(f"days: unknown weekday {item!r}")
        if not 0 <= number <= 6:
            raise ApiError("days: weekday numbers go from 0 (Monday) to 6 (Sunday)")
        days.append(number)
    return sorted(set(days))


class AlarmsApi(ApiBase):
    def alarm_dict(self, alarm: Alarm) -> dict[str, Any]:
        s = self.service
        nxt = s.next_alarm_of(alarm)
        snoozed = s.scheduler.snoozed.get(alarm.id)
        return {
            "id": alarm.id,
            "name": alarm.name,
            "time": alarm.time,
            "date": alarm.date,
            "repeat": alarm.repeat,
            "days": alarm.days,
            "dates": alarm.dates,
            "enabled": alarm.enabled,
            "description": alarm.description,
            "ring_seconds": alarm.ring_seconds,
            "snooze_minutes": alarm.snooze_minutes,
            "sound": self.plan_dict(alarm.sound),
            "next_occurrence": iso(nxt, "minutes"),
            "snoozed_until": iso(snoozed, "minutes"),
        }

    def _alarm_of(self, ref: Any) -> Alarm:
        return self.pick(self.service.alarms, ref, "alarm", lambda a: a.id, lambda a: a.name)

    def occurrences(self, alarm: Alarm, count: int) -> list[datetime]:
        """The next ``count`` times the alarm rings, a pending snooze first."""
        s = self.service
        found: list[datetime] = []
        if alarm.id in s.scheduler.snoozed:
            found.append(s.scheduler.snoozed[alarm.id])
        if alarm.enabled:
            refs = [x for x in (alarm.armed_at, alarm.last_fired) if x is not None]
            cursor: datetime | None = max(refs) if refs else s.clock.now()
            while len(found) < count and cursor is not None:
                cursor = next_occurrence(alarm, cursor)
                if cursor is not None:
                    found.append(cursor)
        return found[:count]

    # --- reading -------------------------------------------------------------------------------------------
    def op_alarm_list(self, args: dict[str, Any]) -> dict[str, Any]:
        alarms = list(self.service.alarms)
        if "enabled" in args:
            alarms = [a for a in alarms if a.enabled == (args["enabled"] is True)]
        if args.get("query"):
            key = norm(str(args["query"]))
            alarms = [a for a in alarms if key in norm(a.name) or key in norm(a.description)]
        return paged(alarms, args, self.alarm_dict, "alarms")

    def op_alarm_get(self, args: dict[str, Any]) -> dict[str, Any]:
        alarm = self._alarm_of(args.get("id"))
        return {
            "alarm": self.alarm_dict(alarm),
            "next_occurrences": [iso(o, "minutes") for o in self.occurrences(alarm, 5)],
        }

    def op_alarm_upcoming(self, args: dict[str, Any]) -> dict[str, Any]:
        s = self.service
        limit, _ = page_of(args)
        horizon = s.clock.now() + timedelta(days=int_arg(args, "days", 1, 366, 366))
        rows: list[tuple[datetime, Alarm]] = []
        for alarm in s.alarms:
            rows += [(when, alarm) for when in self.occurrences(alarm, limit) if when <= horizon]
        rows.sort(key=lambda pair: pair[0])
        now = s.clock.now()
        return {
            "occurrences": [
                {
                    "when": iso(when, "minutes"),
                    "in_s": max(0, int((when - now).total_seconds())),
                    "alarm_id": alarm.id,
                    "name": alarm.name,
                }
                for when, alarm in rows[:limit]
            ],
            "total": len(rows),
        }

    # --- writing -------------------------------------------------------------------------------------------
    def _build(self, args: dict[str, Any], base: dict[str, Any] | None = None) -> Alarm:
        """A validated alarm from the request over ``base`` (a stored alarm), inferring ``repeat`` when it is obvious."""
        known = set(_FIELDS) | {"id", "sound", "volume", "loop", "max_seconds", "fade_in_s", "show_popup"}
        unknown = sorted(set(args) - known)
        if unknown:
            raise ApiError(f"Unknown field(s): {', '.join(unknown)}")
        data = dict(base or {"time": None})
        for key in _FIELDS:
            if key in args:
                data[key] = args[key]
        if "days" in args:
            data["days"] = parse_days(args["days"])
        if "repeat" not in args:  # « tous les lundis à 7h » needs no repeat to be understood
            if "dates" in args:
                data["repeat"] = "dates"
            elif "days" in args:
                data["repeat"] = "days"
            elif "date" in args and args["date"]:
                data["repeat"] = "once"
        if data.get("time") in (None, ""):
            raise ApiError("time: HH:MM required")
        plan = self.sound_plan(
            args, SoundPlan.from_dict(base.get("sound", {})) if base else SoundPlan(max_seconds=30, loop=True)
        )
        data["sound"] = plan.to_dict()
        if "ring_seconds" in args:
            data["ring_seconds"] = int_arg(args, "ring_seconds", 5, 3600)
        if "snooze_minutes" in args:
            data["snooze_minutes"] = int_arg(args, "snooze_minutes", 1, 180)
        if "name" in args:
            data["name"] = text_arg(args, "name", "Alarme") or "Alarme"
        try:
            alarm = Alarm.from_dict(data)
        except ValidationError as exc:
            raise ApiError(str(exc)) from exc
        return alarm

    def _check_rings(self, alarm: Alarm) -> None:
        if alarm.enabled and not self.service.can_ring(alarm):
            raise ApiError(
                f"« {alarm.name} » would never ring: its date is in the past or no day is selected.", "never_rings"
            )

    def op_alarm_create(self, args: dict[str, Any]) -> dict[str, Any]:
        warnings = self.guard_engine()
        alarm = self._build(args)
        self._check_rings(alarm)
        saved = self.service.save_alarm(alarm)
        self.ui.refresh()
        return self.with_warnings({"alarm": self.alarm_dict(saved), "created": True}, warnings)

    def op_alarm_create_many(self, args: dict[str, Any]) -> dict[str, Any]:
        raw = args.get("alarms")
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_BATCH:
            raise ApiError(f"alarms: between 1 and {MAX_BATCH} alarms expected")
        warnings = self.guard_engine()
        built: list[Alarm] = []
        for index, entry in enumerate(raw):
            if not isinstance(entry, dict):
                raise ApiError(f"alarms[{index}]: object expected")
            try:
                alarm = self._build(entry)
                self._check_rings(alarm)
            except ApiError as exc:
                raise ApiError(f"alarms[{index}]: {exc} Nothing was created.", exc.code, exc.data) from exc
            built.append(alarm)
        saved = [self.service.save_alarm(a) for a in built]  # every alarm was validated: all or none
        self.ui.refresh()
        return self.with_warnings({"created": len(saved), "alarms": [self.alarm_dict(a) for a in saved]}, warnings)

    def op_alarm_update(self, args: dict[str, Any]) -> dict[str, Any]:
        alarm = self._alarm_of(args.get("id"))
        changes = {k: v for k, v in args.items() if k != "id"}
        if not changes:
            raise ApiError("Nothing to change: give at least one field.")
        base = alarm.to_dict()
        if "enabled" in changes and changes["enabled"] is True:
            self.guard_engine()
        updated = self._build(changes, base)
        updated.id = alarm.id
        reschedule = any(k in changes for k in _SCHEDULE) or (updated.enabled and not alarm.enabled)
        if not reschedule:  # a name or a sound change must not forget what already rang
            updated.armed_at, updated.last_fired = alarm.armed_at, alarm.last_fired
        self._check_rings(updated)
        saved = self.service.save_alarm(updated, rearm=reschedule)
        self.ui.refresh()
        return {"alarm": self.alarm_dict(saved), "updated": sorted(changes)}

    def op_alarm_duplicate(self, args: dict[str, Any]) -> dict[str, Any]:
        alarm = self._alarm_of(args.get("id"))
        copy = self.service.duplicate_alarm(alarm.id)
        if copy is None:
            raise ApiError("The alarm no longer exists.", "not_found")
        if args.get("name"):
            copy.name = text_arg(args, "name", copy.name) or copy.name
            copy = self.service.save_alarm(copy, rearm=False)
        self.ui.refresh()
        return {"alarm": self.alarm_dict(copy), "created": True}

    def _enable(self, args: dict[str, Any], enabled: bool) -> dict[str, Any]:
        alarm = self._alarm_of(args.get("id"))
        warnings = self.guard_engine() if enabled else []
        if not self.service.set_alarm_enabled(alarm.id, enabled):
            raise ApiError(f"« {alarm.name} » cannot be switched on: it has no coming date to ring for.", "never_rings")
        self.ui.refresh()
        return self.with_warnings({"alarm": self.alarm_dict(alarm)}, warnings)

    def op_alarm_enable(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._enable(args, True)

    def op_alarm_disable(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._enable(args, False)

    def op_alarm_delete(self, args: dict[str, Any]) -> dict[str, Any]:
        refs = args.get("ids") if args.get("ids") is not None else [args.get("id")]
        if not isinstance(refs, list) or not 1 <= len(refs) <= MAX_BATCH:
            raise ApiError(f"ids: between 1 and {MAX_BATCH} alarms expected")
        targets = list({a.id: a for a in (self._alarm_of(ref) for ref in refs)}.values())
        preview = [self.alarm_dict(a) for a in targets]
        names = ", ".join(f"« {a.name} »" for a in targets)
        ask = self.confirmation(
            args, "delete_alarms", {"alarms": preview}, f"This deletes {len(targets)} alarm(s): {names}."
        )
        if ask:
            return ask
        for alarm in targets:
            self.service.delete_alarm(alarm.id)
        self.ui.refresh()
        return {"done": True, "deleted": preview}
