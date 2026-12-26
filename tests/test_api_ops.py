"""The assistant API (``JellyTimerApi.call``): behaviour on the real service with a fake clock and a fake audio backend."""

from __future__ import annotations

import json

import pytest

from jellytimer import __version__
from jellytimer.models.sound import SoundPlan
from jellytimer.services.api import API_VERSION, JellyTimerApi
from jellytimer.services.api_base import ApiError, NoUi, run_key, timer_key
from jellytimer.services.events import RingStarted


@pytest.fixture
def ui():
    return NoUi()


@pytest.fixture
def api(env, ui):
    return JellyTimerApi(env.service, ui)


def sound_file(tmp_path, name="Star Wars épisode 9 - Générique.wav"):
    path = tmp_path / name
    path.write_bytes(b"RIFFfake")
    return path


# --- timers ----------------------------------------------------------------------------------------------------
def test_a_timer_runs_with_a_personal_sound_and_opens_its_mini_window(api, env, ui, tmp_path):
    api.call("sound.import", {"path": str(sound_file(tmp_path))})
    started = api.call("timer.create", {"name": "Thé", "seconds": 600, "sound": "star wars generique"})["timer"]
    assert started["state"] == "running" and started["remaining_s"] == 600
    assert started["popup"] == {"key": timer_key(started["id"]), "open": True}
    assert started["sound"]["name"].startswith("Star Wars")
    env.advance(600)  # it really rings, with that file
    assert env.of(RingStarted)[0].ring.plan.sound_id == started["sound"]["sound_id"]
    assert env.backend.played[-1][1].name.endswith(".wav") and len(env.backend.played) == 1


def test_a_timer_started_without_its_window_does_not_pop_up_by_itself(api, ui):
    timer = api.call("timer.create", {"seconds": 60, "show_popup": False})["timer"]
    assert timer["popup"]["open"] is False and timer_key(timer["id"]) in ui.dismissed


def test_pause_resume_add_time_update_and_stop(api, env, ui):
    tid = api.call("timer.create", {"name": "Four", "seconds": 300})["timer"]["id"]
    env.advance(60)
    assert api.call("timer.pause", {"id": "four"})["timer"]["remaining_s"] == 240  # a name is enough
    assert api.call("timer.add_time", {"id": tid, "seconds": 120})["timer"]["remaining_s"] == 360
    assert api.call("timer.add_time", {"id": tid, "seconds": -60})["timer"]["remaining_s"] == 300
    resumed = api.call("timer.resume", {"id": tid})["timer"]
    assert resumed["state"] == "running" and resumed["ends_at"] == "2026-01-05T08:06:00"
    # a new total length while it runs moves the remaining time by the same amount
    assert api.call("timer.update", {"id": tid, "seconds": 600})["timer"]["remaining_s"] == 540
    assert api.call("timer.update", {"id": tid, "name": "Four 2"})["timer"]["name"] == "Four 2"
    stopped = api.call("timer.stop", {"id": tid})["timer"]
    assert stopped["state"] == "idle" and timer_key(tid) not in ui.opened


def test_deleting_a_timer_asks_first_and_changes_nothing_until_confirmed(api, env):
    tid = api.call("timer.create", {"name": "Four", "seconds": 300})["timer"]["id"]
    asked = api.call("timer.delete", {"id": tid})
    assert asked["needs_confirmation"] is True and asked["done"] is False and "confirm=true" in asked["message"]
    assert tid in env.service.timers.items
    assert api.call("timer.delete", {"id": tid, "confirm": True})["done"] is True
    assert tid not in env.service.timers.items


def test_unknown_and_ambiguous_references_are_explained(api):
    api.call("timer.create", {"name": "Thé vert", "seconds": 60})
    api.call("timer.create", {"name": "Thé noir", "seconds": 60})
    with pytest.raises(ApiError) as unknown:
        api.call("timer.pause", {"id": "zzz"})
    assert unknown.value.code == "not_found"
    with pytest.raises(ApiError) as ambiguous:
        api.call("timer.pause", {"id": "thé"})
    assert ambiguous.value.code == "ambiguous" and len(ambiguous.value.data["candidates"]) == 2


def test_nothing_is_started_when_the_clock_does_not_run(api, env, ui):
    ui.running = False
    for op, args in (
        ("timer.create", {"seconds": 60}),
        ("alarm.create", {"time": "09:00"}),
        ("stopwatch.start", {}),
        ("session.start_pomodoro", {}),
        ("session.start_nap", {}),
    ):
        with pytest.raises(ApiError) as error:
            api.call(op, args)
        assert error.value.code == "engine_unavailable", op
    s = env.service
    assert not s.timers.active() and not s.runs and s.stopwatch.state == "idle"
    assert not any(a.name == "Alarme" for a in s.alarms)


