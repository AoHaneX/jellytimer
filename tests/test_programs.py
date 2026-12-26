from datetime import date, datetime

from jellytimer.core import programs as states
from jellytimer.core.clock import FakeClock
from jellytimer.core.programs import ProgramRun
from jellytimer.core.stats import completed_sessions, daily_focus_seconds, focus_by_program, weekly_focus_seconds
from jellytimer.models.history import HistoryEntry
from jellytimer.models.program import Phase, Program, default_programs, nap_program, pomodoro_program


def test_default_pomodoro_structure():
    program = pomodoro_program()
    kinds = [("F" if p.focus else ("L" if p.seconds == 15 * 60 else "S"), p.seconds // 60) for p in program.phases]
    assert kinds == [("F", 25), ("S", 5), ("F", 25), ("S", 5), ("F", 25), ("S", 5), ("F", 25), ("L", 15)]


def test_pomodoro_without_trailing_short_break():
    program = pomodoro_program(cycles=2)
    assert [p.focus for p in program.phases] == [True, False, True]


def test_presets_are_complete_and_valid():
    names = [p.name for p in default_programs()]
    for expected in (
        "Pause 5 min",
        "Pause 15 min",
        "Pause 30 min",
        "Pomodoro classique",
        "Sieste 30 min",
        "Sieste 2 h",
    ):
        assert expected in names
    for program in default_programs():
        Program.from_dict(program.to_dict())  # every preset passes the strict decoder


def test_sequence_runs_phases_in_order_and_counts_focus_time():
    clock = FakeClock()
    program = Program(kind="sequence", phases=[Phase("A", 60, focus=True), Phase("B", 30), Phase("C", 60, focus=True)])
    run = ProgramRun.start(program, clock)
    ended = []
    for _ in range(160):
        clock.advance(1)
        event = run.tick()
        if event:
            ended.append((event.index, event.has_next))
    assert ended == [(0, True), (1, True), (2, False)]
    assert run.state == states.DONE and run.focus_elapsed_ms() == 120_000 and run.elapsed_ms() == 150_000


def test_repeat_expands_the_phase_list():
    program = Program(kind="sequence", phases=[Phase("A", 10), Phase("B", 5)], repeat=3)
    assert len(program.expanded_phases()) == 6 and program.total_seconds == 45


def test_without_auto_advance_the_run_waits_for_the_user():
    clock = FakeClock()
    program = pomodoro_program(cycles=2, auto_advance=False)
    run = ProgramRun.start(program, clock)
    clock.advance(25 * 60)
    event = run.tick()
    assert event and not event.auto and run.state == states.WAITING and run.index == 1
    clock.advance(600)  # waiting time is not counted
    assert run.elapsed_ms() == 25 * 60_000
    run.next_phase()
    assert run.state == states.RUNNING


def test_pause_resume_and_skip():
    clock = FakeClock()
    run = ProgramRun.start(pomodoro_program(cycles=2), clock)
    clock.advance(60)
    run.pause()
    clock.advance(600)
    run.resume()
    assert run.countdown.remaining_ms(clock) == (25 * 60 - 60) * 1000
    event = run.skip()
    assert event and event.auto and run.index == 1
    assert run.focus_elapsed_ms() == 60_000  # only what was really spent in focus


def test_cycle_counter():
    clock = FakeClock()
    run = ProgramRun.start(pomodoro_program(), clock)
    assert run.cycle() == (1, 4)
    run.skip()
    run.skip()
    assert run.cycle() == (2, 4)


def test_nap_with_sleep_margin_is_two_phases_and_rings_after_the_sum():
    program = nap_program(rest_min=30, margin_min=10)
    assert [(p.label, p.seconds) for p in program.phases] == [("Endormissement", 600), ("Repos", 1800)]
    assert program.phases[0].silent_end and not program.phases[1].silent_end
    assert program.total_seconds == 40 * 60
    assert len(nap_program(rest_min=20).phases) == 1  # no margin: a simple nap


def test_run_roundtrip_and_expiry_while_closed():
    clock = FakeClock()
    run = ProgramRun.start(pomodoro_program(cycles=2), clock)
    clock.advance(100)
    run.tick()
    data = run.to_dict()
    clock.advance(10)
    same, expired = ProgramRun.from_dict(data, clock)
    assert not expired and same.state == states.RUNNING and same.index == 0
    clock.suspend(3600)
    _, expired = ProgramRun.from_dict(data, clock)
    assert expired


def test_statistics():
    now = datetime(2026, 1, 7, 12)
    entries = [
        HistoryEntry("pomodoro", "Pomodoro", 6000, 6000, "completed", now, focus_s=6000),
        HistoryEntry("pomodoro", "Pomodoro", 1500, 600, "cancelled", datetime(2026, 1, 3), focus_s=600),
        HistoryEntry("program", "Lecture", 3000, 3000, "completed", datetime(2025, 12, 1), focus_s=3000),
        HistoryEntry("timer", "Thé", 180, 180, "completed", now),
    ]
    assert daily_focus_seconds(entries, date(2026, 1, 7)) == 6000
    assert weekly_focus_seconds(entries, date(2026, 1, 7)) == 6600
    assert completed_sessions(entries) == 2
    assert focus_by_program(entries)[0] == ("Pomodoro", 6600)
