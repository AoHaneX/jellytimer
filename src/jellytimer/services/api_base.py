"""Shared plumbing of the assistant API: errors, the window port, references, confirmation, sounds and paging.

Nothing here imports Qt. The running application hands the API a ``UiPort`` (mini windows, refresh); tests and
headless callers get ``NoUi``.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import datetime
from typing import Any, Literal, Protocol, TypeVar

from ..models.sound import DEFAULT_SOUND, SILENT, SoundPlan
from .app_service import JellyTimerService
from .audio import NullBackend

T = TypeVar("T")

DEFAULT_PAGE = 50
MAX_PAGE = 200
STOPWATCH_KEY = "sw"
PREVIEW_KEY = "library-preview"  # the sound library page plays its previews under the same key
SILENT_WORDS = ("none", "silent", "silence", "aucun", "sans son")


def timer_key(timer_id: str) -> str:
    return f"t:{timer_id}"


def run_key(run_id: str) -> str:
    return f"r:{run_id}"


class ApiError(ValueError):
    """A request the API refuses. ``code`` is stable; ``data`` carries what helps to correct the request."""

    def __init__(self, message: str, code: str = "invalid_input", data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data or {}


class UiPort(Protocol):
    """What the API needs from the graphical side (implemented by ``ui.remote_port.WindowPort``)."""

    def show_popup(self, key: str) -> bool: ...
    def hide_popup(self, key: str) -> None: ...
    def popup_open(self, key: str) -> bool: ...
    def dismiss_popup(self, key: str) -> None: ...  # something that runs must not open its mini window by itself
    def refresh(self) -> None: ...
    def apply_settings(self) -> None: ...
    def engine_running(self) -> bool: ...
    def describe(self) -> dict[str, Any]: ...


class NoUi:
    """No window: mini windows are only remembered, so the API behaves the same in tests and in a service."""

    def __init__(self) -> None:
        self.opened: set[str] = set()
        self.dismissed: set[str] = set()
        self.refreshes = 0
        self.running = True

    def show_popup(self, key: str) -> bool:
        self.opened.add(key)
        self.dismissed.discard(key)
        return True

    def hide_popup(self, key: str) -> None:
        self.opened.discard(key)

    def popup_open(self, key: str) -> bool:
        return key in self.opened

    def dismiss_popup(self, key: str) -> None:
        self.dismissed.add(key)

    def refresh(self) -> None:
        self.refreshes += 1

    def apply_settings(self) -> None:
        self.refreshes += 1

    def engine_running(self) -> bool:
        return self.running

    def describe(self) -> dict[str, Any]:
        return {"visible": False, "tray": False}


def norm(text: str) -> str:
    """Lower case without accents: « Épisode » matches « episode »."""
    decomposed = unicodedata.normalize("NFKD", str(text).casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


def iso(value: datetime | None, timespec: Literal["seconds", "minutes"] = "seconds") -> str | None:
    return value.isoformat(timespec=timespec) if value else None


def int_arg(args: dict[str, Any], key: str, lo: int, hi: int, default: int | None = None) -> int:
    value = args.get(key, default)
    if value is None:
        raise ApiError(f"{key}: required")
    if isinstance(value, bool) or not isinstance(value, int | float) or value != int(value):
        raise ApiError(f"{key}: whole number expected")
    if not lo <= value <= hi:
        raise ApiError(f"{key}: between {lo} and {hi} expected")
    return int(value)


def text_arg(args: dict[str, Any], key: str, default: str = "", limit: int = 120) -> str:
    value = args.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ApiError(f"{key}: text expected")
    return value.strip()[:limit]


def page_of(args: dict[str, Any]) -> tuple[int, int]:
    return int_arg(args, "limit", 1, MAX_PAGE, DEFAULT_PAGE), int_arg(args, "offset", 0, 10_000_000, 0)


def paged(items: list[T], args: dict[str, Any], render: Callable[[T], dict[str, Any]], label: str) -> dict[str, Any]:
    limit, offset = page_of(args)
    chunk = items[offset : offset + limit]
    return {
        label: [render(i) for i in chunk],
        "total": len(items),
        "offset": offset,
        "has_more": offset + len(chunk) < len(items),
    }


class ApiBase:
    def __init__(self, service: JellyTimerService, ui: UiPort | None = None) -> None:
        self.service = service
        self.ui: UiPort = ui or NoUi()

    # --- references ----------------------------------------------------------------------------------------
    def pick(
        self, items: Iterable[T], ref: Any, what: str, id_of: Callable[[T], str], name_of: Callable[[T], str]
    ) -> T:
        """The item whose id is ``ref``, else the only one whose name matches (exactly, then by words)."""
        text = str(ref).strip() if ref is not None else ""
        if not text:
            raise ApiError(f"{what}: an id or a name is required")
        pool = list(items)
        for item in pool:
            if id_of(item) == text:
                return item
        key = norm(text)
        words = key.split()
        found = [i for i in pool if norm(name_of(i)) == key]
        if not found:
            found = [i for i in pool if key in norm(name_of(i))]
        if not found:
            found = [i for i in pool if words and all(w in norm(name_of(i)) for w in words)]
        if len(found) == 1:
            return found[0]
        listing = [{"id": id_of(i), "name": name_of(i)} for i in (found or pool)[:12]]
        if not found:
            raise ApiError(f"{what}: nothing matches « {text} ».", "not_found", {"available": listing})
        raise ApiError(
            f"{what}: several match « {text} »: ask the user which one (or give its id).",
            "ambiguous",
            {"candidates": listing},
        )

    def only_or_ref(
        self, items: list[T], args: dict[str, Any], what: str, id_of: Callable[[T], str], name_of: Callable[[T], str]
    ) -> T:
        """``id`` given: that item. Otherwise the only one there is; several of them need an id."""
        if args.get("id") not in (None, ""):
            return self.pick(items, args["id"], what, id_of, name_of)
        if len(items) == 1:
            return items[0]
        if not items:
            raise ApiError(f"{what}: none is active.", "not_found")
        listing = [{"id": id_of(i), "name": name_of(i)} for i in items[:12]]
        raise ApiError(f"{what}: several are active, give an id.", "ambiguous", {"candidates": listing})

    # --- confirmation --------------------------------------------------------------------------------------
    @staticmethod
    def confirmation(args: dict[str, Any], action: str, preview: dict[str, Any], message: str) -> dict[str, Any] | None:
        """None when the request carries ``confirm=true``; otherwise the answer that asks for it (nothing is done)."""
        if args.get("confirm") is True:
            return None
        return {
            "done": False,
            "needs_confirmation": True,
            "action": action,
            "preview": preview,
            "message": message + " Ask the user once, unless they already approved this exact change in their request,"
            " then repeat the call with confirm=true.",
        }

    # --- sounds --------------------------------------------------------------------------------------------
    def sound_id(self, ref: Any) -> str:
        """A library sound id from an id or a name; « default » and « none » are the two special choices."""
        text = str(ref).strip()
        if text == DEFAULT_SOUND or norm(text) in ("par defaut", "defaut"):
            return DEFAULT_SOUND
        if text == SILENT or norm(text) in SILENT_WORDS:
            return SILENT
        sound = self.pick(self.service.library.all(), text, "sound", lambda s: s.id, lambda s: s.name)
        if not self.service.library.exists(sound.id):
            raise ApiError(f"The audio file of « {sound.name} » is missing.", "sound_unavailable")
        return sound.id

    def sound_plan(self, args: dict[str, Any], base: SoundPlan | None = None) -> SoundPlan:
        """``sound`` (id or name), ``volume``, ``loop``, ``max_seconds``, ``fade_in_s`` applied over ``base``."""
        plan = replace(base) if base else SoundPlan(max_seconds=30)
        if args.get("sound") not in (None, ""):
            plan.sound_id = self.sound_id(args["sound"])
        if "volume" in args:
            plan.volume = int_arg(args, "volume", 0, 100)
        if "loop" in args:
            plan.loop = bool(args["loop"])
        if "max_seconds" in args:
            plan.max_seconds = int_arg(args, "max_seconds", 1, 3600)
        if "fade_in_s" in args:
            plan.fade_in_s = int_arg(args, "fade_in_s", 0, 600)
        return plan

    def plan_dict(self, plan: SoundPlan) -> dict[str, Any]:
        s = self.service
        return {
            "sound_id": plan.sound_id,
            "name": s.library.name_of(plan.sound_id, lambda: s.settings.default_sound_id),
            "volume": plan.volume,
            "loop": plan.loop,
            "max_seconds": plan.max_seconds,
            "fade_in_s": plan.fade_in_s,
        }

    # --- engine and mini windows ---------------------------------------------------------------------------
    def guard_engine(self) -> list[str]:
        """Refuse to start anything that could not ring; the warnings say what is degraded (no audio engine)."""
        if not self.ui.engine_running():
            raise ApiError("JellyTimer's clock is not running: nothing started now would ring.", "engine_unavailable")
        if isinstance(self.service.audio.backend, NullBackend):
            return ["No audio engine is available: rings will only show a notification, without sound."]
        return []

    def present(self, key: str, show: bool) -> dict[str, Any]:
        """Open the mini window of ``key`` (or keep it from opening by itself) and describe it."""
        if show:
            self.ui.show_popup(key)
        else:
            self.ui.dismiss_popup(key)
        return self.popup_info(key)

    def popup_info(self, key: str) -> dict[str, Any]:
        return {"key": key, "open": self.ui.popup_open(key)}

    @staticmethod
    def with_warnings(result: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
        if warnings:
            result["warnings"] = warnings
        return result
