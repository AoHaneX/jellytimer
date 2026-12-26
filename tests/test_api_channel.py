"""The assistant channel end to end: local server, ``--api`` process, start-on-demand rules, and the real windows."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from jellytimer import __version__, agent
from jellytimer.paths import asset, data_dir
from jellytimer.platform.api_channel import ApiServer, api_name
from jellytimer.platform.autostart import Autostart, MemoryRunKey
from jellytimer.services.api import JellyTimerApi
from jellytimer.ui import popup
from jellytimer.ui.main_window import MainWindow
from jellytimer.ui.remote_port import WindowPort
from jellytimer.ui.theme import load_fonts, stylesheet

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    load_fonts()
    app.setStyleSheet(stylesheet())
    return app


@pytest.fixture
def window(qapp, env):
    win = MainWindow(env.service, Autostart(MemoryRunKey()), tray_wanted=False)
    win.show()
    yield win
    win.quitting = True
    win.tick_timer.stop()
    for opened in list(win.popups.values()):
        opened.close()
    win.close()


@pytest.fixture
def served(qapp, window, env):
    """The real window, its port and a listening channel, named after the temporary profile."""
    api = JellyTimerApi(env.service, WindowPort(window))
    server = ApiServer(api_name(data_dir()), api.handle)
    assert server.listening
    yield api
    server._server.close()


def pump_until(done, timeout=20.0):
    deadline = time.monotonic() + timeout
    while not done() and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.005)
    assert done(), "timed out"


def api_process(request: dict, folder: Path) -> subprocess.Popen:
    """``JellyTimer --api`` as ReefKit Tools runs it, against the profile of this test."""
    (folder / "request.json").write_text(json.dumps({"api": 1, "timeout_s": 15, **request}), encoding="utf-8")
    (folder / "response.json").unlink(missing_ok=True)
    return subprocess.Popen(  # noqa: S603 - the interpreter running these tests, fixed arguments
        [sys.executable, "-m", "jellytimer", "--api", str(folder / "request.json"), str(folder / "response.json")],
        env={
            "PYTHONPATH": str(ROOT / "src"),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "PATH": os.environ.get("PATH", ""),
            "JELLYTIMER_DATA_DIR": str(data_dir()),
            "QT_QPA_PLATFORM": "offscreen",
        },
    )


@pytest.fixture
def ask(tmp_path):
    """Send one request the way the connector does, while this thread serves the channel like the application."""

    def send(request: dict) -> dict:
        process = api_process(request, tmp_path)
        pump_until(lambda: process.poll() is not None, 60)
        assert process.returncode == 0
        return json.loads((tmp_path / "response.json").read_text(encoding="utf-8"))

    return send


def test_a_request_reaches_the_service_that_runs(served, env, window, ask):
    answer = ask({"op": "timer.create", "args": {"name": "Thé", "seconds": 90}})
    assert answer["ok"] is True, answer
    assert answer["result"]["timer"]["remaining_s"] == 90
    (item,) = env.service.timers.items.values()
    assert item.name == "Thé" and item.state == "running"  # the one clock of the application, not a copy
    assert ask({"op": "app.status"})["result"]["timers"][0]["id"] == item.id
    assert ask({"op": "timer.pause", "args": {"id": "inconnu"}})["error"]["code"] == "not_found"


def test_a_closed_application_is_started_only_when_the_request_allows_it():
    never = {"api": 1, "op": "timer.create", "args": {"seconds": 60}}
    nobody = lambda name, message, timeout: None  # noqa: E731
    launched: list[int] = []

    def launch() -> int:
        launched.append(1)
        return 4242

    refused = agent.answer(never, call=nobody, launch=launch, name="x")
    assert refused["error"]["code"] == "not_running" and launched == []
    status = agent.answer({"api": 1, "op": "app.status", "start_app": False}, call=nobody, launch=launch, name="x")
    assert status["result"] == {"running": False, "version": __version__, "api": 1} and launched == []
    # started, but it never answers: no success is announced
    stuck = agent.answer({**never, "start_app": True}, call=nobody, launch=launch, name="x", start_timeout_s=0.3)
    assert stuck["ok"] is False and stuck["error"]["code"] == "app_unavailable" and launched == [1]


def test_the_started_application_answers_and_is_reported_as_started():
    replies = iter([None, None, {"ok": True, "result": {"started": True}}])
    answer = agent.answer(
        {"api": 1, "op": "timer.create", "args": {"seconds": 60}, "start_app": True},
        call=lambda name, message, timeout: next(replies),
        launch=lambda: 777,
        name="x",
    )
    assert answer == {"ok": True, "result": {"started": True}, "started_app": True, "pid": 777}


def test_a_launch_that_fails_is_an_error_not_a_success():
    def broken() -> int:
        raise OSError(2, "No such file", "JellyTimer.exe")

    answer = agent.answer(
        {"api": 1, "op": "timer.create", "args": {"seconds": 60}, "start_app": True},
        call=lambda name, message, timeout: None,
        launch=broken,
        name="x",
    )
    assert answer["ok"] is False and answer["error"]["code"] == "app_unavailable"


def test_the_application_that_runs_is_the_one_that_answers_even_when_the_assistant_connection_ends(served, env, ask):
    ask({"op": "timer.create", "args": {"name": "Four", "seconds": 600}})
    env.advance(10)
    # the connection of the first request is long closed; a later request still finds the same running timer
    later = ask({"op": "timer.get", "args": {"id": "four"}})["result"]["timer"]
    assert later["state"] == "running" and later["remaining_s"] == 590


# --- the real windows ------------------------------------------------------------------------------------------
def test_the_mini_window_opens_and_follows_actions_made_from_either_side(served, env, window, monkeypatch):
    monkeypatch.setattr(window, "show_main", lambda: pytest.fail("the main window must stay where it is"))
    timer = served.call("timer.create", {"name": "Thé", "seconds": 300})["timer"]
    key = popup.timer_key(timer["id"])
    assert window.popups[key].isVisible() and window.popups[key].main.text() == "Pause"

    served.call("timer.pause", {"id": timer["id"]})  # from the assistant: visible in the window
    assert window.popups[key].main.text() == "Reprendre"
    env.service.timer_action(timer["id"], "add", 60)  # from the window: visible to the assistant
    assert served.call("timer.get", {"id": timer["id"]})["timer"]["remaining_s"] == 360
    window.popups[key].main.click()  # the real button of the mini window
    assert served.call("timer.get", {"id": timer["id"]})["timer"]["state"] == "running"

    served.call("timer.stop", {"id": timer["id"]})
    assert key not in window.popups and served.call("timer.get", {"id": timer["id"]})["timer"]["state"] == "idle"


def test_a_start_without_a_window_stays_without_one_and_a_closed_window_can_be_shown_again(served, env, window):
    assert env.service.settings.auto_popups is True
    timer = served.call("timer.create", {"seconds": 300, "show_popup": False})["timer"]
    window._sync_popups()  # what the tick does: the automatic mini window must not appear
    key = popup.timer_key(timer["id"])
    assert key not in window.popups
    shown = served.call("timer.popup", {"id": timer["id"], "show": True})["timer"]
    assert shown["popup"]["open"] is True and window.popups[key].isVisible()
    served.call("timer.popup", {"id": timer["id"], "show": False})
    assert key not in window.popups and served.call("timer.get", {"id": timer["id"]})["timer"]["state"] == "running"


def test_session_and_stopwatch_windows(served, env, window):
    session = served.call("session.start_pomodoro", {"focus_min": 25})["session"]
    assert window.popups[popup.run_key(session["id"])].isVisible()
    watch = served.call("stopwatch.start", {})["stopwatch"]
    assert watch["popup"]["open"] and window.popups[popup.STOPWATCH_KEY].isVisible()
    env.advance(3)
    window.popups[popup.STOPWATCH_KEY].update_live()
    assert window.popups[popup.STOPWATCH_KEY].digits._text.startswith("00:03")


def test_the_clock_state_comes_from_the_real_timer_of_the_window(served, window):
    assert served.call("app.status", {})["engine"]["running"] is True
    window.tick_timer.stop()
    with pytest.raises(Exception, match="not running"):
        served.call("timer.create", {"seconds": 60})
    assert not window.service.timers.items


# --- contracts that other repositories rely on ------------------------------------------------------------------
def test_the_marker_read_by_reefkit_tools_matches_the_application():
    marker = json.loads(asset("agent.json").read_text(encoding="utf-8"))
    assert marker == {"api": agent.API_VERSION, "version": __version__}


def test_popup_keys_are_the_ones_of_the_mini_windows():
    from jellytimer.services import api_base

    assert (api_base.timer_key("a"), api_base.run_key("b"), api_base.STOPWATCH_KEY) == (
        popup.timer_key("a"),
        popup.run_key("b"),
        popup.STOPWATCH_KEY,
    )
