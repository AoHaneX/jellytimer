from datetime import datetime

import pytest

from jellytimer.core.alarms import AlarmScheduler, next_occurrence
from jellytimer.core.clock import FakeClock
from jellytimer.models.alarm import Alarm
from jellytimer.models.common import ValidationError


def setup(start=datetime(2026, 1, 5, 6, 0), grace=15):
    clock = FakeClock(start)
    return clock, AlarmScheduler(clock, grace)


def run(clock, scheduler, alarms, seconds, step=30):
    rings, missed = [], []
    for _ in range(int(seconds / step)):
        clock.advance(step)
        r, m, _ = scheduler.tick(alarms)
        rings += r
        missed += m
    return rings, missed


def test_next_occurrence_rules():
    monday = datetime(2026, 1, 5, 8, 0)  # a Monday, after 07:00
    assert next_occurrence(Alarm(time="07:00", repeat="daily"), monday) == datetime(2026, 1, 6, 7, 0)
    assert next_occurrence(Alarm(time="09:00", repeat="daily"), monday) == datetime(2026, 1, 5, 9, 0)
    friday_evening = datetime(2026, 1, 9, 20, 0)
    assert next_occurrence(Alarm(repeat="workdays"), friday_evening) == datetime(2026, 1, 12, 7, 0)  # Monday
    assert next_occurrence(Alarm(repeat="weekend"), monday) == datetime(2026, 1, 10, 7, 0)  # Saturday
    assert next_occurrence(Alarm(repeat="days", days=[1, 3]), monday) == datetime(2026, 1, 6, 7, 0)
    dated = Alarm(repeat="once", date="2026-03-01")
    assert next_occurrence(dated, monday) == datetime(2026, 3, 1, 7, 0)
    assert next_occurrence(dated, datetime(2026, 3, 2)) is None


def test_one_shot_next_occurrence_rings_once_then_disables():
    clock, scheduler = setup()
    alarm = Alarm(name="Réveil", time="07:00")
    scheduler.arm(alarm)
    assert alarm.date is None  # "next occurrence" never freezes a date
    rings, missed = run(clock, scheduler, [alarm], 2 * 3600)
    assert [r.alarm.name for r in rings] == ["Réveil"] and missed == []
    assert alarm.enabled is False
    # switched on again later, it targets the next 07:00 rather than the date it rang on
    clock.advance(10 * 3600)
    alarm.enabled = True
    scheduler.arm(alarm)
    assert scheduler.next_ring(alarm) == datetime(2026, 1, 6, 7, 0)


def test_one_shot_after_the_time_targets_tomorrow():
    clock, scheduler = setup(datetime(2026, 1, 5, 8, 0))
    alarm = Alarm(time="07:00")
    scheduler.arm(alarm)
    assert alarm.date is None and scheduler.next_ring(alarm) == datetime(2026, 1, 6, 7, 0)


def test_recurring_alarm_rings_every_day_exactly_once():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00", repeat="daily")
    scheduler.arm(alarm)
    rings, _ = run(clock, scheduler, [alarm], 3 * 24 * 3600, step=60)
    assert [r.occurrence for r in rings] == [datetime(2026, 1, 5, 7), datetime(2026, 1, 6, 7), datetime(2026, 1, 7, 7)]
    assert alarm.enabled


def test_weekdays_selection():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00", repeat="days", days=[0, 2])  # Monday, Wednesday
    scheduler.arm(alarm)
    rings, _ = run(clock, scheduler, [alarm], 4 * 24 * 3600, step=300)
    assert [r.occurrence.weekday() for r in rings] == [0, 2]


def test_late_within_grace_rings_and_flags_lateness():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00", repeat="daily")
    scheduler.arm(alarm)
    clock.suspend(3600 + 600)  # the PC slept through 07:00 and wakes at 07:10
    rings, missed, _ = scheduler.tick([alarm])
    assert len(rings) == 1 and rings[0].late_seconds == 600 and missed == []


def test_missed_beyond_grace_is_reported_not_rung():
    clock, scheduler = setup(grace=15)
    alarm = Alarm(name="Pilule", time="07:00", repeat="daily")
    scheduler.arm(alarm)
    clock.suspend(3 * 3600)  # wakes at 09:00
    rings, missed, _ = scheduler.tick([alarm])
    assert rings == [] and len(missed) == 1 and missed[0].count == 1
    # and it is not reported again
    assert scheduler.tick([alarm])[:2] == ([], [])


def test_several_missed_days_collapse_into_one_report():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00", repeat="daily")
    scheduler.arm(alarm)
    clock.suspend(3 * 24 * 3600 + 3 * 3600)  # away from Monday 06:00 to Thursday 09:00
    rings, missed, _ = scheduler.tick([alarm])
    assert rings == [] and len(missed) == 1 and missed[0].count == 4  # Mon, Tue, Wed, Thu


def test_ring_plus_missed_summary_when_last_one_is_recent():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00", repeat="daily")
    scheduler.arm(alarm)
    clock.suspend(24 * 3600 + 3600 + 300)  # next day 07:05
    rings, missed, _ = scheduler.tick([alarm])
    assert len(rings) == 1 and missed[0].count == 1


def test_simultaneous_alarms_all_ring():
    clock, scheduler = setup()
    alarms = [Alarm(name=f"A{i}", time="07:00") for i in range(3)]
    for a in alarms:
        scheduler.arm(a)
    rings, _ = run(clock, scheduler, alarms, 2 * 3600)
    assert sorted(r.alarm.name for r in rings) == ["A0", "A1", "A2"]


