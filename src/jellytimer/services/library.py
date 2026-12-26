"""Local sound library shared by timers, alarms, programs and Pomodoro."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

from ..models.common import ValidationError, new_id
from ..models.sound import AUDIO_EXTENSIONS, BUILTIN_SOUNDS, DEFAULT_BUILTIN_ID, Sound
from ..paths import asset
from ..platform.mci import AudioError
from ..storage.database import Database
from .audio import AudioBackend, ResolvedSound

MAX_IMPORT_BYTES = 20 * 1024 * 1024


class SoundLibrary:
    def __init__(self, db: Database, sounds_dir: Path, backend: AudioBackend) -> None:
        self.db = db
        self.sounds_dir = sounds_dir
        self.backend = backend
        self._custom: dict[str, Sound] = {}
        self.reload()

    def reload(self) -> None:
        self._custom.clear()
        for row in self.db.rows("sounds"):
            try:
                sound = Sound.from_dict(row)
            except ValidationError as exc:
                self.db.warnings.append(f"Son ignoré : {exc}")
                continue
            if not sound.builtin:
                self._custom[sound.id] = sound

    # --- reading -------------------------------------------------------------------------------------------
    def all(self) -> list[Sound]:
        return [*BUILTIN_SOUNDS, *self._custom.values()]

    def get(self, sound_id: str) -> Sound | None:
        return self._custom.get(sound_id) or next((s for s in BUILTIN_SOUNDS if s.id == sound_id), None)

    def path_of(self, sound: Sound) -> Path:
        return asset("sounds", sound.file) if sound.builtin else self.sounds_dir / sound.file

    def exists(self, sound_id: str) -> bool:
        sound = self.get(sound_id)
        return sound is not None and self.path_of(sound).is_file()

    def resolve(self, sound_id: str) -> ResolvedSound | None:
        sound = self.get(sound_id)
        if sound is None or not self.path_of(sound).is_file():
            return None
        return ResolvedSound(self.path_of(sound), sound.gain / 100, sound.clip_start_ms, sound.clip_end_ms or None)

    # --- changes -------------------------------------------------------------------------------------------
    def put(self, sound: Sound) -> None:
        self._custom[sound.id] = sound
        self.db.put("sounds", sound.id, sound.to_dict())

    def import_file(self, source: Path, name: str = "", category: str = "Personnel") -> Sound:
        """Copy ``source`` into the library after checking that it really plays. The original is never modified."""
        if source.suffix.lower() not in AUDIO_EXTENSIONS:
            raise AudioError("Format de fichier non reconnu (WAV et MP3 recommandés).")
        if not source.is_file():
            raise AudioError("Fichier introuvable.")
        if source.stat().st_size > MAX_IMPORT_BYTES:
            raise AudioError("Fichier trop lourd : 20 Mo maximum pour un son.")
        self.sounds_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"{new_id()}{source.suffix.lower()}"
        target = self.sounds_dir / file_name
        try:
            shutil.copyfile(source, target)
            duration = self.backend.probe(target)
        except (AudioError, OSError):
            target.unlink(missing_ok=True)  # no partial file left behind
            raise
        sound = Sound(
            id=new_id(), name=(name or source.stem)[:120], category=category, file=file_name, duration_ms=duration
        )
        self.put(sound)
        return sound

    def update(self, sound_id: str, **changes: object) -> Sound:
        sound = self._custom[sound_id]  # built-in sounds are read-only
        for key, value in changes.items():
            if key not in ("name", "category", "gain", "clip_start_ms", "clip_end_ms"):
                raise ValidationError(f"{key}: not editable")
            setattr(sound, key, value)
        self.put(Sound.from_dict(sound.to_dict()))
        return self._custom[sound_id]

    def remove(self, sound_id: str, delete_file: bool = True) -> None:
        sound = self._custom.pop(sound_id, None)
        if sound is None:
            return
        self.db.delete("sounds", sound_id)
        if delete_file:
            (self.sounds_dir / sound.file).unlink(missing_ok=True)

    def name_of(self, sound_id: str, fallback_default: Callable[[], str] | None = None) -> str:
        if sound_id == "none":
            return "Silencieux"
        if sound_id == "default":
            return f"Son par défaut ({self.name_of(fallback_default())})" if fallback_default else "Son par défaut"
        sound = self.get(sound_id)
        return sound.name if sound else "Son introuvable"


def default_sound_id() -> str:
    return DEFAULT_BUILTIN_ID
