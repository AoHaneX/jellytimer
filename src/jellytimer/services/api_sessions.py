"""Assistant API: Pomodoro, naps and programs (running sessions, and the saved program library)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from ..core import programs as run_states
from ..core.programs import ProgramRun
from ..core.timers import TimerItem
from ..models.common import ValidationError
from ..models.program import (
    Phase,
    Program,
    nap_from_params,
    nap_program,
    pomodoro_from_params,
    pomodoro_program,
)
from ..models.sound import SoundPlan
from .api_base import ApiError, int_arg, iso, norm, paged, run_key, text_arg, timer_key
from .api_timers import TimersApi

POMODORO_PARAMS = ("focus_min", "short_min", "long_min", "long_every", "cycles")
PHASE_FIELDS = {"label", "seconds", "focus", "silent_end", "sound", "volume", "loop", "max_seconds", "fade_in_s"}


class SessionsApi(TimersApi):
    # --- running sessions ----------------------------------------------------------------------------------
    def run_dict(self, run: ProgramRun) -> dict[str, Any]:
        s = self.service
        waiting = run.state == run_states.WAITING
        remaining_ms = run.phase.seconds * 1000 if waiting else run.countdown.remaining_ms(s.clock)
        later_s = sum(p.seconds for p in run.phases[run.index + 1 :])
        ends = s.clock.now() + timedelta(milliseconds=remaining_ms, seconds=later_s)
        cycle, cycles = run.cycle()
        return {
            "id": run.id,
            "program_id": run.program.id,
            "name": run.program.name,
            "type": run.program.kind,
            "state": run.state,
            "goal": run.goal,
            "phase": {
                "index": run.index + 1,
                "of": len(run.phases),
                "label": run.phase.label,
                "focus": run.phase.focus,
                "seconds": run.phase.seconds,
                "remaining_s": round(remaining_ms / 1000),
            },
            "cycle": {"current": cycle, "total": cycles},
            "planned_s": run.planned_ms // 1000,
            "elapsed_s": run.elapsed_ms() // 1000,
            "ends_at": iso(ends) if run.state == run_states.RUNNING else None,
            "started_at": iso(run.started_at),
            "popup": self.popup_info(run_key(run.id)),
        }

    def _run_of(self, args: dict[str, Any]) -> ProgramRun:
        runs = [r for r in self.service.runs.values() if r.active]
        return self.only_or_ref(runs, args, "session", lambda r: r.id, lambda r: r.program.name)

    def _started(self, started: ProgramRun | TimerItem, args: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
        """What a start returns: the session (or the timer a one-phase program becomes) and its mini window."""
        show = args.get("show_popup", True) is True
        if isinstance(started, TimerItem):
            self.present(timer_key(started.id), show)
            result: dict[str, Any] = {"started": True, "type": "timer", "timer": self.timer_dict(started)}
        else:
            self.present(run_key(started.id), show)
            result = {"started": True, "type": started.program.kind, "session": self.run_dict(started)}
        self.ui.refresh()
        return self.with_warnings(result, warnings)

    def op_session_list(self, args: dict[str, Any]) -> dict[str, Any]:
        runs = [r for r in self.service.runs.values() if r.active]
        return paged(runs, args, self.run_dict, "sessions")

    def op_session_get(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"session": self.run_dict(self._run_of(args))}

    def _saved(self, ref: Any, kinds: tuple[str, ...] | None = None) -> Program:
        pool = [p for p in self.service.programs if kinds is None or p.kind in kinds]
        return self.pick(pool, ref, "program", lambda p: p.id, lambda p: p.name)

    def _pomodoro_params(self, args: dict[str, Any]) -> dict[str, Any]:
        params: dict[str, Any] = {k: int_arg(args, k, 1, 240) for k in POMODORO_PARAMS if k in args}
        if "goal" in args:
            params["goal"] = text_arg(args, "goal", "", 120)
        for key in ("start_sound", "end_sound"):
            if args.get(key):
                params[key] = self.sound_plan({"sound": args[key]}, SoundPlan(max_seconds=10)).to_dict()
        return params

    def _pomodoro(self, args: dict[str, Any], base: Program | None) -> Program:
        """The Pomodoro described by the request over a saved profile (or the classic one); nothing is saved."""
        fresh = Program.from_dict(base.to_dict()) if base else pomodoro_program()
        if "name" in args:
            fresh.name = text_arg(args, "name", fresh.name) or fresh.name
        if "auto_advance" in args:
            fresh.auto_advance = args["auto_advance"] is True
        try:
            return pomodoro_from_params(fresh, {**fresh.params, **self._pomodoro_params(args)})
        except ValidationError as exc:
            raise ApiError(str(exc)) from exc

    def op_session_start_pomodoro(self, args: dict[str, Any]) -> dict[str, Any]:
        warnings = self.guard_engine()
        base = self._saved(args["program"], ("pomodoro",)) if args.get("program") else None
        program = self._pomodoro(args, base)
        started = self.service.start_program(program, str(program.params.get("goal", "")))
        return self._started(started, args, warnings)

    def _nap(self, args: dict[str, Any], base: Program | None) -> Program:
        fresh = Program.from_dict(base.to_dict()) if base else nap_program()
        if "name" in args:
            fresh.name = text_arg(args, "name", fresh.name) or fresh.name
        params: dict[str, Any] = {**fresh.params}
        for key, lo, hi in (("rest_min", 1, 600), ("margin_min", 0, 120), ("ramp_s", 0, 600), ("snooze_min", 0, 60)):
            if key in args:
                params[key] = int_arg(args, key, lo, hi)
        wake = SoundPlan.from_dict(params.get("sound", {}))
        if any(k in args for k in ("sound", "volume", "loop", "max_seconds")):
            wake = self.sound_plan(args, wake)
        params["sound"] = wake.to_dict()
        try:
            return nap_from_params(fresh, params)
        except ValidationError as exc:
            raise ApiError(str(exc)) from exc

    def op_session_start_nap(self, args: dict[str, Any]) -> dict[str, Any]:
        warnings = self.guard_engine()
        base = self._saved(args["program"], ("nap",)) if args.get("program") else None
        started = self.service.start_program(self._nap(args, base), "")
        result = self._started(started, args, warnings)
        if isinstance(started, ProgramRun):
            result["wake_at"] = result["session"]["ends_at"]  # fall-asleep margin and rest included
        return result

    def op_session_start_program(self, args: dict[str, Any]) -> dict[str, Any]:
        warnings = self.guard_engine()
        goal = text_arg(args, "goal", "", 120)
        if args.get("program"):
            program = self._saved(args["program"])
        else:
            program = self._sequence({**args, "type": "sequence"}, None)  # started, never saved
        started = self.service.start_program(program, goal)
        return self._started(started, args, warnings)

    def op_session_pause(self, args: dict[str, Any]) -> dict[str, Any]:
        run = self._run_of(args)
        if run.state == run_states.RUNNING:
            self.service.run_action(run.id, "toggle")
        elif run.state != run_states.PAUSED:
            raise ApiError(f"The session is {run.state}: only a running session can be paused.", "invalid_state")
        self.ui.refresh()
        return {"session": self.run_dict(run)}

    def op_session_resume(self, args: dict[str, Any]) -> dict[str, Any]:
        self.guard_engine()
        run = self._run_of(args)
        if run.state == run_states.PAUSED:
            self.service.run_action(run.id, "toggle")
        elif run.state == run_states.WAITING:
            self.service.run_action(run.id, "continue")
        if "show_popup" in args:
            self.present(run_key(run.id), args["show_popup"] is True)
        self.ui.refresh()
        return {"session": self.run_dict(run)}

    def op_session_next(self, args: dict[str, Any]) -> dict[str, Any]:
        run = self._run_of(args)
        self.service.run_action(run.id, "skip")
        self.ui.refresh()
        if run.id not in self.service.runs:
            self.ui.hide_popup(run_key(run.id))
            return {"finished": True, "name": run.program.name}
        return {"session": self.run_dict(run)}

    def op_session_stop(self, args: dict[str, Any]) -> dict[str, Any]:
        run = self._run_of(args)
        summary = self.run_dict(run)
        self.service.run_action(run.id, "cancel")
        self.ui.hide_popup(run_key(run.id))
        self.ui.refresh()
        return {"stopped": True, "session": summary}

    def op_session_popup(self, args: dict[str, Any]) -> dict[str, Any]:
        run = self._run_of(args)
        if args.get("show", True) is True:
            self.ui.show_popup(run_key(run.id))
        else:
            self.ui.hide_popup(run_key(run.id))
        return {"session": self.run_dict(run)}

    # --- program library -----------------------------------------------------------------------------------
    def program_dict(self, program: Program, detail: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": program.id,
            "name": program.name,
            "category": program.category,
            "type": program.kind,
            "favorite": program.favorite,
            "total_s": program.total_seconds,
            "phases": len(program.phases),
            "repeat": program.repeat,
        }
        if detail:
            out.update(
                description=program.description,
                color=program.color,
                icon=program.icon,
                auto_advance=program.auto_advance,
                params={k: v for k, v in program.params.items() if not isinstance(v, dict)},
                phase_list=[
                    {
                        "label": p.label,
                        "seconds": p.seconds,
                        "focus": p.focus,
                        "silent_end": p.silent_end,
                        "sound": self.plan_dict(p.sound),
                    }
                    for p in program.phases
                ],
            )
        return out

    def op_program_list(self, args: dict[str, Any]) -> dict[str, Any]:
        programs = list(self.service.programs)
        if args.get("query"):
            key = norm(str(args["query"]))
            programs = [p for p in programs if key in norm(p.name) or key in norm(p.description)]
        if args.get("type"):
            programs = [p for p in programs if p.kind == args["type"]]
        if args.get("category"):
            programs = [p for p in programs if norm(p.category) == norm(str(args["category"]))]
        if "favorite" in args:
            programs = [p for p in programs if p.favorite == (args["favorite"] is True)]
        return paged(programs, args, self.program_dict, "programs")

    def op_program_get(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"program": self.program_dict(self._saved(args.get("id")), detail=True)}

    def _phase(self, raw: Any, index: int) -> Phase:
        if not isinstance(raw, dict):
            raise ApiError(f"phases[{index}]: object expected")
        unknown = sorted(set(raw) - PHASE_FIELDS)
        if unknown:
            raise ApiError(f"phases[{index}]: unknown field(s) {', '.join(unknown)}")
        plan = self.sound_plan(raw, SoundPlan(max_seconds=10))
        try:
            return Phase(
                label=text_arg(raw, "label", "Phase", 80) or "Phase",
                seconds=int_arg(raw, "seconds", 1, 24 * 3600),
                focus=raw.get("focus") is True,
                silent_end=raw.get("silent_end") is True,
                sound=plan,
            )
        except ApiError as exc:
            raise ApiError(f"phases[{index}]: {exc}") from exc

    def _sequence(self, args: dict[str, Any], base: Program | None) -> Program:
        """A timer or a sequence of phases (a one-phase, one-time ``timer`` runs as a plain timer)."""
        raw = args.get("phases")
        if raw is None and base is None:
            raise ApiError("phases: a non-empty list of phases is required")
        data = base.to_dict() if base else {}
        if raw is not None:
            if not isinstance(raw, list) or not raw:
                raise ApiError("phases: a non-empty list of phases is required")
            data["phases"] = [self._phase(p, i).to_dict() for i, p in enumerate(raw)]
        if "repeat" in args:
            data["repeat"] = int_arg(args, "repeat", 1, 99)
        if "auto_advance" in args:
            data["auto_advance"] = args["auto_advance"] is True
        explicit = args.get("type")
        single = len(data["phases"]) == 1 and data.get("repeat", 1) == 1
        if explicit == "timer" and not single:
            raise ApiError("type: a timer program has exactly one phase and no repeat; use sequence")
        if explicit:
            kind = explicit
        elif base is not None:
            kind = "sequence" if base.kind == "timer" and not single else base.kind
        else:
            kind = "timer" if single else "sequence"
        data["kind"] = kind
        try:
            return Program.from_dict({"name": "Programme", **data})
        except ValidationError as exc:
            raise ApiError(str(exc)) from exc

    def _program_from(self, args: dict[str, Any], base: Program | None) -> Program:
        """A validated program from the request, over ``base`` when it is an edit."""
        kind = args.get("type") or (base.kind if base else "sequence")
        if kind == "pomodoro":
            built = self._pomodoro(args, base if base and base.kind == "pomodoro" else None)
        elif kind == "nap":
            built = self._nap(args, base if base and base.kind == "nap" else None)
        elif kind in ("sequence", "timer"):
            built = self._sequence(args, base if base and base.kind in ("sequence", "timer") else None)
        else:
            raise ApiError("type: sequence, timer, pomodoro or nap expected")
        data = built.to_dict()
        if "name" in args:
            data["name"] = text_arg(args, "name", "Programme", 120) or "Programme"
        for key, limit in (("category", 60), ("description", 1000), ("color", 7), ("icon", 8)):
            if key in args:
                data[key] = text_arg(args, key, "", limit)
        if "favorite" in args:
            data["favorite"] = args["favorite"] is True
        if base is not None:
            data["id"], data["sort_order"] = base.id, base.sort_order
        try:
            return Program.from_dict(data)  # one last strict pass: what is saved is what is valid
        except ValidationError as exc:
            raise ApiError(str(exc)) from exc

    def op_program_create(self, args: dict[str, Any]) -> dict[str, Any]:
        program = self._program_from(args, None)
        saved = self.service.save_program(program)
        self.ui.refresh()
        return {"created": True, "program": self.program_dict(saved, detail=True)}

    def op_program_update(self, args: dict[str, Any]) -> dict[str, Any]:
        base = self._saved(args.get("id"))
        changes = {k: v for k, v in args.items() if k != "id"}
        if not changes:
            raise ApiError("Nothing to change: give at least one field.")
        saved = self.service.save_program(self._program_from(changes, base))
        self.ui.refresh()
        return {"updated": sorted(changes), "program": self.program_dict(saved, detail=True)}

    def op_program_duplicate(self, args: dict[str, Any]) -> dict[str, Any]:
        base = self._saved(args.get("id"))
        copy = self.service.duplicate_program(base.id)
        if copy is None:
            raise ApiError("The program no longer exists.", "not_found")
        if args.get("name"):
            copy.name = text_arg(args, "name", copy.name) or copy.name
            copy = self.service.save_program(copy)
        self.ui.refresh()
        return {"created": True, "program": self.program_dict(copy)}

    def op_program_favorite(self, args: dict[str, Any]) -> dict[str, Any]:
        base = self._saved(args.get("id"))
        base.favorite = args.get("favorite", True) is True
        saved = self.service.save_program(base)
        self.ui.refresh()
        return {"program": self.program_dict(saved)}

    def op_program_delete(self, args: dict[str, Any]) -> dict[str, Any]:
        base = self._saved(args.get("id"))
        running = [r.program.name for r in self.service.runs.values() if r.program.id == base.id]
        note = " Sessions already running keep running." if running else ""
        ask = self.confirmation(
            args,
            "delete_program",
            {"program": self.program_dict(base)},
            f"This deletes the program « {base.name} ».{note}",
        )
        if ask:
            return ask
        self.service.delete_program(base.id)
        self.ui.refresh()
        return {"done": True, "deleted": self.program_dict(base)}
