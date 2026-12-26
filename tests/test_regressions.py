"""Small defects found by the review, one test each (the larger ones are next to their feature)."""

from __future__ import annotations

import shutil
import sys
import zipfile
from datetime import datetime

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from jellytimer.core.clock import FakeClock
from jellytimer.core.timers import TimerEngine
from jellytimer.models.common import ValidationError
from jellytimer.models.history import HistoryEntry
from jellytimer.models.program import Program, nap_program, pomodoro_program
from jellytimer.platform import autostart
from jellytimer.services.api import ApiError, JellyTimerApi
from jellytimer.services.app_service import history_to_csv
from jellytimer.services.backup import export_backup
from jellytimer.services.events import RingStarted
from jellytimer.ui.pages.base import KeyedRows


def test_starting_the_stopwatch_again_after_stop_begins_a_new_measure(env):
    svc = env.service
    svc.stopwatch_action("start")
    env.clock.advance(60)
    svc.stopwatch_action("stop")
    svc.stopwatch_action("start")
    env.clock.advance(30)
    svc.stopwatch_action("stop")
    assert [e.actual_s for e in svc.history()] == [30, 60]


def test_a_session_waiting_for_continue_is_recorded_when_the_application_closes(env):
    svc = env.service
    program = svc.save_program(pomodoro_program(cycles=2, focus_min=1, short_min=1, auto_advance=False))
    svc.run_program(program.id)
    env.advance(65)
    assert not svc.history()  # the focus phase is over, the session waits for « Continuer »
    svc.shutdown()
    entry = env.restart().history()[0]
    assert (entry.kind, entry.status, entry.focus_s) == ("pomodoro", "interrupted", 60)


def test_nothing_is_written_every_five_seconds_while_nothing_counts_down(env, monkeypatch):
    svc = env.service
    writes = []
    real = svc.db.kv_set
    monkeypatch.setattr(svc.db, "kv_set", lambda key, value: (writes.append(key), real(key, value))[1])
    env.advance(60)
    assert "active" not in writes
    svc.create_timer("Thé", 600)
    writes.clear()
    env.advance(60)
    assert "active" in writes  # a running timer still refreshes its deadline


def test_a_failing_listener_never_stops_the_others_or_the_ring(env):
    svc = env.service
    calls = []

    def broken(event):
        raise RuntimeError("listener bug")

    svc.add_listener(broken)
    svc.add_listener(calls.append)
    svc.create_timer("Thé", 2)
    env.advance(3)
    assert any(isinstance(e, RingStarted) for e in calls) and env.backend.playing


def test_csv_neutralises_a_leading_tab_or_carriage_return():
    now = datetime(2026, 1, 5)
    text = history_to_csv(
        [
            HistoryEntry("timer", "\t=1+1", 1, 1, "completed", now),
            HistoryEntry("timer", "\r=1+1", 1, 1, "completed", now),
        ]
    )
    assert "'\t=1+1" in text and "'\r=1+1" in text


def test_api_reports_bad_input_as_api_errors(env):
    api = JellyTimerApi(env.service)
    with pytest.raises(ApiError):
        api.focus_history("abc")
    with pytest.raises(ApiError):
        api.propose_alarm("Passée", "08:00", date_="2025-01-01")  # a date in the past: it would never ring


def test_a_run_from_the_sources_never_replaces_the_installed_autostart_entry(monkeypatch):
    key = autostart.MemoryRunKey()
    key.value = '"C:\\Program Files\\JellyTimer\\JellyTimer.exe" --background'
    manager = autostart.Autostart(key)
    monkeypatch.delattr(sys, "frozen", raising=False)
    manager.refresh()
    assert key.value.startswith('"C:\\Program Files')
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    manager.refresh()
    assert key.value == autostart.launch_command()


def test_a_failed_copy_leaves_no_partial_sound(env, tmp_path, monkeypatch):
    source = tmp_path / "a.wav"
    shutil.copyfile(_any_wav(), source)

    def half_copy(src, dst):
        dst.write_bytes(b"half")
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copyfile", half_copy)
    with pytest.raises(OSError):
        env.service.library.import_file(source, "x")
    assert list(env.service.library.sounds_dir.iterdir()) == []


def _any_wav():
    from jellytimer.paths import asset

    return asset("sounds", "soft.wav")


def test_a_failed_export_keeps_the_previous_backup(env, tmp_path, monkeypatch):
    target = tmp_path / "backup.zip"
    export_backup(env.service, target)
    before = target.read_bytes()

    def boom(self, name, data, *args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(zipfile.ZipFile, "writestr", boom)
    with pytest.raises(OSError):
        export_backup(env.service, target)
    assert target.read_bytes() == before and not list(tmp_path.glob("*.part"))


def test_badly_typed_stored_values_do_not_break_loading_or_the_end_of_a_nap():
    base = nap_program(rest_min=1).to_dict()
    base["params"]["snooze_min"] = "abc"
    with pytest.raises(ValidationError):
        Program.from_dict(base)
    clock = FakeClock(datetime(2026, 1, 5, 8, 0))
    row = {"id": "t", "name": "x", "countdown": {"state": "running", "duration_ms": 1000, "end_utc": float("inf")}}
    assert TimerEngine(clock).restore([row]) == []  # skipped, no OverflowError


def test_rows_follow_the_order_of_the_items_when_one_changes(qapp):
    host = QWidget()
    layout = QVBoxLayout(host)
    rows = KeyedRows(layout, lambda key, data: (lambda w: (w, lambda d: w.setText(d)))(QLabel(key)))
    rows.sync([("a", "A"), ("b", "B")])
    rows.sync([("b", "B"), ("a", "A")])
    assert [layout.itemAt(i).widget().text() for i in range(layout.count())] == ["B", "A"]
    assert layout.count() == 2


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])
