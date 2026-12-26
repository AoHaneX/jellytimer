import sqlite3
from datetime import datetime

import pytest

from jellytimer.core.countdown import PAUSED, RUNNING
from jellytimer.models.alarm import Alarm
from jellytimer.models.common import ValidationError
from jellytimer.models.program import Program, nap_program, pomodoro_program
from jellytimer.models.sound import SoundPlan
from jellytimer.platform.mci import AudioError
from jellytimer.services.app_service import history_to_csv
from jellytimer.services.events import MissedAlarms, Notice, RingEnded, RingStarted


def test_first_launch_seeds_editable_presets_once(env):
    names = [p.name for p in env.service.programs]
    assert "Pomodoro classique" in names and "Sieste 2 h" in names
    env.service.delete_program(env.service.programs[0].id)
    count = len(env.service.programs)
    restarted = env.restart()
    assert len(restarted.programs) == count  # a deleted preset does not come back by itself
    assert restarted.restore_default_programs() == 1


def test_timer_expiry_rings_records_history_and_stops_audio(env):
    svc = env.service
    item = svc.create_timer("Thé", 180, SoundPlan("builtin:bell", max_seconds=10))
    env.advance(181)
    assert [r.ring.title for r in env.of(RingStarted)] == ["Thé"]
    assert env.backend.playing  # a sound is playing
    ring_id = env.of(RingStarted)[0].ring.id
    svc.stop_ring(ring_id)
    assert not env.backend.playing and env.of(RingEnded)[0].reason == "stopped"
    entry = svc.history()[0]
    assert (entry.kind, entry.name, entry.status, entry.actual_s) == ("timer", "Thé", "completed", 180)
    assert item.state == "idle" and svc.timers.remaining_ms(item.id) == 180_000  # acknowledged: full length again


def test_a_finished_timer_goes_back_to_its_set_length_whatever_ends_its_ring(env):
    svc = env.service
    long = svc.create_timer("Long", 600, SoundPlan("builtin:bell", max_seconds=5))
    svc.timer_action(long.id, "add", 300)  # stretched to 15 min, but it was set to 10
    env.advance(901)
    assert long.state == "finished"
    env.advance(10)  # nobody stops it: the ring times out
    assert long.state == "idle" and svc.timers.remaining_ms(long.id) == 600_000
    svc.timer_action(long.id, "start")  # not stuck at zero: it starts again
    assert long.state == "running"


def test_ring_ends_by_itself_after_its_maximum_duration(env):
    env.service.create_timer("x", 5, SoundPlan("builtin:bell", loop=True, max_seconds=8))
    env.advance(20)
    assert [e.reason for e in env.of(RingEnded)] == ["timeout"] and not env.backend.playing


def test_cancelled_timer_is_recorded_as_cancelled_once(env):
    svc = env.service
    item = svc.create_timer("Court", 600)
    env.advance(120)
    svc.timer_action(item.id, "stop")
    svc.timer_action(item.id, "stop")
    entries = svc.history()
    assert len(entries) == 1 and entries[0].status == "cancelled" and entries[0].actual_s == 120


def test_several_rings_share_one_audio_voice_and_pass_the_baton(env):
    svc = env.service
    for name in ("A", "B", "C"):
        svc.create_timer(name, 5, SoundPlan("builtin:bell", loop=True, max_seconds=60))
    env.advance(6)
    rings = [e.ring for e in env.of(RingStarted)]
    assert len(rings) == 3 and len(env.backend.playing) == 1  # a single sound, no cacophony
    first_handle = next(iter(env.backend.playing))
    svc.stop_ring(rings[0].id)
    assert len(env.backend.playing) == 1 and next(iter(env.backend.playing)) != first_handle
    svc.stop_all_rings()
    assert not env.backend.playing and not svc.rings


def test_snoozing_a_timer_ring_restarts_a_countdown(env):
    svc = env.service
    svc.create_timer("Sieste", 5, SoundPlan("builtin:bell", max_seconds=60))
    env.advance(6)
    ring = env.of(RingStarted)[0].ring
    svc.snooze_ring(ring.id, 7)
    assert not env.backend.playing
    snoozed = [t for t in svc.timers.items.values() if "report" in t.name][0]
    assert snoozed.state == RUNNING and 6 * 60 < svc.timers.remaining_ms(snoozed.id) / 1000 <= 7 * 60


