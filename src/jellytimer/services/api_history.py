"""Assistant API: history (filtered, paged), focus statistics, period comparison and export."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from typing import Any

from ..core.stats import completed_sessions, daily_focus_seconds, focus_by_program, weekly_focus_seconds
from ..models.history import KIND_LABELS, STATUS_LABELS, HistoryEntry
from .api_base import ApiBase, ApiError, int_arg, iso, norm, paged
from .app_service import history_to_csv

EXPORT_LIMIT = 20_000
DAILY_DETAIL_DAYS = 92  # a longer period is summarised by program only: a long list of days costs tokens
KINDS = tuple(KIND_LABELS)
STATUSES = tuple(STATUS_LABELS)


def parse_when(value: Any, key: str, end: bool = False) -> datetime:
    """An ISO date (« 2026-01-05 », the whole day) or date-time."""
    if not isinstance(value, str) or not value.strip():
        raise ApiError(f"{key}: ISO date or date-time expected")
    try:
        if len(value.strip()) <= 10:
            day = date.fromisoformat(value.strip())
            return datetime.combine(day, time(23, 59, 59) if end else time(0, 0))
        return datetime.fromisoformat(value.strip()).replace(tzinfo=None)
    except ValueError as exc:
        raise ApiError(f"{key}: ISO date or date-time expected") from exc


class HistoryApi(ApiBase):
    def entry_dict(self, entry: HistoryEntry) -> dict[str, Any]:
        return {
            "id": entry.id,
            "type": entry.kind,
            "name": entry.name,
            "goal": entry.goal,
            "status": entry.status,
            "started_at": iso(entry.started_at),
            "planned_s": entry.planned_s,
            "actual_s": entry.actual_s,
            "focus_s": entry.focus_s,
            "program_id": entry.program_id,
        }

    def _entries(self, args: dict[str, Any]) -> list[HistoryEntry]:
        kind, status = args.get("type"), args.get("status")
        if kind is not None and kind not in KINDS:
            raise ApiError(f"type: one of {', '.join(KINDS)} expected")
        if status is not None and status not in STATUSES:
            raise ApiError(f"status: one of {', '.join(STATUSES)} expected")
        since = parse_when(args["since"], "since") if args.get("since") else None
        until = parse_when(args["until"], "until", end=True) if args.get("until") else None
        if since and until and until < since:
            raise ApiError("until must not be before since")
        entries = self.service.history(
            kind=kind, since=since, until=until, text=str(args.get("text", "")).strip(), limit=EXPORT_LIMIT
        )
        if status:
            entries = [e for e in entries if e.status == status]
        if args.get("goal"):
            goal = norm(str(args["goal"]))
            entries = [e for e in entries if goal in norm(e.goal)]
        return entries

    def op_history_list(self, args: dict[str, Any]) -> dict[str, Any]:
        out = paged(self._entries(args), args, self.entry_dict, "entries")
        return out

    def op_history_export(self, args: dict[str, Any]) -> dict[str, Any]:
        """The filtered history as text; ReefKit Tools writes it to a file it has checked."""
        fmt = args.get("format", "csv")
        entries = self._entries(args)
        if fmt == "csv":
            content = history_to_csv(entries)
        elif fmt == "json":
            content = json.dumps([self.entry_dict(e) for e in entries], ensure_ascii=False, indent=2)
        else:
            raise ApiError("format: csv or json expected")
        return {"format": fmt, "count": len(entries), "truncated": len(entries) >= EXPORT_LIMIT, "content": content}

    # --- statistics ----------------------------------------------------------------------------------------
    def _period(self, args: dict[str, Any], key: str = "") -> tuple[date, date]:
        """(first day, last day) of the period; ``days`` back from today when no dates are given."""
        today = self.service.clock.now().date()
        since, until = args.get(f"{key}since"), args.get(f"{key}until")
        if since or until:
            first = parse_when(since, f"{key}since").date() if since else date.min
            last = parse_when(until, f"{key}until").date() if until else today
        else:
            days = int_arg(args, "days", 1, 3650, 7)
            first, last = today - timedelta(days=days - 1), today
        if last < first:
            raise ApiError("The end of the period is before its start.")
        return first, last

    def _summary(self, first: date, last: date) -> dict[str, Any]:
        entries = self.service.history(
            since=datetime.combine(first, time.min) if first != date.min else None,
            until=datetime.combine(last, time(23, 59, 59)),
            limit=EXPORT_LIMIT,
        )
        focus = sum(e.focus_s for e in entries)
        span = (last - first).days + 1 if first != date.min else None
        out: dict[str, Any] = {
            "since": first.isoformat() if first != date.min else None,
            "until": last.isoformat(),
            "focus_s": focus,
            "sessions": len(entries),
            "completed_focus_sessions": completed_sessions(entries),
            "by_program": [{"name": name, "focus_s": seconds} for name, seconds in focus_by_program(entries)[:20]],
            "average_focus_s_per_day": round(focus / span) if span else None,
        }
        if span and span <= DAILY_DETAIL_DAYS:
            out["by_day"] = [
                {
                    "date": (first + timedelta(days=i)).isoformat(),
                    "focus_s": daily_focus_seconds(entries, first + timedelta(days=i)),
                }
                for i in range(span)
            ]
        return out

    def op_history_stats(self, args: dict[str, Any]) -> dict[str, Any]:
        first, last = self._period(args)
        out = self._summary(first, last)
        today = self.service.clock.now().date()
        recent = self.service.history(since=datetime.combine(today - timedelta(days=6), time.min), limit=EXPORT_LIMIT)
        out["today_focus_s"] = daily_focus_seconds(recent, today)
        out["last_7_days_focus_s"] = weekly_focus_seconds(recent, today)
        return out

    def op_history_compare(self, args: dict[str, Any]) -> dict[str, Any]:
        """A period against another one (by default the same number of days just before it)."""
        first, last = self._period(args)
        if args.get("against_since") or args.get("against_until"):
            other_first, other_last = self._period(args, "against_")
        else:
            length = (last - first).days + 1
            other_last = first - timedelta(days=1)
            other_first = other_last - timedelta(days=length - 1)
        a, b = self._summary(first, last), self._summary(other_first, other_last)
        for part in (a, b):
            part.pop("by_day", None)

        def change(now: int, before: int) -> dict[str, Any]:
            return {"difference_s": now - before, "percent": round((now - before) * 100 / before) if before else None}

        return {
            "period": a,
            "compared_with": b,
            "focus": change(a["focus_s"], b["focus_s"]),
            "sessions": change(a["sessions"], b["sessions"]),
        }
