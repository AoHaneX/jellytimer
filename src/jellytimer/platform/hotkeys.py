"""Optional global shortcuts (RegisterHotKey). One registered chord per action, nothing else:
JellyTimer never watches the keyboard in general, it only asks Windows to call it for the chords it registers.
"""

from __future__ import annotations

import ctypes
import re
import sys
from collections.abc import Callable
from typing import Protocol

from ..models.settings import Shortcut

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_MODS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "meta": MOD_WIN,
}
_NAMED = {
    "space": 0x20, "return": 0x0D, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "backspace": 0x08,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdown": 0x22,
    "ins": 0x2D, "del": 0x2E,
}  # fmt: skip


def parse_hotkey(text: str) -> tuple[int, int]:
    """'Ctrl+Alt+Space' -> (modifiers, virtual key). A global chord needs at least one modifier."""
    parts = [p.strip().lower() for p in re.split(r"\+(?=.)", text.strip()) if p.strip()]
    if len(parts) < 2:
        raise ValueError("Un raccourci global doit combiner au moins une touche de modification et une touche.")
    mods = 0
    for part in parts[:-1]:
        if part not in _MODS:
            raise ValueError(f"Touche de modification inconnue : {part}")
        mods |= _MODS[part]
    key = parts[-1]
    if key in _NAMED:
        vk = _NAMED[key]
    elif len(key) == 1 and key.isalnum() and key.isascii():
        vk = ord(key.upper())
    elif re.fullmatch(r"f([1-9]|1\d|2[0-4])", key):
        vk = 0x70 + int(key[1:]) - 1
    else:
        raise ValueError(f"Touche non prise en charge : {key}")
    return mods, vk


def normalise(text: str) -> str:
    """Canonical text of a chord, used to detect conflicts between actions."""
    try:
        mods, vk = parse_hotkey(text)
    except ValueError:
        return text.strip().lower()
    return f"{mods}:{vk}"


def find_conflicts(shortcuts: dict[str, Shortcut]) -> dict[str, list[str]]:
    """Chords used by more than one action: {chord: [actions]}."""
    seen: dict[str, list[str]] = {}
    for action, shortcut in shortcuts.items():
        if shortcut.key:
            seen.setdefault(normalise(shortcut.key), []).append(action)
    return {chord: actions for chord, actions in seen.items() if len(actions) > 1}


class Registrar(Protocol):
    def register(self, hotkey_id: int, mods: int, vk: int) -> bool: ...

    def unregister(self, hotkey_id: int) -> None: ...


class WindowsRegistrar:
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OSError("global hotkeys need Windows")
        user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined,unused-ignore]
        self._register = user32.RegisterHotKey
        self._register.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        self._register.restype = ctypes.c_int
        self._unregister = user32.UnregisterHotKey
        self._unregister.argtypes = [ctypes.c_void_p, ctypes.c_int]

    def register(self, hotkey_id: int, mods: int, vk: int) -> bool:
        return bool(self._register(None, hotkey_id, mods | MOD_NOREPEAT, vk))

    def unregister(self, hotkey_id: int) -> None:
        self._unregister(None, hotkey_id)


class FakeRegistrar:
    def __init__(self, taken: set[tuple[int, int]] | None = None) -> None:
        self.taken = taken or set()
        self.registered: dict[int, tuple[int, int]] = {}

    def register(self, hotkey_id: int, mods: int, vk: int) -> bool:
        if (mods, vk) in self.taken or (mods, vk) in self.registered.values():
            return False
        self.registered[hotkey_id] = (mods, vk)
        return True

    def unregister(self, hotkey_id: int) -> None:
        self.registered.pop(hotkey_id, None)


class GlobalHotkeys:
    BASE_ID = 0x4A54  # "JT"

    def __init__(self, registrar: Registrar, callback: Callable[[str], None]) -> None:
        self.registrar, self.callback = registrar, callback
        self.ids: dict[int, str] = {}

    def apply(self, shortcuts: dict[str, Shortcut]) -> dict[str, str]:
        """(Re)register the chords flagged global; returns {action: reason} for those that could not be."""
        self.clear()
        problems: dict[str, str] = {}
        conflicts = {a for actions in find_conflicts(shortcuts).values() for a in actions}
        for offset, (action, shortcut) in enumerate(shortcuts.items()):
            if not shortcut.global_ or not shortcut.key:
                continue
            if action in conflicts:
                problems[action] = "Ce raccourci est déjà attribué à une autre action."
                continue
            try:
                mods, vk = parse_hotkey(shortcut.key)
            except ValueError as exc:
                problems[action] = str(exc)
                continue
            hotkey_id = self.BASE_ID + offset
            if self.registrar.register(hotkey_id, mods, vk):
                self.ids[hotkey_id] = action
            else:
                problems[action] = "Ce raccourci est déjà utilisé par une autre application."
        return problems

    def clear(self) -> None:
        for hotkey_id in list(self.ids):
            self.registrar.unregister(hotkey_id)
        self.ids.clear()

    def triggered(self, hotkey_id: int) -> None:
        action = self.ids.get(hotkey_id)
        if action:
            self.callback(action)
