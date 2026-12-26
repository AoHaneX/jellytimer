"""Offscreen UI smoke tests: nothing here plays a sound, touches the registry or registers a hotkey."""

from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QPushButton

from jellytimer import __version__
from jellytimer.app import EXPECTED_ASSETS
from jellytimer.models.alarm import Alarm
from jellytimer.models.history import HistoryEntry
from jellytimer.models.program import Program
from jellytimer.paths import asset
from jellytimer.platform.autostart import Autostart, MemoryRunKey
from jellytimer.services.events import RingStarted
from jellytimer.ui.main_window import NAV, MainWindow
from jellytimer.ui.popup import STOPWATCH_KEY, timer_key
from jellytimer.ui.theme import load_fonts, stylesheet
from jellytimer.ui.widgets import WrapCheck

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
    win.close()


def test_nine_sections_with_the_nap_in_the_drawer(window):
    assert [text for _, text in NAV] == [
        "Accueil", "Minuteurs", "Chronomètre", "Alarmes", "Pomodoro",
        "Sieste", "Bibliothèque de sons", "Historique", "Paramètres",
    ]  # fmt: skip
    assert list(window.pages) == [key for key, _ in NAV]


def test_every_page_renders_with_data(window, env):
    s = env.service
    s.create_timer("Thé", 300)
    s.stopwatch_action("start")
    s.save_alarm(Alarm(name="Réveil", time="07:00", repeat="daily"))
    s.run_program([p for p in s.programs if p.kind == "pomodoro"][0].id)
    for key in window.pages:
        window.goto(key)
        env.advance(1)
        window.pages[key].update_live()
        assert not window.pages[key].grab().isNull()


HOSTILE_NAME = '<img src="file:///nowhere.png">hostile'  # Qt would render this as HTML in an auto-format label


def test_names_are_shown_as_plain_text_never_as_html(window, env):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel

    s = env.service
    s.create_timer(HOSTILE_NAME, 300)
    s.save_alarm(Alarm(name=HOSTILE_NAME, time="07:00", repeat="daily"))
    program = [p for p in s.programs if p.kind == "pomodoro"][0]
    program.name = HOSTILE_NAME
    s.save_program(program)
    s.run_program(program.id)
    window.toast(HOSTILE_NAME)
    for key in window.pages:
        window.goto(key)
        env.advance(1)
        window.pages[key].update_live()
    shown = [lbl for lbl in window.findChildren(QLabel) if "hostile" in lbl.text()]
    assert len(shown) >= 3  # home, timers/alarms/pomodoro pages and the speech bubble show the name
    assert all(lbl.textFormat() == Qt.TextFormat.PlainText for lbl in shown)


def test_message_boxes_show_their_text_as_plain_text(qapp, monkeypatch):
    from PySide6.QtCore import Qt

    from jellytimer.ui.errors import MessageDialog
    from jellytimer.ui.widgets import ask, inform

    shown = []
    monkeypatch.setattr(MessageDialog, "exec", lambda self: shown.append(self.findChildren(QLabel)) or 0)
    ask(None, "Titre", f"Supprimer « {HOSTILE_NAME} » ?")
    inform(None, "Titre", HOSTILE_NAME)
    inform(None, "Titre", HOSTILE_NAME, warning=True)
    assert len(shown) == 3  # questions, notices and errors all use the one window
    for labels in shown:
        texts = [lbl for lbl in labels if HOSTILE_NAME in lbl.text()]
        assert texts and all(lbl.textFormat() == Qt.TextFormat.PlainText for lbl in texts)


def test_message_windows_are_compact_and_a_question_returns_the_answer(qapp, monkeypatch):
    from jellytimer.ui.errors import MessageDialog
    from jellytimer.ui.widgets import ask

    short = MessageDialog(None, "Durée invalide", "Choisissez une durée d'au moins une seconde.")
    assert short.width() == 380 and short.height() < 190  # was 231 px high: the wrapped text inflated the size hint
    long = MessageDialog(None, "Import impossible", "a.mp3 : trop lourd\n" * 3, "error")
    assert long.height() > short.height()
    answers = iter((1, 0))
    monkeypatch.setattr(MessageDialog, "exec", lambda self: next(answers))
    assert ask(None, "Quitter", "Quitter ?") is True and ask(None, "Quitter", "Quitter ?") is False


def test_every_page_fits_the_phone_sized_window(window, env):
    long_name = "Un nom particulièrement long, avec " + "Unmotsansespacesdutout" * 3
    env.service.create_timer(long_name, 3725)
    env.service.create_timer("", 90, start=False)
    env.service.stopwatch_action("start")
    env.service.save_alarm(Alarm(name=long_name, time="07:00", repeat="daily"))
    window.resize(*MainWindow.MIN_SIZE)
    for key, page in window.pages.items():
        window.goto(key)
        assert page.content.minimumSizeHint().width() <= MainWindow.MIN_SIZE[0] - 30, key
    assert window.minimumWidth() == MainWindow.MIN_SIZE[0]


def test_a_wide_saved_frame_from_the_old_layout_opens_portrait(qapp, env):
    env.service.settings.window_geometry = [50, 50, 960, 620]
    win = MainWindow(env.service, Autostart(MemoryRunKey()), tray_wanted=False)
    win.show()
    try:
        assert win.height() > win.width()
    finally:
        win.quitting = True
        win.tick_timer.stop()
        win.close()


