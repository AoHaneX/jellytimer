"""Stable, JSON-friendly facade over the service: the contract ReefKit Tools drives the running application with.

``JellyTimerApi.call(op, args)`` is the whole surface (``domain.action`` operations, plain dicts in and out);
``handle`` wraps it for the local channel (``platform/api_channel.py``). The facade acts on the service of the
instance that runs: it never opens the database by itself, and it never creates a second clock.

Policy (docs/reefkit-tools.md): an explicit request is the authorisation to act, so nothing asks twice. Deletions
answer ``needs_confirmation`` (and change nothing) until ``confirm=true`` comes with the call.
"""

from __future__ import annotations

import logging
import os
from datetime import timedelta
from typing import Any

from .. import __version__
from ..core.countdown import RUNNING
from ..core.timers import TimerItem
from ..models.alarm import Alarm, parse_hhmm
from ..models.common import ValidationError, new_id
from ..platform.mci import AudioError
from .api_alarms import AlarmsApi
from .api_base import ApiError, NoUi, UiPort, int_arg, iso
from .api_history import HistoryApi
from .api_sessions import SessionsApi
from .api_sounds import SoundsApi
from .app_service import JellyTimerService
from .audio import NullBackend

log = logging.getLogger(__name__)

API_VERSION = 1
MAX_PROPOSALS = 20
SETTINGS_FLAGS = ("auto_popups", "compact_on_top", "show_end_time", "system_notifications", "own_notifications")

__all__ = ["API_VERSION", "ApiError", "JellyTimerApi", "NoUi", "UiPort"]


