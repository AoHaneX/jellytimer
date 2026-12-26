import json
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from jellytimer.models.alarm import Alarm
from jellytimer.models.common import ValidationError
from jellytimer.models.history import HistoryEntry
from jellytimer.models.program import Program
from jellytimer.models.settings import SHORTCUT_ACTIONS, Settings
from jellytimer.models.sound import Sound, SoundPlan
from jellytimer.storage.database import SCHEMA_VERSION, Database, StorageError


def test_database_roundtrip(tmp_path):
    db = Database(tmp_path / "t.db")
    db.put("alarms", "a", {"x": 1}, 1)
    db.put("alarms", "b", {"x": 2}, 0)
    db.kv_set("k", {"v": [1, 2]})
    db.close()
    db = Database(tmp_path / "t.db")
    assert [r["x"] for r in db.rows("alarms")] == [2, 1]  # position order
    assert db.kv_get("k") == {"v": [1, 2]} and db.kv_get("absent", 5) == 5
    db.delete("alarms", "a")
    assert len(db.rows("alarms")) == 1


def test_corrupt_database_is_quarantined_not_deleted(tmp_path):
    path = tmp_path / "t.db"
    path.write_bytes(b"this is not a database" * 50)
    db = Database(path)
    assert db.recovered_from is not None and db.recovered_from.read_bytes().startswith(b"this is not")
    db.put("programs", "p", {"a": 1})  # the new database works
    assert db.rows("programs") == [{"a": 1}]


def test_newer_schema_is_refused_and_left_alone(tmp_path):
    path = tmp_path / "t.db"
    conn = sqlite3.connect(path)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()
    with pytest.raises(StorageError):
        Database(path)
    assert path.exists()


def test_a_healthy_database_that_cannot_be_opened_is_never_quarantined(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    Database(path).close()

    def locked(self):  # a lock held by a backup tool, a read-only file: OperationalError, not corruption
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Database, "_open", locked)
    with pytest.raises(StorageError):
        Database(path)
    assert path.exists() and not list(tmp_path.glob("*.corrupt-*"))


def test_unreadable_rows_are_skipped_and_reported(tmp_path):
    db = Database(tmp_path / "t.db")
    db._conn.execute("INSERT INTO alarms(id, position, data) VALUES('bad', 0, '{not json')")
    db.put("alarms", "ok", {"x": 1})
    assert db.rows("alarms") == [{"x": 1}] and any("bad" in w for w in db.warnings)


def test_history_filters_and_delete(tmp_path):
    db = Database(tmp_path / "t.db")
    for day, kind, name in ((1, "timer", "Thé"), (2, "pomodoro", "Travail 100%"), (3, "timer", "Pâtes")):
        db.history_add(HistoryEntry(kind, name, 60, 60, "completed", datetime(2026, 1, day, 10)))
    assert [e.name for e in db.history_query(kind="timer")] == ["Pâtes", "Thé"]
    assert [e.name for e in db.history_query(since=datetime(2026, 1, 2), until=datetime(2026, 1, 2, 23))] == [
        "Travail 100%"
    ]
    assert len(db.history_query(text="100%")) == 1 and db.history_query(text="%") == db.history_query(text="%")[:1]
    db.history_delete([e.id for e in db.history_query(kind="timer")])
    assert len(db.history_query()) == 1
    db.history_clear()
    assert db.history_query() == []


@pytest.mark.parametrize(
    "data",
    [
        {"time": "25:99"},
        {"time": "7h"},
        {"time": "07:00", "date": "demain"},
        {"time": "07:00", "repeat": "yearly"},
        {"time": "07:00", "repeat": "days", "days": []},
        {"time": "07:00", "days": "lundi"},
        {"time": "07:00", "enabled": "yes"},
        {"time": "07:00", "sound": {"volume": "loud"}},
        "not an object",
    ],
)
def test_invalid_alarm_data_is_rejected(data):
    with pytest.raises(ValidationError):
        Alarm.from_dict(data)


