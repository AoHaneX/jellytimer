import json
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from jellytimer.models.alarm import Alarm
from jellytimer.models.common import ValidationError
from jellytimer.models.settings import Shortcut, default_shortcuts
from jellytimer.models.sound import Sound, SoundPlan
from jellytimer.platform import autostart
from jellytimer.platform.hotkeys import FakeRegistrar, GlobalHotkeys, find_conflicts, parse_hotkey
from jellytimer.services.api import ApiError, JellyTimerApi
from jellytimer.services.backup import BackupError, export_backup, read_backup, restore_backup


def test_parse_hotkey():
    assert parse_hotkey("Ctrl+Alt+Space") == (0x2 | 0x1, 0x20)
    assert parse_hotkey("shift+F5") == (0x4, 0x74)
    assert parse_hotkey("Ctrl+Alt+J") == (0x3, ord("J"))
    for bad in ("J", "Ctrl+", "Hyper+J", "Ctrl+Alt+é", "Ctrl+F99"):
        with pytest.raises(ValueError):
            parse_hotkey(bad)


def test_conflicts_between_actions_are_detected():
    shortcuts = default_shortcuts()
    shortcuts["stop_ringing"] = Shortcut("shift+ctrl+r")  # same chord as timer_reset, written differently
    assert list(find_conflicts(shortcuts).values()) == [["timer_reset", "stop_ringing"]]


def test_global_hotkeys_register_only_what_is_flagged_and_report_problems():
    taken = {parse_hotkey("Ctrl+Shift+L")}
    registrar = FakeRegistrar(taken)
    calls = []
    hotkeys = GlobalHotkeys(registrar, calls.append)
    shortcuts = default_shortcuts()
    assert hotkeys.apply(shortcuts) == {} and registrar.registered == {}  # nothing global by default
    shortcuts["stopwatch_toggle"].global_ = True
    shortcuts["stopwatch_lap"].global_ = True  # already used by another application
    shortcuts["open_app"] = Shortcut("J", global_=True)  # a global chord needs a modifier
    problems = hotkeys.apply(shortcuts)
    assert set(problems) == {"stopwatch_lap", "open_app"} and len(registrar.registered) == 1
    (hotkey_id,) = hotkeys.ids
    hotkeys.triggered(hotkey_id)
    hotkeys.triggered(12345)  # unknown ids are ignored
    assert calls == ["stopwatch_toggle"]
    hotkeys.clear()
    assert registrar.registered == {}


def test_global_conflict_is_refused_for_both_actions():
    registrar = FakeRegistrar()
    hotkeys = GlobalHotkeys(registrar, lambda _: None)
    shortcuts = default_shortcuts()
    for action in ("timer_toggle", "timer_reset"):
        shortcuts[action] = Shortcut("Ctrl+Alt+Q", global_=True)
    assert set(hotkeys.apply(shortcuts)) == {"timer_toggle", "timer_reset"} and not registrar.registered


def test_autostart_is_opt_in_and_uses_the_given_run_key():
    key = autostart.MemoryRunKey()
    manager = autostart.Autostart(key)
    assert not manager.is_enabled()  # never enabled automatically
    manager.set_enabled(True)
    assert manager.is_enabled() and key.value.endswith("--background")
    manager.set_enabled(False)
    assert key.get() is None


def test_backup_roundtrip_with_sounds(env, tmp_path):
    svc = env.service
    source = tmp_path / "chime.wav"
    source.write_bytes(b"RIFFdata")
    sound = svc.library.import_file(source, "Carillon")
    svc.save_alarm(Alarm(name="Cours", time="09:00", repeat="daily", sound=SoundPlan(sound.id)))
    svc.create_timer("Thé", 2)
    env.advance(3)
    backup = tmp_path / "save.zip"
    export_backup(svc, backup)
    svc.delete_alarm(svc.alarms[0].id)
    svc.delete_sound(sound.id)
    svc.db.history_clear()
    summary = restore_backup(svc, backup)
    assert (summary.alarms, summary.sounds, summary.history, summary.skipped) == (1, 1, 1, 0)
    assert svc.alarms[0].name == "Cours" and svc.library.exists(sound.id)
    assert svc.history()[0].name == "Thé" and len(svc.programs) >= 7


def test_backup_rejects_foreign_or_hostile_files(tmp_path):
    notzip = tmp_path / "a.zip"
    notzip.write_text("hello")
    with pytest.raises(BackupError):
        read_backup(notzip)
    other = tmp_path / "b.zip"
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("data.json", json.dumps({"format": "something-else"}))
    with pytest.raises(BackupError):
        read_backup(other)
    future = tmp_path / "c.zip"
    with zipfile.ZipFile(future, "w") as z:
        z.writestr("data.json", json.dumps({"format": "jellytimer.backup", "version": 99}))
    with pytest.raises(BackupError):
        read_backup(future)


