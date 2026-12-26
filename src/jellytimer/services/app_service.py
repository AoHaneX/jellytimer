"""The application service: one object that owns every engine, the storage and the audio, without any Qt.

The UI calls it and listens to its events. ReefKit Tools drives the same object, in the running application,
through ``services.api.JellyTimerApi`` (see docs/reefkit-tools.md).
"""

from __future__ import annotations

import csv
import io
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from ..core import programs as run_states
from ..core.alarms import AlarmScheduler, Missed, Ring
from ..core.clock import Clock
from ..core.countdown import FINISHED, IDLE, PAUSED, RUNNING, Countdown
from ..core.formatting import format_duration
from ..core.programs import PhaseEnded, ProgramRun
from ..core.stopwatch import RUNNING as SW_RUNNING
from ..core.stopwatch import Stopwatch
from ..core.timers import TimerEngine, TimerItem
from ..models.alarm import Alarm
from ..models.common import ValidationError, new_id
from ..models.history import KIND_LABELS, STATUS_LABELS, HistoryEntry
from ..models.program import Program, default_programs
from ..models.settings import SHORTCUT_ACTIONS, Settings
from ..models.sound import DEFAULT_BUILTIN_ID, RETIRED_BUILTIN_IDS, SoundPlan
from ..storage.database import Database
from .audio import AudioBackend, AudioService
from .events import Event, MissedAlarms, Notice, RingEnded, RingInfo, RingStarted
from .library import SoundLibrary

log = logging.getLogger(__name__)  # "jellytimer.…": goes to the log file when diagnostics is installed
SAVE_INTERVAL_S = 5.0
_NS = 1_000_000_000
LISTENER = Callable[[Event], None]


def history_to_csv(entries: list[HistoryEntry]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["date", "type", "name", "goal", "planned_seconds", "actual_seconds", "status"])
    for e in entries:
        writer.writerow(
            [
                e.started_at.isoformat(timespec="seconds"),
                KIND_LABELS.get(e.kind, e.kind),
                _csv_safe(e.name),
                _csv_safe(e.goal),
                e.planned_s,
                e.actual_s,
                STATUS_LABELS.get(e.status, e.status),
            ]
        )
    return out.getvalue()


