"""Events emitted by the application service (the UI turns them into windows, sounds and tray messages)."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models.sound import SoundPlan


@dataclass
class RingInfo:
    """Something that is ringing or has just rung and waits for the user."""

    id: str
    kind: str  # "alarm" | "timer" | "program" | "nap"
    title: str
    body: str
    plan: SoundPlan
    source_id: str = ""
    snooze_minutes: int = 0  # 0 = no snooze button
    dialog: bool = True  # show the identifiable ring window (False: sound and tray message only)
    limit_s: int = 30  # the ring closes by itself after this long
    late_seconds: int = 0
    started_ns: int = 0
    repeat_seconds: int = 0  # a timer: its own length, offered again as the first "restart" choice


@dataclass
class RingStarted:
    ring: RingInfo


@dataclass
class RingEnded:
    ring_id: str
    reason: str  # "stopped" | "snoozed" | "timeout" | "finished"


@dataclass
class Notice:
    level: str  # "info" | "warning"
    text: str
    toast: bool = True  # also shown as a system notification


@dataclass
class MissedAlarms:
    lines: list[str] = field(default_factory=list)


Event = RingStarted | RingEnded | Notice | MissedAlarms