def test_ring_window_has_a_red_stop_and_one_click_snooze_presets(qapp, env):
    from PySide6.QtWidgets import QPushButton

    from jellytimer.models.sound import SoundPlan
    from jellytimer.services.events import RingInfo
    from jellytimer.ui.dialogs import RingWindow

    info = RingInfo("x", "alarm", "Réveil", "07:00", SoundPlan(), snooze_minutes=7)
    ring = RingWindow(env.service, info)
    buttons = {b.text(): b for b in ring.findChildren(QPushButton)}
    assert buttons["Arrêter"].property("role") == "stop"
    assert [t for t in buttons if t.endswith("min")] == ["5 min", "7 min", "10 min", "15 min"]


def test_the_mascot_floats_up_and_down_without_jumping(qapp):
    from jellytimer.ui.widgets import MascotLabel

    mascot = MascotLabel("mascot-home.png", 80, animated=False)
    offsets = []
    for step in range(0, 101, 5):  # one full cycle
        mascot._moved(step / 100)
        offsets.append(mascot._offset)
    assert offsets[0] == pytest.approx(offsets[-1])  # the loop restarts where it ended: no teleport
    assert min(offsets) < 0 < max(offsets) and offsets[10] == pytest.approx(max(offsets))  # low point at mid-cycle
    assert all(abs(a - b) < 2 for a, b in zip(offsets, offsets[1:], strict=False))


def test_wrapping_checkbox_keeps_its_text_and_toggles(qapp):
    box = WrapCheck("Une très longue phrase " * 8)
    box.setChecked(True)
    box.resize(200, 10)
    assert box.isChecked()
    assert box.text().startswith("Une très longue")
    assert box.heightForWidth(200) > box.heightForWidth(2000)


def test_clicking_the_mascot_plays_the_gif_once(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from jellytimer.ui import widgets

    image = pytest.importorskip("PIL.Image")
    frames = [image.new("RGB", (16, 16), color) for color in ("red", "blue")]
    gif = tmp_path / "mascot.gif"
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=30, loop=0)
    monkeypatch.setattr(widgets, "mascot_gif", lambda: gif)
    mascot = widgets.MascotLabel("mascot-home.png", 80, animated=False)
    mascot.show()
    assert not mascot.playing_gif()
    QTest.mouseClick(mascot, Qt.MouseButton.LeftButton)
    assert mascot.playing_gif()
    QTest.qWait(400)
    assert not mascot.playing_gif()  # the GIF loops forever but is played a single time