def test_alarm_rings_and_snooze_brings_it_back(env):
    svc = env.service
    alarm = svc.save_alarm(Alarm(name="Réveil", time="08:30", description="Debout", snooze_minutes=10))
    env.advance(30 * 60 + 10, step=10)
    ring = env.of(RingStarted)[0].ring
    assert ring.kind == "alarm" and ring.title == "Réveil" and ring.body == "Debout" and ring.snooze_minutes == 10
    assert env.backend.playing and svc.alarms[0].enabled is False
    svc.snooze_ring(ring.id, 15)  # custom snooze
    assert not env.backend.playing
    assert svc.next_alarm_of(alarm) == datetime(2026, 1, 5, 8, 45, 10)
    env.advance(16 * 60, step=30)
    assert len(env.of(RingStarted)) == 2


def test_stopping_an_alarm_silences_it_immediately(env):
    svc = env.service
    svc.save_alarm(Alarm(time="08:01", sound=SoundPlan("builtin:bell", loop=True)))
    env.advance(90)
    svc.stop_all_rings()
    assert not env.backend.playing and not svc.rings


def test_missed_alarms_are_summarised_after_a_long_sleep(env):
    svc = env.service
    svc.save_alarm(Alarm(name="Pilule", time="08:30", repeat="daily"))
    env.clock.suspend(5 * 3600)
    svc.tick()
    assert [r for r in env.of(RingStarted)] == []  # never an old alarm rung blindly
    lines = env.of(MissedAlarms)[0].lines
    assert len(lines) == 1 and "Pilule" in lines[0]


def test_missed_alarms_found_at_startup_are_kept_for_the_summary(env):
    svc = env.service
    svc.save_alarm(Alarm(name="Cours", time="08:30", repeat="daily"))
    svc.shutdown()
    env.clock.suspend(6 * 3600)  # the application was closed
    reopened = env.open()
    env.events.clear()
    reopened.listeners.clear()  # the UI is not attached yet
    reopened.tick()
    assert any("Cours" in line for line in reopened.take_startup_summary())
    assert reopened.take_startup_summary() == []


def test_sleep_wakes_timers_and_rings_once(env):
    svc = env.service
    svc.create_timer("Lessive", 600, SoundPlan("builtin:bell", max_seconds=10))
    env.advance(60)
    env.clock.suspend(1200)  # sleeps through the end of the timer
    svc.on_resume()  # Windows announces the resume (WM_POWERBROADCAST)
    svc.tick()
    assert len(env.of(RingStarted)) == 1
    env.advance(30)
    assert len(env.of(RingStarted)) == 1  # not duplicated
    assert any(isinstance(e, Notice) and "veille" in e.text for e in env.events)


def test_setting_the_system_clock_forward_does_not_shorten_a_timer(env):
    svc = env.service
    item = svc.create_timer("Lessive", 600, SoundPlan("builtin:bell", max_seconds=10))
    env.advance(60)
    env.clock.set_wall(datetime(2026, 1, 5, 9, 30))  # the user (or a time sync) moves the clock forward by 1 h 29
    env.advance(1)
    assert not env.of(RingStarted)
    assert svc.timers.remaining_ms(item.id) == pytest.approx(539_000, abs=1500)  # durations follow the monotonic clock
    assert not any(isinstance(e, Notice) and "veille" in e.text for e in env.events)


def _disk_full(*args, **kwargs):
    raise sqlite3.OperationalError("database or disk is full")


def test_a_failing_history_write_never_silences_a_timer(env, monkeypatch):
    svc = env.service
    svc.create_timer("Thé", 5, SoundPlan("builtin:bell", max_seconds=10))
    monkeypatch.setattr(svc.db, "history_add", _disk_full)
    env.advance(6)
    assert len(env.of(RingStarted)) == 1
    assert [e.level for e in env.of(Notice)].count("warning") == 1  # reported once, not at every tick
    env.advance(3)
    assert [e.level for e in env.of(Notice)].count("warning") == 1


