"""Assistant API: the sound library (search, import, edit, default sound, preview, deletion)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..models.common import ValidationError
from ..models.sound import Sound
from ..platform.mci import AudioError
from .api_base import PREVIEW_KEY, ApiBase, ApiError, int_arg, norm, paged, text_arg
from .audio import NullBackend, ResolvedSound


class SoundsApi(ApiBase):
    def sound_dict(self, sound: Sound, usage: bool = False) -> dict[str, Any]:
        s = self.service
        out: dict[str, Any] = {
            "id": sound.id,
            "name": sound.name,
            "category": sound.category,
            "builtin": sound.builtin,
            "duration_s": round(sound.duration_ms / 1000, 1) if sound.duration_ms else None,
            "volume": sound.gain,
            "clip_start_ms": sound.clip_start_ms,
            "clip_end_ms": sound.clip_end_ms or None,
            "default": s.settings.default_sound_id == sound.id,
            "available": s.library.exists(sound.id),
        }
        if usage:
            out["used_by"] = s.sound_usages(sound.id)
        return out

    def _sound_of(self, ref: Any) -> Sound:
        return self.pick(self.service.library.all(), ref, "sound", lambda s: s.id, lambda s: s.name)

    def op_sound_list(self, args: dict[str, Any]) -> dict[str, Any]:
        sounds = self.service.library.all()
        if args.get("query"):
            words = norm(str(args["query"])).split()
            sounds = [x for x in sounds if all(w in norm(f"{x.name} {x.category}") for w in words)]
        if args.get("category"):
            sounds = [x for x in sounds if norm(x.category) == norm(str(args["category"]))]
        if "builtin" in args:
            sounds = [x for x in sounds if x.builtin == (args["builtin"] is True)]
        out = paged(sounds, args, self.sound_dict, "sounds")
        out["categories"] = sorted({x.category for x in self.service.library.all()})
        return out

    def op_sound_get(self, args: dict[str, Any]) -> dict[str, Any]:
        return {"sound": self.sound_dict(self._sound_of(args.get("id")), usage=True)}

    def op_sound_import(self, args: dict[str, Any]) -> dict[str, Any]:
        """Copy an audio file into the library. ReefKit Tools has already checked that its folder is allowed."""
        raw = args.get("path")
        if not isinstance(raw, str) or not Path(raw).is_absolute():
            raise ApiError("path: an absolute file path is required")
        try:
            sound = self.service.library.import_file(
                Path(raw), text_arg(args, "name", "", 120), text_arg(args, "category", "Personnel", 60) or "Personnel"
            )
        except AudioError as exc:
            raise ApiError(str(exc), "audio_error") from exc
        except OSError as exc:
            raise ApiError(f"The file cannot be read ({exc.strerror}).", "audio_error") from exc
        self.ui.refresh()
        return {"imported": True, "sound": self.sound_dict(sound)}

    def op_sound_update(self, args: dict[str, Any]) -> dict[str, Any]:
        sound = self._sound_of(args.get("id"))
        if sound.builtin:
            raise ApiError("The sounds supplied with JellyTimer cannot be edited.", "read_only")
        changes: dict[str, object] = {}
        if "name" in args:
            changes["name"] = text_arg(args, "name", sound.name, 120) or sound.name
        if "category" in args:
            changes["category"] = text_arg(args, "category", sound.category, 60) or sound.category
        if "volume" in args:
            changes["gain"] = int_arg(args, "volume", 0, 200)
        start = int_arg(args, "clip_start_ms", 0, 24 * 3600 * 1000) if "clip_start_ms" in args else sound.clip_start_ms
        end = int_arg(args, "clip_end_ms", 0, 24 * 3600 * 1000) if "clip_end_ms" in args else sound.clip_end_ms
        if end and end <= start:
            raise ApiError("clip_end_ms must be after clip_start_ms (0 plays to the end of the file).")
        if sound.duration_ms and start >= sound.duration_ms:
            raise ApiError("clip_start_ms is beyond the end of the sound.")
        if "clip_start_ms" in args or "clip_end_ms" in args:
            changes.update(clip_start_ms=start, clip_end_ms=end)
        if not changes:
            raise ApiError("Nothing to change: give name, category, volume, clip_start_ms or clip_end_ms.")
        try:
            updated = self.service.library.update(sound.id, **changes)
        except ValidationError as exc:
            raise ApiError(str(exc)) from exc
        self.ui.refresh()
        return {"sound": self.sound_dict(updated)}

    def op_sound_set_default(self, args: dict[str, Any]) -> dict[str, Any]:
        sound = self._sound_of(args.get("id"))
        if not self.service.library.exists(sound.id):
            raise ApiError(f"The audio file of « {sound.name} » is missing.", "sound_unavailable")
        self.service.settings.default_sound_id = sound.id
        self.service.save_settings()
        self.ui.apply_settings()
        return {"default_sound": self.sound_dict(sound)}

    def op_sound_preview(self, args: dict[str, Any]) -> dict[str, Any]:
        s = self.service
        if isinstance(s.audio.backend, NullBackend):
            raise ApiError("No audio engine is available on this PC.", "audio_unavailable")
        sound = self._sound_of(args.get("id"))
        resolved = s.library.resolve(sound.id)
        if resolved is None:
            raise ApiError(f"The audio file of « {sound.name} » is missing.", "sound_unavailable")
        volume = int_arg(args, "volume", 0, 100, 100)
        result = s.audio.preview(
            PREVIEW_KEY,
            ResolvedSound(resolved.path, resolved.gain, resolved.start_ms, resolved.end_ms),
            volume,
            False,
            600,
        )
        if not result.ok:
            raise ApiError(result.message or "The sound cannot be played.", "audio_error")
        return {"playing": True, "sound": self.sound_dict(sound)}

    def op_sound_stop_preview(self, args: dict[str, Any]) -> dict[str, Any]:
        self.service.audio.stop(PREVIEW_KEY)
        return {"playing": False}

    def op_sound_delete(self, args: dict[str, Any]) -> dict[str, Any]:
        sound = self._sound_of(args.get("id"))
        if sound.builtin:
            raise ApiError("The sounds supplied with JellyTimer cannot be deleted.", "read_only")
        used = self.service.sound_usages(sound.id)
        note = (
            f" {len(used)} alarm(s), program(s) or setting(s) use it and will fall back to the default sound."
            if used
            else ""
        )
        ask = self.confirmation(
            args, "delete_sound", {"sound": self.sound_dict(sound, usage=True)}, f"This deletes « {sound.name} ».{note}"
        )
        if ask:
            return ask
        if self.service.audio.is_playing(PREVIEW_KEY):
            self.service.audio.stop(PREVIEW_KEY)
        reset = self.service.delete_sound(sound.id)
        self.ui.refresh()
        return {"done": True, "deleted": self.sound_dict(sound), "references_reset": reset}
