"""Backup and restore of the user data (alarms, programs, sound library, history, preferences) as a ZIP file.

Restoring validates everything before touching the current data and only reads the two kinds of entry a backup
contains (``data.json`` and ``sounds/<plain file name>``): nothing is ever extracted by path.
"""

from __future__ import annotations

import json
import sqlite3
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .. import __version__
from ..models.alarm import Alarm
from ..models.common import ValidationError, get_int, get_str
from ..models.history import HistoryEntry
from ..models.program import Program
from ..models.settings import Settings
from ..models.sound import Sound
from .app_service import JellyTimerService

FORMAT = "jellytimer.backup"
VERSION = 1
MAX_JSON = 20 * 1024 * 1024
MAX_SOUND = 20 * 1024 * 1024
MAX_TOTAL = 200 * 1024 * 1024
MAX_ITEMS = 20_000


class BackupError(ValueError):
    """The file is not a usable JellyTimer backup."""


@dataclass
class RestoreSummary:
    alarms: int = 0
    programs: int = 0
    sounds: int = 0
    history: int = 0
    skipped: int = 0


def export_backup(service: JellyTimerService, target: Path) -> None:
    custom = [s for s in service.library.all() if not s.builtin]
    data = {
        "format": FORMAT,
        "version": VERSION,
        "app_version": __version__,
        "created": datetime.now().isoformat(timespec="seconds"),
        "alarms": [a.to_dict() for a in service.alarms],
        "programs": [p.to_dict() for p in service.programs],
        "sounds": [s.to_dict() for s in custom],
        "settings": {k: v for k, v in service.settings.to_dict().items() if k != "start_with_windows"},
        "history": [
            {
                "started_at": e.started_at.isoformat(timespec="seconds"),
                "kind": e.kind,
                "name": e.name,
                "planned_s": e.planned_s,
                "actual_s": e.actual_s,
                "status": e.status,
                "focus_s": e.focus_s,
                "program_id": e.program_id,
                "goal": e.goal,
            }
            for e in service.history(limit=1_000_000)
        ],
    }
    part = target.with_name(target.name + ".part")  # an error must never destroy the previous backup of that name
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("data.json", json.dumps(data, ensure_ascii=False, indent=1))
            for sound in custom:
                path = service.library.path_of(sound)
                if path.is_file():
                    archive.write(path, f"sounds/{sound.file}")
        part.replace(target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _history_from(raw: Any) -> HistoryEntry:
    if not isinstance(raw, dict):
        raise ValidationError("history: object expected")
    try:
        started = datetime.fromisoformat(str(raw["started_at"]))
    except (KeyError, ValueError) as exc:
        raise ValidationError("history: invalid date") from exc
    status = get_str(raw, "status", "completed", 20)
    kind = get_str(raw, "kind", "timer", 20)
    if status not in ("completed", "cancelled", "interrupted") or kind not in (
        "timer", "stopwatch", "pomodoro", "program", "nap", "alarm",
    ):  # fmt: skip
        raise ValidationError("history: unknown kind or status")
    return HistoryEntry(
        kind,
        get_str(raw, "name", "", 200),
        get_int(raw, "planned_s", 0, 0, 10**7),
        get_int(raw, "actual_s", 0, 0, 10**7),
        status,
        started.replace(tzinfo=None),
        get_int(raw, "focus_s", 0, 0, 10**7),
        get_str(raw, "program_id", "", 40),
        get_str(raw, "goal", "", 120),
    )


def read_backup(source: Path) -> dict[str, Any]:
    """Validate a backup file and return its decoded content (nothing is written)."""
    try:
        return _read_archive(source)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as exc:
        # damaged member (bad checksum, truncated data) or unsupported compression/encryption
        raise BackupError("Sauvegarde invalide ou endommagée.") from exc


def _read_archive(source: Path) -> dict[str, Any]:
    try:
        archive = zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError) as exc:
        raise BackupError("Ce fichier n'est pas une sauvegarde JellyTimer.") from exc
    with archive:
        infos = {i.filename: i for i in archive.infolist()}
        info = infos.get("data.json")
        if info is None or info.file_size > MAX_JSON:
            raise BackupError("Sauvegarde invalide : data.json absent ou trop lourd.")
        if sum(i.file_size for i in infos.values()) > MAX_TOTAL:
            raise BackupError("Sauvegarde trop lourde : 200 Mo maximum.")
        try:
            data = json.loads(archive.read("data.json"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise BackupError("Sauvegarde invalide : data.json illisible.") from exc
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise BackupError("Ce fichier n'est pas une sauvegarde JellyTimer.")
        if not isinstance(data.get("version"), int) or data["version"] > VERSION:
            raise BackupError("Cette sauvegarde provient d'une version plus récente de JellyTimer.")
        sound_files: dict[str, bytes] = {}
        for name, entry in infos.items():
            if name.startswith("sounds/") and len(name) > 7 and "/" not in name[7:] and "\\" not in name:
                if entry.file_size > MAX_SOUND:
                    raise BackupError(f"Fichier audio trop lourd dans la sauvegarde (20 Mo maximum) : {name}")
                sound_files[name[7:]] = archive.read(name)
    for key in ("alarms", "programs", "sounds", "history"):
        if not isinstance(data.get(key, []), list) or len(data.get(key, [])) > MAX_ITEMS:
            raise BackupError(f"Sauvegarde invalide : « {key} » incorrect.")
    data["_sound_files"] = sound_files
    return data


def restore_backup(service: JellyTimerService, source: Path) -> RestoreSummary:
    """Replace the current alarms, programs, custom sounds, history and settings with the backup's content."""
    data = read_backup(source)
    summary = RestoreSummary()

    def decode(items: list[Any], builder: Any) -> list[Any]:
        out = []
        for raw in items:
            try:
                out.append(builder(raw))
            except (ValidationError, ValueError, TypeError):
                summary.skipped += 1
        return out

    alarms = decode(data.get("alarms", []), Alarm.from_dict)
    programs = decode(data.get("programs", []), Program.from_dict)
    sounds = [s for s in decode(data.get("sounds", []), Sound.from_dict) if not s.builtin]
    history = decode(data.get("history", []), _history_from)
    settings = Settings.from_dict(data.get("settings", {}))
    files: dict[str, bytes] = data["_sound_files"]

    usable = [s for s in sounds if s.file in files]
    summary.skipped += len(sounds) - len(usable)
    sounds_dir = service.library.sounds_dir
    old_sounds = [s for s in service.library.all() if not s.builtin]
    before = (list(service.alarms), list(service.programs), service.settings, service.scheduler.to_state())
    staged: list[tuple[Path, Path]] = []  # (provisional file, final file)
    # All or nothing: new sound files are written under a provisional name, the database work is one transaction, and
    # the old files are only deleted once it is committed. On any failure the previous data is back, files included.
    try:
        sounds_dir.mkdir(parents=True, exist_ok=True)
        for sound in usable:
            temp = sounds_dir / f"{sound.file}.restore"
            temp.write_bytes(files[sound.file])
            staged.append((temp, sounds_dir / sound.file))
        with service.db.transaction():
            for old in old_sounds:
                service.library.remove(old.id, delete_file=False)
            for existing in list(service.alarms):
                service.delete_alarm(existing.id)
            for existing_program in list(service.programs):
                service.delete_program(existing_program.id)
            service.db.history_clear()
            for sound in usable:
                service.library.put(sound)
            for alarm in alarms:
                service.save_alarm(alarm, rearm=False)
            for program in programs:
                service.save_program(program)
            for entry in history:
                service.db.history_add(entry)
            settings.start_with_windows = service.settings.start_with_windows
            settings.window_geometry = service.settings.window_geometry
            service.settings = settings
            service.save_settings()
    except BaseException as exc:
        for temp, _ in staged:
            temp.unlink(missing_ok=True)
        service.alarms, service.programs, service.settings = before[0], before[1], before[2]
        service.scheduler.restore_state(before[3])
        service.scheduler.grace = timedelta(minutes=service.settings.missed_grace_minutes)
        service.library.reload()  # the transaction was rolled back: memory follows the database again
        if isinstance(exc, OSError | sqlite3.Error):
            raise BackupError("La restauration a échoué : vos données n'ont pas été modifiées.") from exc
        raise
    for old in old_sounds:  # committed: from here a leftover file is harmless, so nothing below can fail the restore
        if old.file:
            try:
                (sounds_dir / old.file).unlink(missing_ok=True)
            except OSError:
                pass  # e.g. still playing: it stays as an unreferenced file
    installed = 0
    for temp, final in staged:
        try:
            temp.replace(final)
            installed += 1
        except OSError:
            temp.unlink(missing_ok=True)
    summary.skipped += len(staged) - installed
    summary.alarms, summary.programs = len(alarms), len(programs)
    summary.sounds, summary.history = installed, len(history)
    return summary