def test_alarm_values_are_clamped_and_roundtrip():
    alarm = Alarm.from_dict({"time": "07:00", "ring_seconds": 999999, "snooze_minutes": 0, "sound": {"volume": 500}})
    assert alarm.ring_seconds == 3600 and alarm.snooze_minutes == 1 and alarm.sound.volume == 100
    assert Alarm.from_dict(json.loads(json.dumps(alarm.to_dict()))) == alarm


@pytest.mark.parametrize(
    "data",
    [
        {"phases": []},
        {"phases": "x"},
        {"phases": [{"seconds": 10}], "color": "red"},
        {"phases": [{"seconds": 10}], "kind": "x"},
        {"phases": [{"seconds": 10}] * 61},
    ],
)
def test_invalid_program_data_is_rejected(data):
    with pytest.raises(ValidationError):
        Program.from_dict(data)


def test_sound_file_name_cannot_escape_the_library():
    for bad in ("..\\evil.wav", "../evil.wav", "C:/x.wav", ".hidden"):
        with pytest.raises(ValidationError):
            Sound.from_dict({"id": "s", "name": "x", "file": bad})
    assert (
        Sound.from_dict(
            {"id": "s", "name": "x", "file": "a.wav", "clip_start_ms": 5000, "clip_end_ms": 1000}
        ).clip_end_ms
        == 0
    )


def test_settings_bad_values_fall_back_to_defaults():
    s = Settings.from_dict(
        {
            "master_volume": 9999,
            "language": 3,
            "stopwatch_precision": "nano",
            "close_to_tray": "yes",
            "shortcuts": {"timer_toggle": {"key": "Ctrl+Q", "global": True}, "bogus": {"key": "x"}},
            "quick_add_minutes": [0, 1000],
        }
    )
    assert (
        s.master_volume == 100 and s.language == "fr" and s.stopwatch_precision == "centi" and s.close_to_tray is True
    )
    assert s.shortcuts["timer_toggle"].key == "Ctrl+Q" and s.shortcuts["timer_toggle"].global_ is True
    assert "bogus" not in s.shortcuts and set(s.shortcuts) == set(SHORTCUT_ACTIONS)
    assert s.quick_add_minutes == [1, 600]
    assert Settings.from_dict("garbage") == Settings()
    assert Settings.from_dict(s.to_dict()) == s


def test_sound_plan_defaults():
    plan = SoundPlan.from_dict({})
    assert plan.sound_id == "default" and not plan.silent and SoundPlan("none").silent


def test_waveform_peaks_follow_the_loudness_of_a_wav(tmp_path):
    import math
    import struct
    import wave

    from jellytimer.core.waveform import peaks

    path = tmp_path / "tone.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        silence = b"\x00\x00" * 8000
        tone = b"".join(struct.pack("<h", int(20000 * math.sin(i / 5))) for i in range(8000))
        wav.writeframes(silence + tone)  # one second of silence, then one second of tone
    values = peaks(path, 20)
    assert values is not None and len(values) == 20
    assert max(values[:9]) < 0.01 and min(values[11:]) > 0.5
    assert peaks(tmp_path / "missing.wav") is None
    (tmp_path / "song.mp3").write_bytes(b"ID3")
    assert peaks(tmp_path / "song.mp3") is None  # not a real MP3
    (tmp_path / "song.m4a").write_bytes(b"\x00" * 64)
    assert peaks(tmp_path / "song.m4a") is None


def test_waveform_and_length_of_compressed_formats(tmp_path):
    # half-tone.*: a 440 Hz tone for about 0.3 s, then silence up to 0.5 s (generated once with ffmpeg)
    from jellytimer.core.waveform import duration_ms, peaks

    accented = tmp_path / "Hélène vérif"  # a user name with accents must work too
    accented.mkdir()
    for extension in ("mp3", "flac", "ogg"):
        path = accented / f"half-tone.{extension}"
        path.write_bytes((Path(__file__).parent / "data" / f"half-tone.{extension}").read_bytes())
        values = peaks(path, 20)
        assert values is not None and len(values) == 20, extension
        assert min(values[:8]) > 0.1 and max(values[13:]) < 0.05, extension  # the tone is quiet (sine at 1/8)
        assert 450 <= duration_ms(path) <= 550, extension
