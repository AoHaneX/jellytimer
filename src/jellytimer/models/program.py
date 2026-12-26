"""Programs: reusable time sessions (simple timer, phase sequence, Pomodoro profile, nap)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .common import ValidationError, as_dict, get_bool, get_choice, get_int, get_str, new_id
from .sound import SILENT, SoundPlan

KINDS = ("timer", "sequence", "pomodoro", "nap")
KIND_LABELS = {"timer": "Minuteur", "sequence": "Séquence", "pomodoro": "Pomodoro", "nap": "Sieste"}
CATEGORIES = ("Pauses", "Concentration", "Siestes", "Routines", "Autres")
ICONS = {"dot": "●", "star": "★", "heart": "♥", "moon": "☾", "cup": "☕", "bolt": "⚡", "note": "♪", "leaf": "✿"}
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_PHASES = 60


@dataclass
class Phase:
    label: str = "Phase"
    seconds: int = 300
    focus: bool = False  # counts as concentration time in the statistics
    silent_end: bool = False  # no ringing at the end of this phase (e.g. nap fall-asleep margin)
    sound: SoundPlan = field(default_factory=SoundPlan)

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "seconds": self.seconds,
            "focus": self.focus,
            "silent_end": self.silent_end,
            "sound": self.sound.to_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> Phase:
        data = as_dict(raw, "phase")
        return cls(
            label=get_str(data, "label", "Phase", 80) or "Phase",
            seconds=get_int(data, "seconds", 300, 1, 24 * 3600),
            focus=get_bool(data, "focus", False),
            silent_end=get_bool(data, "silent_end", False),
            sound=SoundPlan.from_dict(data.get("sound", {})),
        )


@dataclass
class Program:
    id: str = field(default_factory=new_id)
    name: str = "Programme"
    category: str = "Autres"
    description: str = ""
    color: str = "#1bc5eb"
    icon: str = "dot"
    favorite: bool = False
    kind: str = "timer"
    phases: list[Phase] = field(default_factory=list)
    repeat: int = 1  # the phase list is played this many times
    auto_advance: bool = True
    params: dict[str, Any] = field(default_factory=dict)  # Pomodoro / nap settings kept to re-edit the program
    sort_order: int = 0

    def expanded_phases(self) -> list[Phase]:
        return [p for _ in range(self.repeat) for p in self.phases]

    @property
    def total_seconds(self) -> int:
        return sum(p.seconds for p in self.expanded_phases())

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "color": self.color,
            "icon": self.icon,
            "favorite": self.favorite,
            "kind": self.kind,
            "phases": [p.to_dict() for p in self.phases],
            "repeat": self.repeat,
            "auto_advance": self.auto_advance,
            "params": dict(self.params),
            "sort_order": self.sort_order,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> Program:
        data = as_dict(raw, "program")
        phases_raw = data.get("phases", [])
        if not isinstance(phases_raw, list) or not phases_raw or len(phases_raw) > MAX_PHASES:
            raise ValidationError(f"phases: between 1 and {MAX_PHASES} phases expected")
        color = get_str(data, "color", "#1bc5eb", 7)
        if not _COLOR.match(color):
            raise ValidationError("color: #rrggbb expected")
        params = data.get("params", {})
        if not isinstance(params, dict):
            raise ValidationError("params: object expected")
        if "snooze_min" in params:
            params = {**params, "snooze_min": get_int(params, "snooze_min", 0, 0, 60)}  # read by int() when a nap ends
        return cls(
            id=get_str(data, "id", "", 40) or new_id(),
            name=get_str(data, "name", "Programme", 120) or "Programme",
            category=get_str(data, "category", "Autres", 60) or "Autres",
            description=get_str(data, "description", "", 1000),
            color=color.lower(),
            icon=get_str(data, "icon", "dot", 8) or "dot",  # a key of ICONS or a character chosen by the user
            favorite=get_bool(data, "favorite", False),
            kind=get_choice(data, "kind", "timer", KINDS),
            phases=[Phase.from_dict(p) for p in phases_raw],
            repeat=get_int(data, "repeat", 1, 1, 99),
            auto_advance=get_bool(data, "auto_advance", True),
            params=params,
            sort_order=get_int(data, "sort_order", 0, 0, 1_000_000),
        )


def simple_timer_program(name: str, minutes: int, category: str, **extra: Any) -> Program:
    return Program(
        name=name,
        category=category,
        kind="timer",
        phases=[Phase(label=name, seconds=minutes * 60)],
        **extra,
    )


def pomodoro_program(
    name: str = "Pomodoro classique",
    focus_min: int = 25,
    short_min: int = 5,
    long_min: int = 15,
    long_every: int = 4,
    cycles: int = 4,
    auto_advance: bool = True,
    goal: str = "",
    start_sound: SoundPlan | None = None,
    end_sound: SoundPlan | None = None,
    **extra: Any,
) -> Program:
    """Build a Pomodoro program: focus, short break ..., a long break after every ``long_every`` focus phases.

    No trailing break is added after the last focus phase unless it is a long-break slot.
    """
    start_sound = start_sound or SoundPlan(sound_id="builtin:bell", max_seconds=4)
    end_sound = end_sound or SoundPlan(sound_id="default", max_seconds=10)
    phases: list[Phase] = []
    for i in range(1, cycles + 1):
        phases.append(Phase(label=f"Concentration {i}/{cycles}", seconds=focus_min * 60, focus=True, sound=end_sound))
        long_slot = i % long_every == 0
        if i == cycles and not long_slot:
            break
        phases.append(
            Phase(
                label="Pause longue" if long_slot else "Pause courte",
                seconds=(long_min if long_slot else short_min) * 60,
                sound=start_sound,
            )
        )
    params = {
        "focus_min": focus_min,
        "short_min": short_min,
        "long_min": long_min,
        "long_every": long_every,
        "cycles": cycles,
        "goal": goal,
        "start_sound": start_sound.to_dict(),
        "end_sound": end_sound.to_dict(),
    }
    return Program(
        name=name,
        category="Concentration",
        kind="pomodoro",
        phases=phases,
        auto_advance=auto_advance,
        params=params,
        **extra,
    )


def pomodoro_from_params(base: Program, params: dict[str, Any]) -> Program:
    """Rebuild a Pomodoro program from edited parameters, keeping the identity of ``base``."""
    p = as_dict(params, "params")
    built = pomodoro_program(
        name=base.name,
        focus_min=get_int(p, "focus_min", 25, 1, 240),
        short_min=get_int(p, "short_min", 5, 1, 120),
        long_min=get_int(p, "long_min", 15, 1, 240),
        long_every=get_int(p, "long_every", 4, 1, 12),
        cycles=get_int(p, "cycles", 4, 1, 24),
        auto_advance=base.auto_advance,
        goal=get_str(p, "goal", "", 120),
        start_sound=SoundPlan.from_dict(p.get("start_sound", {})),
        end_sound=SoundPlan.from_dict(p.get("end_sound", {})),
    )
    built.id, built.description, built.color, built.icon = base.id, base.description, base.color, base.icon
    built.favorite, built.category, built.sort_order = base.favorite, base.category, base.sort_order
    return built


def nap_program(
    name: str = "Sieste",
    rest_min: int = 30,
    margin_min: int = 0,
    ramp_s: int = 30,
    snooze_min: int = 0,
    sound: SoundPlan | None = None,
    **extra: Any,
) -> Program:
    """Nap: optional fall-asleep margin (silent) then the wanted rest; the alarm rings after margin + rest."""
    wake = sound or SoundPlan(sound_id="builtin:sunrise", loop=True, max_seconds=120, fade_in_s=ramp_s)
    phases: list[Phase] = []
    if margin_min > 0:
        phases.append(Phase(label="Endormissement", seconds=margin_min * 60, silent_end=True, sound=SoundPlan(SILENT)))
    phases.append(Phase(label="Repos", seconds=rest_min * 60, sound=wake))
    params = {
        "rest_min": rest_min,
        "margin_min": margin_min,
        "ramp_s": ramp_s,
        "snooze_min": snooze_min,
        "sound": wake.to_dict(),
    }
    return Program(name=name, category="Siestes", kind="nap", phases=phases, params=params, icon="moon", **extra)


def nap_from_params(base: Program, params: dict[str, Any]) -> Program:
    p = as_dict(params, "params")
    ramp = get_int(p, "ramp_s", 30, 0, 600)
    sound = SoundPlan.from_dict(p.get("sound", {}))
    sound.fade_in_s = ramp
    built = nap_program(
        name=base.name,
        rest_min=get_int(p, "rest_min", 30, 1, 600),
        margin_min=get_int(p, "margin_min", 0, 0, 120),
        ramp_s=ramp,
        snooze_min=get_int(p, "snooze_min", 0, 0, 60),
        sound=sound,
    )
    built.id, built.description, built.color, built.icon = base.id, base.description, base.color, base.icon
    built.favorite, built.category, built.sort_order = base.favorite, base.category, base.sort_order
    return built


def default_programs() -> list[Program]:
    """Editable presets created on first launch. Durations are examples, not recommendations."""
    programs: list[Program] = []
    for minutes in (5, 15, 30):  # a few timers are enough; a timer's save button makes more
        programs.append(simple_timer_program(f"Pause {minutes} min", minutes, "Pauses", icon="cup", color="#e0a030"))
    programs.append(pomodoro_program(favorite=True, icon="bolt", color="#1bc5eb"))
    for minutes, label in ((30, "30 min"), (60, "1 h"), (120, "2 h")):
        programs.append(nap_program(name=f"Sieste {label}", rest_min=minutes, color="#9a8cf0"))
    for order, program in enumerate(programs):
        program.sort_order = order
    programs[0].favorite = True
    return programs