def test_a_failing_save_never_silences_an_alarm(env, monkeypatch):
    svc = env.service
    svc.save_alarm(Alarm(time="08:01", sound=SoundPlan("builtin:bell", max_seconds=10)))
    monkeypatch.setattr(svc.db, "put", _disk_full)
    monkeypatch.setattr(svc.db, "kv_set", _disk_full)
    env.advance(90)
    assert len(env.of(RingStarted)) == 1


def test_running_timer_survives_a_restart_and_expired_one_is_reported(env):
    svc = env.service
    svc.create_timer("Long", 3600)
    svc.create_timer("Court", 300)
    env.advance(10)
    svc.shutdown()
    env.clock.suspend(600)
    reopened = env.open()
    states = {t.name: t.state for t in reopened.timers.items.values()}
    assert states == {"Long": RUNNING, "Court": "idle"}  # reported, then back to its length: not stuck at zero
    assert (
        reopened.timers.remaining_ms(next(i for i, t in reopened.timers.items.items() if t.name == "Court")) == 300_000
    )
    summary = reopened.take_startup_summary()
    assert any("Court" in line for line in summary)
    assert reopened.history()[0].name == "Court" and reopened.history()[0].status == "completed"
    assert not env.of(RingStarted)  # no sound for something that ended while closed


def test_a_timer_that_was_given_more_time_goes_back_to_its_set_length_after_a_restart(env):
    svc = env.service
    item = svc.create_timer("Thé", 600)
    svc.timer_action(item.id, "add", 600)
    reopened = env.restart()
    restored = reopened.timers.items[item.id]
    assert restored.countdown.duration_ms == 1_200_000  # still stretched while it runs
    reopened.timer_action(item.id, "stop")
    assert reopened.timers.items[item.id].countdown.duration_ms == 600_000  # not 20 minutes


def test_paused_timer_restores_paused(env):
    svc = env.service
    item = svc.create_timer("P", 600)
    env.advance(100)
    svc.timer_action(item.id, "pause")
    reopened = env.restart()
    env.clock.suspend(10_000)
    restored = reopened.timers.items[item.id]
    assert restored.state == PAUSED and reopened.timers.remaining_ms(item.id) == 500_000


def test_pomodoro_session_records_focus_time_in_history(env):
    svc = env.service
    program = svc.save_program(pomodoro_program(name="Travail", cycles=2, focus_min=1, short_min=1, long_min=1))
    run = svc.run_program(program.id, goal="Rapport")
    env.advance(3 * 60 + 5)
    assert not svc.runs
    entry = svc.history()[0]
    assert (entry.kind, entry.name, entry.goal, entry.status) == ("pomodoro", "Travail", "Rapport", "completed")
    assert entry.focus_s == 120 and entry.actual_s == 180
    assert run.state == "done"


def test_auto_advance_phase_ring_has_no_dialog_but_last_one_has(env):
    svc = env.service
    program = svc.save_program(pomodoro_program(cycles=2, focus_min=1, short_min=1))
    svc.run_program(program.id)
    env.advance(65)
    assert env.of(RingStarted)[0].ring.dialog is False
    env.advance(130)
    assert env.of(RingStarted)[-1].ring.dialog is True  # the final end asks for attention


def test_ending_the_last_phase_by_hand_is_recorded_as_interrupted_and_rings_nothing(env):
    svc = env.service
    run = svc.run_program(svc.save_program(nap_program(rest_min=20)).id)
    assert run.on_last_phase
    env.advance(60)
    svc.run_action(run.id, "skip")
    assert run.id not in svc.runs and env.of(RingStarted) == []
    entry = svc.history()[0]
    assert (entry.status, entry.planned_s, entry.actual_s) == ("interrupted", 1200, 60)


def test_nap_rings_after_margin_plus_rest_only(env):
    svc = env.service
    program = svc.save_program(nap_program(rest_min=2, margin_min=1, snooze_min=5))
    svc.run_program(program.id)
    env.advance(61)
    assert env.of(RingStarted) == []  # the margin ends silently
    env.advance(120)
    ring = env.of(RingStarted)[0].ring
    assert ring.kind == "nap" and ring.snooze_minutes == 5 and ring.plan.fade_in_s == 30