def test_a_silent_machine_is_reported_with_the_start(env, ui):
    from jellytimer.services.audio import NullBackend

    env.service.audio.backend = NullBackend()
    api = JellyTimerApi(env.service, ui)
    result = api.call("timer.create", {"seconds": 60})
    assert result["timer"]["state"] == "running" and "without sound" in result["warnings"][0]
    assert api.call("app.status", {})["engine"] == {"running": True, "audio": "unavailable"}


# --- sounds ----------------------------------------------------------------------------------------------------
def test_sound_choice_asks_when_several_match_and_lists_the_library_when_none_does(api, tmp_path):
    api.call("sound.import", {"path": str(sound_file(tmp_path, "Épisode 8.wav")), "name": "Star Wars 8"})
    api.call("sound.import", {"path": str(sound_file(tmp_path, "Épisode 9.wav")), "name": "Star Wars 9"})
    with pytest.raises(ApiError) as several:
        api.call("timer.create", {"seconds": 60, "sound": "star wars"})
    assert several.value.code == "ambiguous"
    assert {c["name"] for c in several.value.data["candidates"]} == {"Star Wars 8", "Star Wars 9"}
    with pytest.raises(ApiError) as none:
        api.call("timer.create", {"seconds": 60, "sound": "Imperial March"})
    assert none.value.code == "not_found" and "Cloche" in {x["name"] for x in none.value.data["available"]}
    assert api.call("app.status", {})["timers"] == []  # neither request started anything


def test_importing_editing_and_deleting_a_sound(api, env, tmp_path):
    sound = api.call("sound.import", {"path": str(sound_file(tmp_path, "a.wav")), "name": "Carillon"})["sound"]
    with pytest.raises(ApiError):
        api.call("sound.import", {"path": "relative.wav"})
    with pytest.raises(ApiError) as bad:
        (tmp_path / "bad.wav").write_bytes(b"BADdata")
        api.call("sound.import", {"path": str(tmp_path / "bad.wav")})
    assert bad.value.code == "audio_error"
    edited = api.call("sound.update", {"id": sound["id"], "volume": 150, "clip_start_ms": 200, "clip_end_ms": 900})[
        "sound"
    ]
    assert (edited["volume"], edited["clip_start_ms"], edited["clip_end_ms"]) == (150, 200, 900)
    with pytest.raises(ApiError):
        api.call("sound.update", {"id": sound["id"], "clip_start_ms": 900, "clip_end_ms": 200})
    with pytest.raises(ApiError) as builtin:
        api.call("sound.update", {"id": "builtin:bell", "volume": 10})
    assert builtin.value.code == "read_only"

    api.call("sound.set_default", {"id": "carillon"})
    alarm = api.call("alarm.create", {"time": "09:00", "sound": "Carillon"})["alarm"]
    asked = api.call("sound.delete", {"id": sound["id"]})
    assert asked["needs_confirmation"] and set(asked["preview"]["sound"]["used_by"]) == {
        "Alarme : Alarme", "Son de notification par défaut",
    }  # fmt: skip
    assert env.service.library.get(sound["id"]) is not None
    done = api.call("sound.delete", {"id": sound["id"], "confirm": True})
    assert done["references_reset"] == 1 and env.service.library.get(sound["id"]) is None
    assert api.call("alarm.get", {"id": alarm["id"]})["alarm"]["sound"]["sound_id"] == "default"
    assert env.service.settings.default_sound_id == "builtin:sunrise"


def test_preview_plays_under_the_library_key_and_stops(api, env):
    assert api.call("sound.preview", {"id": "cloche", "volume": 50})["playing"] is True
    assert env.service.audio.is_playing("library-preview")
    api.call("sound.stop_preview", {})
    assert not env.service.audio.is_playing("library-preview")


