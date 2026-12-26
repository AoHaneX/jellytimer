"""Running a program: a sequence of phases played one after the other (Pomodoro and nap included)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..models.common import new_id
from ..models.program import Phase, Program
from .clock import Clock
from .countdown import FINISHED, Countdown

RUNNING, PAUSED, WAITING, DONE, CANCELLED = "running", "paused", "waiting", "done", "cancelled"


@dataclass
class PhaseEnded:
    run: ProgramRun
    index: int  # the phase that just ended
    phase: Phase
    has_next: bool
    auto: bool  # the next phase started by itself


@dataclass
class ProgramRun:
    program: Program
    phases: list[Phase]
    clock: Clock
    goal: str = ""
    id: str = field(default_factory=new_id)
    index: int = 0
    state: str = RUNNING
    started_at: datetime = field(default_factory=datetime.now)
    done_ms: int = 0  # elapsed time of the phases already ended
    focus_ms: int = 0  # part of done_ms spent in concentration phases
    recorded: bool = False
    countdown: Countdown = field(init=False)

    @classmethod
    def start(cls, program: Program, clock: Clock, goal: str = "") -> ProgramRun:
        phases = program.expanded_phases()
        run = cls(program=program, phases=phases, clock=clock, goal=goal, started_at=clock.now())
        run._begin_phase(0)
        return run

    # --- reading -------------------------------------------------------------------------------------------
    @property
    def phase(self) -> Phase:
        return self.phases[self.index]

    @property
    def on_last_phase(self) -> bool:
        return self.index + 1 >= len(self.phases)

    @property
    def planned_ms(self) -> int:
        return sum(p.seconds for p in self.phases) * 1000

    @property
    def active(self) -> bool:
        return self.state in (RUNNING, PAUSED, WAITING)

    def elapsed_ms(self) -> int:
        current = self.countdown.elapsed_ms(self.clock) if self.state in (RUNNING, PAUSED) else 0
        return self.done_ms + current

    def focus_elapsed_ms(self) -> int:
        current = self.countdown.elapsed_ms(self.clock) if self.phase.focus and self.state in (RUNNING, PAUSED) else 0
        return self.focus_ms + current

    def cycle(self) -> tuple[int, int]:
        """(current concentration cycle, total concentration cycles) for the Pomodoro display."""
        total = sum(1 for p in self.phases if p.focus)
        current = sum(1 for p in self.phases[: self.index + 1] if p.focus)
        return max(current, 1 if total else 0), total

    # --- control -------------------------------------------------------------------------------------------
    def _begin_phase(self, index: int, run_now: bool = True) -> None:
        self.index = index
        self.countdown = Countdown(self.phase.seconds * 1000)
        self.state = RUNNING if run_now else WAITING
        if run_now:
            self.countdown.start(self.clock)

    def pause(self) -> None:
        if self.state == RUNNING:
            self.countdown.pause(self.clock)
            self.state = PAUSED

    def resume(self) -> None:
        if self.state == PAUSED:
            self.countdown.start(self.clock)
            self.state = RUNNING

    def toggle(self) -> None:
        self.pause() if self.state == RUNNING else self.resume()

    def _close_phase(self) -> None:
        elapsed = (
            self.countdown.elapsed_ms(self.clock) if self.countdown.state != FINISHED else self.phase.seconds * 1000
        )
        self.done_ms += elapsed
        if self.phase.focus:
            self.focus_ms += elapsed

    def tick(self) -> PhaseEnded | None:
        if self.state != RUNNING or not self.countdown.tick(self.clock):
            return None
        return self._advance(skipped=False)

    def skip(self) -> PhaseEnded | None:
        """Jump to the next phase now (also leaves the waiting state)."""
        if self.state == WAITING:
            return self.next_phase()
        if self.state in (RUNNING, PAUSED):
            return self._advance(skipped=True)
        return None

    def _advance(self, skipped: bool) -> PhaseEnded:
        ended_index, ended = self.index, self.phase
        self._close_phase()
        has_next = ended_index + 1 < len(self.phases)
        if not has_next:
            self.state = DONE
            return PhaseEnded(self, ended_index, ended, False, False)
        auto = self.program.auto_advance or skipped
        self._begin_phase(ended_index + 1, run_now=auto)
        return PhaseEnded(self, ended_index, ended, True, auto)

    def next_phase(self) -> PhaseEnded | None:
        """Leave the waiting state and start the prepared next phase."""
        if self.state != WAITING:
            return None
        self.countdown.start(self.clock)
        self.state = RUNNING
        return None

    def cancel(self) -> None:
        if self.active:
            if self.state in (RUNNING, PAUSED):
                self._close_phase()
            self.state = CANCELLED

    def resync(self) -> None:
        self.countdown.resync(self.clock)

    # --- persistence ---------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "program": self.program.to_dict(),
            "goal": self.goal,
            "index": self.index,
            "state": self.state,
            "started_at": self.started_at.isoformat(),
            "done_ms": self.done_ms,
            "focus_ms": self.focus_ms,
            "countdown": self.countdown.to_dict(self.clock),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], clock: Clock) -> tuple[ProgramRun, bool]:
        """Rebuild a run; the flag is True when its running phase expired while the application was closed."""
        program = Program.from_dict(data["program"])
        phases = program.expanded_phases()
        index = min(max(0, int(data["index"])), len(phases) - 1)
        run = cls(
            program=program,
            phases=phases,
            clock=clock,
            goal=str(data.get("goal", ""))[:120],
            id=str(data["id"]),
            index=index,
            started_at=datetime.fromisoformat(data["started_at"]),
            done_ms=max(0, int(data.get("done_ms", 0))),
            focus_ms=max(0, int(data.get("focus_ms", 0))),
        )
        run.countdown, expired = Countdown.from_dict(data["countdown"], clock)
        run.state = data.get("state", PAUSED) if data.get("state") in (RUNNING, PAUSED, WAITING) else PAUSED
        if run.state == RUNNING and run.countdown.state != "running":
            run.state = PAUSED
        return run, expired
