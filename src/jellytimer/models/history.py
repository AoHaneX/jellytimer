"""History entries (one per finished, cancelled or interrupted session)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

KIND_LABELS = {
    "timer": "Minuteur",
    "stopwatch": "Chronomètre",
    "pomodoro": "Pomodoro",
    "program": "Programme",
    "nap": "Sieste",
    "alarm": "Alarme",
}
STATUS_LABELS = {"completed": "Terminée", "cancelled": "Annulée", "interrupted": "Interrompue"}


@dataclass
class HistoryEntry:
    kind: str
    name: str
    planned_s: int
    actual_s: int
    status: str
    started_at: datetime = field(default_factory=datetime.now)
    focus_s: int = 0  # time spent in concentration phases
    program_id: str = ""
    goal: str = ""
    id: int | None = None
