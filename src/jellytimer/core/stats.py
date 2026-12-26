"""Light statistics over the history (kept deliberately small: JellyTimer is not a productivity suite)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta

from ..models.history import HistoryEntry


def daily_focus_seconds(entries: Iterable[HistoryEntry], day: date) -> int:
    return sum(e.focus_s for e in entries if e.started_at.date() == day)


def weekly_focus_seconds(entries: Iterable[HistoryEntry], today: date) -> int:
    """Concentration time over the 7 days ending today (inclusive)."""
    start = today - timedelta(days=6)
    return sum(e.focus_s for e in entries if start <= e.started_at.date() <= today)


def completed_sessions(entries: Iterable[HistoryEntry]) -> int:
    return sum(1 for e in entries if e.status == "completed" and e.focus_s > 0)


def focus_by_program(entries: Iterable[HistoryEntry]) -> list[tuple[str, int]]:
    totals: dict[str, int] = defaultdict(int)
    for entry in entries:
        if entry.focus_s > 0:
            totals[entry.name] += entry.focus_s
    return sorted(totals.items(), key=lambda pair: pair[1], reverse=True)