# --- alarms ----------------------------------------------------------------------------------------------------
def test_alarms_are_created_changed_and_listed_without_any_confirmation(api, env):
    made = api.call("alarm.create", {"name": "Sport", "time": "18:30", "days": ["mardi", "Thu"]})["alarm"]
    assert made["repeat"] == "days" and made["days"] == [1, 3] and made["next_occurrence"] == "2026-01-06T18:30"
    stored = env.service.alarms[0]
    assert stored.id == made["id"]
    dated = api.call("alarm.create", {"name": "Dentiste", "time": "14:00", "dates": ["2026-02-03", "2026-03-03"]})[
        "alarm"
    ]
    assert dated["repeat"] == "dates" and dated["next_occurrence"] == "2026-02-03T14:00"

    moved = api.call("alarm.update", {"id": "sport", "time": "19:00"})["alarm"]
    assert moved["time"] == "19:00" and moved["next_occurrence"] == "2026-01-06T19:00"
    assert api.call("alarm.update", {"id": "sport", "description": "Salle"})["alarm"]["description"] == "Salle"
    assert api.call("alarm.disable", {"id": "sport"})["alarm"]["enabled"] is False
    assert [a["name"] for a in api.call("alarm.list", {"enabled": True})["alarms"]] == ["Dentiste"]
    assert api.call("alarm.enable", {"id": "sport"})["alarm"]["enabled"] is True
    copy = api.call("alarm.duplicate", {"id": "sport", "name": "Sport bis"})["alarm"]
    assert copy["name"] == "Sport bis" and copy["id"] != made["id"]


def test_a_batch_is_created_whole_or_not_at_all_and_a_dead_alarm_is_refused(api, env):
    with pytest.raises(ApiError) as error:
        api.call("alarm.create_many", {"alarms": [{"name": "A", "time": "07:00"}, {"name": "B", "time": "25:00"}]})
    assert "alarms[1]" in str(error.value) and env.service.alarms == []
    with pytest.raises(ApiError) as past:
        api.call("alarm.create", {"time": "09:00", "date": "2025-12-01"})
    assert past.value.code == "never_rings"
    made = api.call(
        "alarm.create_many",
        {
            "alarms": [
                {"name": "A", "time": "07:00", "repeat": "daily"},
                {"name": "B", "time": "08:00", "repeat": "workdays"},
            ]
        },
    )
    assert made["created"] == 2 and len(env.service.alarms) == 2


def test_deleting_alarms_needs_confirm_and_names_what_goes(api, env):
    a = api.call("alarm.create", {"name": "A", "time": "07:00", "repeat": "daily"})["alarm"]["id"]
    b = api.call("alarm.create", {"name": "B", "time": "08:00", "repeat": "daily"})["alarm"]["id"]
    asked = api.call("alarm.delete", {"ids": [a, b]})
    assert asked["needs_confirmation"] and "« A », « B »" in asked["message"] and len(env.service.alarms) == 2
    assert len(api.call("alarm.delete", {"ids": [a, b], "confirm": True})["deleted"]) == 2
    assert env.service.alarms == []


def test_next_occurrences_across_alarms(api):
    api.call("alarm.create", {"name": "Matin", "time": "07:00", "repeat": "daily"})
    api.call("alarm.create", {"name": "Midi", "time": "12:00", "date": "2026-01-05"})
    rows = api.call("alarm.upcoming", {"limit": 4})["occurrences"]
    assert [(r["name"], r["when"]) for r in rows] == [
        ("Midi", "2026-01-05T12:00"), ("Matin", "2026-01-06T07:00"), ("Matin", "2026-01-07T07:00"), ("Matin", "2026-01-08T07:00"),
    ]  # fmt: skip
    assert rows[0]["in_s"] == 4 * 3600


def test_a_ringing_alarm_can_be_snoozed_for_a_custom_time_or_stopped(api, env):
    api.call("alarm.create", {"name": "Réveil", "time": "08:01"})
    env.advance(61)
    (ring,) = api.call("ring.list", {})["rings"]
    assert ring["type"] == "alarm" and ring["can_snooze"]
    snoozed = api.call("ring.snooze", {"minutes": 20})
    assert snoozed["delay_s"] == 1200 and api.call("ring.list", {})["rings"] == []
    assert api.call("alarm.get", {"id": "réveil"})["alarm"]["snoozed_until"] == "2026-01-05T08:21"
    env.advance(20 * 60)
    assert api.call("ring.stop", {})["stopped"] == 1  # the only ring: no id needed


# --- stopwatch -------------------------------------------------------------------------------------------------
def test_stopwatch_laps_best_worst_export_and_window(api, env, ui):
    started = api.call("stopwatch.start", {})["stopwatch"]
    assert started["state"] == "running" and started["popup"]["open"] is True
    env.advance(10)
    api.call("stopwatch.lap", {})
    env.advance(4)
    api.call("stopwatch.lap", {})
    watch = api.call("stopwatch.pause", {})["stopwatch"]
    assert [lap["lap_ms"] for lap in watch["laps"]] == [10000, 4000] and watch["laps"][1]["total_ms"] == 14000
    assert (watch["best_lap"], watch["worst_lap"]) == (2, 1)
    assert api.call("stopwatch.export", {"format": "csv"})["content"].splitlines()[1].startswith("1,00:10.00")
    assert json.loads(api.call("stopwatch.export", {"format": "json"})["content"])["lap_count"] == 2
    assert api.call("stopwatch.delete_lap", {"index": 1})["stopwatch"]["lap_count"] == 1
    with pytest.raises(ApiError):
        api.call("stopwatch.lap", {})  # paused
    assert api.call("stopwatch.reset", {})["stopwatch"]["state"] == "idle"