def test_simple_timer_program_becomes_a_timer(env):
    svc = env.service
    program = next(p for p in svc.programs if p.name == "Pause 5 min")
    item = svc.run_program(program.id)
    assert item.name == "Pause 5 min" and item.state == RUNNING and svc.timers.remaining_ms(item.id) == 300_000


def test_cancelled_run_is_recorded_interrupted_run_on_restart(env):
    svc = env.service
    program = svc.save_program(pomodoro_program(cycles=2, focus_min=1))
    run = svc.run_program(program.id)
    env.advance(20)
    svc.shutdown()
    env.clock.suspend(3600)
    reopened = env.open()
    assert not reopened.runs and reopened.history()[0].status == "interrupted"
    assert any("interrompue" in line for line in reopened.take_startup_summary())
    assert run.id  # the original run object is untouched


def test_stopwatch_history_and_restore(env):
    svc = env.service
    svc.stopwatch_action("start")
    env.clock.advance(12.5)
    svc.stopwatch_action("lap")
    svc.stopwatch_action("stop")
    svc.stopwatch_action("stop")
    entries = svc.history()
    assert len(entries) == 1 and entries[0].kind == "stopwatch" and entries[0].actual_s == 12
    svc.stopwatch_action("reset")
    assert svc.stopwatch.elapsed_ms() == 0


def test_alarm_validation_and_duplication(env):
    svc = env.service
    with pytest.raises(ValidationError):
        svc.save_alarm(Alarm(time="99:00"))
    alarm = svc.save_alarm(Alarm(name="A", time="09:00", repeat="daily"))
    copy = svc.duplicate_alarm(alarm.id)
    assert copy.id != alarm.id and copy.name == "A (copie)" and len(svc.alarms) == 2
    svc.delete_alarm(alarm.id)
    assert [a.id for a in env.restart().alarms] == [copy.id]


def test_enabling_a_past_one_shot_rearms_it(env):
    svc = env.service
    alarm = svc.save_alarm(Alarm(time="09:00", date="2026-01-01"))
    svc.set_alarm_enabled(alarm.id, False)
    svc.set_alarm_enabled(alarm.id, True)
    assert svc.next_alarm_of(svc.alarms[0]) == datetime(2026, 1, 5, 9, 0)


def test_program_ordering_favorite_duplicate(env):
    svc = env.service
    first, second = svc.programs[0], svc.programs[1]
    svc.move_program(first.id, 1)
    assert svc.programs[0].id == second.id
    svc = env.restart()
    assert svc.programs[0].id == second.id  # the order is persisted
    copy = svc.duplicate_program(first.id)
    assert copy and not copy.favorite and copy.name.endswith("(copie)")
    assert isinstance(Program.from_dict(copy.to_dict()), Program)


def test_deleting_a_sound_replaces_its_references(env, tmp_path):
    svc = env.service
    source = tmp_path / "mon son.wav"
    source.write_bytes(b"RIFFfake")
    sound = svc.library.import_file(source, "Mon son")
    assert (svc.library.sounds_dir / sound.file).exists() and source.read_bytes() == b"RIFFfake"
    svc.save_alarm(Alarm(name="Alarme perso", time="09:00", sound=SoundPlan(sound.id)))
    svc.settings.default_sound_id = sound.id
    assert svc.sound_usages(sound.id) == ["Alarme : Alarme perso", "Son de notification par défaut"]
    assert svc.delete_sound(sound.id) == 1
    assert svc.alarms[0].sound.sound_id == "default" and svc.settings.default_sound_id == "builtin:sunrise"
    assert not (svc.library.sounds_dir / sound.file).exists() and sound.id not in [s.id for s in svc.library.all()]
    assert source.exists()  # the original file is never touched


