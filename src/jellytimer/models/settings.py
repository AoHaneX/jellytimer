"""User preferences, with strict decoding (a bad value falls back to its default, never crashes)."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any

from .sound import DEFAULT_BUILTIN_ID

SHORTCUT_ACTIONS: dict[str, tuple[str, str]] = {
    # action id: (label, default key sequence)
    "timer_toggle": ("Démarrer / mettre en pause le minuteur sélectionné", "Ctrl+Shift+Space"),
    "timer_reset": ("Réinitialiser le minuteur sélectionné", "Ctrl+Shift+R"),
    "stopwatch_toggle": ("Démarrer / mettre en pause le chronomètre", "Ctrl+Shift+S"),
    "stopwatch_lap": ("Enregistrer un tour", "Ctrl+Shift+L"),
    "stop_ringing": ("Arrêter la sonnerie", "Ctrl+Shift+X"),
    "open_app": ("Ouvrir JellyTimer", "Ctrl+Shift+J"),
    "toggle_compact": ("Afficher ou masquer les mini-fenêtres", "Ctrl+Shift+K"),
}


@dataclass
class Shortcut:
    key: str
    global_: bool = False  # also active when JellyTimer is not the foreground application


def default_shortcuts() -> dict[str, Shortcut]:
    return {action: Shortcut(default) for action, (_, default) in SHORTCUT_ACTIONS.items()}


@dataclass
class Settings:
    language: str = "fr"
    master_volume: int = 80
    default_sound_id: str = DEFAULT_BUILTIN_ID
    stopwatch_precision: str = "centi"  # "centi" (1/100 s) or "milli" (1/1000 s)
    show_end_time: bool = True
    quick_add_minutes: list[int] = field(default_factory=lambda: [1, 5, 10])
    close_to_tray: bool = True
    minimize_to_tray: bool = False
    start_with_windows: bool = False  # mirrors the registry value, never enabled automatically
    system_notifications: bool = True
    own_notifications: bool = True
    illustrations: bool = True
    animations: bool = True
    default_snooze_minutes: int = 5
    missed_grace_minutes: int = 15
    compact_on_top: bool = True
    pinned: bool = False  # main window kept above the others
    auto_popups: bool = True  # a mini window opens when a timer, the stopwatch or a session starts
    assistant_api: bool = (
        True  # AI assistants (ReefKit Tools) may drive JellyTimer; ReefKit Tools has its own permissions
    )
    first_run_done: bool = False
    tray_hint_shown: bool = False
    shortcuts: dict[str, Shortcut] = field(default_factory=default_shortcuts)
    window_geometry: list[int] = field(default_factory=list)  # x, y, w, h

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name == "shortcuts":
                value = {k: {"key": s.key, "global": s.global_} for k, s in value.items()}
            out[f.name] = value
        return out

    @classmethod
    def from_dict(cls, raw: Any) -> Settings:
        base = cls()
        if not isinstance(raw, dict):
            return base
        for f in fields(base):
            if f.name not in raw or f.name == "shortcuts":
                continue
            value, default = raw[f.name], getattr(base, f.name)
            if isinstance(default, bool):
                ok = isinstance(value, bool)
            elif isinstance(default, int):
                ok = isinstance(value, int) and not isinstance(value, bool)
            elif isinstance(default, str):
                ok = isinstance(value, str)
            else:  # lists of ints
                ok = isinstance(value, list) and all(isinstance(v, int) and not isinstance(v, bool) for v in value)
            if ok:
                setattr(base, f.name, value)
        base.master_volume = min(100, max(0, base.master_volume))
        base.default_snooze_minutes = min(180, max(1, base.default_snooze_minutes))
        base.missed_grace_minutes = min(1440, max(1, base.missed_grace_minutes))
        if base.stopwatch_precision not in ("centi", "milli"):
            base.stopwatch_precision = "centi"
        base.quick_add_minutes = [min(600, max(1, v)) for v in base.quick_add_minutes][:6] or [1, 5, 10]
        shortcuts = raw.get("shortcuts")
        if isinstance(shortcuts, dict):
            for action, entry in shortcuts.items():
                if action in base.shortcuts and isinstance(entry, dict) and isinstance(entry.get("key"), str):
                    base.shortcuts[action] = Shortcut(entry["key"][:40], entry.get("global") is True)
        return base
