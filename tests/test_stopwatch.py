from jellytimer.core.clock import FakeClock
from jellytimer.core.stopwatch import IDLE, PAUSED, RUNNING, Stopwatch


def test_start_pause_resume_reset():
    clock = FakeClock()
    sw = Stopwatch(clock)
    sw.start()
    clock.advance(1.5)
    sw.pause()
    clock.advance(100)
    assert sw.state == PAUSED and sw.elapsed_ms() == 1500
    sw.start()
    clock.advance(0.25)
    assert sw.state == RUNNING and sw.elapsed_ms() == 1750
    sw.reset()
    assert sw.state == IDLE and sw.elapsed_ms() == 0 and sw.laps == []


def test_laps_best_and_worst():
    clock = FakeClock()
    sw = Stopwatch(clock)
    assert sw.lap() is None  # not running
    sw.start()
    for seconds in (10, 7, 12):
        clock.advance(seconds)
        sw.lap()
    assert [lp.lap_ms for lp in sw.laps] == [10_000, 7_000, 12_000]
    assert [lp.total_ms for lp in sw.laps] == [10_000, 17_000, 29_000]
    assert sw.best_worst() == (2, 3)


def test_delete_lap_renumbers():
    clock = FakeClock()
    sw = Stopwatch(clock)
    sw.start()
    for _ in range(3):
        clock.advance(5)
        sw.lap()
    sw.delete_lap(2)
    assert [lp.index for lp in sw.laps] == [1, 2] and sw.laps[1].total_ms == 15_000
    clock.advance(5)
    assert sw.lap().lap_ms == 5_000  # the next lap is measured from the last remaining one


def test_csv_and_clipboard_text():
    clock = FakeClock()
    sw = Stopwatch(clock)
    sw.start()
    clock.advance(1.234)
    sw.lap()
    assert sw.to_csv("milli").splitlines() == ["lap,lap_time,total_time", "1,00:01.234,00:01.234"]
    assert "Tour 1" in sw.to_text()


def test_restore_is_paused():
    clock = FakeClock()
    sw = Stopwatch(clock)
    sw.start()
    clock.advance(42)
    sw.lap()
    data = sw.to_dict()
    other = Stopwatch(clock)
    assert other.restore(data) is True
    clock.advance(999)
    assert other.state == PAUSED and other.elapsed_ms() == 42_000 and len(other.laps) == 1
    assert Stopwatch(clock).restore({"nope": 1}) is False
