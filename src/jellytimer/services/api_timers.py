"""Assistant API: timers, stopwatch and rings (what is ringing now)."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from ..core.countdown import FINISHED, IDLE, PAUSED, RUNNING
from ..core.formatting import format_stopwatch
from ..core.stopwatch import IDLE as SW_IDLE
from ..core.stopwatch import RUNNING as SW_RUNNING
from ..core.timers import TimerItem
from ..models.sound import SoundPlan
from .api_base import (
    STOPWATCH_KEY,
    ApiBase,
    ApiError,
    int_arg,
    iso,
    paged,
    text_arg,
    timer_key,
)
from .events import RingInfo

MAX_TIMER_S = 24 * 3600
TIMER_STATES = ("all", "active", "idle", "running", "paused", "finished")


class TimersApi(ApiBase):
    # --- timers --------------------------------------------------------------------------------------------
    def timer_dict(self, item: TimerItem) -> dict[str, Any]:
        s = self.service
        return {
            "id": item.id,
            "name": item.name,
            "state": item.state,
            "duration_s": item.countdown.duration_ms // 1000,
            "remaining_s": round(s.timers.remaining_ms(item.id) / 1000),
            "ends_at": iso(s.timers.end_time(item.id)),
            "sound": self.plan_dict(item.sound),
            "popup": self.popup_info(timer_key(item.id)),
        }

    def _timer_of(self, args: dict[str, Any]) -> TimerItem:
        items = list(self.service.timers.items.values())
        return self.pick(items, args.get("id"), "timer", lambda t: t.id, lambda t: t.name)

    def _timer_result(self, item: TimerItem, **extra: Any) -> dict[str, Any]:
        return {"timer": self.timer_dict(item), **extra}

    def op_timer_list(self, args: dict[str, Any]) -> dict[str, Any]:
        state = args.get("state", "all")
        if state not in TIMER_STATES:
            raise ApiError(f"state: one of {', '.join(TIMER_STATES)} expected")
        items = list(self.service.timers.items.values())
        if state == "active":
            items = [i for i in items if i.state in (RUNNING, PAUSED)]
        elif state != "all":
            items = [i for i in items if i.state == state]
        return paged(items, args, self.timer_dict, "timers")

    def op_timer_get(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._timer_result(self._timer_of(args))

    def op_timer_create(self, args: dict[str, Any]) -> dict[str, Any]:
        start = args.get("start", True) is True
        warnings = self.guard_engine() if start else []
        seconds = int_arg(args, "seconds", 1, MAX_TIMER_S)
        plan = self.sound_plan(args, SoundPlan(max_seconds=30))
        item = self.service.create_timer(text_arg(args, "name", "Minuteur") or "Minuteur", seconds, plan, start=start)
        self.present(timer_key(item.id), args.get("show_popup", True) is True)
        self.ui.refresh()
        return self.with_warnings(self._timer_result(item, created=True), warnings)

    def _start_timer(self, args: dict[str, Any], popup_default: bool, restart: bool = False) -> dict[str, Any]:
        warnings = self.guard_engine()
        item = self._timer_of(args)
        if restart and item.state != IDLE:
            self.service.timer_action(item.id, "reset")
        if item.state != RUNNING:
            self.service.timer_action(item.id, "start")
        if popup_default or "show_popup" in args:
            self.present(timer_key(item.id), args.get("show_popup", popup_default) is True)
        self.ui.refresh()
        return self.with_warnings(self._timer_result(item), warnings)

    def op_timer_start(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._start_timer(args, popup_default=True)

    def op_timer_resume(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._start_timer(args, popup_default=False)  # a window closed by hand is not forced open again

    def op_timer_restart(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._start_timer(args, popup_default=True, restart=True)

    def op_timer_pause(self, args: dict[str, Any]) -> dict[str, Any]:
        item = self._timer_of(args)
        if item.state == RUNNING:
            self.service.timer_action(item.id, "pause")
        elif item.state != PAUSED:
            raise ApiError(f"The timer is {item.state}: only a running timer can be paused.", "invalid_state")
        self.ui.refresh()
        return self._timer_result(item)

    def op_timer_stop(self, args: dict[str, Any]) -> dict[str, Any]:
        """Stop and close, like the « Arrêter » button of the mini window: the timer goes back to its full length."""
        item = self._timer_of(args)
        self.service.timer_action(item.id, "stop")
        self.ui.hide_popup(timer_key(item.id))
        self.ui.refresh()
        return self._timer_result(item)

    def op_timer_reset(self, args: dict[str, Any]) -> dict[str, Any]:
        item = self._timer_of(args)
        self.service.timer_action(item.id, "reset")
        self.ui.refresh()
        return self._timer_result(item)

    def op_timer_add_time(self, args: dict[str, Any]) -> dict[str, Any]:
        item = self._timer_of(args)
        seconds = int_arg(args, "seconds", -MAX_TIMER_S, MAX_TIMER_S)
        if seconds == 0:
            raise ApiError("seconds: a non-zero number is expected (negative removes time).")
        if item.state == FINISHED:
            raise ApiError("The timer has finished: restart it first.", "invalid_state")
        self.service.timer_action(item.id, "add", seconds)
        self.ui.refresh()
        return self._timer_result(item)

    def op_timer_update(self, args: dict[str, Any]) -> dict[str, Any]:
        item = self._timer_of(args)
        if item.state == FINISHED and "seconds" in args:
            raise ApiError("The timer has finished: restart it before changing its length.", "invalid_state")
        plan = self.sound_plan(args, item.sound)
        name = text_arg(args, "name", item.name) or item.name
        seconds = int_arg(args, "seconds", 1, MAX_TIMER_S) if "seconds" in args else None
        self.service.update_timer(item.id, name, plan, seconds if item.state == IDLE else None)
        if seconds is not None and item.state in (RUNNING, PAUSED):
            delta = seconds - item.countdown.duration_ms // 1000
            if delta:
                self.service.timer_action(item.id, "add", delta)  # the remaining time moves by the same amount
        self.ui.refresh()
        return self._timer_result(item)

    def op_timer_delete(self, args: dict[str, Any]) -> dict[str, Any]:
        item = self._timer_of(args)
        preview = self.timer_dict(item)
        ask = self.confirmation(args, "delete_timer", {"timer": preview}, f"This deletes the timer « {item.name} ».")
        if ask:
            return ask
        self.service.timer_action(item.id, "remove")
        self.ui.hide_popup(timer_key(item.id))
        self.ui.refresh()
        return {"done": True, "deleted": preview}

    def op_timer_popup(self, args: dict[str, Any]) -> dict[str, Any]:
        item = self._timer_of(args)
        key = timer_key(item.id)
        if args.get("show", True) is True:
            self.ui.show_popup(key)
        else:
            self.ui.hide_popup(key)
        return self._timer_result(item)

    # --- stopwatch -----------------------------------------------------------------------------------------
    def stopwatch_dict(self, with_laps: bool = True) -> dict[str, Any]:
        s = self.service
        sw = s.stopwatch
        precision = s.settings.stopwatch_precision
        best, worst = sw.best_worst()
        out: dict[str, Any] = {
            "state": sw.state,
            "elapsed_ms": sw.elapsed_ms(),
            "elapsed": format_stopwatch(sw.elapsed_ms(), precision),
            "lap_count": len(sw.laps),
            "best_lap": best,
            "worst_lap": worst,
            "started_at": iso(s.stopwatch_started_at),
            "popup": self.popup_info(STOPWATCH_KEY),
        }
        if with_laps:
            out["laps"] = [
                {
                    "index": lap.index,
                    "lap_ms": lap.lap_ms,
                    "total_ms": lap.total_ms,
                    "lap": format_stopwatch(lap.lap_ms, precision),
                    "total": format_stopwatch(lap.total_ms, precision),
                }
                for lap in sw.laps[-500:]
            ]
        return out

    def op_stopwatch_get(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"stopwatch": self.stopwatch_dict()}

    def _stopwatch(self, action: str, args: dict[str, Any], popup: bool = False) -> dict[str, Any]:
        self.service.stopwatch_action(action)
        if popup:
            self.present(STOPWATCH_KEY, args.get("show_popup", True) is True)
        self.ui.refresh()
        return {"stopwatch": self.stopwatch_dict()}

    def op_stopwatch_start(self, args: dict[str, Any]) -> dict[str, Any]:
        warnings = self.guard_engine()
        if self.service.stopwatch.state == SW_RUNNING:
            return self.with_warnings({"stopwatch": self.stopwatch_dict()}, warnings)
        return self.with_warnings(self._stopwatch("start", args, popup=True), warnings)

    def op_stopwatch_resume(self, args: dict[str, Any]) -> dict[str, Any]:
        if self.service.stopwatch.state != SW_RUNNING:
            self.guard_engine()
        return self._stopwatch("start", args, popup="show_popup" in args)

    def op_stopwatch_pause(self, args: dict[str, Any]) -> dict[str, Any]:
        if self.service.stopwatch.state != SW_RUNNING:
            raise ApiError("The stopwatch is not running.", "invalid_state")
        return self._stopwatch("pause", args)

    def op_stopwatch_stop(self, args: dict[str, Any]) -> dict[str, Any]:
        if self.service.stopwatch.state == SW_IDLE:
            raise ApiError("The stopwatch is not started.", "invalid_state")
        return self._stopwatch("stop", args)

    def op_stopwatch_reset(self, args: dict[str, Any]) -> dict[str, Any]:
        result = self._stopwatch("reset", args)
        self.ui.hide_popup(STOPWATCH_KEY)
        return result

    def op_stopwatch_lap(self, args: dict[str, Any]) -> dict[str, Any]:
        if self.service.stopwatch.state != SW_RUNNING:
            raise ApiError("Laps can only be recorded while the stopwatch runs.", "invalid_state")
        return self._stopwatch("lap", args)

    def op_stopwatch_delete_lap(self, args: dict[str, Any]) -> dict[str, Any]:
        index = int_arg(args, "index", 1, 1_000_000)
        if not self.service.delete_lap(index):
            raise ApiError(f"There is no lap {index}.", "not_found")
        self.ui.refresh()
        return {"stopwatch": self.stopwatch_dict()}

    def op_stopwatch_popup(self, args: dict[str, Any]) -> dict[str, Any]:
        if args.get("show", True) is True:
            self.ui.show_popup(STOPWATCH_KEY)
        else:
            self.ui.hide_popup(STOPWATCH_KEY)
        return {"stopwatch": self.stopwatch_dict(with_laps=False)}

    def op_stopwatch_export(self, args: dict[str, Any]) -> dict[str, Any]:
        """The laps as text; ReefKit Tools writes them to a file it has checked."""
        fmt = args.get("format", "csv")
        sw = self.service.stopwatch
        precision = self.service.settings.stopwatch_precision
        if fmt == "csv":
            content = sw.to_csv(precision)
        elif fmt == "text":
            content = sw.to_text(precision)
        elif fmt == "json":
            content = json.dumps(self.stopwatch_dict(), ensure_ascii=False, indent=2)
        else:
            raise ApiError("format: csv, json or text expected")
        return {"format": fmt, "laps": len(sw.laps), "content": content}

    # --- rings ---------------------------------------------------------------------------------------------
    def ring_dict(self, ring: RingInfo) -> dict[str, Any]:
        s = self.service
        elapsed = (s.clock.mono_ns() - ring.started_ns) // 1_000_000_000 if ring.started_ns else 0
        return {
            "id": ring.id,
            "type": ring.kind,
            "title": ring.title,
            "message": ring.body,
            "source_id": ring.source_id,
            "can_snooze": ring.snooze_minutes > 0,
            "snooze_minutes": ring.snooze_minutes,
            "playing": s.audio.is_playing(ring.id),
            "ringing_for_s": elapsed,
            "sound": self.plan_dict(ring.plan),
        }

    def op_ring_list(self, args: dict[str, Any]) -> dict[str, Any]:
        return paged(list(self.service.rings.values()), args, self.ring_dict, "rings")

    def op_ring_stop(self, args: dict[str, Any]) -> dict[str, Any]:
        s = self.service
        if args.get("all") is True:
            stopped = len(s.rings)
            s.stop_all_rings()
        else:
            ring = self.only_or_ref(list(s.rings.values()), args, "ring", lambda r: r.id, lambda r: r.title)
            s.stop_ring(ring.id)
            stopped = 1
        self.ui.refresh()
        return {"stopped": stopped, "rings": len(s.rings)}

    def op_ring_snooze(self, args: dict[str, Any]) -> dict[str, Any]:
        s = self.service
        ring = self.only_or_ref(list(s.rings.values()), args, "ring", lambda r: r.id, lambda r: r.title)
        if ring.snooze_minutes <= 0:
            raise ApiError(f"« {ring.title} » cannot be snoozed.", "not_snoozable")
        minutes = int_arg(args, "minutes", 1, 600, ring.snooze_minutes) if "seconds" not in args else None
        seconds = int_arg(args, "seconds", 1, MAX_TIMER_S) if "seconds" in args else None
        if ring.kind == "alarm":
            minutes = minutes if minutes is not None else max(1, (seconds or 60) // 60)
            if minutes > 180:
                raise ApiError("minutes: an alarm can be snoozed for 180 minutes at most.")
            delay = timedelta(minutes=minutes)
            s.snooze_ring(ring.id, minutes=minutes)
        else:
            delay = timedelta(seconds=seconds if seconds is not None else (minutes or 1) * 60)
            s.snooze_ring(ring.id, minutes=minutes, seconds=seconds)
        self.ui.refresh()
        return {"snoozed": True, "delay_s": int(delay.total_seconds()), "until": iso(s.clock.now() + delay)}