# --- sessions and programs -------------------------------------------------------------------------------------
def test_a_temporary_pomodoro_runs_without_touching_the_library(api, env, ui):
    before = [p.id for p in env.service.programs]
    started = api.call(
        "session.start_pomodoro",
        {"focus_min": 50, "short_min": 10, "cycles": 2, "goal": "Rapport", "start_sound": "cloche"},
    )
    session = started["session"]
    assert (
        started["type"] == "pomodoro"
        and session["goal"] == "Rapport"
        and session["cycle"] == {"current": 1, "total": 2}
    )
    assert session["phase"]["seconds"] == 3000 and session["ends_at"] == "2026-01-05T09:50:00"  # 50+10+50 min
    assert session["popup"]["open"] and [p.id for p in env.service.programs] == before
    sid = session["id"]
    assert api.call("session.pause", {})["session"]["state"] == "paused"  # a single active session: no id needed
    assert api.call("session.resume", {"id": sid})["session"]["state"] == "running"
    assert api.call("session.next", {"id": sid})["session"]["phase"]["label"] == "Pause courte"
    stopped = api.call("session.stop", {"id": sid})
    assert stopped["stopped"] and not env.service.runs and run_key(sid) not in ui.opened


def test_a_saved_profile_can_be_started_with_overrides_and_a_nap_tells_when_to_wake(api, env):
    profile = next(p for p in api.call("program.list", {"type": "pomodoro"})["programs"])
    session = api.call("session.start_pomodoro", {"program": profile["id"], "focus_min": 30})["session"]
    assert session["program_id"] == profile["id"] and session["phase"]["seconds"] == 1800
    assert (
        next(p for p in env.service.programs if p.id == profile["id"]).params["focus_min"] == 25
    )  # saved one unchanged
    nap = api.call("session.start_nap", {"rest_min": 20, "margin_min": 5, "sound": "aquatique", "ramp_s": 40})
    assert nap["wake_at"] == "2026-01-05T08:25:00" and nap["type"] == "nap"
    plan = env.service.runs[nap["session"]["id"]].phases[-1].sound
    assert (plan.sound_id, plan.fade_in_s) == ("builtin:aquatic", 40)


def test_a_one_off_program_and_a_saved_one_start_as_sessions(api, env):
    count = len(env.service.programs)
    one_off = api.call(
        "session.start_program",
        {
            "name": "Étirements",
            "phases": [{"label": "Dos", "seconds": 60}, {"label": "Jambes", "seconds": 90, "sound": "none"}],
            "repeat": 2,
        },
    )
    assert one_off["session"]["planned_s"] == 300 and len(env.service.programs) == count
    created = api.call(
        "program.create",
        {"name": "Routine", "phases": [{"label": "A", "seconds": 120}], "favorite": True, "category": "Routines"},
    )["program"]
    assert created["type"] == "timer" and created["total_s"] == 120 and created["favorite"] is True
    started = api.call("session.start_program", {"program": "routine"})
    assert started["type"] == "timer" and started["timer"]["duration_s"] == 120  # one phase, one time: a plain timer


def test_program_library_edit_duplicate_and_delete(api, env):
    pid = api.call("program.create", {"name": "Lecture", "phases": [{"label": "Lire", "seconds": 600, "focus": True}]})[
        "program"
    ]["id"]
    updated = api.call(
        "program.update",
        {"id": pid, "phases": [{"label": "A", "seconds": 60}, {"label": "B", "seconds": 60}], "repeat": 3},
    )
    assert updated["program"]["total_s"] == 360 and updated["program"]["type"] == "sequence"
    copy = api.call("program.duplicate", {"id": pid, "name": "Lecture 2"})["program"]
    assert copy["id"] != pid and api.call("program.favorite", {"id": copy["id"]})["program"]["favorite"] is True
    pomodoro = api.call("program.create", {"name": "Focus 50", "type": "pomodoro", "focus_min": 50, "cycles": 3})[
        "program"
    ]
    assert pomodoro["type"] == "pomodoro" and pomodoro["total_s"] > 3 * 3000
    asked = api.call("program.delete", {"id": pid})
    assert asked["needs_confirmation"] and env.service.get_program(pid) is not None
    assert api.call("program.delete", {"id": pid, "confirm": True})["done"] and env.service.get_program(pid) is None
    detail = api.call("program.get", {"id": "focus 50"})["program"]
    assert detail["params"]["focus_min"] == 50 and detail["phase_list"][0]["focus"] is True