def test_import_rejects_unplayable_and_unknown_files(env, tmp_path):
    lib = env.service.library
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"BAD content")  # the fake backend refuses files starting with BAD, like MCI refuses garbage
    with pytest.raises(AudioError):
        lib.import_file(bad)
    with pytest.raises(AudioError):
        lib.import_file(tmp_path / "missing.wav")
    (tmp_path / "notes.txt").write_text("hello")
    with pytest.raises(AudioError):
        lib.import_file(tmp_path / "notes.txt")
    assert not lib.sounds_dir.exists() or list(lib.sounds_dir.iterdir()) == []  # failed imports leave nothing behind


def test_missing_audio_file_still_notifies(env):
    svc = env.service
    svc.create_timer("x", 3, SoundPlan("custom-gone", max_seconds=5))
    env.advance(4)
    assert env.of(RingStarted) and env.backend.playing  # fell back to the default sound
    assert any(isinstance(e, Notice) and "introuvable" in e.text.lower() for e in env.events)


def test_csv_export_neutralises_formulas(env):
    svc = env.service
    item = svc.create_timer('=HYPERLINK("x")', 2)
    env.advance(3)
    csv_text = history_to_csv(svc.history())
    assert "'=HYPERLINK" in csv_text and csv_text.splitlines()[0].startswith("date,type,name")
    assert item.name.startswith("=")


def test_shortcut_actions(env):
    svc = env.service
    item = svc.create_timer("S", 600, start=False)
    assert svc.perform("timer_toggle") and item.state == RUNNING
    svc.perform("timer_toggle")
    assert item.state == PAUSED
    svc.perform("stopwatch_toggle")
    assert svc.stopwatch.state == "running"
    assert svc.perform("open_app") is False and svc.perform("nope") is False


def test_data_dir_override(monkeypatch, tmp_path):
    from jellytimer.paths import data_dir

    monkeypatch.setenv("JELLYTIMER_DATA_DIR", str(tmp_path / "x"))
    assert data_dir() == tmp_path / "x"
    monkeypatch.delenv("JELLYTIMER_DATA_DIR")
    assert data_dir().name == "JellyTimer"


def test_the_retired_dynamic_ringtone_is_replaced_by_the_progressive_wake_up(env):
    svc = env.service
    svc.save_alarm(Alarm(name="Vieille alarme", time="07:00", sound=SoundPlan("builtin:energetic")))
    svc.settings.default_sound_id = "builtin:energetic"
    svc.save_settings()
    restarted = env.restart()
    assert restarted.settings.default_sound_id == "builtin:sunrise"
    assert restarted.alarms[0].sound.sound_id == "default"
    assert "builtin:energetic" not in [s.id for s in restarted.library.all()]


def test_an_alarm_whose_dates_are_all_past_cannot_be_switched_on(env):
    svc = env.service
    past = svc.save_alarm(Alarm(time="05:00", repeat="dates", dates=["2026-01-04"], enabled=False))
    assert svc.set_alarm_enabled(past.id, True) is False and not svc.alarms[0].enabled
    future = svc.save_alarm(Alarm(time="05:00", repeat="dates", dates=["2026-01-04", "2026-01-09"], enabled=False))
    assert svc.set_alarm_enabled(future.id, True) is True and svc.alarms[1].enabled
    assert svc.can_ring(svc.alarms[1]) and not svc.can_ring(svc.alarms[0])


def test_a_ringing_alarm_is_recorded_in_the_history(env):
    svc = env.service
    svc.save_alarm(Alarm(name="Réveil", time="08:30"))
    env.advance(30 * 60 + 10, step=10)
    entries = svc.history(kind="alarm")
    assert [(e.name, e.status) for e in entries] == [("Réveil", "completed")]


def test_a_finished_timer_can_restart_for_its_own_length(env):
    svc = env.service
    svc.create_timer("Pâtes", 10, SoundPlan("builtin:bell", max_seconds=60))
    env.advance(11)
    ring = env.of(RingStarted)[0].ring
    assert ring.repeat_seconds == 10
    svc.snooze_ring(ring.id, seconds=ring.repeat_seconds)
    again = [t for t in svc.timers.items.values() if "report" in t.name][0]
    assert again.state == RUNNING and 9 < svc.timers.remaining_ms(again.id) / 1000 <= 10