def _csv_safe(text: str) -> str:
    """Neutralise spreadsheet formulas in user-provided names."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


class JellyTimerService:
    def __init__(self, db: Database, clock: Clock, backend: AudioBackend, data_dir: Path) -> None:
        self.db, self.clock, self.data_dir = db, clock, data_dir
        self.listeners: list[LISTENER] = []
        self.settings = Settings.from_dict(db.kv_get("settings"))
        self.library = SoundLibrary(db, data_dir / "sounds", backend)
        self.audio = AudioService(
            backend,
            clock,
            self.library.resolve,
            lambda: self.settings.master_volume,
            lambda: self.settings.default_sound_id,
        )
        self.timers = TimerEngine(clock)
        self.stopwatch = Stopwatch(clock)
        self.runs: dict[str, ProgramRun] = {}
        self.scheduler = AlarmScheduler(clock, self.settings.missed_grace_minutes)
        self.alarms: list[Alarm] = []
        self.programs: list[Program] = []
        self.rings: dict[str, RingInfo] = {}
        self.selected_timer_id: str = ""
        self.missed_log: list[str] = []
        self.startup_lines: list[str] = []
        self._audio_owner: str | None = None
        self._storage_failing = False
        self._last_save = 0.0
        self._sw_started: datetime | None = None
        self._sw_recorded = False
        self.last_tick_ns = 0  # monotonic time of the last tick: tells an assistant that the clock really runs
        self._load()

    # --- events --------------------------------------------------------------------------------------------
    def add_listener(self, listener: LISTENER) -> None:
        self.listeners.append(listener)

    def _emit(self, event: Event) -> None:
        for listener in list(self.listeners):
            try:
                listener(event)
            except Exception:  # noqa: BLE001 - a broken listener must never stop a ring or the tick
                log.exception("Listener failed on %s", type(event).__name__)

    # --- loading / saving ----------------------------------------------------------------------------------
    def _load(self) -> None:
        if self.db.recovered_from:
            log.warning("Corrupt database moved to %s", self.db.recovered_from)
            self.startup_lines.append(
                f"La base de données était endommagée : elle a été conservée sous « {self.db.recovered_from.name} » "
                "et une nouvelle base a été créée."
            )
        for row in self.db.rows("alarms"):
            try:
                self.alarms.append(Alarm.from_dict(row))
            except ValidationError as exc:
                self.db.warnings.append(f"Alarme ignorée : {exc}")
        for row in self.db.rows("programs"):
            try:
                self.programs.append(Program.from_dict(row))
            except ValidationError as exc:
                self.db.warnings.append(f"Programme ignoré : {exc}")
        if self.db.kv_get("seeded") is None:
            self.programs = default_programs()
            for position, program in enumerate(self.programs):
                self.db.put("programs", program.id, program.to_dict(), position)
            self.db.kv_set("seeded", True)
        self.missed_log = [str(x) for x in self.db.kv_get("missed_log", []) if isinstance(x, str)][-30:]
        self._restore_active()
        for retired in RETIRED_BUILTIN_IDS:
            self._drop_references(retired)
        for warning in self.db.warnings:
            self.startup_lines.append(warning)
            log.warning(warning)
        self.db.warnings.clear()

    def save_settings(self) -> None:
        self.db.kv_set("settings", self.settings.to_dict())
        self.scheduler.grace = timedelta(minutes=self.settings.missed_grace_minutes)

    def reset_settings(self) -> None:
        self.settings = Settings(first_run_done=True, tray_hint_shown=self.settings.tray_hint_shown)
        self.save_settings()

    def _guard(self, write: Callable[[], object]) -> bool:
        """A failed write (disk full, locked file) is reported once and never stops what is ringing."""
        try:
            write()
        except sqlite3.Error as exc:
            if not self._storage_failing:
                self._storage_failing = True
                log.error("Write failed: %s", exc)
                self._emit(Notice("warning", f"Impossible d'enregistrer vos données : {exc}", toast=False))
            return False
        return True

    def _save_active(self) -> None:
        state = {
            "saved_utc": self.clock.utc(),
            "timers": self.timers.to_list(),
            "runs": [r.to_dict() for r in self.runs.values() if r.active],
            "stopwatch": self.stopwatch.to_dict(),
            "sw_started": self._sw_started.isoformat() if self._sw_started else None,
            "snoozes": self.scheduler.to_state(),
        }
        if self._guard(lambda: self.db.kv_set("active", state)):
            self._storage_failing = False  # this periodic write works again: a later failure is worth a new warning
        self._last_save = self.clock.mono_ns() / _NS

    def _restore_active(self) -> None:
        data = self.db.kv_get("active")
        if not isinstance(data, dict):
            return
        rows = [r for r in data.get("timers", []) if isinstance(r, dict)]
        for item in self.timers.restore(rows):
            self._record_timer(item, "completed")
            self.startup_lines.append(f"Le minuteur « {item.name} » s'est terminé pendant l'absence de JellyTimer.")
        for item in self.timers.items.values():
            if item.state == FINISHED:  # nothing rings for it any more: back to its full length, not stuck at zero
                self.timers.reset(item.id)
        for row in data.get("runs", []):
            try:
                run, expired = ProgramRun.from_dict(row, self.clock)
            except (KeyError, TypeError, ValueError, OverflowError, AttributeError, ValidationError):
                continue
            if expired:
                run.state = run_states.CANCELLED
                self._record_run(run, "interrupted")
                self.startup_lines.append(
                    f"La session « {run.program.name} » a été interrompue : sa phase s'est terminée pendant l'absence."
                )
            else:
                self.runs[run.id] = run
        sw = data.get("stopwatch")
        if isinstance(sw, dict) and self.stopwatch.restore(sw):
            started = data.get("sw_started")
            self._sw_started = datetime.fromisoformat(started) if isinstance(started, str) else None
            self.startup_lines.append("Le chronomètre a été restauré en pause à son dernier temps enregistré.")
        self.scheduler.restore_state(data.get("snoozes"))
        self._save_active()

    def take_startup_summary(self) -> list[str]:
        lines, self.startup_lines = self.startup_lines, []
        return lines

    # --- history -------------------------------------------------------------------------------------------
    def _add_history(self, entry: HistoryEntry) -> None:
        self._guard(lambda: self.db.history_add(entry))

    def _record_timer(self, item: TimerItem, status: str) -> None:
        if item.recorded or item.started_at is None:
            return
        item.recorded = True
        planned = item.countdown.duration_ms // 1000
        actual = planned if status == "completed" else item.countdown.elapsed_ms(self.clock) // 1000
        self._add_history(
            HistoryEntry("timer", item.name, planned, actual, status, item.started_at, program_id=item.program_id)
        )

    def _record_run(self, run: ProgramRun, status: str) -> None:
        if run.recorded:
            return
        run.recorded = True
        kind = run.program.kind if run.program.kind in ("pomodoro", "nap") else "program"
        self._add_history(
            HistoryEntry(
                kind,
                run.program.name,
                run.planned_ms // 1000,
                run.elapsed_ms() // 1000,
                status,
                run.started_at,
                run.focus_elapsed_ms() // 1000,
                run.program.id,
                goal=run.goal,
            )
        )

    def history(self, **filters: Any) -> list[HistoryEntry]:
        return self.db.history_query(**filters)

    # --- alarms --------------------------------------------------------------------------------------------
    def save_alarm(self, alarm: Alarm, rearm: bool = True) -> Alarm:
        alarm = Alarm.from_dict(alarm.to_dict())  # validate what the UI built
        if alarm.enabled and (rearm or alarm.armed_at is None):
            self.scheduler.arm(alarm)
        self.scheduler.cancel_snooze(alarm.id)
        for i, existing in enumerate(self.alarms):
            if existing.id == alarm.id:
                self.alarms[i] = alarm
                break
        else:
            self.alarms.append(alarm)
        self.db.put("alarms", alarm.id, alarm.to_dict(), self.alarms.index(alarm))
        return alarm

    def delete_alarm(self, alarm_id: str) -> None:
        self.alarms = [a for a in self.alarms if a.id != alarm_id]
        self.scheduler.cancel_snooze(alarm_id)
        self.db.delete("alarms", alarm_id)

    def duplicate_alarm(self, alarm_id: str) -> Alarm | None:
        source = next((a for a in self.alarms if a.id == alarm_id), None)
        if source is None:
            return None
        data = source.to_dict()
        data.update(id=new_id(), name=f"{source.name} (copie)", armed_at=None, last_fired=None)
        return self.save_alarm(Alarm.from_dict(data))

    def can_ring(self, alarm: Alarm) -> bool:
        """False when, switched on now, the alarm would have nothing left to ring for (all its dates are past)."""
        probe = Alarm.from_dict({**alarm.to_dict(), "enabled": True, "armed_at": None, "last_fired": None})
        self.scheduler.arm(probe)
        return self.scheduler.next_ring(probe) is not None

    def set_alarm_enabled(self, alarm_id: str, enabled: bool) -> bool:
        """Switch an alarm on or off. False (and it stays off) if it has no coming date to ring for."""
        alarm = next((a for a in self.alarms if a.id == alarm_id), None)
        if alarm is None:
            return False
        if enabled and alarm.repeat == "once" and alarm.on_date and alarm.on_date < self.clock.now().date():
            alarm.date = None  # a past one-shot is re-armed for its next occurrence
        if enabled and not self.can_ring(alarm):
            return False
        alarm.enabled = enabled
        if enabled:
            self.scheduler.arm(alarm)
        else:
            self.scheduler.cancel_snooze(alarm_id)
        self.db.put("alarms", alarm.id, alarm.to_dict(), self.alarms.index(alarm))
        return True

    def upcoming_alarms(self, limit: int = 5) -> list[tuple[datetime, Alarm]]:
        return self.scheduler.upcoming(self.alarms, limit)

    def next_alarm_of(self, alarm: Alarm) -> datetime | None:
        return self.scheduler.next_ring(alarm)

    # --- programs ------------------------------------------------------------------------------------------
    def save_program(self, program: Program) -> Program:
        program = Program.from_dict(program.to_dict())
        for i, existing in enumerate(self.programs):
            if existing.id == program.id:
                self.programs[i] = program
                break
        else:
            program.sort_order = len(self.programs)
            self.programs.append(program)
        self.db.put("programs", program.id, program.to_dict(), self.programs.index(program))
        return program

    def delete_program(self, program_id: str) -> None:
        self.programs = [p for p in self.programs if p.id != program_id]
        self.db.delete("programs", program_id)

    def duplicate_program(self, program_id: str) -> Program | None:
        source = next((p for p in self.programs if p.id == program_id), None)
        if source is None:
            return None
        data = source.to_dict()
        data.update(id=new_id(), name=f"{source.name} (copie)", favorite=False)
        return self.save_program(Program.from_dict(data))

    def move_program(self, program_id: str, delta: int) -> None:
        index = next((i for i, p in enumerate(self.programs) if p.id == program_id), None)
        if index is None or not 0 <= index + delta < len(self.programs):
            return
        self.programs[index], self.programs[index + delta] = self.programs[index + delta], self.programs[index]
        for position, program in enumerate(self.programs):
            program.sort_order = position
            self.db.put("programs", program.id, program.to_dict(), position)

    def restore_default_programs(self, kind: str | None = None) -> int:
        names = {p.name for p in self.programs}
        added = [p for p in default_programs() if p.name not in names and kind in (None, p.kind)]
        for program in added:
            program.favorite = False
            self.save_program(program)
        return len(added)

    def favorites(self) -> list[Program]:
        return [p for p in self.programs if p.favorite]

    def get_program(self, program_id: str) -> Program | None:
        return next((p for p in self.programs if p.id == program_id), None)

    def run_program(self, program_id: str, goal: str = "") -> ProgramRun | TimerItem:
        program = self.get_program(program_id)
        if program is None:
            raise KeyError(program_id)
        return self.start_program(program, goal)

    def start_program(self, program: Program, goal: str = "") -> ProgramRun | TimerItem:
        """Start a program, saved or not (the nap page starts one-off programs)."""
        if program.kind == "timer" and len(program.phases) == 1 and program.repeat == 1:
            phase = program.phases[0]
            item = self.timers.create(program.name, phase.seconds, replace(phase.sound), program.id)
            self.timers.start(item.id)
            self.selected_timer_id = item.id
            self._save_active()
            return item
        run = ProgramRun.start(program, self.clock, goal.strip()[:120])
        self.runs[run.id] = run
        self._save_active()
        return run

    # --- timers --------------------------------------------------------------------------------------------
    def create_timer(self, name: str, seconds: int, sound: SoundPlan | None = None, start: bool = True) -> TimerItem:
        if not 1 <= seconds <= 24 * 3600:
            raise ValidationError("La durée doit être comprise entre 1 seconde et 24 heures.")
        item = self.timers.create(name.strip()[:120], seconds, sound or SoundPlan(max_seconds=30))
        self.selected_timer_id = item.id
        if start:
            self.timers.start(item.id)
        self._save_active()
        return item

    def timer_action(self, timer_id: str, action: str, seconds: int = 0) -> None:
        item = self.timers.items.get(timer_id)
        if item is None:
            return
        if action == "start":
            self.timers.start(timer_id)
        elif action == "pause":
            self.timers.pause(timer_id)
        elif action == "toggle":
            self.timers.toggle(timer_id)
        elif action == "add":
            self.timers.add_time(timer_id, seconds)
        elif action in ("stop", "reset", "restart"):
            if item.state in (RUNNING, PAUSED) and item.countdown.elapsed_ms(self.clock) > 0:
                self._record_timer(item, "cancelled")
            was_running = item.state == RUNNING
            self.timers.reset(timer_id)
            if action == "restart" and was_running:
                self.timers.start(timer_id)
        elif action == "remove":
            if item.state in (RUNNING, PAUSED) and item.countdown.elapsed_ms(self.clock) > 0:
                self._record_timer(item, "cancelled")
            self.timers.remove(timer_id)
            if self.selected_timer_id == timer_id:
                self.selected_timer_id = ""
        self._save_active()

    def update_timer(self, timer_id: str, name: str, sound: SoundPlan, seconds: int | None = None) -> None:
        item = self.timers.items.get(timer_id)
        if item:
            item.name, item.sound = name.strip()[:120] or "Minuteur", sound
            if seconds and item.state == IDLE and 1 <= seconds <= 24 * 3600:
                item.countdown = Countdown(seconds * 1000)  # the duration can only change while the timer is idle
            self._save_active()

    def selected_timer(self) -> TimerItem | None:
        if self.selected_timer_id in self.timers.items:
            return self.timers.items[self.selected_timer_id]
        active = self.timers.active()
        if active:
            return active[0]
        return next(iter(self.timers.items.values()), None)

    # --- stopwatch -----------------------------------------------------------------------------------------
    def stopwatch_action(self, action: str) -> None:
        sw = self.stopwatch
        if action in ("start", "toggle") and sw.state != SW_RUNNING:
            if self._sw_recorded:
                sw.reset()  # "stop" ended and recorded a measure: starting again begins a new one
            if sw.elapsed_ms() == 0:
                self._sw_started, self._sw_recorded = self.clock.now(), False
            sw.start()
        elif action in ("pause", "toggle"):
            sw.pause()
        elif action == "lap":
            sw.lap()
        elif action == "stop":
            sw.pause()
            self._record_stopwatch("completed")
        elif action == "reset":
            self._record_stopwatch("cancelled")
            sw.reset()
            self._sw_started = None
        self._save_active()

    @property
    def stopwatch_started_at(self) -> datetime | None:
        return self._sw_started

    def delete_lap(self, index: int) -> bool:
        if not any(lap.index == index for lap in self.stopwatch.laps):
            return False
        self.stopwatch.delete_lap(index)
        self._save_active()
        return True

    def _record_stopwatch(self, status: str) -> None:
        sw = self.stopwatch
        if self._sw_recorded or sw.elapsed_ms() == 0 or self._sw_started is None:
            return
        self._sw_recorded = True
        self._add_history(
            HistoryEntry(
                "stopwatch", f"Chronomètre ({len(sw.laps)} tours)", 0, sw.elapsed_ms() // 1000, status, self._sw_started
            )
        )

    # --- program runs --------------------------------------------------------------------------------------
    def run_action(self, run_id: str, action: str) -> None:
        run = self.runs.get(run_id)
        if run is None:
            return
        if action == "toggle":
            run.toggle()
        elif action == "continue":
            run.next_phase()
        elif action == "skip":
            ended = run.skip()
            if ended:
                self._after_phase(ended, ring=False, status="interrupted")  # cut short by hand, not run to the end
        elif action in ("cancel", "reset"):
            run.cancel()
            if run.elapsed_ms() > 0:
                self._record_run(run, "cancelled")
            self.runs.pop(run_id, None)
        self._save_active()

    def _after_phase(self, ended: PhaseEnded, ring: bool, status: str = "completed") -> None:
        run = ended.run
        if not ended.has_next:
            self._record_run(run, status)
            self.runs.pop(run.id, None)
        if not ring or ended.phase.silent_end and ended.has_next:
            return
        program = run.program
        title = program.name if not run.goal else f"{program.name} — {run.goal}"
        if not ended.has_next:
            kind = "nap" if program.kind == "nap" else "program"
            snooze = int(program.params.get("snooze_min", 0)) if program.kind == "nap" else 0
            body = "Heure de se réveiller." if kind == "nap" else f"{ended.phase.label} terminée : programme achevé."
            info = RingInfo(
                new_id(),
                kind,
                title,
                body,
                ended.phase.sound,
                run.id,
                snooze,
                True,
                ended.phase.sound.max_seconds if not ended.phase.sound.silent else 0,
            )
        else:
            following = run.phases[ended.index + 1]
            body = f"{ended.phase.label} terminée. Suite : {following.label} ({format_duration(following.seconds)})."
            if not ended.auto:
                body += " Appuyez sur Continuer pour la démarrer."
            info = RingInfo(
                new_id(),
                "program",
                title,
                body,
                ended.phase.sound,
                run.id,
                0,
                not ended.auto,
                ended.phase.sound.max_seconds if not ended.phase.sound.silent else 0,
            )
        self._start_ring(info)

    # --- rings ---------------------------------------------------------------------------------------------
    def _start_ring(self, info: RingInfo) -> None:
        self.rings[info.id] = info
        if info.plan.silent:
            info.started_ns = self.clock.mono_ns()
        elif self._audio_owner is None:
            self._play(info)
        self._emit(RingStarted(info))

    def _play(self, info: RingInfo) -> None:
        self._audio_owner = info.id
        info.started_ns = self.clock.mono_ns()
        result = self.audio.play(info.id, info.plan)
        if result.message:
            self._emit(Notice("warning", result.message))

    def _end_ring(self, ring_id: str, reason: str) -> None:
        info = self.rings.pop(ring_id, None)
        if info is None:
            return
        self.audio.stop(ring_id)
        if self._audio_owner == ring_id:
            self._audio_owner = None
            following = next((r for r in self.rings.values() if not r.plan.silent and not r.started_ns), None)
            if following:
                self._play(following)
        if info.kind == "timer":
            item = self.timers.items.get(info.source_id)
            if item is not None and item.state == FINISHED:
                self.timers.reset(item.id)  # acknowledged: back to its full length, ready to start again
                self._save_active()
        self._emit(RingEnded(ring_id, reason))

    def stop_ring(self, ring_id: str) -> None:
        self._end_ring(ring_id, "stopped")

    def stop_all_rings(self) -> None:
        for ring_id in list(self.rings):
            self._end_ring(ring_id, "stopped")
        self.audio.stop_all()

    def snooze_ring(self, ring_id: str, minutes: int | None = None, seconds: int | None = None) -> None:
        """Ring again later: an alarm after ``minutes``; a timer restarts for ``seconds`` (else ``minutes``)."""
        info = self.rings.get(ring_id)
        if info is None or not info.snooze_minutes:
            return
        minutes = max(1, minutes or info.snooze_minutes)
        if info.kind == "alarm":
            alarm = next((a for a in self.alarms if a.id == info.source_id), None)
            if alarm:
                self.scheduler.snooze(alarm, minutes)
        else:
            length = min(24 * 3600, max(1, seconds or minutes * 60))
            item = self.timers.create(f"{info.title} (report)", length, replace(info.plan), "")
            self.timers.start(item.id)
        self._end_ring(ring_id, "snoozed")
        self._save_active()

    # --- the clock tick ------------------------------------------------------------------------------------
    def on_resume(self) -> None:
        """The PC woke up: running countdowns are recomputed from their UTC deadline (sleep counts as time)."""
        self.timers.resync()
        for run in self.runs.values():
            run.resync()
        if any(i.state == RUNNING for i in self.timers.items.values()) or self.runs:
            self._emit(Notice("info", "Le PC était en veille : les minuteurs ont été mis à jour.", toast=False))

    def tick(self) -> None:
        self.last_tick_ns = self.clock.mono_ns()
        # Sleep is announced by Windows (WM_POWERBROADCAST -> on_resume). It is not guessed from a gap between the UTC
        # and the monotonic clocks: that gap is just as large when the user sets the system clock forward.
        for item in self.timers.tick():
            self._record_timer(item, "completed")
            plan = item.sound
            self._start_ring(
                RingInfo(
                    new_id(),
                    "timer",
                    item.name,
                    "Minuteur terminé.",
                    plan,
                    item.id,
                    self.settings.default_snooze_minutes,
                    self.settings.own_notifications,
                    0 if plan.silent else plan.max_seconds,
                    repeat_seconds=max(1, item.countdown.duration_ms // 1000),
                )
            )
        for run in list(self.runs.values()):
            ended = run.tick()
            if ended:
                self._after_phase(ended, ring=True)

        self._tick_alarms()
        now_ns = self.clock.mono_ns()
        for ring in list(self.rings.values()):
            if not ring.started_ns:
                continue  # waiting for the ring that currently plays
            if ring.limit_s and now_ns - ring.started_ns >= ring.limit_s * _NS:
                self._end_ring(ring.id, "timeout")
            elif not ring.dialog and not self.audio.is_playing(ring.id):
                self._end_ring(ring.id, "finished")
        self.audio.tick()

        # The periodic write only refreshes the deadlines of what is counting down; every change saves by itself.
        if self.clock.mono_ns() / _NS - self._last_save >= SAVE_INTERVAL_S and self._counting():
            self._save_active()

    def _tick_alarms(self) -> None:
        rings, missed, changed = self.scheduler.tick(self.alarms)
        for alarm in changed:
            if alarm in self.alarms:
                self._guard(partial(self.db.put, "alarms", alarm.id, alarm.to_dict(), self.alarms.index(alarm)))
        for ring in rings:
            self._ring_alarm(ring)
        if missed:
            lines = [self._missed_line(m) for m in missed]
            self.missed_log = (self.missed_log + lines)[-30:]
            self._guard(lambda: self.db.kv_set("missed_log", self.missed_log))
            if not self.listeners:  # the UI is not up yet: keep them for the start-up summary
                self.startup_lines.extend(lines)
            self._emit(MissedAlarms(lines))
        if rings or missed:
            self._save_active()

    @staticmethod
    def _missed_line(missed: Missed) -> str:
        when = missed.occurrence.strftime("%d/%m %H:%M")
        extra = f" ({missed.count} fois)" if missed.count > 1 else ""
        return f"Alarme manquée : « {missed.alarm.name} » prévue le {when}{extra}"

    def _ring_alarm(self, ring: Ring) -> None:
        alarm = ring.alarm
        body = alarm.description or f"Il est {alarm.time}."
        if ring.late_seconds >= 60:
            body += f" (en retard de {ring.late_seconds // 60} min : l'ordinateur n'était pas disponible)"
        plan = replace(alarm.sound, max_seconds=alarm.ring_seconds)
        info = RingInfo(
            new_id(),
            "alarm",
            alarm.name,
            body,
            plan,
            alarm.id,
            alarm.snooze_minutes,
            True,
            0 if plan.silent else alarm.ring_seconds,
            ring.late_seconds,
        )
        self._add_history(HistoryEntry("alarm", alarm.name, 0, 0, "completed", self.clock.now()))
        self._start_ring(info)

    # --- keyboard actions ----------------------------------------------------------------------------------
    def perform(self, action: str) -> bool:
        """Run a shortcut action that does not need the UI; False when the UI must handle it."""
        if action not in SHORTCUT_ACTIONS:
            return False
        timer = self.selected_timer()
        if action == "timer_toggle":
            if timer:
                self.timer_action(timer.id, "toggle")
        elif action == "timer_reset":
            if timer:
                self.timer_action(timer.id, "reset")
        elif action == "stopwatch_toggle":
            self.stopwatch_action("toggle")
        elif action == "stopwatch_lap":
            self.stopwatch_action("lap")
        elif action == "stop_ringing":
            self.stop_all_rings()
        else:
            return False
        return True

    # --- sound references ----------------------------------------------------------------------------------
    def sound_usages(self, sound_id: str) -> list[str]:
        used: list[str] = []
        for alarm in self.alarms:
            if _mentions(alarm.to_dict(), sound_id):
                used.append(f"Alarme : {alarm.name}")
        for program in self.programs:
            if _mentions(program.to_dict(), sound_id):
                used.append(f"Programme : {program.name}")
        if self.settings.default_sound_id == sound_id:
            used.append("Son de notification par défaut")
        return used

    def delete_sound(self, sound_id: str) -> int:
        """Delete a library sound; every reference falls back to the default sound. Returns how many were changed."""
        changed = self._drop_references(sound_id)
        self.library.remove(sound_id)
        return changed

    def _drop_references(self, sound_id: str) -> int:
        changed = 0
        for alarm in list(self.alarms):
            data = alarm.to_dict()
            if _replace_sound(data, sound_id, "default"):
                self.save_alarm(Alarm.from_dict(data), rearm=False)
                changed += 1
        for program in list(self.programs):
            data = program.to_dict()
            if _replace_sound(data, sound_id, "default"):
                self.save_program(Program.from_dict(data))
                changed += 1
        for item in self.timers.items.values():
            if item.sound.sound_id == sound_id:
                item.sound.sound_id = "default"
        if self.settings.default_sound_id == sound_id:
            self.settings.default_sound_id = DEFAULT_BUILTIN_ID
            self.save_settings()
        return changed

    # --- lifecycle -----------------------------------------------------------------------------------------
    def active_summary(self) -> str:
        """One line telling what keeps JellyTimer useful in the background (tray tooltip)."""
        parts = []
        running = [i for i in self.timers.items.values() if i.state in (RUNNING, PAUSED)]
        if running or self.runs:
            parts.append(f"{len(running) + len(self.runs)} minuteur(s)/session(s)")
        nxt = self.upcoming_alarms(1)
        if nxt:
            parts.append(f"prochaine alarme {nxt[0][0].strftime('%d/%m %H:%M')}")
        return " · ".join(parts) if parts else "aucune échéance"

    def _counting(self) -> bool:
        return (
            any(i.state == RUNNING for i in self.timers.items.values())
            or any(r.state == run_states.RUNNING for r in self.runs.values())
            or self.stopwatch.state == SW_RUNNING
        )

    def has_pending_work(self) -> bool:
        return (
            bool(self.upcoming_alarms(1))
            or bool(self.runs)
            or any(i.state in (RUNNING, PAUSED) for i in self.timers.items.values())
            or self.stopwatch.state == SW_RUNNING
        )

    def shutdown(self) -> None:
        """Stop sounds and write the state; running sessions are restored by their UTC deadline."""
        self.audio.stop_all()
        for run in list(self.runs.values()):
            if run.state == run_states.WAITING:
                self._record_run(run, "interrupted")  # its finished phase still counts
                run.cancel()
        self._save_active()
        self.db.close()


def _mentions(data: Any, sound_id: str) -> bool:
    if isinstance(data, dict):
        return any((k == "sound_id" and v == sound_id) or _mentions(v, sound_id) for k, v in data.items())
    if isinstance(data, list):
        return any(_mentions(v, sound_id) for v in data)
    return False


def _replace_sound(data: Any, old: str, new: str) -> bool:
    changed = False
    if isinstance(data, dict):
        for key, value in data.items():
            if key == "sound_id" and value == old:
                data[key] = new
                changed = True
            else:
                changed = _replace_sound(value, old, new) or changed
    elif isinstance(data, list):
        for value in data:
            changed = _replace_sound(value, old, new) or changed
    return changed
