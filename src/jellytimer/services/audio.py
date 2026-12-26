"""Audio service: plays sound plans through a backend, with looping, fade-in, time limit and ring ownership.

The backend is injected (MCI on Windows, a fake in tests), so no automated test ever makes a real sound.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..core.clock import Clock
from ..models.sound import SoundPlan
from ..platform.mci import AudioError

_NS = 1_000_000_000


class AudioBackend(Protocol):
    def probe(self, path: Path) -> int:
        """Duration in ms; raises AudioError if the file cannot be played."""

    def play(self, path: Path, volume: float, start_ms: int = 0, end_ms: int | None = None) -> int:
        """Start playing and return a handle."""

    def restart(self, handle: int) -> None:
        """Play the same clip again (a loop). AudioError when the sound is gone."""

    def set_volume(self, handle: int, volume: float) -> None: ...

    def is_playing(self, handle: int) -> bool: ...

    def stop(self, handle: int) -> None: ...


class NullBackend:
    """Used when no audio device API is available: everything is reported as unplayable."""

    def probe(self, path: Path) -> int:
        raise AudioError("Aucun moteur audio disponible")

    def play(self, path: Path, volume: float, start_ms: int = 0, end_ms: int | None = None) -> int:
        raise AudioError("Aucun moteur audio disponible")

    def restart(self, handle: int) -> None:
        raise AudioError("Aucun moteur audio disponible")

    def set_volume(self, handle: int, volume: float) -> None:
        return None

    def is_playing(self, handle: int) -> bool:
        return False

    def stop(self, handle: int) -> None:
        return None


class FakeAudioBackend:
    """Test double: records what would be played and lets a test end a sound by hand."""

    def __init__(self, duration_ms: int = 1500) -> None:
        self.duration_ms = duration_ms
        self.played: list[tuple[int, Path, float, int, int | None]] = []
        self.volumes: dict[int, float] = {}
        self.playing: set[int] = set()
        self.unplayable: set[str] = set()
        self._next = 1

    def probe(self, path: Path) -> int:
        if path.name in self.unplayable or not path.exists() or path.read_bytes().startswith(b"BAD"):
            raise AudioError(f"Fichier introuvable ou illisible : {path.name}")
        return self.duration_ms

    def play(self, path: Path, volume: float, start_ms: int = 0, end_ms: int | None = None) -> int:
        self.probe(path)
        handle, self._next = self._next, self._next + 1
        self.played.append((handle, path, volume, start_ms, end_ms))
        self.volumes[handle] = volume
        self.playing.add(handle)
        return handle

    def restart(self, handle: int) -> None:
        """A loop: recorded like a new play of the same clip, under the same handle."""
        first = next(p for p in self.played if p[0] == handle)
        self.played.append((handle, first[1], self.volumes[handle], first[3], first[4]))
        self.playing.add(handle)

    def set_volume(self, handle: int, volume: float) -> None:
        self.volumes[handle] = volume

    def is_playing(self, handle: int) -> bool:
        return handle in self.playing

    def stop(self, handle: int) -> None:
        self.playing.discard(handle)

    def finish(self, handle: int) -> None:
        """The sound reached its end by itself."""
        self.playing.discard(handle)


@dataclass
class ResolvedSound:
    path: Path
    gain: float = 1.0  # 0..2
    start_ms: int = 0
    end_ms: int | None = None


@dataclass
class _Voice:
    handle: int
    sound: ResolvedSound
    plan: SoundPlan
    master: int
    started_ns: int
    deadline_ns: int
    last_volume: float = -1.0


@dataclass
class PlayResult:
    ok: bool
    message: str = ""  # a user-facing warning (missing file, fallback used...)
    used_fallback: bool = False


@dataclass
class AudioService:
    backend: AudioBackend
    clock: Clock
    resolve: Callable[[str], ResolvedSound | None]  # sound id -> file (None when missing)
    master_volume: Callable[[], int] = lambda: 100
    default_sound_id: Callable[[], str] = lambda: "builtin:soft"
    _voices: dict[str, _Voice] = field(default_factory=dict)

    def _volume(self, voice: _Voice, now_ns: int) -> float:
        fade = voice.plan.fade_in_s
        ramp = 1.0 if fade <= 0 else min(1.0, (now_ns - voice.started_ns) / (fade * _NS))
        return min(1.0, voice.master / 100 * voice.plan.volume / 100 * voice.sound.gain * ramp)

    def play(self, key: str, plan: SoundPlan) -> PlayResult:
        """Play ``plan`` under ``key`` (a ring id); replaces what that key played. Never raises."""
        self.stop(key)
        if plan.silent:
            return PlayResult(True)
        sound_id = self.default_sound_id() if plan.sound_id == "default" else plan.sound_id
        resolved = self.resolve(sound_id)
        message, fallback = "", False
        voice = self._start(key, plan, resolved) if resolved else None
        if voice is None:
            message, fallback = "Son introuvable ou illisible : le son par défaut est utilisé.", True
            for candidate in (self.default_sound_id(), "builtin:soft"):
                resolved = self.resolve(candidate)
                voice = self._start(key, plan, resolved) if resolved else None
                if voice:
                    break
        if voice is None:
            return PlayResult(False, "Aucun son n'a pu être joué.", fallback)
        self._voices[key] = voice
        return PlayResult(True, message, fallback)

    def _start(self, key: str, plan: SoundPlan, resolved: ResolvedSound | None) -> _Voice | None:
        if resolved is None:
            return None
        now = self.clock.mono_ns()
        voice = _Voice(0, resolved, plan, self.master_volume(), now, now + plan.max_seconds * _NS)
        try:
            voice.handle = self.backend.play(
                resolved.path, self._volume(voice, now), resolved.start_ms, resolved.end_ms
            )
        except AudioError:
            return None
        return voice

    def stop(self, key: str) -> None:
        voice = self._voices.pop(key, None)
        if voice:
            self.backend.stop(voice.handle)

    def stop_all(self) -> None:
        for key in list(self._voices):
            self.stop(key)

    def is_playing(self, key: str) -> bool:
        return key in self._voices

    def tick(self) -> None:
        """Loop sounds that ended, apply the fade-in, enforce the maximum duration."""
        now = self.clock.mono_ns()
        for key, voice in list(self._voices.items()):
            if now >= voice.deadline_ns:
                self.stop(key)
                continue
            if not self.backend.is_playing(voice.handle):
                if not voice.plan.loop:
                    self.stop(key)
                    continue
                try:
                    self.backend.restart(voice.handle)  # same device, nothing reopened: the windows keep moving
                except AudioError:
                    self.stop(key)
                    continue
            if voice.plan.fade_in_s > 0:
                level = self._volume(voice, now)
                if abs(level - voice.last_volume) > 0.01:
                    voice.last_volume = level
                    self.backend.set_volume(voice.handle, level)

    def preview(
        self, key: str, sound: ResolvedSound, volume: int = 100, loop: bool = False, max_seconds: int = 60
    ) -> PlayResult:
        plan = SoundPlan(sound_id="preview", volume=volume, loop=loop, max_seconds=max_seconds)
        self.stop(key)
        voice = self._start(key, plan, sound)
        if voice is None:
            return PlayResult(False, "Ce fichier audio ne peut pas être lu.")
        self._voices[key] = voice
        return PlayResult(True)