def test_restore_skips_invalid_items_and_never_writes_outside_the_library(env, tmp_path):
    svc = env.service
    bad = tmp_path / "bad.zip"
    data = {
        "format": "jellytimer.backup",
        "version": 1,
        "alarms": [{"time": "99:99"}, {"name": "Ok", "time": "10:00"}],
        "programs": [{"phases": []}],
        "sounds": [{"id": "x", "name": "x", "file": "..\\escape.wav"}],
        "history": [
            {"started_at": "garbage"},
            {"started_at": "2026-01-01T10:00:00", "kind": "timer", "name": "n", "status": "completed"},
        ],
    }
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("data.json", json.dumps(data))
        z.writestr("sounds/../../escape.wav", b"x")
        z.writestr("sounds/sub/inner.wav", b"x")
    summary = restore_backup(svc, bad)
    assert (summary.alarms, summary.programs, summary.history, summary.sounds) == (1, 0, 1, 0) and summary.skipped == 4
    assert not (tmp_path / "escape.wav").exists() and not (tmp_path.parent / "escape.wav").exists()


@pytest.mark.parametrize(
    "name",
    [
        "D:x.wav",
        "C:x.wav",
        "x:y.mp3",
        "a.wav:stream",
        "..\\a.wav",
        "a/b.wav",
        ".hidden.wav",
        'a".wav',
        "run.exe",
        "noext",
    ],
)
def test_a_sound_file_name_cannot_leave_the_sounds_folder(name):
    # On Windows "D:x.wav" joined to a folder of another drive replaces that folder: only plain audio names pass.
    with pytest.raises(ValidationError):
        Sound.from_dict({"id": "x", "name": "x", "file": name})


@pytest.mark.parametrize("name", ["0123456789ab.wav", "Mon son (2).MP3", "été.flac", "a-b_c.ogg"])
def test_plain_audio_file_names_are_still_accepted(name):
    assert Sound.from_dict({"id": "x", "name": "x", "file": name}).file == name


def test_restore_never_writes_a_sound_to_another_drive(env, tmp_path, monkeypatch):
    svc = env.service
    written: list[Path] = []
    real_write = Path.write_bytes

    def spy(self, data):  # writes inside the sounds folder for real; anywhere else is only recorded, never done
        written.append(self)
        return real_write(self, data) if self.parent == svc.library.sounds_dir else len(data)

    monkeypatch.setattr(Path, "write_bytes", spy)
    data = {
        "format": "jellytimer.backup",
        "version": 1,
        "sounds": [
            {"id": "a", "name": "ok", "file": "ok.wav"},
            {"id": "b", "name": "other drive", "file": "D:x.wav"},
        ],
    }
    hostile = tmp_path / "hostile.zip"
    with zipfile.ZipFile(hostile, "w") as z:
        z.writestr("data.json", json.dumps(data))
        z.writestr("sounds/ok.wav", b"RIFFdata")
        z.writestr("sounds/D:x.wav", b"RIFFdata")
    summary = restore_backup(svc, hostile)
    assert (summary.sounds, summary.skipped) == (1, 1)
    assert written == [svc.library.sounds_dir / "ok.wav.restore"]  # staged, then renamed; nothing on another drive
    assert (svc.library.sounds_dir / "ok.wav").read_bytes() == b"RIFFdata"


def _disk_full(*args, **kwargs):
    raise sqlite3.OperationalError("database or disk is full")


def test_a_failed_restore_changes_nothing(env, tmp_path, monkeypatch):
    svc = env.service
    chime = tmp_path / "chime.wav"
    chime.write_bytes(b"RIFFdata")
    sound = svc.library.import_file(chime, "Carillon")
    svc.save_alarm(Alarm(name="Avant", time="09:00", repeat="daily"))
    svc.create_timer("Thé", 2)
    env.advance(3)
    kept_file = svc.library.path_of(sound)
    data = {
        "format": "jellytimer.backup",
        "version": 1,
        "alarms": [{"name": "Après", "time": "10:00"}],
        "sounds": [{"id": "n", "name": "Neuf", "file": "neuf.wav"}],
        "history": [{"started_at": "2026-01-01T10:00:00", "kind": "timer", "name": "n", "status": "completed"}],
    }
    backup = tmp_path / "other.zip"
    with zipfile.ZipFile(backup, "w") as z:
        z.writestr("data.json", json.dumps(data))
        z.writestr("sounds/neuf.wav", b"RIFFnew")
    with monkeypatch.context() as patch:
        patch.setattr(svc.db, "history_add", _disk_full)  # fails in the middle of the database work
        with pytest.raises(BackupError):
            restore_backup(svc, backup)
    sounds_dir = svc.library.sounds_dir
    assert kept_file.read_bytes() == b"RIFFdata" and not (sounds_dir / "neuf.wav").exists()
    assert not list(sounds_dir.glob("*.restore"))  # no staged file left behind

    def unchanged(service):
        assert [a.name for a in service.alarms] == ["Avant"]
        assert service.library.exists(sound.id) and service.library.get("n") is None
        assert service.history()[0].name == "Thé"

    unchanged(svc)  # the live state...
    unchanged(env.restart())  # ...and what a restart reads from the database agree