# --- history, statistics, settings, channel rules ---------------------------------------------------------------
def test_history_is_filtered_paged_summarised_compared_and_exported(api, env):
    api.call("session.start_pomodoro", {"focus_min": 1, "short_min": 1, "cycles": 1, "goal": "Rapport"})
    env.advance(61)
    api.call("timer.create", {"name": "Thé", "seconds": 30})
    env.advance(31)
    page = api.call("history.list", {"limit": 1})
    assert page["total"] == 2 and page["has_more"] is True and len(page["entries"]) == 1
    assert [e["name"] for e in api.call("history.list", {"type": "timer"})["entries"]] == ["Thé"]
    assert api.call("history.list", {"goal": "rapport"})["entries"][0]["focus_s"] == 60
    assert api.call("history.list", {"since": "2026-01-06"})["total"] == 0
    stats = api.call("history.stats", {"days": 3})
    assert stats["focus_s"] == 60 and stats["by_program"][0]["name"] == "Pomodoro classique"
    assert [d["date"] for d in stats["by_day"]] == ["2026-01-03", "2026-01-04", "2026-01-05"] and stats[
        "today_focus_s"
    ] == 60
    compared = api.call("history.compare", {"days": 1})
    assert compared["focus"] == {"difference_s": 60, "percent": None} and compared["compared_with"]["focus_s"] == 0
    csv_export = api.call("history.export", {"format": "csv", "type": "pomodoro"})
    assert csv_export["count"] == 1 and "Pomodoro classique" in csv_export["content"]


def test_assistants_change_only_the_safe_settings(api, env, ui):
    changed = api.call("settings.update", {"master_volume": 40, "default_sound": "cloche", "auto_popups": False})
    assert changed["settings"]["master_volume"] == 40 and env.service.settings.default_sound_id == "builtin:bell"
    assert env.service.settings.auto_popups is False and ui.refreshes
    for forbidden in ("start_with_windows", "shortcuts", "assistant_api", "close_to_tray"):
        with pytest.raises(ApiError):
            api.call("settings.update", {forbidden: True})
    assert env.service.settings.assistant_api is True and env.service.settings.start_with_windows is False
    with pytest.raises(ApiError):
        api.call("settings.update", {"master_volume": 101})


def test_the_channel_rules_version_switch_unknown_operation_and_internal_errors(api, env, monkeypatch):
    assert api.handle({"api": API_VERSION, "op": "app.info"})["result"] == {
        "app": "jellytimer",
        "version": __version__,
        "api": 1,
    }
    assert api.handle({"api": 99, "op": "app.info"})["error"]["code"] == "incompatible"
    assert api.handle({"api": 1, "op": "files.delete"})["error"]["code"] == "unknown_operation"
    assert api.handle({"api": 1, "op": "timer.create", "args": {"seconds": "soon"}})["error"]["code"] == "invalid_input"
    env.service.settings.assistant_api = False
    assert api.handle({"api": 1, "op": "timer.create", "args": {"seconds": 60}})["error"]["code"] == "disabled"
    assert api.handle({"api": 1, "op": "app.info"})["ok"] is True and not env.service.timers.items
    env.service.settings.assistant_api = True
    monkeypatch.setattr(env.service, "tick", lambda: 1 / 0)
    monkeypatch.setattr(api, "op_app_status", lambda args: 1 / 0)
    api._ops["app.status"] = api.op_app_status
    failed = api.handle({"api": 1, "op": "app.status"})
    assert failed["error"] == {"code": "internal", "message": "Unexpected error; see jellytimer.log."}  # no trace leaks


def test_status_gives_one_picture_of_everything(api, env):
    api.call("timer.create", {"name": "Thé", "seconds": 120})
    api.call("alarm.create", {"name": "Réveil", "time": "07:00", "repeat": "daily"})
    api.call("session.start_nap", {"rest_min": 30})
    status = api.call("app.status", {})
    assert status["running"] and status["version"] == __version__ and status["now"] == "2026-01-05T08:00:00"
    assert [t["name"] for t in status["timers"]] == ["Thé"] and status["sessions"][0]["type"] == "nap"
    assert status["next_alarms"][0]["name"] == "Réveil" and status["counts"]["alarms"] == 1
    assert status["settings"]["master_volume"] == env.service.settings.master_volume
    assert SoundPlan(status["settings"]["default_sound"]["id"]).sound_id == "builtin:sunrise"