def test_disabled_alarm_never_rings():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00", repeat="daily", enabled=False)
    assert run(clock, scheduler, [alarm], 2 * 3600)[0] == []


def test_snooze_rings_again_even_for_a_one_shot():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00")
    scheduler.arm(alarm)
    rings, _ = run(clock, scheduler, [alarm], 3700)
    assert len(rings) == 1 and alarm.enabled is False
    scheduler.snooze(alarm, 10)
    assert scheduler.next_ring(alarm) is not None
    rings, _ = run(clock, scheduler, [alarm], 11 * 60)
    assert len(rings) == 1 and rings[0].snoozed


def test_dst_fall_back_does_not_ring_twice():
    clock, scheduler = setup(datetime(2026, 10, 25, 1, 0))
    alarm = Alarm(time="01:30", repeat="daily")
    scheduler.arm(alarm)
    rings, _ = run(clock, scheduler, [alarm], 1800 + 60)  # 01:31, first pass
    assert len(rings) == 1
    clock.dst_shift(-1)  # the local clock goes back to 00:31: the hour repeats
    rings, _ = run(clock, scheduler, [alarm], 2 * 3600)
    assert rings == []


def test_dst_jump_tick_rings_with_no_lateness():
    clock, scheduler = setup(datetime(2026, 3, 29, 1, 59))
    alarm = Alarm(time="02:30", repeat="daily")
    scheduler.arm(alarm)
    scheduler.tick([alarm])
    clock.advance(1)
    clock.dst_shift(1.5)  # local time jumps from 02:00 to 03:30
    rings, missed, _ = scheduler.tick([alarm])
    assert len(rings) == 1 and rings[0].late_seconds == 0 and missed == []


def test_clock_set_back_rearms_alarms_that_rang_in_the_future():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00", repeat="daily")
    scheduler.arm(alarm)
    run(clock, scheduler, [alarm], 2 * 3600)
    assert alarm.last_fired == datetime(2026, 1, 5, 7)
    clock.set_wall(datetime(2026, 1, 5, 6, 30))  # the user sets the clock back
    scheduler.tick([alarm])
    rings, _ = run(clock, scheduler, [alarm], 3600)
    assert len(rings) == 1  # rings again at the new 07:00


def test_clock_set_forward_makes_alarms_missed_not_a_burst():
    clock, scheduler = setup()
    alarms = [Alarm(name=f"A{i}", time="07:00", repeat="daily") for i in range(2)]
    for a in alarms:
        scheduler.arm(a)
    clock.set_wall(datetime(2026, 1, 9, 12, 0))
    rings, missed, _ = scheduler.tick(alarms)
    assert rings == [] and sorted(m.alarm.name for m in missed) == ["A0", "A1"]


def test_pending_snooze_survives_restart_state():
    clock, scheduler = setup()
    alarm = Alarm(time="07:00")
    due = scheduler.snooze(alarm, 5)
    other = AlarmScheduler(clock)
    other.restore_state(scheduler.to_state())
    assert other.snoozed[alarm.id] == due.replace(microsecond=0)
    other.restore_state({"x": "garbage"})  # damaged state is ignored


def test_several_dates_ring_in_order_then_the_alarm_parks_itself():
    clock, scheduler = setup()  # Monday 2026-01-05 06:00
    alarm = Alarm(time="07:00", repeat="dates", dates=["2026-01-08", "2026-01-06", "2026-01-06"])
    scheduler.arm(alarm)
    assert Alarm.from_dict(alarm.to_dict()).dates == ["2026-01-06", "2026-01-08"]  # sorted, no duplicates
    rings, _ = run(clock, scheduler, [alarm], 5 * 24 * 3600, step=300)
    assert [r.occurrence.day for r in rings] == [6, 8]
    assert alarm.enabled is False and scheduler.next_ring(alarm) is None


def test_dates_alarm_needs_at_least_one_date():
    import pytest

    from jellytimer.models.common import ValidationError

    with pytest.raises(ValidationError):
        Alarm.from_dict({"time": "07:00", "repeat": "dates", "dates": []})


def test_alarm_times_are_normalised_to_hh_mm_and_sort_correctly():
    assert Alarm.from_dict({"time": "7:00"}).time == "07:00"
    assert Alarm.from_dict({"time": " 9:05 "}).time == "09:05"
    assert Alarm.from_dict({"time": "7:5"}).time == "07:05"
    for bad in ("07:300", "7:", ":30", "24:00", "07:60", "7", "", "07-30", "٠٧:٣٠"):
        with pytest.raises(ValidationError):
            Alarm.from_dict({"time": bad})
    alarms = [Alarm.from_dict({"time": t}) for t in ("9:00", "10:00", "7:00")]
    assert [a.time for a in sorted(alarms, key=lambda a: a.time)] == ["07:00", "09:00", "10:00"]


def test_a_date_counts_as_chosen_only_when_it_is_not_just_the_next_occurrence():
    armed = datetime(2026, 1, 5, 6, 0)
    assert Alarm(time="07:00").is_next_occurrence  # no day at all
    assert Alarm(time="07:00", date="2026-01-05", armed_at=armed).is_next_occurrence  # stored by an older version
    assert Alarm(time="07:00", date="2026-01-06", armed_at=datetime(2026, 1, 5, 8, 0)).is_next_occurrence
    assert not Alarm(time="07:00", date="2026-01-07", armed_at=armed).is_next_occurrence  # a day that was picked
    assert not Alarm(time="07:00", date="2026-01-05").is_next_occurrence  # nothing to compare with: picked
    assert not Alarm(repeat="daily").is_next_occurrence
