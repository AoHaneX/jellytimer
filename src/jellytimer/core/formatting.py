"""Time formatting helpers shared by the UI, the CSV exports and the tests."""

from __future__ import annotations

from datetime import datetime


def format_hms(ms: int, round_up: bool = True) -> str:
    """Countdown style ``H:MM:SS`` / ``MM:SS``; a running countdown rounds up so it never shows 0 early."""
    seconds = (max(0, ms) + (999 if round_up else 0)) // 1000
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def format_stopwatch(ms: int, precision: str = "centi") -> str:
    ms = max(0, ms)
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    fraction = f"{millis:03d}" if precision == "milli" else f"{millis // 10:02d}"
    base = f"{minutes:02d}:{secs:02d}.{fraction}"
    return f"{hours}:{base}" if hours else base


def format_duration(seconds: int) -> str:
    """Human duration for lists: ``1 h 05 min``, ``25 min``, ``45 s``."""
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes:02d} min" if minutes else f"{hours} h"
    if minutes:
        return f"{minutes} min {secs:02d} s" if secs else f"{minutes} min"
    return f"{secs} s"


_DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def format_when(when: datetime, now: datetime) -> str:
    """'aujourd'hui à 07:00', 'demain à 07:00', 'lundi 12 janv. à 07:00' (French, independent of the OS locale)."""
    days = (when.date() - now.date()).days
    clock = when.strftime("%H:%M")
    if days == 0:
        return f"aujourd'hui à {clock}"
    if days == 1:
        return f"demain à {clock}"
    return f"{_DAYS[when.weekday()]} {when.day} {_MONTHS[when.month - 1]} à {clock}"