def test_restoring_over_the_same_sounds_keeps_their_files(env, tmp_path):
    svc = env.service
    chime = tmp_path / "chime.wav"
    chime.write_bytes(b"RIFFdata")
    sound = svc.library.import_file(chime, "Carillon")
    backup = tmp_path / "save.zip"
    export_backup(svc, backup)
    summary = restore_backup(svc, backup)  # same file names as the ones being replaced
    assert summary.sounds == 1 and svc.library.path_of(sound).read_bytes() == b"RIFFdata"
    assert [p.name for p in svc.library.sounds_dir.iterdir()] == [sound.file]


def test_a_stored_sound_with_a_hostile_file_name_is_ignored_on_load(env):
    svc = env.service
    svc.db.put("sounds", "z", {"id": "z", "name": "z", "file": "D:x.wav"})
    svc.library.reload()
    assert svc.library.get("z") is None and any("Son ignoré" in w for w in svc.db.warnings)


def test_api_reads_and_controls_timers(env):
    api = JellyTimerApi(env.service)
    started = api.start_timer("Thé", 180)
    env.advance(30)
    (active,) = api.list_active_timers()
    assert active["name"] == "Thé" and active["remaining_s"] == 150 and active["ends_at"]
    assert api.pause_timer(started["id"])["state"] == "paused"
    assert api.resume_timer(started["id"])["state"] == "running"
    with pytest.raises(ApiError):
        api.pause_timer("nope")
    with pytest.raises(ApiError):
        api.start_timer("x", 0)


def test_api_alarm_is_only_a_proposal_until_confirmed(env):
    api = JellyTimerApi(env.service)
    proposal = api.propose_alarm("Sport", "18:30", repeat="days", days=[1, 3])
    assert api.list_alarms() == [] and proposal["alarm"]["next_occurrence"] == "2026-01-06T18:30"
    created = api.confirm_alarm(proposal["proposal_id"])
    assert created["name"] == "Sport" and len(api.list_alarms()) == 1
    with pytest.raises(ApiError):
        api.confirm_alarm(proposal["proposal_id"])  # a proposal is used once
    with pytest.raises(ApiError):
        api.propose_alarm("Bad", "25:00")


def test_api_programs_and_focus_history(env):
    api = JellyTimerApi(env.service)
    program = next(p for p in api.list_programs() if p["kind"] == "pomodoro")
    assert api.run_program(program["id"])["started"] == "Pomodoro classique"
    with pytest.raises(ApiError):
        api.run_program("zzz")
    result = api.focus_history(7)
    assert result["today_s"] == 0 and result["completed_sessions"] == 0
    assert env.clock.now() == datetime(2026, 1, 5, 8, 0)


def test_a_corrupted_archive_is_a_backup_error_not_a_crash(tmp_path):
    good = {"format": "jellytimer.backup", "version": 1, "alarms": []}
    damaged = tmp_path / "damaged.zip"
    with zipfile.ZipFile(damaged, "w", zipfile.ZIP_STORED) as z:
        z.writestr("data.json", json.dumps(good))
    raw = bytearray(damaged.read_bytes())
    raw[raw.index(b"jellytimer.backup")] ^= 0xFF  # one wrong byte inside the data: the checksum no longer matches
    damaged.write_bytes(raw)
    with pytest.raises(BackupError):
        read_backup(damaged)


def test_alarms_in_the_history_survive_a_backup(env, tmp_path):
    svc = env.service
    svc.save_alarm(Alarm(name="Réveil", time="08:30"))
    env.advance(30 * 60 + 10, step=10)
    target = tmp_path / "b.zip"
    export_backup(svc, target)
    assert restore_backup(svc, target).history == 1
    assert [e.kind for e in svc.history(kind="alarm")] == ["alarm"]


def test_a_backup_with_a_too_heavy_sound_is_refused_with_a_clear_message(tmp_path, monkeypatch):
    from jellytimer.services import backup

    monkeypatch.setattr(backup, "MAX_SOUND", 100)
    heavy = tmp_path / "heavy.zip"
    with zipfile.ZipFile(heavy, "w") as z:
        z.writestr("data.json", json.dumps({"format": "jellytimer.backup", "version": 1}))
        z.writestr("sounds/big.wav", b"x" * 500)
    with pytest.raises(BackupError, match="trop lourd"):
        read_backup(heavy)