class JellyTimerApi(SessionsApi, AlarmsApi, SoundsApi, HistoryApi):
    def __init__(self, service: JellyTimerService, ui: UiPort | None = None) -> None:
        super().__init__(service, ui)
        self._proposals: dict[str, Alarm] = {}
        self._ops = {name[3:].replace("_", ".", 1): getattr(self, name) for name in dir(self) if name.startswith("op_")}

    # --- dispatch ------------------------------------------------------------------------------------------
    def operations(self) -> list[str]:
        return sorted(self._ops)

    def call(self, op: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        handler = self._ops.get(op)
        if handler is None:
            raise ApiError(f"Unknown operation: {op}", "unknown_operation")
        if args is not None and not isinstance(args, dict):
            raise ApiError("args: object expected")
        try:
            result: dict[str, Any] = handler(dict(args or {}))
            return result
        except ApiError:
            raise
        except (ValidationError, AudioError, KeyError, TypeError, ValueError, OverflowError) as exc:
            detail = (
                f"Invalid request ({type(exc).__name__}: {exc})" if isinstance(exc, KeyError | TypeError) else str(exc)
            )
            raise ApiError(detail) from exc

    def handle(self, message: dict[str, Any]) -> dict[str, Any]:
        """One request of the local channel: ``{"api", "op", "args"}`` in, ``{"ok", "result" | "error"}`` out."""
        op = message.get("op")
        try:
            if message.get("api") != API_VERSION:
                raise ApiError(f"This JellyTimer speaks interface {API_VERSION}.", "incompatible")
            if not isinstance(op, str):
                raise ApiError("op: text expected")
            if op != "app.info" and not self.service.settings.assistant_api:
                raise ApiError(
                    "Assistants are not allowed to drive JellyTimer: switch it on in Settings, Assistants.", "disabled"
                )
            return {"ok": True, "result": self.call(op, message.get("args"))}
        except ApiError as exc:
            return {"ok": False, "error": {"code": exc.code, "message": str(exc), "data": exc.data}}
        except Exception:  # noqa: BLE001 - one broken request must never take the clock down
            log.exception("Assistant request %s failed", op)
            return {"ok": False, "error": {"code": "internal", "message": "Unexpected error; see jellytimer.log."}}

    # --- state and settings --------------------------------------------------------------------------------
    def op_app_info(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"app": "jellytimer", "version": __version__, "api": API_VERSION}

    def settings_dict(self) -> dict[str, Any]:
        s = self.service
        st = s.settings
        return {
            "master_volume": st.master_volume,
            "default_sound": {
                "id": st.default_sound_id,
                "name": s.library.name_of(st.default_sound_id),
            },
            "default_snooze_minutes": st.default_snooze_minutes,
            "stopwatch_precision": st.stopwatch_precision,
            "quick_add_minutes": list(st.quick_add_minutes),
            **{flag: getattr(st, flag) for flag in SETTINGS_FLAGS},
        }

    def op_settings_get(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"settings": self.settings_dict()}

    def op_settings_update(self, args: dict[str, Any]) -> dict[str, Any]:
        """Volume, default sound, snooze, precision, mini windows and notifications. Never autostart or shortcuts."""
        allowed = {
            "master_volume",
            "default_sound",
            "default_snooze_minutes",
            "stopwatch_precision",
            "quick_add_minutes",
        }
        allowed |= set(SETTINGS_FLAGS)
        unknown = sorted(set(args) - allowed)
        if unknown:
            raise ApiError(
                f"Not a setting an assistant may change: {', '.join(unknown)}. Allowed: {', '.join(sorted(allowed))}"
            )
        if not args:
            raise ApiError("Nothing to change: give at least one setting.")
        st = self.service.settings
        if "master_volume" in args:
            st.master_volume = int_arg(args, "master_volume", 0, 100)
        if "default_snooze_minutes" in args:
            st.default_snooze_minutes = int_arg(args, "default_snooze_minutes", 1, 180)
        if "stopwatch_precision" in args:
            if args["stopwatch_precision"] not in ("centi", "milli"):
                raise ApiError("stopwatch_precision: centi or milli expected")
            st.stopwatch_precision = args["stopwatch_precision"]
        if "quick_add_minutes" in args:
            raw = args["quick_add_minutes"]
            if not isinstance(raw, list) or not 1 <= len(raw) <= 6:
                raise ApiError("quick_add_minutes: between 1 and 6 numbers of minutes expected")
            st.quick_add_minutes = [int_arg({"v": v}, "v", 1, 600) for v in raw]
        if "default_sound" in args:
            chosen = self.sound_id(args["default_sound"])
            if chosen in ("default", "none"):
                raise ApiError("default_sound: choose a sound of the library")
            st.default_sound_id = chosen
        for flag in SETTINGS_FLAGS:
            if flag in args:
                if not isinstance(args[flag], bool):
                    raise ApiError(f"{flag}: true or false expected")
                setattr(st, flag, args[flag])
        self.service.save_settings()
        self.ui.apply_settings()
        return {"settings": self.settings_dict(), "updated": sorted(args)}

    def op_app_status(self, args: dict[str, Any]) -> dict[str, Any]:
        s = self.service
        now = s.clock.now()
        return {
            "running": True,
            "pid": os.getpid(),
            "version": __version__,
            "api": API_VERSION,
            "now": iso(now),
            "engine": {
                "running": self.ui.engine_running(),
                "audio": "unavailable" if isinstance(s.audio.backend, NullBackend) else "ok",
            },
            "window": self.ui.describe(),
            "timers": [self.timer_dict(t) for t in s.timers.active()],
            "stopwatch": self.stopwatch_dict(with_laps=False),
            "sessions": [self.run_dict(r) for r in s.runs.values() if r.active],
            "next_alarms": [
                {
                    "id": a.id,
                    "name": a.name,
                    "when": iso(when, "minutes"),
                    "in_s": max(0, int((when - now).total_seconds())),
                }
                for when, a in s.upcoming_alarms(3)
            ],
            "rings": [self.ring_dict(r) for r in s.rings.values()],
            "settings": self.settings_dict(),
            "counts": {
                "timers": len(s.timers.items),
                "alarms": len(s.alarms),
                "programs": len(s.programs),
                "sounds": len(s.library.all()),
            },
        }

    # --- the first, narrower contract (kept as it was) -----------------------------------------------------
    def _timer(self, item: TimerItem) -> dict[str, Any]:
        return self.timer_dict(item)

    def _alarm(self, alarm: Alarm) -> dict[str, Any]:
        return self.alarm_dict(alarm)

    def list_active_timers(self) -> list[dict[str, Any]]:
        return [self._timer(i) for i in self.service.timers.active()]

    def start_timer(self, name: str, seconds: int) -> dict[str, Any]:
        try:
            return self._timer(self.service.create_timer(name, int(seconds)))
        except (ValidationError, TypeError, ValueError) as exc:
            raise ApiError(str(exc)) from exc

    def _known(self, timer_id: str) -> None:
        if timer_id not in self.service.timers.items:
            raise ApiError(f"Unknown timer: {timer_id}")

    def pause_timer(self, timer_id: str) -> dict[str, Any]:
        self._known(timer_id)
        self.service.timer_action(timer_id, "pause")
        return self._timer(self.service.timers.items[timer_id])

    def resume_timer(self, timer_id: str) -> dict[str, Any]:
        self._known(timer_id)
        if self.service.timers.items[timer_id].state != RUNNING:
            self.service.timer_action(timer_id, "start")
        return self._timer(self.service.timers.items[timer_id])

    def list_alarms(self) -> list[dict[str, Any]]:
        return [self._alarm(a) for a in self.service.alarms]

    def propose_alarm(
        self, name: str, time: str, repeat: str = "once", days: list[int] | None = None, date_: str | None = None
    ) -> dict[str, Any]:
        """Validate an alarm and keep it as a pending proposal; nothing is created until it is confirmed."""
        try:
            parse_hhmm(time)
            alarm = Alarm.from_dict(
                {"name": name, "time": time, "repeat": repeat, "days": days or [], "date": date_, "armed_at": None}
            )
        except ValidationError as exc:
            raise ApiError(str(exc)) from exc
        if alarm.enabled and not self.service.can_ring(alarm):
            raise ApiError("This alarm would never ring (the date is in the past or no day is selected).")
        if len(self._proposals) >= MAX_PROPOSALS:
            self._proposals.pop(next(iter(self._proposals)))
        proposal_id = new_id()
        self._proposals[proposal_id] = alarm
        preview = Alarm.from_dict(alarm.to_dict())
        self.service.scheduler.arm(preview)
        return {"proposal_id": proposal_id, "alarm": self._alarm(preview) | {"id": None}}

    def confirm_alarm(self, proposal_id: str) -> dict[str, Any]:
        alarm = self._proposals.pop(proposal_id, None)
        if alarm is None:
            raise ApiError("Unknown or expired proposal")
        return self._alarm(self.service.save_alarm(alarm))

    def list_programs(self) -> list[dict[str, Any]]:
        return [
            {
                "id": p.id,
                "name": p.name,
                "category": p.category,
                "kind": p.kind,
                "favorite": p.favorite,
                "total_s": p.total_seconds,
            }
            for p in self.service.programs
        ]

    def run_program(self, program_id: str) -> dict[str, Any]:
        if self.service.get_program(program_id) is None:
            raise ApiError(f"Unknown program: {program_id}")
        started = self.service.run_program(program_id)
        return {"started": started.name if isinstance(started, TimerItem) else started.program.name}

    def focus_history(self, days: int = 7) -> dict[str, Any]:
        from ..core.stats import completed_sessions, daily_focus_seconds, focus_by_program, weekly_focus_seconds

        try:
            days = min(max(1, int(days)), 365)
        except (TypeError, ValueError) as exc:
            raise ApiError("days: whole number expected") from exc
        today = self.service.clock.now().date()
        entries = self.service.history(since=self.service.clock.now() - timedelta(days=days))
        return {
            "today_s": daily_focus_seconds(entries, today),
            "week_s": weekly_focus_seconds(entries, today),
            "completed_sessions": completed_sessions(entries),
            "by_program": [{"name": n, "seconds": s} for n, s in focus_by_program(entries)],
            "since": (today - timedelta(days=days)).isoformat(),
            "generated": today.isoformat(),
        }
