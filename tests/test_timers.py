from datetime import datetime

from jellytimer.core.clock import FakeClock
from jellytimer.core.countdown import FINISHED, IDLE, PAUSED, RUNNING, Countdown
from jellytimer.core.formatting import format_duration, format_hms, format_stopwatch
from jellytimer.core.timers import TimerEngine


def test_countdown_state_transitions():
    clock = FakeClock()
    c = Countdown(10_000)
    assert c.state == IDLE and c.remaining_ms(clock) == 10_000
    c.start(clock)
    clock.advance(3)
    assert c.state == RUNNING and c.remaining_ms(clock) == 7000
    c.pause(clock)
    clock.advance(60)  # paused time never counts
    assert c.state == PAUSED and c.remaining_ms(clock) == 7000
    c.start(clock)  # resume
    clock.advance(7)
    assert c.tick(clock) is True and c.state == FINISHED
    assert c.tick(clock) is False  # reported exactly once
    c.reset()
    assert c.state == IDLE and c.remaining_ms(clock) == 10_000


def test_precision_does_not_depend_on_tick_count():
    clock_a, clock_b = FakeClock(), FakeClock()
    a, b = Countdown(60_000), Countdown(60_000)
    a.start(clock_a)
    b.start(clock_b)
    for _ in range(600):  # 600 ticks of 50 ms
        clock_a.advance(0.05)
        a.tick(clock_a)
    clock_b.advance(30)  # a single jump of 30 s, no tick in between
    assert a.remaining_ms(clock_a) == b.remaining_ms(clock_b) == 30_000


def test_add_and_remove_time():
    clock = FakeClock()
    c = Countdown(60_000)
    c.start(clock)
    clock.advance(10)
    c.add_ms(clock, 300_000)
    assert c.remaining_ms(clock) == 350_000 and c.duration_ms == 360_000
    c.add_ms(clock, -400_000)  # removing more than what is left ends the countdown
    assert c.remaining_ms(clock) == 0 and c.tick(clock) is True


def test_removing_more_than_what_is_left_rings_a_paused_or_idle_timer():
    clock = FakeClock()
    engine = TimerEngine(clock)
    paused, idle = engine.create("En pause", 600), engine.create("Pas lancé", 120)
    engine.start(paused.id)
    clock.advance(400)
    engine.pause(paused.id)
    engine.add_time(paused.id, -300)  # 200 s left: removing 300 s runs it out
    engine.add_time(idle.id, -300)
    assert idle.started_at is not None and idle.recorded is False  # recorded in the history like any run
    assert {t.name for t in engine.tick()} == {"En pause", "Pas lancé"}
    assert paused.state == idle.state == FINISHED


def test_removing_less_than_what_is_left_keeps_the_timer_as_it_is():
    clock = FakeClock()
    engine = TimerEngine(clock)
    paused = engine.create("En pause", 600)
    engine.start(paused.id)
    engine.pause(paused.id)
    engine.add_time(paused.id, -300)
    assert paused.state == PAUSED and engine.remaining_ms(paused.id) == 300_000 and engine.tick() == []


def test_simultaneous_timers_are_independent():
    clock = FakeClock()
    engine = TimerEngine(clock)
    a = engine.create("Thé", 180)
    b = engine.create("Pâtes", 600)
    engine.start(a.id)
    engine.start(b.id)
    clock.advance(100)
    engine.pause(b.id)
    clock.advance(80)
    assert [t.name for t in engine.tick()] == ["Thé"]
    assert engine.remaining_ms(b.id) == 500_000 and b.state == PAUSED
    assert {t.id for t in engine.active()} == {b.id}


def test_resync_after_suspend_counts_sleep_time():
    clock = FakeClock()
    engine = TimerEngine(clock)
    item = engine.create("Sieste", 600)
    engine.start(item.id)
    clock.advance(60)
    engine.tick()  # refreshes the UTC mirror
    clock.suspend(300)  # the PC sleeps for 5 minutes: the monotonic clock does not move
    assert engine.remaining_ms(item.id) == 540_000
    engine.resync()
    assert engine.remaining_ms(item.id) == 240_000


def test_clock_change_does_not_move_a_timer():
    clock = FakeClock()
    engine = TimerEngine(clock)
    item = engine.create("x", 600)
    engine.start(item.id)
    clock.advance(10)
    clock.set_wall(datetime(2030, 1, 1))  # the user changes the system clock
    assert engine.remaining_ms(item.id) == 590_000


def test_restore_running_timer_and_expired_while_closed():
    clock = FakeClock()
    engine = TimerEngine(clock)
    keep, gone = engine.create("long", 3600), engine.create("short", 120)
    engine.start(keep.id)
    engine.start(gone.id)
    clock.advance(1)
    engine.tick()
    rows = engine.to_list()
    clock.suspend(300)  # the app is closed for 5 minutes
    reopened = TimerEngine(clock)
    expired = reopened.restore(rows)
    assert [t.name for t in expired] == ["short"]
    assert reopened.items[keep.id].state == RUNNING
    assert 3_290_000 < reopened.remaining_ms(keep.id) < 3_300_000


def test_restore_ignores_damaged_rows():
    engine = TimerEngine(FakeClock())
    assert engine.restore([{"id": "x"}, {"countdown": 3}, {"id": "y", "countdown": {"state": "bogus"}}]) == []


def test_formatting():
    assert format_hms(61_000) == "01:01" and format_hms(3_725_000) == "1:02:05"
    assert format_hms(1) == "00:01"  # a running countdown never shows zero early
    assert format_stopwatch(61_234, "centi") == "01:01.23"
    assert format_stopwatch(3_661_234, "milli") == "1:01:01.234"
    assert (
        format_duration(3900) == "1 h 05 min" and format_duration(25 * 60) == "25 min" and format_duration(45) == "45 s"
    )
