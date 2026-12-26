"""Strict decoding helpers shared by every model (used for storage rows and imported files)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any


class ValidationError(ValueError):
    """Raised when stored or imported data is not acceptable."""


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def as_dict(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationError(f"{what}: object expected")
    return value


def get_str(data: dict[str, Any], key: str, default: str = "", max_len: int = 200) -> str:
    value = data.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{key}: text expected")
    return value.strip()[:max_len]


def get_int(data: dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValidationError(f"{key}: number expected")
    return int(min(hi, max(lo, value)))


def get_bool(data: dict[str, Any], key: str, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ValidationError(f"{key}: boolean expected")
    return value


def get_choice(data: dict[str, Any], key: str, default: str, choices: tuple[str, ...]) -> str:
    value = data.get(key, default)
    if value not in choices:
        raise ValidationError(f"{key}: one of {', '.join(choices)} expected")
    return str(value)


def get_datetime(data: dict[str, Any], key: str) -> datetime | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{key}: ISO date-time expected")
    try:
        return datetime.fromisoformat(value).replace(tzinfo=None)
    except ValueError as exc:
        raise ValidationError(f"{key}: invalid date-time") from exc


def iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None
