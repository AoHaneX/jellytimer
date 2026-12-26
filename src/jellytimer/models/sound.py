"""Sound library entries and per-use sound settings."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from .common import ValidationError, as_dict, get_bool, get_int, get_str, new_id

DEFAULT_SOUND = "default"  # resolved to the preferred sound from the settings
SILENT = "none"  # no sound at all (a visual notification is still shown)
BUILTIN_PREFIX = "builtin:"
AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".wma", ".aac", ".flac", ".ogg")
# A plain file name of the sounds folder. No ":" (on Windows "D:x.wav" joined to a folder of another drive leaves that
# folder), no separator, no leading dot.
_PLAIN_FILE_NAME = re.compile(r"\w[\w ().-]*")


@dataclass
class SoundPlan:
    """How a feature wants to ring: which sound, how loud, looping, how long."""

    sound_id: str = DEFAULT_SOUND
    volume: int = 80
    loop: bool = False
    max_seconds: int = 30
    fade_in_s: int = 0

    @property
    def silent(self) -> bool:
        return self.sound_id == SILENT

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any) -> SoundPlan:
        data = as_dict(raw, "sound")
        return cls(
            sound_id=get_str(data, "sound_id", DEFAULT_SOUND, 80) or DEFAULT_SOUND,
            volume=get_int(data, "volume", 80, 0, 100),
            loop=get_bool(data, "loop", False),
            max_seconds=get_int(data, "max_seconds", 30, 1, 3600),
            fade_in_s=get_int(data, "fade_in_s", 0, 0, 600),
        )


@dataclass
class Sound:
    """A library entry. Imported files are copied into the data directory; originals are never touched."""

    id: str
    name: str
    category: str = "Personnel"
    file: str = ""  # file name inside the sounds directory (imported) or the bundled sounds directory (built-in)
    builtin: bool = False
    gain: int = 100  # per-sound gain, applied on top of the use volume
    duration_ms: int = 0
    clip_start_ms: int = 0
    clip_end_ms: int = 0  # 0 = until the end of the file
    license: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any) -> Sound:
        data = as_dict(raw, "sound")
        sound = cls(
            id=get_str(data, "id", "", 80) or new_id(),
            name=get_str(data, "name", "", 120),
            category=get_str(data, "category", "Personnel", 60) or "Personnel",
            file=get_str(data, "file", "", 260),
            builtin=get_bool(data, "builtin", False),
            gain=get_int(data, "gain", 100, 0, 200),
            duration_ms=get_int(data, "duration_ms", 0, 0, 24 * 3600 * 1000),
            clip_start_ms=get_int(data, "clip_start_ms", 0, 0, 24 * 3600 * 1000),
            clip_end_ms=get_int(data, "clip_end_ms", 0, 0, 24 * 3600 * 1000),
            license=get_str(data, "license", "", 200),
        )
        if not sound.name:
            sound.name = sound.file or "Son"
        if sound.file and not (
            _PLAIN_FILE_NAME.fullmatch(sound.file) and sound.file.lower().endswith(AUDIO_EXTENSIONS)
        ):
            raise ValidationError("file: plain audio file name expected")
        if sound.clip_end_ms and sound.clip_end_ms <= sound.clip_start_ms:
            sound.clip_start_ms, sound.clip_end_ms = 0, 0
        return sound


def _builtin(key: str, name: str, category: str, license_text: str) -> Sound:
    return Sound(
        id=BUILTIN_PREFIX + key,
        name=name,
        category=category,
        file=f"{key}.wav",
        builtin=True,
        license=license_text,
    )


_GENERATED = "Généré par scripts/make_sounds.py, CC0 1.0"
BUILTIN_SOUNDS: tuple[Sound, ...] = (
    _builtin("soft", "Notification douce", "Notifications", _GENERATED),
    _builtin("bell", "Cloche", "Notifications", _GENERATED),
    _builtin("aquatic", "Son aquatique", "Notifications", _GENERATED),
    _builtin("sunrise", "Réveil progressif", "Alarmes", _GENERATED),
)
RETIRED_BUILTIN_IDS = (BUILTIN_PREFIX + "energetic",)  # removed sounds: saved references move to the default sound
DEFAULT_BUILTIN_ID = BUILTIN_PREFIX + "sunrise"  # the progressive wake-up rings by default