def test_the_gif_keeps_the_size_of_the_still_mascot(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest

    from jellytimer.ui import widgets

    image = pytest.importorskip("PIL.Image")
    frames = []
    for _ in range(2):  # visible part much smaller than the canvas, unlike the still
        frame = image.new("RGBA", (200, 200), (0, 0, 0, 0))
        frame.paste((255, 0, 0, 255), (80, 60, 120, 140))
        frames.append(frame)
    gif = tmp_path / "mascot.gif"
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=200, loop=0, disposal=2)
    monkeypatch.setattr(widgets, "mascot_gif", lambda: gif)
    mascot = widgets.MascotLabel("mascot-home.png", 84, animated=False)
    mascot.setStyleSheet("background: transparent;")
    mascot.show()

    def visible() -> QRect:
        img = QImage(mascot.size() * 2, QImage.Format.Format_ARGB32)
        img.fill(0)
        img.setDevicePixelRatio(2)
        mascot.render(img, QPoint(0, 0))
        return widgets._opaque_box(img)

    still = visible()
    QTest.mouseClick(mascot, Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    assert mascot.playing_gif()
    playing = visible()
    assert abs(playing.width() - still.width()) <= 2 and abs(playing.height() - still.height()) <= 2
    assert abs(playing.x() - still.x()) <= 2 and abs(playing.y() - still.y()) <= 2


def test_the_nap_page_lists_the_saved_naps_and_keeps_a_new_one(window, env):
    window.goto("nap")
    page = window.pages["nap"]
    before = page.saved_list.count()
    page._save_nap()
    assert [p.kind for p in env.service.programs].count("nap") == 4
    assert page.saved_list.count() == before + 1
    assert all(p.kind == "nap" for p in env.service.favorites() if p.name.startswith("Sieste"))


def test_ring_opens_an_identifiable_window_and_stop_closes_it(window, env):
    s = env.service
    s.save_alarm(Alarm(name="Réveil", time="08:05", repeat="once", date="2026-01-05"))
    env.advance(5 * 60 + 10, step=10)
    assert env.of(RingStarted)
    assert len(window.notifier.windows) == 1
    ring_window = next(iter(window.notifier.windows.values()))
    assert "Réveil" in ring_window.ring.title
    s.stop_all_rings()
    assert window.notifier.windows == {}


def test_starting_a_timer_pops_up_a_mini_window_with_pause_stop_and_reset(window, env):
    s = env.service
    item = s.create_timer("Pâtes", 90)
    window.on_tick()
    popup = window.popups[f"t:{item.id}"]
    assert popup.isVisible() and popup.size().toTuple() == (260, 220)  # 196 plus the row of the arrow, timers only
    assert popup.main.text() == "Pause" and popup.stop.property("role") == "stop"
    popup.main.click()
    assert item.state == "paused" and popup.main.text() == "Reprendre"
    popup.main.click()
    assert item.state == "running"
    popup.stop.click()
    assert item.state == "idle" and item.id not in [k[2:] for k in window.popups]
    window.on_tick()
    assert window.popups == {}  # stopped: it does not come back


def test_a_mini_window_closed_by_hand_stays_closed_while_the_timer_runs(window, env):
    item = env.service.create_timer("Thé", 300)
    window.on_tick()
    window.popups[f"t:{item.id}"].close()
    window.on_tick()
    assert window.popups == {} and item.state == "running"


def test_sessions_pop_up_by_themselves_but_the_stopwatch_only_on_demand(window, env):
    s = env.service
    s.stopwatch_action("start")
    s.run_program([p for p in s.programs if p.kind == "pomodoro"][0].id)
    window.on_tick()
    assert set(window.popups) == {f"r:{next(iter(s.runs))}"}  # no pop-up for the stopwatch
    window.pages["stopwatch"].compact.click()
    assert "sw" in window.popups
    window.popups["sw"].lap.click()
    assert len(s.stopwatch.laps) == 1
    window.popups["sw"].stop.click()
    assert "sw" not in window.popups


def test_auto_popup_can_be_turned_off(window, env):
    env.service.settings.auto_popups = False
    env.service.create_timer("Thé", 300)
    window.on_tick()
    assert window.popups == {}


def test_plus_opens_a_drawer_that_goes_to_the_secondary_sections(window):
    window.resize(400, 700)
    window.toggle_drawer()
    assert window.drawer.is_open() and set(window.drawer.buttons) == {"nap", "sounds", "history", "settings"}
    window.drawer.buttons["history"].click()
    assert window.stack.currentWidget() is window.pages["history"]
    assert not window.drawer.is_open() and window.nav["more"].isChecked()


def test_plus_is_never_framed_together_with_a_tab_of_the_bar(window):
    window.resize(400, 700)
    window.goto("home")
    window.toggle_drawer()
    more = window.nav["more"]
    assert window.nav["home"].isChecked() and more.isChecked() and more.property("ghost") is True  # text only
    window.drawer.close_drawer()  # also what Escape or a click on the layer does
    assert not more.isChecked()
    window.goto("history")
    assert more.isChecked() and more.property("ghost") is False and not window.nav["home"].isChecked()


def test_closing_without_tray_quits_when_nothing_is_pending(window, env):
    window.close()
    assert window.quitting
    assert env.service.db._conn is not None  # the window never leaves a half-closed state behind


def test_shortcuts_follow_settings_and_run_actions(window, env):
    s = env.service
    timer = s.create_timer("t", 60, start=False)
    window.run_action("timer_toggle")
    assert s.timers.items[timer.id].state == "running"
    s.settings.shortcuts["timer_toggle"].key = "Ctrl+Shift+Y"
    window.apply_settings()
    assert any(sc.key().toString() == "Ctrl+Shift+Y" for sc in window.shortcuts)


def test_bundled_files_exist_and_sounds_are_valid_wav():
    for parts in EXPECTED_ASSETS:
        assert asset(*parts).is_file(), parts
    for name in ("soft", "bell", "aquatic", "sunrise"):
        with wave.open(str(asset("sounds", f"{name}.wav"))) as wav:
            assert 0.5 < wav.getnframes() / wav.getframerate() < 30


def test_legal_copies_match_the_root_files():
    for root_name, bundled in (
        ("LICENSE", "LICENSE.txt"),
        ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
        ("ASSETS.md", "ASSETS.md"),
    ):
        assert (ROOT / root_name).read_bytes() == asset("legal", bundled).read_bytes(), root_name


def test_self_test_runs_from_anywhere_without_the_workspace(tmp_path):
    report = tmp_path / "report.json"
    env = {"PYTHONPATH": str(ROOT / "src"), "QT_QPA_PLATFORM": "offscreen", "PATH": str(Path(sys.executable).parent)}
    import os

    env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
    done = subprocess.run(
        [sys.executable, "-m", "jellytimer", "--self-test", str(report)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    data = json.loads(report.read_text(encoding="utf-8"))
    assert done.returncode == 0 and data["ok"], [c for c in data["checks"] if not c["ok"]]
    assert {c["name"] for c in data["checks"]} == {
        "bundled files",
        "font",
        "audio probe",
        "waveform decoder",
        "storage",
        "window",
    }


def test_version_flag():
    done = subprocess.run(
        [sys.executable, "-m", "jellytimer", "--version"],
        env={"PYTHONPATH": str(ROOT / "src"), "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")},
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.stdout.strip() == f"JellyTimer {__version__}"


def test_alarm_dialog_is_tall_and_narrow_and_collects_several_dates(window, env):
    from PySide6.QtCore import QDate

    from jellytimer.ui.dialogs import AlarmDialog

    dialog = AlarmDialog(env.service, None, window)
    assert dialog.height() > dialog.width() and dialog.time.time().toString("HH:mm") == "08:00"
    assert dialog.ring.value() == 30 and dialog.snooze.value() == 5
    dialog.show()
    assert not dialog.dates_box.isVisible() and not dialog.days_box.isVisible()
    dialog.mode.setCurrentIndex(dialog.mode.findData("dates"))
    assert dialog.dates_box.isVisible()
    first, second = QDate.currentDate().addDays(1), QDate.currentDate().addDays(3)
    dialog.date.setDate(first)
    dialog._add_date()
    dialog.dates.add(second)
    dialog._render_dates()
    alarm = dialog.alarm()
    assert alarm.repeat == "dates" and alarm.dates == [first.toString("yyyy-MM-dd"), second.toString("yyyy-MM-dd")]
    dialog.mode.setCurrentIndex(dialog.mode.findData("days"))
    assert dialog.days_box.isVisible()
    dialog.days[2].setChecked(True)
    assert dialog.alarm().days == [2]
    dialog.close()


def test_dates_picker_toggles_days_and_returns_them_all(qapp):
    from PySide6.QtCore import QDate

    from jellytimer.ui.dialogs import DatesPicker

    today = QDate.currentDate()
    picker = DatesPicker([today], None)
    picker._toggle(today.addDays(2))
    picker._toggle(today.addDays(4))
    picker._toggle(today)  # a second click removes the day
    assert picker.dates() == [today.addDays(2), today.addDays(4)]


def test_sound_library_is_a_plain_list_and_the_dialog_saves_the_played_part(window, env):
    from jellytimer.paths import asset
    from jellytimer.ui.sound_dialog import SoundDialog

    mine = env.service.library.import_file(asset("sounds", "bell.wav"), "Ma cloche")
    window.goto("sounds")
    page = window.pages["sounds"]
    names = [page.table.item(r, 1).text() for r in range(page.table.rowCount())]
    assert "Ma cloche" in names and page.table.columnCount() == 3
    row_buttons = page.table.cellWidget(names.index("Ma cloche"), 0).findChildren(QPushButton)
    assert [b.toolTip() for b in row_buttons] == ["Écouter", "Réglages du son"]  # play, then the wrench
    assert page.table.item(names.index("Ma cloche"), 2).text() != "—"  # the length comes from the WAV itself
    dialog = SoundDialog(env.service, mine, window)
    assert dialog.editor._peaks  # a WAV shows its waveform
    dialog.editor.set_sound(dialog.editor._peaks, dialog.editor.duration_ms, 300, 900)
    dialog.name.setText("Cloche courte")
    dialog.accept()
    saved = env.service.library.get(mine.id)
    assert (saved.name, saved.clip_start_ms, saved.clip_end_ms) == ("Cloche courte", 300, 900)


def test_wheel_only_changes_a_field_once_it_is_clicked(qapp):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QScrollArea, QSpinBox, QVBoxLayout, QWidget

    from jellytimer.ui.widgets import WheelGuard

    guard = WheelGuard(qapp)
    qapp.installEventFilter(guard)
    try:
        content = QWidget()
        layout = QVBoxLayout(content)
        spin = QSpinBox()  # the first field of a page gets the focus by itself, as on the Accueil page
        spin.setRange(0, 100)
        spin.setValue(5)
        layout.addWidget(spin)
        other = QPushButton("other")
        layout.addWidget(other)
        layout.addWidget(QWidget(minimumHeight=2000))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(content)
        area.resize(300, 300)
        area.show()
        QApplication.processEvents()

        def wheel() -> None:
            event = QWheelEvent(
                QPointF(10, 10), QPointF(10, 10), QPoint(), QPoint(0, -120),
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
            )  # fmt: skip
            QApplication.sendEvent(spin, event)

        wheel()
        assert spin.value() == 5 and area.verticalScrollBar().value() > 0  # the page scrolled, the field did not
        assert spin.lineEdit().hasFocus()  # it has the focus, but nobody clicked it: still no change
        before = area.verticalScrollBar().value()
        QTest.mouseClick(spin.lineEdit(), Qt.MouseButton.LeftButton)  # a real click lands on the edit part
        QApplication.processEvents()
        assert spin.lineEdit().selectedText() == "5"  # the number is selected: typing replaces it
        wheel()
        assert spin.value() == 4 and area.verticalScrollBar().value() == before  # clicked: now the field reacts
        other.setFocus(Qt.FocusReason.TabFocusReason)
        spin.setFocus(Qt.FocusReason.TabFocusReason)  # back by keyboard only
        wheel()
        assert spin.value() == 4
    finally:
        qapp.removeEventFilter(guard)
        area.close()


def test_alarm_switch_turns_an_alarm_on_and_says_why_when_it_cannot(window, env, monkeypatch):
    from jellytimer.ui.pages import alarms as alarms_page

    asked = []
    monkeypatch.setattr(alarms_page, "ask", lambda *args: asked.append(args[2]) or False)
    ok = env.service.save_alarm(Alarm(name="Matin", time="07:00", repeat="days", days=[0, 1], enabled=False))
    stale = env.service.save_alarm(
        Alarm(name="Passée", time="05:00", repeat="dates", dates=["2026-01-04"], enabled=False)
    )
    window.goto("alarms")
    rows = {key: widget for key, (widget, _update) in window.pages["alarms"].rows.rows.items()}
    rows[ok.id].switch.click()
    assert next(a for a in env.service.alarms if a.id == ok.id).enabled and rows[ok.id].switch.isChecked()
    assert [d.property("on") for d in rows[ok.id].day_labels][:3] == [True, True, False]
    rows[stale.id].switch.click()
    assert not next(a for a in env.service.alarms if a.id == stale.id).enabled
    assert not rows[stale.id].switch.isChecked() and len(asked) == 1


def test_clicking_a_week_day_dot_ticks_or_unticks_that_day(window, env):
    alarm = env.service.save_alarm(Alarm(name="Sport", time="07:00", repeat="days", days=[4]))
    window.goto("alarms")
    row_ = next(widget for key, (widget, _u) in window.pages["alarms"].rows.rows.items() if key == alarm.id)
    stored = lambda: next(a for a in env.service.alarms if a.id == alarm.id).days  # noqa: E731
    row_.day_labels[1].clicked.emit()
    assert stored() == [1, 4] and row_.day_labels[1].property("on") is True
    row_.day_labels[4].clicked.emit()
    row_.day_labels[1].clicked.emit()  # the last day cannot be removed: the alarm keeps one
    assert stored() == [1]


def test_a_mini_window_has_a_pin_and_the_tray_entry_follows_what_runs(window, env):
    from PySide6.QtCore import Qt

    from jellytimer.ui.tray import TrayController

    s = env.service
    tray = TrayController(window)

    def mini_entry():
        tray.rebuild()
        return next(a for a in tray.menu.actions() if "mini-fenêtres" in a.text())

    assert not mini_entry().isEnabled() and mini_entry().text() == "Afficher les mini-fenêtres"  # nothing runs
    item = s.create_timer("Thé", 300)
    window.on_tick()
    popup = window.popups[f"t:{item.id}"]
    assert mini_entry().text() == "Masquer les mini-fenêtres" and mini_entry().isEnabled()
    assert popup.pin.isChecked() and popup.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    popup.pin.click()  # unpinned: it can go behind other windows, and the choice is kept
    assert not popup.pin.isChecked() and not s.settings.compact_on_top
    popup.pin.click()
    assert popup.pin.isChecked() and s.settings.compact_on_top


def test_a_kind_filter_hiding_the_latest_entry_does_not_reload_the_history_every_tick(window, env, monkeypatch):
    s, now = env.service, env.clock.now()
    s.db.history_add(HistoryEntry("timer", "Thé", 60, 60, "completed", now))
    s.db.history_add(HistoryEntry("nap", "Sieste", 60, 60, "completed", now))
    window.goto("history")
    page = window.pages["history"]
    page.kind.setCurrentIndex(page.kind.findData("timer"))
    assert [e.name for e in page.entries] == ["Thé"]
    reloads = []
    monkeypatch.setattr(page, "reload", lambda: reloads.append(1))
    for _ in range(3):
        page.update_live()
    assert reloads == []
    s.db.history_add(HistoryEntry("timer", "Café", 60, 60, "completed", now))
    page.update_live()
    assert reloads == [1]


def test_history_column_widths_are_kept_between_launches(window, env):
    window.goto("history")
    page = window.pages["history"]
    page.table.setColumnWidth(0, 333)
    page._save_widths()  # the drag's debounce timer fires this
    assert env.service.db.kv_get("history_columns")[0] == 333
    assert page._saved_widths()[0] == 333
    env.service.db.kv_set("history_columns", ["bad"])
    assert page._saved_widths() == [110, 110, 110, 95, 190]


def test_a_program_started_from_the_home_or_nap_page_opens_the_right_page(window, env):
    s = env.service
    pomodoro = next(p for p in s.programs if p.kind == "pomodoro")
    timer = next(p for p in s.programs if p.kind == "timer" and len(p.phases) == 1 and p.repeat == 1)
    for page in (window.pages["home"], window.pages["nap"]):
        arg = (lambda p: p.id) if page is window.pages["home"] else (lambda p: p)
        page._run(arg(pomodoro))
        assert window.stack.currentWidget() is window.pages["pomodoro"]
        page._run(arg(timer))
        assert window.stack.currentWidget() is window.pages["timers"]
    window.run_program(pomodoro.id)
    assert window.stack.currentWidget() is window.pages["pomodoro"]
    window.run_program(timer.id)
    assert window.stack.currentWidget() is window.pages["timers"]


def test_a_too_heavy_sound_is_refused_and_the_error_window_says_so(window, env, tmp_path, monkeypatch):
    from jellytimer.platform.mci import AudioError
    from jellytimer.services import library
    from jellytimer.ui.errors import MessageDialog

    big = tmp_path / "gros.wav"
    big.write_bytes(b"x" * 1024)
    monkeypatch.setattr(library, "MAX_IMPORT_BYTES", 512)
    with pytest.raises(AudioError, match="trop lourd"):
        env.service.library.import_file(big)
    shown = []
    monkeypatch.setattr(
        MessageDialog, "exec", lambda self: shown.append([lbl.text() for lbl in self.findChildren(QLabel)]) or 0
    )
    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog.getOpenFileNames", lambda *a, **k: ([str(big)], ""))
    window.goto("sounds")
    window.pages["sounds"]._import()
    assert any("gros.wav" in text and "trop lourd" in text for text in shown[0])


def test_every_icon_the_application_asks_for_exists(window):
    from jellytimer.ui.icons import DRAWINGS, icon
    from jellytimer.ui.theme import nav_icon

    assert all(not nav_icon(key).isNull() and nav_icon(key).availableSizes() for key in window.pages)
    for name in ("pin", "close", "minimize", "settings", "check", *DRAWINGS):
        assert icon(name).availableSizes() or not nav_icon(name).isNull()


def test_the_edit_dialogs_open_beside_the_window_only_the_first_time(window, env, monkeypatch):
    from jellytimer.ui import dialogs
    from jellytimer.ui.dialogs import AlarmDialog, ProgramDialog
    from jellytimer.ui.sound_dialog import SoundDialog

    placed = []
    monkeypatch.setattr(dialogs, "place_beside", lambda dialog, _window: placed.append(type(dialog).__name__))
    sound = env.service.library.all()[0]
    for dialog in (AlarmDialog(env.service, None, window), ProgramDialog(env.service, None, None, window),
                   SoundDialog(env.service, sound, window)):  # fmt: skip
        dialog.show()
        dialog.hide()
        dialog.show()
        dialog.close()
    assert placed == ["AlarmDialog", "ProgramDialog", "SoundDialog"]


def test_the_window_starts_with_its_tray_icon(qapp, env, monkeypatch):
    from PySide6.QtWidgets import QSystemTrayIcon

    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    win = MainWindow(env.service, Autostart(MemoryRunKey()), tray_wanted=True)
    try:
        assert win.tray is not None and win.tray_available
    finally:
        win.quitting = True
        win.tick_timer.stop()
        win.close()


def test_each_shortcut_has_its_own_reset_button(window, env):
    from PySide6.QtGui import QKeySequence

    s = env.service
    page = window.pages["settings"]
    window.goto("settings")
    assert not page.resets["timer_reset"].isEnabled()  # already the default: nothing to undo
    page.editors["timer_reset"].setKeySequence(QKeySequence("Ctrl+C"))
    page.editors["timer_reset"].editingFinished.emit()
    page.globals["timer_reset"].setChecked(True)
    assert s.settings.shortcuts["timer_reset"].key == "Ctrl+C" and page.resets["timer_reset"].isEnabled()
    assert not page.resets["open_app"].isEnabled()  # the other shortcuts are untouched
    page.resets["timer_reset"].click()
    assert s.settings.shortcuts["timer_reset"].key == "Ctrl+Shift+R" and not s.settings.shortcuts["timer_reset"].global_
    assert page.editors["timer_reset"].keySequence().toString() == "Ctrl+Shift+R"
    assert not page.resets["timer_reset"].isEnabled()


def test_mini_window_shows_how_much_of_the_countdown_has_gone_by(window, env):
    item = env.service.create_timer("Thé", 200)
    window.on_tick()
    popup = window.popups[f"t:{item.id}"]
    assert popup.percent.text() == "0 %"
    env.advance(50)
    popup.update_live()
    assert popup.percent.text() == "25 %"
    env.advance(149)
    popup.update_live()
    assert popup.percent.text() == "99 %"  # rounded down: 100 % only once the timer is over
    sw = window.open_popup("sw") or window.popups["sw"]
    assert sw.percent.isHidden()  # a stopwatch has no end to measure against


def test_a_finished_timer_offers_its_own_length_then_5_and_15_minutes(env):
    from PySide6.QtWidgets import QPushButton

    from jellytimer.models.sound import SoundPlan
    from jellytimer.services.events import RingInfo
    from jellytimer.ui.dialogs import RingWindow

    def offered(seconds: int) -> list[str]:
        info = RingInfo(
            "x", "timer", "Pâtes", "Minuteur terminé.", SoundPlan(), snooze_minutes=5, repeat_seconds=seconds
        )
        return [b.text() for b in RingWindow(env.service, info).findChildren(QPushButton) if b.text() != "Arrêter"]

    assert offered(10) == ["10 s", "5 min", "15 min"]
    assert offered(180) == ["3 min", "5 min", "15 min"]
    assert offered(300) == ["5 min", "15 min"]  # the same length is not offered twice
    assert offered(3600) == ["1 h", "5 min", "15 min"]


def test_pomodoro_page_offers_a_choice_only_with_several_profiles(window):
    service = window.service
    page = window.pages["pomodoro"]
    page.on_show()
    assert [p.name for p in service.programs if p.kind == "pomodoro"] == ["Pomodoro classique"]
    assert page.combo.isHidden() and not page.only.isHidden() and page.only.text() == "Pomodoro classique"
    service.duplicate_program(service.programs[service.programs.index(page._current())].id)
    page.on_show()
    assert not page.combo.isHidden() and page.only.isHidden()


def test_program_window_builds_only_the_page_it_shows_and_keeps_custom_icon_and_colour(window, env):
    from jellytimer.ui.dialogs import ProgramDialog

    pomodoro = next(p for p in env.service.programs if p.kind == "pomodoro")
    dialog = ProgramDialog(env.service, pomodoro, "pomodoro", window)
    assert list(dialog._pages) == ["pomodoro"]  # the three other pages (and their sound editors) are not built
    dialog.icon_custom.setText("🐙")
    dialog.icon_custom.textEdited.emit("🐙")
    dialog._set_color("#123abc")
    saved = env.service.save_program(dialog.program())
    assert (saved.icon, saved.color) == ("🐙", "#123abc")
    assert Program.from_dict(saved.to_dict()).icon == "🐙"  # an older database keeps its icon keys ("bolt") as well
    dialog._set_icon("moon")
    assert dialog.program().icon == "moon" and dialog.icon_custom.text() == ""
    new = ProgramDialog(env.service, None, None, window)  # new program: switching the type builds the page then
    new.kind.setCurrentIndex(new.kind.findData("sequence"))
    assert set(new._pages) == {"timer", "sequence"} and new.width() >= 500
    new.kind.setCurrentIndex(new.kind.findData("nap"))
    assert new.width() == 420 and new.program().kind == "nap"


def test_building_a_window_never_flashes_stray_windows(window, env):
    from PySide6.QtWidgets import QApplication

    from jellytimer.ui.dialogs import ProgramDialog
    from jellytimer.ui.popup import RunPopup
    from jellytimer.ui.widgets import SoundPlanEditor, show_child

    def visible_windows() -> list:
        return [w for w in QApplication.topLevelWidgets() if w.isVisible()]

    before = visible_windows()
    editor = SoundPlanEditor(env.service)  # no parent yet: its loop and duration fields must not open windows
    ProgramDialog(env.service, None, None, window)
    RunPopup(env.service, "stopwatch")
    QApplication.processEvents()
    assert set(visible_windows()) <= set(before)  # windows leaked by other tests may be collected meanwhile
    assert editor.loop.isHidden() is False and editor.fade.isHidden()  # the choices still apply once shown
    orphan = QLabel("x")
    show_child(orphan, True)
    assert not orphan.isVisible()
    show_child(orphan, False)


def test_choosing_another_sound_stops_the_preview_of_the_old_one(qapp, env):
    from jellytimer.ui.widgets import SoundPlanEditor

    editor = SoundPlanEditor(env.service)
    editor._toggle_preview()
    assert env.service.audio.is_playing(editor._key)
    editor.combo.setCurrentIndex((editor.combo.currentIndex() + 1) % editor.combo.count())
    assert not env.service.audio.is_playing(editor._key)


def test_right_click_on_a_sound_listens_to_it_or_deletes_it(window, env, monkeypatch):
    from jellytimer.paths import asset

    mine = env.service.library.import_file(asset("sounds", "bell.wav"), "Ma cloche")
    window.goto("sounds")
    page = window.pages["sounds"]

    def choose(sound, wanted):
        menu = page._sound_menu(sound)
        actions = {a.text(): a for a in menu.actions()}
        if actions[wanted].isEnabled():
            actions[wanted].trigger()
        return {text: a.isEnabled() for text, a in actions.items()}

    assert choose(mine, "Écouter") == {"Écouter": True, "Supprimer": True}
    assert page.playing_id == mine.id  # same effect as pressing its play button
    choose(mine, "Arrêter")
    assert page.playing_id == ""
    builtin = next(s for s in page._sounds if s.builtin)
    assert choose(builtin, "Supprimer")["Supprimer"] is False  # the sounds shipped with JellyTimer stay
    monkeypatch.setattr("jellytimer.ui.pages.sounds.confirm_delete", lambda *a: True)
    choose(mine, "Supprimer")
    assert env.service.library.get(mine.id) is None


def test_sound_window_buttons_are_close_for_built_in_and_delete_next_to_save_for_mine(window, env):
    from jellytimer.paths import asset
    from jellytimer.ui.sound_dialog import SoundDialog

    def texts(dialog):
        return sorted(b.text() for b in dialog.findChildren(QPushButton) if b.isVisibleTo(dialog) or b.text())

    builtin = next(s for s in env.service.library.all() if s.builtin)
    assert "Fermer" in texts(SoundDialog(env.service, builtin, window))
    assert "Annuler" not in texts(SoundDialog(env.service, builtin, window))
    mine = env.service.library.import_file(asset("sounds", "bell.wav"), "Ma cloche")
    own = texts(SoundDialog(env.service, mine, window))
    assert "Enregistrer" in own and "Supprimer ce son" in own and "Annuler" not in own and "Fermer" not in own


def test_pomodoro_window_has_its_own_picture_behind(qapp, env):
    from jellytimer.ui.dialogs import ProgramDialog
    from jellytimer.ui.theme import backdrop

    assert not backdrop("pomodoro.webp").isNull()  # the file ships and Qt can read WebP
    dialog = ProgramDialog(env.service, None, "pomodoro")
    dialog.resize(420, 720)
    assert not dialog.grab().isNull()  # paints with the picture without error


@pytest.mark.parametrize("state", [True, False])
def test_main_window_follows_the_animations_setting(window, env, state):
    env.service.settings.animations = state
    window.sea.refresh()
    assert window.sea.running is state


def test_mini_window_arrow_opens_six_adjustments_and_the_card_has_no_arrow(window, env):
    s = env.service
    item = s.create_timer("Thé", 20 * 60 + 40, start=True)  # 20 min 40 s: "+20 min"
    window.open_popup(timer_key(item.id))
    popup = window.popups[timer_key(item.id)]
    chips = {b.text(): b for b in popup.adjust.findChildren(QPushButton)}
    assert list(chips) == ["−5 min", "−1 min", "+1 min", "+5 min", "+10 min", "+20 min"]
    assert popup.adjust.isHidden() and popup.height() == 220
    popup.more.click()
    assert not popup.adjust.isHidden() and popup.height() > 220
    arrow, main, reset = popup.more.geometry(), popup.main.geometry(), popup.reset.geometry()
    assert main.bottom() < arrow.top() and arrow.bottom() < popup.adjust.geometry().top()  # arrow under Pause and Stop
    assert popup.adjust.geometry().bottom() < reset.top()  # Reset stays under every adjustment
    assert abs(arrow.center().x() - popup.width() / 2) <= 2  # centred
    before = s.timers.remaining_ms(item.id)
    chips["+20 min"].click()
    assert s.timers.remaining_ms(item.id) - before in range(1_195_000, 1_205_000)
    chips["−5 min"].click()
    popup.more.click()
    assert popup.adjust.isHidden() and popup.height() == 220

    ten = s.create_timer("Dix", 600, start=True)  # "+10 min" already exists: no second one
    short = s.create_timer("Court", 30, start=True)  # under a minute: nothing to add
    window.open_popup(timer_key(ten.id))
    window.open_popup(timer_key(short.id))
    assert window.popups[timer_key(ten.id)].unit_chip.isHidden()
    assert window.popups[timer_key(short.id)].unit_chip.isHidden()
    window.open_popup(STOPWATCH_KEY)
    assert window.popups[STOPWATCH_KEY].more.isHidden()  # timers only

    window.goto("timers")
    window.pages["timers"].update_live()
    card = window.pages["timers"].rows.rows[item.id][0]
    assert not hasattr(card, "more") and not hasattr(card, "adjust")  # the Minuteurs page keeps its own buttons


def test_the_alarm_card_shows_a_date_only_for_a_day_the_user_chose():
    from datetime import datetime

    from jellytimer.ui.pages.alarms import repeat_text

    armed = datetime(2026, 1, 5, 6, 0)
    assert repeat_text(Alarm(time="07:00")) == "Une seule fois"
    assert repeat_text(Alarm(time="07:00", date="2026-01-05", armed_at=armed)) == "Une seule fois"  # next occurrence
    assert repeat_text(Alarm(time="07:00", date="2026-01-09", armed_at=armed)) == "09/01/2026"


def test_right_click_menus_carry_the_actions_of_the_card_buttons(window, env):
    s = env.service

    def texts(entries):
        return [e[0] for e in entries if e]

    item = s.create_timer("Thé", 300, start=False)
    window.goto("timers")
    window.pages["timers"].update_live()
    card = window.pages["timers"].rows.rows[item.id][0]
    idle = card.context_entries()
    assert texts(idle) == ["Démarrer", "Arrêter", "Réinitialiser", "Modifier", "Enregistrer comme programme",
                           "Ouvrir dans une mini-fenêtre", "Supprimer"]  # fmt: skip
    assert not idle[1][2]  # nothing to stop yet
    idle[0][1]()  # the first entry starts it, like the button
    card.update_item(s.timers.items[item.id])
    running = card.context_entries()
    assert running[0][0] == "Pause" and running[1][2]
    running[-1][1]()  # "Supprimer" removes it, no question asked, like the card's bin button
    assert item.id not in s.timers.items

    alarm = s.save_alarm(Alarm(name="Réveil", time="07:00", repeat="daily"))
    window.goto("alarms")
    window.pages["alarms"].update_live()
    row = window.pages["alarms"].rows.rows[alarm.id][0]
    assert texts(row.context_entries()) == ["Désactiver", "Modifier", "Dupliquer", "Supprimer"]
    row.context_entries()[0][1]()
    assert not next(a for a in s.alarms if a.id == alarm.id).enabled
    assert row.context_entries()[0][0] == "Activer"
    row.context_entries()[3][1]()  # Dupliquer (index 1 is a separator)
    assert len(s.alarms) == 2

    window.goto("nap")
    holders = [w for w in window.pages["nap"].findChildren(QFrame) if hasattr(w, "context_entries")]
    assert holders and texts(holders[0].context_entries())[0] == "Lancer"
    assert texts(holders[0].context_entries())[-1] == "Supprimer"

    window.goto("pomodoro")
    page = window.pages["pomodoro"]
    assert texts(page._profile_menu())[0] == "Démarrer une session"
    assert texts(page._run_menu()) == ["Pause", "Phase suivante", "Ouvrir dans une mini-fenêtre", "Réinitialiser"]


def test_clicking_the_ring_window_mascot_turns_the_clock_with_a_ticking(env):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from jellytimer.models.sound import SoundPlan
    from jellytimer.services.events import RingInfo
    from jellytimer.ui.dialogs import RingWindow
    from jellytimer.ui.widgets import MascotLabel

    ring = RingWindow(env.service, RingInfo("x", "alarm", "Réveil", "07:00", SoundPlan()))
    mascot = ring.findChild(MascotLabel)
    assert mascot is not None and not mascot.playing_gif()
    QTest.mouseClick(mascot, Qt.MouseButton.LeftButton)
    assert mascot.playing_gif()
    assert [p[1].name for p in env.backend.played] == ["clock.wav"]
    ring.close()
    assert not env.backend.playing  # the ticking stops with the window


def test_the_drawer_panel_paints_the_main_background_when_illustrations_are_on(window, env):
    assert window.drawer.scene() == window.sea.paint  # the window's own sea
    env.service.settings.illustrations = False
    assert window.drawer.scene() is None  # then the plain panel of the stylesheet
    drawn = []
    window.drawer.scene = lambda: lambda painter, w, h: drawn.append((w, h))
    window.drawer.panel.resize(230, 400)
    window.drawer.panel.grab()
    assert drawn == [(window.width(), window.height())]  # the whole window's scene, of which the panel shows a part


def test_the_mini_window_adjustments_are_sorted_by_time_with_the_timers_own_length(window, env):
    def order(minutes: int) -> list[str]:
        item = env.service.create_timer(f"T{minutes}", minutes * 60, start=True)
        window.open_popup(timer_key(item.id))
        grid = window.popups[timer_key(item.id)]._grid
        cells = [(grid.getItemPosition(i)[:2], grid.itemAt(i).widget().text()) for i in range(grid.count())]
        return [text for _pos, text in sorted(cells)]

    assert order(2) == ["−5 min", "−1 min", "+1 min", "+2 min", "+5 min", "+10 min"]
    assert order(8) == ["−5 min", "−1 min", "+1 min", "+5 min", "+8 min", "+10 min"]
    assert order(20) == ["−5 min", "−1 min", "+1 min", "+5 min", "+10 min", "+20 min"]
    assert order(5) == ["−5 min", "−1 min", "+1 min", "+5 min", "+10 min"]  # its own length is already there
